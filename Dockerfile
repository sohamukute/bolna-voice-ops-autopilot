FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VOICEOPS_DB_PATH=/app/data/autopilot.db \
    VOICEOPS_HOST=0.0.0.0 \
    VOICEOPS_PORT=8000

COPY pyproject.toml README.md ./
COPY src ./src
COPY static ./static
COPY scripts ./scripts

RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -e .
RUN mkdir -p /app/data /app/artifacts

EXPOSE 8000
CMD ["sh", "-c", "python3 -m voiceops.cli demo --no-serve && uvicorn voiceops.api:app --host 0.0.0.0 --port 8000"]
