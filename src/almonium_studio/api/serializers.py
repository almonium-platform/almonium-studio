from __future__ import annotations

from rest_framework import serializers

from almonium_studio.catalog.models import (
    Chapter,
    ContentBlock,
    Edition,
    PipelineRun,
    SourceDownload,
    Work,
)
from almonium_studio.ingest.source import SUPPORTED_SOURCE_EXTENSIONS
from almonium_studio.languages import LANGUAGE_CHOICES
from almonium_studio.levels.adaptation_floor import PROBE_LEVELS
from almonium_studio.sources.intake import create_source_edition
from almonium_studio.sources.source_download import (
    DownloadRefused,
    check_download_url,
    check_page_url,
)


class WorkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Work
        fields = (
            "id",
            "slug",
            "title",
            "author",
            "description",
            "original_language",
            "publication_year",
            "cover_url",
        )


class EditionSerializer(serializers.ModelSerializer):
    work = WorkSerializer(read_only=True)
    # Clients need this to offer (or withhold) side-by-side reading: only
    # canonical and parallel editions share canonical block groups.
    supports_parallel_reading = serializers.BooleanField(read_only=True)
    machine_generated = serializers.BooleanField(source="is_machine_generated", read_only=True)
    # The blurb in the edition's language, or the work's when it has none of its own.
    description = serializers.CharField(source="public_description", read_only=True)
    translator = serializers.CharField(source="public_translator", read_only=True, allow_null=True)

    class Meta:
        model = Edition
        fields = (
            "id",
            "slug",
            "work",
            "source_edition_id",
            "title",
            "author",
            "description",
            "language",
            "edition_type",
            "parallel_role",
            "supports_parallel_reading",
            "machine_generated",
            "translator",
            "cefr_level",
            "status",
            "word_count",
            "source_sha256",
            "published_book_id",
            "published_at",
            "created_at",
            "updated_at",
        )


class EditionUploadSerializer(serializers.Serializer):
    source_file = serializers.FileField()
    work_slug = serializers.SlugField(max_length=160)
    work_title = serializers.CharField(max_length=500)
    author = serializers.CharField(max_length=300)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    original_language = serializers.ChoiceField(choices=LANGUAGE_CHOICES)
    publication_year = serializers.IntegerField(min_value=1, max_value=9999)
    cover_url = serializers.URLField(max_length=1000, required=False, allow_blank=True)
    edition_slug = serializers.SlugField(max_length=180)
    edition_title = serializers.CharField(max_length=500)
    language = serializers.ChoiceField(choices=LANGUAGE_CHOICES)
    edition_type = serializers.ChoiceField(choices=Edition.EditionType.choices)
    cefr_level = serializers.ChoiceField(choices=Edition.CEFRLevel.choices)

    def validate_source_file(self, source):
        if not any(
            source.name.lower().endswith(extension) for extension in SUPPORTED_SOURCE_EXTENSIONS
        ):
            raise serializers.ValidationError("Only EPUB and TEI XML files are supported.")
        return source

    def validate(self, attrs):
        # An upload never derives from another edition: a translation or
        # abridgement joins the work its slug names and is read on its own.
        if attrs["edition_type"] != Edition.EditionType.ORIGINAL:
            attrs["work"] = Work.objects.filter(
                slug=attrs["work_slug"], visibility=Work.Visibility.PUBLIC
            ).first()
            if attrs["work"] is None:
                raise serializers.ValidationError(
                    {"work_slug": "A derived edition must join a work already in the catalogue."}
                )
        return attrs

    def create(self, validated_data):
        return create_source_edition(**validated_data)


class PrivateImportSerializer(serializers.Serializer):
    import_id = serializers.UUIDField()
    owner_id = serializers.UUIDField()
    owner_label = serializers.CharField(
        max_length=150, allow_blank=True, required=False, default=""
    )
    source_file = serializers.FileField()
    # Every bibliographic field is optional: blanks are read from the file
    # header after ingestion and refined by the metadata stage.
    title = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    author = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")
    language = serializers.ChoiceField(
        choices=LANGUAGE_CHOICES, required=False, allow_blank=True, default=""
    )
    publication_year = serializers.IntegerField(
        min_value=1,
        max_value=9999,
        required=False,
        allow_null=True,
    )

    def validate_source_file(self, source):
        if not any(
            source.name.lower().endswith(extension) for extension in SUPPORTED_SOURCE_EXTENSIONS
        ):
            raise serializers.ValidationError("Only EPUB and TEI XML files are supported.")
        return source

    def create(self, validated_data):
        from almonium_studio.sources.intake import create_private_import

        return create_private_import(**validated_data)


class PrivateImportMetadataSerializer(serializers.Serializer):
    """The owner's confirmed metadata; a missing key leaves that field alone."""

    title = serializers.CharField(max_length=500, required=False)
    author = serializers.CharField(max_length=300, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    language = serializers.ChoiceField(choices=LANGUAGE_CHOICES, required=False)
    publication_year = serializers.IntegerField(
        min_value=1, max_value=9999, required=False, allow_null=True
    )


class PipelineRunSerializer(serializers.ModelSerializer):
    edition_slug = serializers.CharField(source="edition.slug", read_only=True)

    class Meta:
        model = PipelineRun
        fields = (
            "id",
            "edition_id",
            "edition_slug",
            "stage",
            "status",
            "progress",
            "confidence",
            "summary",
            "error",
            "created_at",
            "started_at",
            "finished_at",
        )


def before_the_story(chapter: Chapter) -> dict:
    """The mark of a preface or title page: a reader new to the book starts behind it."""
    return {"front": True} if chapter.analysis_role == Chapter.AnalysisRole.FRONT else {}


class ContentBlockSerializer(serializers.ModelSerializer):
    chapter = serializers.IntegerField(source="chapter.sequence")
    chapter_title = serializers.CharField(source="chapter.title")

    class Meta:
        model = ContentBlock
        fields = (
            "id",
            "block_id",
            "chapter",
            "chapter_title",
            "sequence",
            "block_type",
            "text",
            "sentences",
            "align_group",
            "source_ref",
            "attributes",
        )

    def to_representation(self, instance):
        return {**super().to_representation(instance), **before_the_story(instance.chapter)}


class TranslationEstimateSerializer(serializers.Serializer):
    edition_slug = serializers.SlugField(max_length=180)
    target_language = serializers.CharField(max_length=35)
    tier = serializers.ChoiceField(choices=["draft", "quality"], default="quality")
    mode = serializers.ChoiceField(choices=["batch", "inline"], default="batch")


class TranslationJobSerializer(TranslationEstimateSerializer):
    job_id = serializers.UUIDField()
    register = serializers.ChoiceField(
        choices=Edition.LiteraryRegister.choices,
        default=Edition.LiteraryRegister.CONTEMPORARY,
    )
    auto_publish = serializers.BooleanField(default=True)


class LibraryIngestSerializer(serializers.Serializer):
    suggestion_id = serializers.UUIDField()
    import_id = serializers.UUIDField()
    owner_id = serializers.UUIDField()
    title = serializers.CharField(max_length=500)
    author = serializers.CharField(max_length=300)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    language = serializers.ChoiceField(choices=LANGUAGE_CHOICES)
    publication_year = serializers.IntegerField(
        min_value=1, max_value=9999, required=False, allow_null=True
    )


class SourceFallbackSerializer(serializers.Serializer):
    """Another free text of the same book, tried when the one asked for cannot be had."""

    download_url = serializers.URLField(max_length=1000)
    source_kind = serializers.ChoiceField(choices=SourceDownload.Kind.choices)
    source_page_url = serializers.URLField(max_length=1000)

    def validate(self, attrs):
        errors = {}
        for field, check in (
            ("download_url", check_download_url),
            ("source_page_url", check_page_url),
        ):
            try:
                check(attrs[field], attrs["source_kind"])
            except DownloadRefused as error:
                errors[field] = str(error)
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class SourceIngestSerializer(serializers.Serializer):
    external_id = serializers.UUIDField()
    download_url = serializers.URLField(max_length=1000)
    source_kind = serializers.ChoiceField(choices=SourceDownload.Kind.choices)
    source_page_url = serializers.URLField(max_length=1000)
    title = serializers.CharField(max_length=500)
    author = serializers.CharField(max_length=300)
    language = serializers.ChoiceField(choices=LANGUAGE_CHOICES)
    publication_year = serializers.IntegerField(
        min_value=1, max_value=9999, required=False, allow_null=True
    )
    # what the factory makes of the text once it is on the shelf; nothing when absent
    levels = serializers.ListField(
        child=serializers.ChoiceField(choices=PROBE_LEVELS), required=False, default=list
    )
    languages = serializers.ListField(
        child=serializers.ChoiceField(choices=LANGUAGE_CHOICES), required=False, default=list
    )
    # a reader is waiting for the text: the live queue, and no patience with a library
    live = serializers.BooleanField(required=False, default=False)
    # other free texts of the same book in the same language, best first
    fallbacks = SourceFallbackSerializer(many=True, required=False, default=list, max_length=5)

    def validate(self, attrs):
        errors = {}
        if attrs["language"] in attrs.get("languages", []):
            errors["languages"] = "A translation is into another language than the text's."
        for field, check in (
            ("download_url", check_download_url),
            ("source_page_url", check_page_url),
        ):
            try:
                check(attrs[field], attrs["source_kind"])
            except DownloadRefused as error:
                errors[field] = str(error)
        if errors:
            raise serializers.ValidationError(errors)
        return attrs
