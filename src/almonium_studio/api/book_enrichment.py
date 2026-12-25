from rest_framework.response import Response
from rest_framework.views import APIView

from almonium_studio.api.views import InternalBooksPermission
from almonium_studio.dictionary import book_enrichment


class BookEnrichmentView(APIView):
    authentication_classes = []
    permission_classes = [InternalBooksPermission]

    def post(self, request):
        if request.data.get("action") == "take":
            return Response({"job": book_enrichment.take()})
        if request.data.get("action") == "finish":
            try:
                if request.data.get("claim") and book_enrichment.finish(request.data):
                    return Response({"recorded": True})
            except (ValueError, KeyError) as exc:
                return Response({"error": str(exc)}, status=400)
            return Response({"error": "Expired claim"}, status=409)
        return Response({"error": "Unknown action"}, status=400)
