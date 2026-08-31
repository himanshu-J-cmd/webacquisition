FROM python:3.12-slim-bookworm

WORKDIR /app

# Install gosu without apt (debian mirrors blocked on some networks).
RUN python -c "import urllib.request, os; \
    urllib.request.urlretrieve( \
        'https://github.com/tianon/gosu/releases/download/1.17/gosu-amd64', \
        '/usr/local/bin/gosu'); \
    os.chmod('/usr/local/bin/gosu', 0o755)"

COPY requirements.txt requirements-security.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip install --no-cache-dir --no-deps --upgrade -r requirements-security.txt \
    && python -c "import importlib.metadata as m; assert m.version('cryptography') == '50.0.0'"

# ECS container health check uses curl (see infra/lib/constructs/l3/egress-proxy.ts).
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=shared . ./shared/
COPY . ./egress_proxy/
COPY docker-entrypoint.sh /docker-entrypoint.sh

RUN useradd --create-home --shell /bin/sh appuser \
    && sed -i 's/\r$//' /docker-entrypoint.sh \
    && chmod +x /docker-entrypoint.sh \
    && chown -R appuser:appuser /app /home/appuser

ENV PYTHONPATH=/app
ENV HOME=/home/appuser

EXPOSE 8080

ENTRYPOINT ["sh", "/docker-entrypoint.sh"]
CMD ["mitmdump", "-s", "egress_proxy/addon.py", "--listen-host", "0.0.0.0", "--listen-port", "8080"]
