FROM python:3.13-slim
WORKDIR /app
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY core /app/core
RUN pip install --no-cache-dir /app/core "aegra-api==0.13.3" "langgraph-sdk>=0.4.16,<0.5" "psycopg[binary,pool]>=3.2,<4" \
    "opentelemetry-sdk>=1,<2" "opentelemetry-exporter-otlp-proto-http>=1,<2" \
    && mkdir -p /var/lib/jyje-agent \
    && useradd --system --uid 10001 --no-create-home agent \
    && chown 10001:10001 /var/lib/jyje-agent \
    && chmod 0700 /var/lib/jyje-agent
COPY apps/api/aegra /app/apps/api/aegra
USER 10001:10001
EXPOSE 2026
HEALTHCHECK --interval=5s --timeout=3s --retries=20 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:2026/health', timeout=2).close()"]
