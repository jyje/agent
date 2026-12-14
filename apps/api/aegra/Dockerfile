FROM python:3.13-slim
WORKDIR /app
ENV PYTHONPATH=/app
COPY core /app/core
RUN pip install --no-cache-dir /app/core "aegra-api==0.13.3" "langgraph-sdk>=0.4.16,<0.5" "psycopg[binary,pool]>=3.2,<4"
COPY apps/api /app/apps/api
