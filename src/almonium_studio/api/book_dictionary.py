"""The host receives only the spellings of the public edition requested by staff."""

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from almonium_studio.api.views import InternalBooksPermission
from almonium_studio.catalog.management.commands.book_spellings import spellings
from almonium_studio.catalog.models import BookDictionaryRun
from almonium_studio.dictionary import book_sync
from almonium_studio.dictionary.book_examples import open_editions, story_blocks


class Outcome(serializers.Serializer):
    candidates = serializers.IntegerField(min_value=0)
    failed = serializers.IntegerField(min_value=0)
    refused = serializers.IntegerField(min_value=0)


class BookDictionaryView(APIView):
    authentication_classes = []
    permission_classes = [InternalBooksPermission]

    def get(self, request, run_id):
        run = get_object_or_404(BookDictionaryRun.objects.select_related("writer"), pk=run_id)
        if not run.writer.running or book_sync.pending(run.writer) != run:
            return Response({"active": False})
        edition = open_editions().filter(pk=run.edition_id, language=run.writer.language).first()
        words = spellings(b.text for b in story_blocks(edition)) if edition else {}
        if not words:
            return Response({"active": False, "empty": True})
        return Response(
            {
                "active": True,
                "language": edition.language,
                "words": run.words,
                "names": run.names,
                "spellings": {w: [uses, openings, 1] for w, (uses, openings) in words.items()},
            },
            headers={"Cache-Control": "no-store"},
        )

    def post(self, request, run_id):
        run = get_object_or_404(BookDictionaryRun, pk=run_id)
        if request.data.get("empty") is True:
            summary = "Skipped. No published public story text."
        else:
            result = Outcome(data=request.data)
            result.is_valid(raise_exception=True)
            summary = "{candidates} candidates · {refused} refused · {failed} failed".format(
                **result.validated_data
            )
        book_sync.finish(run, summary)
        return Response({"recorded": True})
