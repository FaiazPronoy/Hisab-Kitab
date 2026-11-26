import hmac

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings


def client_key(request) -> str:
    """The visitor's address for rate limits. Behind the web app's server-side
    proxy every request comes from the proxy, which passes the visitor's
    address in X-Client-IP. That header is trusted only on a request that also
    carries the API key, which only the proxy holds."""
    given = request.headers.get("x-api-key") or ""
    ip = (request.headers.get("x-client-ip") or "").strip()
    if ip and given and hmac.compare_digest(given.encode(), get_settings().api_key.encode()):
        return ip[:64]
    return get_remote_address(request)


limiter = Limiter(key_func=client_key, default_limits=["600/minute"])
