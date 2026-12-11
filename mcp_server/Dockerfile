FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

COPY mcp_server/requirements.txt /app/mcp_server/requirements.txt
RUN pip install --no-cache-dir -r /app/mcp_server/requirements.txt

COPY shared /app/shared
COPY backend/app/__init__.py /app/backend/app/__init__.py
COPY backend/app/db /app/backend/app/db
COPY backend/app/mcp/__init__.py /app/backend/app/mcp/__init__.py
COPY backend/app/mcp/tools.py /app/backend/app/mcp/tools.py
COPY mcp_server /app/mcp_server

EXPOSE 8001

CMD ["python", "-m", "mcp_server.server"]
