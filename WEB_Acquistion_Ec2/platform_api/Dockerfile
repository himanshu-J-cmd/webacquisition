FROM python:3.12-slim-bookworm

WORKDIR /app

# COPY requirements.txt .
COPY platform_api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY platform_api ./platform_api/
COPY shared ./shared/

ENV PYTHONPATH=/app
CMD ["uvicorn", "platform_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
