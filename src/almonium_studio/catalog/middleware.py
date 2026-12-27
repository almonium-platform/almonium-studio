"""Answers a form that ``page.js`` sent from an open page."""

from __future__ import annotations

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse
from django.http.response import HttpResponseRedirectBase

IN_PLACE = "X-Studio-In-Place"
LOCATION = "X-Studio-Location"


class InPlaceMiddleware:
    """Tell the script where a view redirects instead of redirecting it.

    A browser script cannot read a redirect's address: it can only follow it, and following
    one that leads to another page would spend that page's messages on a page nobody sees.
    With the address in a header, the script refreshes the open page or goes to the other.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        if request.headers.get(IN_PLACE) and isinstance(response, HttpResponseRedirectBase):
            # The same response is changed, so the cookies set on it stay.
            response[LOCATION] = response["Location"]
            del response["Location"]
            response.status_code = 204
        return response
