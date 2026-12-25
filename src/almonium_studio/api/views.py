from __future__ import annotations

import hmac
import os

from django.http import FileResponse, HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from almonium_studio.alignment.tasks import align_edition_to_source
from almonium_studio.api.serializers import (
    ContentBlockSerializer,
    EditionSerializer,
    EditionUploadSerializer,
    LibraryIngestSerializer,
    PipelineRunSerializer,
    PrivateImportMetadataSerializer,
    PrivateImportSerializer,
    SourceIngestSerializer,
    TranslationEstimateSerializer,
    TranslationJobSerializer,
    before_the_story,
)
from almonium_studio.catalog.metadata import confirm_metadata, metadata_payload
from almonium_studio.catalog.models import (
    BlockAlignment,
    Edition,
    EditionTombstone,
    PipelineRun,
    Work,
)
from almonium_studio.catalog.tasks import split_edition_sentences
from almonium_studio.ingest.epub_cover import find_cover
from almonium_studio.publishing.promotion import (
    PieceConflict,
    PromotionError,
    accepted_promotion_token,
    capabilities,
    export_bundle,
    export_listing,
    import_bundle,
    piece_inventory,
    queue_publications,
)
from almonium_studio.publishing.promotion_client import TOKEN_HEADER as PROMOTION_TOKEN_HEADER
from almonium_studio.sources.intake import (
    SourceIngestConflict,
    create_library_ingest,
    create_source_ingest,
)
from almonium_studio.spending.spend import ai_spend
from almonium_studio.storage.purge import purge_edition
from almonium_studio.translations.translation_jobs import (
    JobConflict,
    JobNotFound,
    cancel_translation,
    estimate_translation,
    library_ingest,
    library_ingest_status,
    source_ingest,
    start_translation_job,
    translation_job,
    translation_status,
)


class EditionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Edition.objects.select_related("work", "source_edition")
    serializer_class = EditionSerializer
    permission_classes = [permissions.IsAdminUser]

    @action(
        detail=False,
        methods=["post"],
        parser_classes=[MultiPartParser, FormParser],
        serializer_class=EditionUploadSerializer,
    )
    def upload(self, request):
        serializer = EditionUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        edition = serializer.save()
        return Response(EditionSerializer(edition).data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["get"])
    def blocks(self, request, pk=None):
        edition = self.get_object()
        blocks = edition.blocks.select_related("chapter").order_by("chapter__sequence", "sequence")
        return Response(ContentBlockSerializer(blocks, many=True).data)

    @action(detail=True, methods=["post"])
    def split_sentences(self, request, pk=None):
        edition = self.get_object()
        split_edition_sentences.delay(str(edition.id))
        return Response({"status": "queued"}, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def align_to_source(self, request, pk=None):
        edition = self.get_object()
        if edition.inferred_alignment_source is None:
            return Response(
                {"edition": "Only a standalone edition with a canonical text can be aligned."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        align_edition_to_source.delay(str(edition.id))
        return Response({"status": "queued"}, status=status.HTTP_202_ACCEPTED)


class PipelineRunViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = PipelineRun.objects.select_related("edition")
    serializer_class = PipelineRunSerializer
    permission_classes = [permissions.IsAdminUser]


class InternalBooksPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        expected = os.getenv("ALMONIUM_STUDIO_PUBLISHER_SECRET", "")
        provided = request.headers.get("X-Almonium-Studio-Secret", "")
        return bool(expected and provided and hmac.compare_digest(expected, provided))


class PrivateImportView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = PrivateImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        edition = serializer.save()
        return Response(_private_import_payload(edition), status=status.HTTP_202_ACCEPTED)


class PrivateImportDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, import_id):
        edition = _private_import(import_id, request.query_params.get("owner_id"))
        return Response(_private_import_payload(edition))

    def delete(self, request, import_id):
        """Destroy an owner's import at the owner's request.

        A private import is never published, so nothing outside the owner's own
        library refers to it and there is nothing to coordinate. The upload, the
        normalized text, and the book's words inside AI payloads all go; the
        token ledger keeps what the processing cost.
        """

        edition = _private_import(import_id, request.query_params.get("owner_id"))
        purge_edition(edition, reason=EditionTombstone.Reason.OWNER_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PrivateImportMetadataView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def put(self, request, import_id):
        edition = _private_import(import_id, request.query_params.get("owner_id"))
        serializer = PrivateImportMetadataSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fields = dict(serializer.validated_data)
        clear_year = "publication_year" in fields and fields["publication_year"] is None
        confirm_metadata(edition, **fields, clear_publication_year=clear_year)
        edition.refresh_from_db()
        return Response(_private_import_payload(edition))


class PrivateImportBlocksView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, import_id):
        edition = _private_import(import_id, request.query_params.get("owner_id"))
        if edition.status != Edition.Status.READY:
            return Response(
                {"detail": "Private book content is not ready."},
                status=status.HTTP_409_CONFLICT,
            )
        blocks = edition.blocks.select_related("chapter").order_by("chapter__sequence", "sequence")
        return Response(ContentBlockSerializer(blocks, many=True).data)


class PrivateImportSourceView(APIView):
    """The owner's upload, streamed back for a reviewer; ownership is checked first."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, import_id):
        edition = _private_import(import_id, request.query_params.get("owner_id"))
        if not edition.source_file:
            raise NotFound("Private import has no source file.")
        filename = os.path.basename(edition.source_file.name)
        return FileResponse(edition.source_file.open("rb"), as_attachment=True, filename=filename)


class PrivateImportCoverView(APIView):
    """The cover the owner's upload carries, for the owner's own shelf; 404 when it has none."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, import_id):
        edition = _private_import(import_id, request.query_params.get("owner_id"))
        found = None
        if edition.source_file:
            with edition.source_file.open("rb") as source:
                found = find_cover(source)
        if found is None:
            raise NotFound("Private import has no cover.")
        return HttpResponse(found[0], content_type=found[1])


class TranslationEstimateView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request):
        serializer = TranslationEstimateSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            return Response(estimate_translation(**serializer.validated_data))
        except JobNotFound as error:
            raise NotFound(str(error)) from error
        except ValueError as error:
            raise ValidationError({"detail": str(error)}) from error


class TranslationJobView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def post(self, request):
        serializer = TranslationJobSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            edition, created = start_translation_job(**serializer.validated_data)
        except JobNotFound as error:
            raise NotFound(str(error)) from error
        except ValueError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(
            translation_status(edition),
            status=status.HTTP_202_ACCEPTED if created else status.HTTP_200_OK,
        )


class TranslationJobDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, edition_id):
        return Response(translation_status(_translation_job(edition_id)))


class TranslationJobCancelView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def post(self, request, edition_id):
        edition = _translation_job(edition_id)
        try:
            cancel_translation(edition)
        except JobConflict as error:
            return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)
        return Response(translation_status(edition))


class LibraryIngestView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def post(self, request):
        serializer = LibraryIngestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            edition, created = create_library_ingest(**serializer.validated_data)
        except LookupError as error:
            raise NotFound(str(error)) from error
        return Response(
            library_ingest_status(edition),
            status=status.HTTP_202_ACCEPTED if created else status.HTTP_200_OK,
        )


class LibraryIngestDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, edition_id):
        try:
            edition = library_ingest(edition_id)
        except JobNotFound as error:
            raise NotFound(str(error)) from error
        return Response(library_ingest_status(edition))


class SourceIngestView(APIView):
    """A public-domain text fetched from Gutenberg or Wikisource, then ingested."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def post(self, request):
        serializer = SourceIngestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            edition, created = create_source_ingest(**serializer.validated_data)
        except SourceIngestConflict as error:
            return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)
        return Response(
            library_ingest_status(edition),
            status=status.HTTP_202_ACCEPTED if created else status.HTTP_200_OK,
        )


class SourceIngestDetailView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, edition_id):
        try:
            edition = source_ingest(edition_id)
        except JobNotFound as error:
            raise NotFound(str(error)) from error
        return Response(library_ingest_status(edition))


def _translation_job(edition_id):
    try:
        return translation_job(edition_id)
    except JobNotFound as error:
        raise NotFound(str(error)) from error


class InternalBookSummariesView(APIView):
    """Only the product API may expose a guide, after applying reading rights."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request, slug=None):
        from almonium_studio.extras.book_summaries import published

        copies = published(slug, request.query_params.get("language") if slug else None)
        if slug is None:
            return Response(copies)
        if len(copies) != 1:
            raise NotFound("Summary unavailable")
        return Response(copies[0])


class InternalAiSpendView(APIView):
    """The token ledger summed for the API's spend page; the API owns the window."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def get(self, request):
        since = _aware_datetime(request.query_params.get("since"), "since")
        until_raw = request.query_params.get("until")
        until = _aware_datetime(until_raw, "until") if until_raw else timezone.now()
        if since >= until:
            raise ValidationError({"since": "must be before until"})
        return Response(ai_spend(since, until))


class AiRequestView(APIView):
    """A model request for work outside the processor, handed to the plan workers.

    POST the request ``manage.py ask`` takes (a seat or a bare model, instructions, input, a
    schema); the answer is read from the request's own address until it is no longer
    ``queued``. Which account answers is the gateway's business, never the caller's.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalBooksPermission]

    def post(self, request):
        from almonium_studio.spending import outside_calls

        try:
            row = outside_calls.queue(request.data)
        except ValueError as refused:
            raise ValidationError({"request": str(refused)}) from refused
        return Response({"id": str(row.id), "status": row.status}, status=status.HTTP_202_ACCEPTED)

    def get(self, request, request_id):
        from almonium_studio.spending import outside_calls

        said = outside_calls.answer_of(str(request_id))
        if said is None:
            raise NotFound("No such request")
        return Response(said)


class PromotionPermission(permissions.BasePermission):
    """The token this deployment was given for promotions, and nothing else.

    It is deliberately not the publisher secret: that one guards what the
    product API may do here, and it would otherwise have to be copied to every
    machine that promotes.
    """

    def has_permission(self, request, view):
        expected = accepted_promotion_token()
        provided = request.headers.get(PROMOTION_TOKEN_HEADER, "")
        return bool(expected and provided and hmac.compare_digest(expected, provided))


class PromotionCapabilitiesView(APIView):
    """What this deployment runs, so a source can tell whether its bundle fits."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [PromotionPermission]

    def get(self, request):
        if slug := request.query_params.get("piece_slug"):
            return Response(piece_inventory(slug, reader=request.query_params.get("reader") == "1"))
        return Response(capabilities(request.query_params.getlist("slug")))


class PromotionImportView(APIView):
    """Land an edition bundle another deployment pushed here.

    The whole bundle is written in one transaction before the response, so a
    2xx means the edition is readable here and a 4xx means nothing changed.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [PromotionPermission]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        upload = request.FILES.get("bundle")
        if upload is None:
            return Response(
                {"message": "An edition bundle is required."}, status=status.HTTP_400_BAD_REQUEST
            )
        publish = str(request.data.get("publish", "")).lower() in {"1", "true", "yes", "on"}
        try:
            result = import_bundle(upload.read())
        except PieceConflict as error:
            return Response(
                {"code": error.code, "message": str(error)}, status=status.HTTP_409_CONFLICT
            )
        except PromotionError as error:
            return Response({"message": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        if publish:
            result["publish_queued"] = queue_publications(
                result["imported"] + result["skipped"], changed_works=result["changed_works"]
            )
        return Response(result)


class PromotionExportListView(APIView):
    """What may leave this deployment, for an environment that pulls instead.

    A laptop is not reachable from staging, so staging cannot push to it; the
    laptop fetches bundles with the token staging already accepts from it.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [PromotionPermission]

    def get(self, request):
        return Response(export_listing(reader=request.query_params.get("reader") == "1"))


class PromotionRemovalView(APIView):
    """A peer that cannot be pulled from says it removed an edition (publishing/sync.py).

    The removal is taken only once it is older than the hold, checked here as well, and only
    for an edition that nothing generated here still depends on.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [PromotionPermission]

    def post(self, request):
        from almonium_studio.publishing.sync import receive_removal

        missing = [
            name for name in ("edition_id", "reason", "removed_at") if not request.data.get(name)
        ]
        if missing:
            return Response(
                {"message": f"Missing {', '.join(missing)}."}, status=status.HTTP_400_BAD_REQUEST
            )
        try:
            return Response(receive_removal(dict(request.data)))
        except (PromotionError, ValueError) as error:
            return Response({"message": str(error)}, status=status.HTTP_400_BAD_REQUEST)


class PromotionCoverDecisionView(APIView):
    """The studio where covers are judged hands over a decision (extras/covers.py): it is kept
    and this environment's API and mirrors are told. Nothing is asked of a model here."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [PromotionPermission]

    def post(self, request):
        from almonium_studio.extras.covers import CoverError, receive

        try:
            return Response(receive(dict(request.data)))
        except ValueError as error:
            return Response({"message": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        except CoverError as error:
            return Response({"message": str(error)}, status=status.HTTP_502_BAD_GATEWAY)


class PromotionExportView(APIView):
    """The bundle an edition would be promoted as, for a puller to import."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [PromotionPermission]

    def get(self, request, slug):
        try:
            edition = Edition.objects.select_related("work", "source_edition").get(slug=slug)
        except Edition.DoesNotExist:
            return Response(
                {"message": f"No edition with slug {slug}."}, status=status.HTTP_404_NOT_FOUND
            )
        try:
            reader = request.query_params.get("reader") == "1"
            if reader and edition.status != Edition.Status.PUBLISHED:
                raise PromotionError("Routine sync only exports published editions.")
            bundle = export_bundle(edition, reader=reader)
        except PromotionError as error:
            return Response({"message": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        response = HttpResponse(bundle, content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{slug}.zip"'
        return response


def _aware_datetime(value, name):
    parsed = parse_datetime(value) if value else None
    if parsed is None or timezone.is_naive(parsed):
        raise ValidationError({name: "an ISO 8601 datetime with a timezone is required"})
    return parsed


def _private_import(import_id, owner_id):
    if not owner_id:
        raise NotFound("Private import not found.")
    try:
        return Edition.objects.select_related("work").get(
            id=import_id,
            work__visibility=Work.Visibility.PRIVATE,
            work__owner_id=owner_id,
        )
    except (Edition.DoesNotExist, ValueError) as error:
        raise NotFound("Private import not found.") from error


def _private_import_payload(edition):
    latest_run = edition.pipeline_runs.order_by("-created_at").first()
    return {
        "id": edition.id,
        "title": edition.title,
        "author": edition.author,
        "description": edition.work.description,
        "language": edition.language,
        "publication_year": edition.work.publication_year,
        "status": edition.status,
        "progress": latest_run.progress if latest_run else 0,
        "error": latest_run.error if latest_run else "",
        "word_count": edition.word_count,
        "metadata": metadata_payload(edition),
        "created_at": edition.created_at,
        "updated_at": edition.updated_at,
    }


class PublicExamplesView(APIView):
    """Book sentences that show a looked-up word, under the meanings of its entry.

    ``GET public/examples/?language=en&word=bank``. Only sentences a model placed under a
    meaning, from published public editions, while they still stand in the text
    (``docs/BOOK_EXAMPLES.md``). It reads what is stored: no model call, no tokenizing.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from almonium_studio.dictionary.book_examples import public_examples

        word = (request.query_params.get("word") or "").strip()
        language = (request.query_params.get("language") or "").strip()
        if not word or len(word) > 120 or not language:
            raise ValidationError("A request names its language and its word")
        try:
            return Response(public_examples(language, word))
        except ValueError as error:
            raise ValidationError(str(error)) from error


class PublishedEditionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Edition.objects.filter(
        status=Edition.Status.PUBLISHED,
        work__visibility=Work.Visibility.PUBLIC,
    ).select_related("work")
    serializer_class = EditionSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = "slug"

    @action(detail=True, methods=["get"])
    def chapters(self, request, slug=None):
        from almonium_studio.publishing.public_chapters import public_chapters

        return Response(public_chapters(self.get_object()))

    @action(detail=True, methods=["get"], url_path="characters")
    def characters(self, request, slug=None):
        from rest_framework.exceptions import ValidationError

        from almonium_studio.extras.character_cast import released_rows, visible_cast

        edition = self.get_object()
        try:
            through = int(request.query_params["through"])
        except (KeyError, ValueError) as error:
            raise ValidationError(
                {"through": "Supply the sequence of the last finished chapter."}
            ) from error
        if through < 0 or through > 2_147_483_647:
            raise ValidationError({"through": "Invalid chapter sequence."})
        if not edition.chapters.filter(sequence=through).exists():
            if through == 0:
                return Response([])
            raise NotFound("Chapter not found.")
        return Response(visible_cast(released_rows(edition), through))

    @action(detail=False, methods=["get"], url_path="aligned-editions")
    def aligned_editions(self, request):
        from almonium_studio.alignment.reader_alignment import available_companions

        return Response(available_companions(self.get_queryset()))

    @action(detail=False, methods=["get"], url_path="chapter-sequences")
    def chapter_sequences(self, request):
        """Published chapter sequences in one query, optionally for one edition.

        The per-edition chapters endpoint runs the reader analysis; a sitemap
        only needs the numbers the reader's URLs carry, which need not run 1..n.
        """
        from almonium_studio.catalog.models import Chapter

        editions = self.get_queryset()
        if slug := request.query_params.get("edition"):
            editions = editions.filter(slug=slug)
        sequences: dict[str, list[int]] = {}
        rows = (
            Chapter.objects.filter(edition__in=editions)
            .order_by("edition__slug", "sequence")
            .values_list("edition__slug", "sequence")
        )
        for slug, sequence in rows:
            sequences.setdefault(slug, []).append(sequence)
        return Response(sequences)

    @action(detail=True, methods=["get"], url_path=r"chapters/(?P<sequence>\d+)/vocabulary")
    def chapter_vocabulary(self, request, slug=None, sequence=None):
        from django.shortcuts import get_object_or_404

        from almonium_studio.dictionary.public_vocabulary import public_vocabulary

        edition = self.get_object()
        chapter = get_object_or_404(edition.chapters, sequence=sequence)
        return Response(public_vocabulary(edition, chapter))

    @action(detail=True, methods=["get"])
    def blocks(self, request, slug=None):
        from almonium_studio.dictionary.book_senses import reader_spans
        from almonium_studio.extras.character_mentions import CharacterMentions
        from almonium_studio.extras.glosses import public_notes

        edition = self.get_object()
        blocks = edition.blocks.select_related("chapter").order_by("chapter__sequence", "sequence")

        spans = reader_spans(edition)
        notes = public_notes(edition)
        characters = CharacterMentions(edition)
        payload = ContentBlockSerializer(blocks, many=True).data
        for row in payload:
            row["notes"] = notes.get(row["block_id"], [])
            if matches := characters.in_block(row["text"], row["chapter"]):
                row["character_mentions"] = matches
            if row["block_id"] in spans:
                row["sense_spans"] = spans[row["block_id"]]
        # a row of marks is shown as the break it is, and a translation, which holds no
        # scene breaks of its own, is shown the original's
        from almonium_studio.publishing.scene_breaks import with_breaks, with_marks

        payload = with_breaks(edition, with_marks(payload))
        self._attach_cast(payload, characters)
        return Response(payload)

    @staticmethod
    def _attach_cast(blocks, primary, secondary=None):
        from itertools import groupby
        from operator import itemgetter

        for chapter, group in groupby(blocks, key=itemgetter("chapter")):
            rows = list(group)
            sides = [(primary, chapter, "primary_" if secondary else "")]
            if secondary:
                # A primary chapter can span several companion chapters. Never
                # reveal a companion update beyond the first aligned passage.
                sides.append(
                    (secondary, min(row.pop("secondary_chapter") for row in rows), "secondary_")
                )
            cast = []
            for source, sequence, prefix in sides:
                mentions = (
                    hit for row in rows for hit in row.get(f"{prefix}character_mentions", [])
                )
                cast.extend(source.contents(sequence, mentions))
            if cast:
                rows[0]["character_cast"] = cast

    @action(
        detail=True,
        methods=["get"],
        url_path=r"parallel/(?P<other_slug>[^/.]+)",
    )
    def parallel(self, request, slug=None, other_slug=None):
        edition = self.get_object()
        try:
            other = self.queryset.get(slug=other_slug, work=edition.work)
        except Edition.DoesNotExist as error:
            raise NotFound("Published edition variant not found.") from error

        from almonium_studio.alignment.parallel_content import inherited_payload
        from almonium_studio.dictionary.book_senses import reader_spans
        from almonium_studio.extras.character_mentions import CharacterMentions

        primary_spans, secondary_spans = reader_spans(edition), reader_spans(other)

        primary_cast, secondary_cast = CharacterMentions(edition), CharacterMentions(other)

        def add_reader_spans(row, secondary_chapter):
            for side, spans, cast, chapter in (
                ("primary", primary_spans, primary_cast, row["chapter"]),
                ("secondary", secondary_spans, secondary_cast, secondary_chapter),
            ):
                if matches := spans.get(row[f"{side}_block_id"]):
                    row[f"{side}_sense_spans"] = matches
                if matches := cast.in_block(row[f"{side}_text"], chapter):
                    row[f"{side}_character_mentions"] = matches

        inherited = inherited_payload(edition, other, compact=True, include_secondary_chapter=True)
        if inherited is not None:
            from almonium_studio.extras.glosses import public_notes

            primary_notes, secondary_notes = public_notes(edition), public_notes(other)
            for row in inherited["blocks"]:
                add_reader_spans(row, row["secondary_chapter"])
                row["primary_notes"] = primary_notes.get(row["primary_block_id"], [])
                row["secondary_notes"] = secondary_notes.get(row["secondary_block_id"], [])
            # only what both editions hold is paired, so the original's scene breaks are added
            from almonium_studio.publishing.scene_breaks import pair_with_breaks, pair_with_marks

            inherited["blocks"] = pair_with_breaks(
                edition, pair_with_marks(edition, inherited["blocks"])
            )
            self._attach_cast(inherited["blocks"], primary_cast, secondary_cast)
            return Response(inherited)

        alignments = BlockAlignment.objects.filter(
            source_edition=other,
            target_edition=edition,
        ).select_related("source_block__chapter", "target_block__chapter")
        primary_side = "target"
        if not alignments.exists():
            alignments = BlockAlignment.objects.filter(
                source_edition=edition,
                target_edition=other,
            ).select_related("source_block__chapter", "target_block__chapter")
            primary_side = "source"
        if not alignments.exists():
            raise NotFound("Published editions have no reviewed alignment.")

        order_fields = (
            ("target_block__chapter__sequence", "target_block__sequence")
            if primary_side == "target"
            else ("source_block__chapter__sequence", "source_block__sequence")
        )
        blocks = []
        from almonium_studio.extras.glosses import public_notes

        primary_notes, secondary_notes = public_notes(edition), public_notes(other)
        for alignment in alignments.order_by(*order_fields):
            primary = alignment.target_block if primary_side == "target" else alignment.source_block
            secondary = (
                alignment.source_block if primary_side == "target" else alignment.target_block
            )
            blocks.append(
                {
                    "chapter": primary.chapter.sequence,
                    **before_the_story(primary.chapter),
                    "chapter_title": primary.chapter.title,
                    "sequence": primary.sequence,
                    "block_type": primary.block_type,
                    "primary_text": primary.text,
                    "secondary_text": secondary.text,
                    "primary_block_id": primary.block_id,
                    "secondary_block_id": secondary.block_id,
                    "primary_notes": primary_notes.get(primary.block_id, []),
                    "secondary_notes": secondary_notes.get(secondary.block_id, []),
                }
            )
            blocks[-1]["secondary_chapter"] = secondary.chapter.sequence
            add_reader_spans(blocks[-1], secondary.chapter.sequence)
        from almonium_studio.publishing.scene_breaks import pair_with_marks

        blocks = pair_with_marks(edition, blocks)
        self._attach_cast(blocks, primary_cast, secondary_cast)
        return Response(
            {
                "primary_language": edition.language,
                "secondary_language": other.language,
                "blocks": blocks,
            }
        )
