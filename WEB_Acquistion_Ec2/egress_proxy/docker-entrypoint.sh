set -e
mkdir -p /home/appuser/.mitmproxy
chown -R appuser:appuser /home/appuser/.mitmproxy
exec gosu appuser "$@"
