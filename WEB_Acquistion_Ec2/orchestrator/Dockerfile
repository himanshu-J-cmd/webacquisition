FROM python:3.12-slim-bookworm

WORKDIR /app

COPY orchestrator/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY orchestrator ./orchestrator/
COPY shared ./shared/

RUN mkdir -p /cache/l1 /cache/l2

ENV PYTHONPATH=/app
CMD ["uvicorn", "orchestrator.main:app", "--host", "0.0.0.0", "--port", "8001"]
