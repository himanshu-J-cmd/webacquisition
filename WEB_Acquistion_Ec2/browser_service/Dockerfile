FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN pip install --no-cache-dir -r requirements.txt && \
    playwright install chromium

COPY . ./browser_service/
COPY --from=shared . ./shared/

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app /ms-playwright /home/appuser

ENV PYTHONPATH=/app
USER appuser
CMD ["uvicorn", "browser_service.main:app", "--host", "0.0.0.0", "--port", "8002"]
