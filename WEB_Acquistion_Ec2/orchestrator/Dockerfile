FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy

WORKDIR /app

COPY requirements.txt .

# Install Python deps + run crawl4ai-setup (downloads Playwright browsers for crawl4ai)
RUN pip install --no-cache-dir -r requirements.txt \
    && crawl4ai-setup \
    && playwright install chromium

# Extra system libs needed by Playwright/undetected Chromium in headless-new / headful modes
ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Asia/Kolkata
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    tzdata \
    libnss3 \
    libatk-bridge2.0-0 \
    libdrm2 \
    libxkbcommon0 \
    libgbm1 \
    libasound2 \
    libxshmfence1 \
    xvfb \
    && rm -rf /var/lib/apt/lists/*

COPY . ./orchestrator/
COPY --from=shared . ./shared/

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /cache/l1 /cache/l2 \
    && chown -R appuser:appuser /cache /app

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
# Strip Windows CRLF so ENTRYPOINT works on Linux even if checkout has \r\n
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh \
    && chmod +x /usr/local/bin/docker-entrypoint.sh

ENV PYTHONPATH=/app
ENV DISPLAY=:99
USER appuser
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["uvicorn", "orchestrator.main:app", "--host", "0.0.0.0", "--port", "8001"]
