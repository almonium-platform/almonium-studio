from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from almonium_studio.api.views import InternalBooksPermission
from almonium_studio.catalog.discover_languages import DISCOVER_LANGUAGES
from almonium_studio.productions.demand_lists import generation_list


class DemandListView(APIView):
    authentication_classes = []
    permission_classes = [InternalBooksPermission]

    def get(self, request, language):
        if language.upper() not in DISCOVER_LANGUAGES:
            raise NotFound
        return Response(generation_list(language), headers={"Cache-Control": "no-store"})
