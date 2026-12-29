FROM node:24-slim

# Install curl (entrypoint readiness probe) and Python for the thin MCP/UI proxy.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    python3 \
    python3-pip \
    python3-venv \
    && rm -rf /var/lib/apt/lists/*

# Install Malloy Publisher server globally (all MCP tools + model retrieval are native).
RUN npm install -g @malloy-publisher/server@0.31.2

# Python virtual environment: thin FastAPI reverse proxy only (fastapi, uvicorn, httpx).
ENV VIRTUAL_ENV=/opt/venv
RUN python3 -m venv $VIRTUAL_ENV
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

COPY context/orchestration/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /app

# Copy Publisher config, synced packages, and proxy/entrypoint code.
COPY malloy-config.json ./
COPY workspace/ ./workspace/
COPY context/ ./context/

# Ensure entrypoint script is executable
RUN chmod +x ./context/deploy/entrypoint.sh

# Cleanup any stale local database files
RUN rm -rf ./workspace/publisher.db* \
           ./workspace/publisher_data/

ENV PUBLISHER_PACKAGE_LOAD_JOB_TIMEOUT_MS=600000
ENV PUBLISHER_PACKAGE_LOAD_WORKERS=1
ENV MALLOY_SERVER_MODE=mcp
ENV PORT=8080

EXPOSE 8080

ENTRYPOINT ["/app/context/deploy/entrypoint.sh"]
