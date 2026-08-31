from egress_proxy.domain_rules import extract_domain, is_proxy_health_probe, is_static_resource


def test_proxy_health_probe_urls():
    assert is_proxy_health_probe("http://egress-proxy:8080/") is True
    assert is_proxy_health_probe("http://egress-proxy-tcp:8080/") is True
    assert is_proxy_health_probe("http://127.0.0.1:8080/") is True
    assert is_proxy_health_probe("http://localhost:8080/") is True


def test_real_targets_are_not_health_probes():
    assert is_proxy_health_probe("https://kiatechinfo.snapon.com/") is False
    assert is_proxy_health_probe("https://example.com/") is False


def test_static_resources():
    assert is_static_resource("https://kiatechinfo.snapon.com/app.js") is True
    assert is_static_resource("https://kiatechinfo.snapon.com/login") is False
    assert is_static_resource("https://x.com/file.axd?q=1") is True


def test_extract_domain_and_probe_errors():
    assert extract_domain("https://oem.example.com/path") == "oem.example.com"
    assert extract_domain("not a url") in ("",)
    assert is_proxy_health_probe("::::") is False

