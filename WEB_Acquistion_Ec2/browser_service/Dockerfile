FROM mcr.microsoft.com/playwright/python:v1.49.1-jammy

WORKDIR /app

COPY browser_service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY browser_service ./browser_service/
COPY shared ./shared/

ENV PYTHONPATH=/app
CMD ["uvicorn", "browser_service.main:app", "--host", "0.0.0.0", "--port", "8002"]
