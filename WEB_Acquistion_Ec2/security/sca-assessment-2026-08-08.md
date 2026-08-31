# Egress proxy SCA controls — evidence 2026-08-21

## Environment (after local upgrade test)

- Base image: `python:3.12-slim-bookworm`
- Manifest: `egress_proxy/requirements.txt` → **mitmproxy==12.2.3**
- Security override: `egress_proxy/requirements-security.txt` → **cryptography==50.0.0**
- Dockerfile asserts exact cryptography version after `--no-deps` install
- Compose `127.0.0.1:8080`. HTTP/2 is **enabled** (do not set `http2=false`) so Ford SSO / PartsLink24 login can complete.

## Local verification (2026-08-21)

| Check | Result |
|---|---|
| Image build + crypto assert | Pass |
| Container status | Up (no restart loop) |
| Runtime versions | mitmproxy 12.2.3, cryptography 50.0.0, pyOpenSSL 26.2.0 |
| Import `mitmproxy.certs` | Pass |
| Health `GET /` | `ok` |
| HTTPS via proxy `https://example.com/` | `http_code=200` |
| `egress_proxy/tests` + policy tests | Pass |

## Prior finding (do not re-apply on 10.4.2)

Forcing cryptography 50.0.0 on **mitmproxy 10.4.2** crash-looped with:

`AttributeError: module 'lib' has no attribute 'GEN_EMAIL'` (pyOpenSSL 24.2.1).

Upgrade mitmproxy first, then apply the crypto pin.

## Applied controls

1. mitmproxy **12.2.3** + cryptography **50.0.0** build assert  
2. HTTP/2 left on for OEM TLS (`h2` scanner findings accepted as residual risk)  
3. Compose publishes egress `127.0.0.1:8080` only  
4. Auth atomic attempt reservation (orchestrator)  
5. Standalone `scraper_api` SSRF / no client `js_code`
