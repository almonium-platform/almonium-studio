import re

from rest_framework.response import Response
from rest_framework.views import APIView

from almonium_studio.api.views import InternalBooksPermission
from almonium_studio.dictionary.grammar_translation import translate
from almonium_studio.dictionary.passage_resolution import add_definitions, cached, submit
from almonium_studio.languages import LANGUAGE_CODES


class PassageResolutionView(APIView):
    cache_only = False
    authentication_classes = []
    permission_classes = [InternalBooksPermission]

    def post(self, request):
        language = request.data.get("language")
        text = request.data.get("text")
        if not isinstance(language, str) or language not in LANGUAGE_CODES:
            return Response({"error": "Unsupported resolver language."}, status=400)
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            return Response({"error": "Supply a passage of up to 2000 characters."}, status=400)
        target = request.data.get("entry")
        if target is not None:
            if not isinstance(target, str) or not target.strip() or len(target) > 2000:
                return Response({"error": "Supply a selected word."}, status=400)
            target = target.strip().lower()
        start = request.data.get("wordStart")
        if start is not None and (
            type(start) is not int
            or not target
            or not 0 <= start < len(text)
            or not text[start:].lower().startswith(target)
        ):
            return Response({"error": "Invalid selected word position."}, status=400)
        resolve = cached if self.cache_only else submit
        result = resolve(language, text, target, start)
        if not target and result["status"] == "completed":
            add_definitions(result)
        return Response(result, status=202 if result["status"] == "pending" else 200)


class GrammarTranslationView(APIView):
    authentication_classes = []
    permission_classes = [InternalBooksPermission]

    def post(self, request):
        key, target = request.data.get("ref"), request.data.get("target")
        if (
            not isinstance(key, str)
            or not re.fullmatch("[0-9a-f]{64}", key)
            or not isinstance(target, str)
            or not re.fullmatch("[a-z]{2,3}", target)
        ):
            return Response({"error": "Invalid grammar reference or target."}, status=400)
        result = translate(key, target, generate=request.data.get("generate") is True)
        return Response(result, status=202 if result["status"] == "pending" else 200)
