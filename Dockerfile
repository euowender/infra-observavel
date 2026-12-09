FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    INFRA_WEB_DIR=/app/web \
    INFRA_PORT=8080

WORKDIR /app

COPY src ./src
COPY web ./web

RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/live', timeout=4)"

CMD ["python", "-m", "infra_observavel", "serve"]
