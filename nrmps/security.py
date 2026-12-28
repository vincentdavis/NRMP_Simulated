"""Request helpers for security features."""

import ipaddress

from django.conf import settings


def client_ip(request) -> str | None:
    """Return the client's IP address when the site runs behind reverse proxies.

    `CLIENT_IP_HEADER` names a header that the outermost trusted proxy sets to the client's address, replacing
    whatever the client sent: `X-Real-IP` on Railway, also with Cloudflare in front of it (docs/DEPLOY.md).

    Without it, or if it holds no address, `TRUSTED_PROXY_COUNT` proxies are trusted. Each proxy appends the address
    it received the request from to `X-Forwarded-For`. The entry that many places from the right was therefore added
    by our own outermost proxy, and a client cannot forge it by sending its own header. Without trusted proxies
    (local development) the socket address is used. django-axes uses this to count failed sign-ins per client.
    """
    if settings.CLIENT_IP_HEADER:
        try:
            return str(ipaddress.ip_address(request.headers.get(settings.CLIENT_IP_HEADER, "").strip()))
        except ValueError:
            pass
    count = settings.TRUSTED_PROXY_COUNT
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if count and forwarded:
        hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
        if len(hops) >= count:
            return hops[-count]
    return request.META.get("REMOTE_ADDR")
