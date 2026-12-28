"""Middleware of the site."""

from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import middleware
from django.contrib.auth.views import redirect_to_login
from django.http import HttpRequest
from django.http.response import HttpResponseRedirectBase
from django.shortcuts import resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django_htmx.http import HttpResponseClientRedirect


def _page_of(request: HttpRequest) -> str:
    """Return the address (path and query) of the page that sent the request, or the home page's if it is unknown."""
    url = request.headers.get("HX-Current-URL") or request.headers.get("Referer") or ""
    if not url_has_allowed_host_and_scheme(url, {request.get_host()}, require_https=request.is_secure()):
        return resolve_url(settings.LOGIN_REDIRECT_URL)
    parts = urlsplit(url)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path


class LoginRequiredMiddleware(middleware.LoginRequiredMiddleware):
    """Send visitors who are not signed in to the login page, and afterwards to a page they can open.

    Django's middleware sends them back to the address they asked for. That is right for opening a page. But after a
    session has ended, a button on a page that is still open asks for an address that only accepts POST, or (HTMX) for
    a part of a page. Those come back to the page with the button, and HTMX leaves that page instead of swapping the
    login page into it.
    """

    def handle_no_permission(  # type: ignore[override]  # the HTMX response is not a 302
        self, request: HttpRequest, view_func: Callable[..., Any]
    ) -> HttpResponseRedirectBase:
        """Return the redirect to the login page."""
        htmx = bool(getattr(request, "htmx", False))
        if not htmx and request.method in {"GET", "HEAD"}:
            return super().handle_no_permission(request, view_func)
        if request.method == "POST":
            messages.info(request, "You are not logged in, so that was not done. Log in and try again.")
        response = redirect_to_login(
            _page_of(request), resolve_url(self.get_login_url(view_func)), self.get_redirect_field_name(view_func)
        )
        return HttpResponseClientRedirect(response.url) if htmx else response
