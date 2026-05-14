FROM python:3.12-slim-bookworm

WORKDIR /app

# COPY requirements.txt .
COPY egress_proxy/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY egress_proxy ./egress_proxy/
COPY shared ./shared/

ENV PYTHONPATH=/app

EXPOSE 8080

CMD ["mitmdump", "-s", "egress_proxy/addon.py", "--listen-host", "0.0.0.0", "--listen-port", "8080", "--set", "ssl_insecure=true"]
