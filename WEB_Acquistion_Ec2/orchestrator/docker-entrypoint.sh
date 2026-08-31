#!/bin/sh
set -e

export DISPLAY="${DISPLAY:-:99}"

# Trust mitmproxy CA when shared with egress-proxy (docker volume or ECS mount).
for ca in /mitmproxy-certs/mitmproxy-ca-cert.pem /app/certs/mitmproxy-ca-cert.pem; do
  if [ -f "$ca" ]; then
    export MITMPROXY_CA_CERT="$ca"
    export EGRESS_PROXY_CA_TRUSTED=true
    echo "egress_proxy_tls: using CA $ca"
    break
  fi
done

# Start virtual framebuffer for headed Chromium/Playwright in Docker.
if ! pgrep -f "Xvfb ${DISPLAY}" >/dev/null 2>&1; then
  Xvfb "${DISPLAY}" -screen 0 1920x1080x24 -ac +extension GLX +render -noreset &
  sleep 1
fi

exec "$@"
