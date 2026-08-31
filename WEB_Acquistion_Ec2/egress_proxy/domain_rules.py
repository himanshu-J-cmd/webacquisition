STATIC_EXTENSIONS = frozenset([
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".css", ".js", ".mjs", ".json", ".map",
    ".woff", ".woff2", ".ttf", ".eot",
    ".mp4", ".webm", ".mp3",
    # ASP.NET static handlers (common on OEM portals)
    ".axd", ".ashx",
])


def is_static_resource(url: str) -> bool:
    path = url.split("?")[0].lower()
    return any(path.endswith(ext) for ext in STATIC_EXTENSIONS)


def extract_domain(url: str) -> str:
    try:
        from urllib.parse import urlparse
        return urlparse(url).netloc
    except Exception:
        return ""


# Hosts used for ECS/orchestrator reachability probes (GET proxy root), not real targets.
# Service Connect registers the proxy as egress-proxy-tcp (TCP CONNECT); legacy name kept.
_PROXY_PROBE_HOSTS = frozenset({
    "egress-proxy",
    "egress-proxy-tcp",
    "localhost",
    "127.0.0.1",
})


def is_proxy_health_probe(url: str) -> bool:
    """True for bare GET http://egress-proxy:8080/ style health checks — must not rate-limit."""
    try:
        from urllib.parse import urlparse

        host = (urlparse(url).hostname or "").lower()
        return host in _PROXY_PROBE_HOSTS
    except Exception:
        return False
