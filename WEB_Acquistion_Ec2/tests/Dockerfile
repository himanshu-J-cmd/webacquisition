FROM python:3.11-slim
WORKDIR /app
COPY orchestrator/requirements.txt .
RUN pip install -r requirements.txt
RUN pip install pytest pytest-asyncio httpx
COPY . .
CMD ["pytest", "tests/enterprise/", "tests/integration/", "-v", "--tb=short"]
