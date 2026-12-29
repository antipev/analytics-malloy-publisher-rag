#!/bin/bash
# ==============================================================================
# Cloud Run Dual-Process Supervisor (single container):
#   Node Malloy Publisher -> 127.0.0.1:4000 (UI/REST) + 127.0.0.1:5051 (internal MCP)
#   Thin Python gateway   -> $PORT (public MCP relay + UI proxy + /context/healthz)
#
# The Node Publisher owns all MCP tools and model retrieval (get_context,
# execute_query, get_skill, get_workflow, reports...). The Python process is only
# a transparent reverse proxy and startup-probe endpoint.
# ==============================================================================
set -e

APP_ROOT="${APP_ROOT:-/app}"
CTX_DIR="${CTX_DIR:-${APP_ROOT}/context}"
WORKSPACE_ROOT="${WORKSPACE_ROOT:-${APP_ROOT}/workspace}"
NODE_UI_PORT="${NODE_UI_PORT:-4000}"
NODE_MCP_PORT="${NODE_MCP_PORT:-5051}"
NODE_PID=""
PYTHON_PID=""

cleanup() {
  echo "[entrypoint] Received shutdown signal, gracefully terminating processes..."
  [ -n "$PYTHON_PID" ] && kill -TERM "$PYTHON_PID" 2>/dev/null || true
  [ -n "$NODE_PID" ] && kill -TERM "$NODE_PID" 2>/dev/null || true
  wait 2>/dev/null || true
  exit 0
}

trap cleanup TERM INT

echo "[entrypoint] Starting Malloy Publisher (Node) on 127.0.0.1:${NODE_UI_PORT} (UI) and 127.0.0.1:${NODE_MCP_PORT} (MCP) ..."
malloy-publisher \
  --init \
  --root "${WORKSPACE_ROOT}" \
  --host 127.0.0.1 \
  --port "${NODE_UI_PORT}" \
  --mcp-port "${NODE_MCP_PORT}" \
  --no-mcp-config-file-enabled &
NODE_PID=$!

echo "[entrypoint] Waiting for Node MCP on 127.0.0.1:${NODE_MCP_PORT} ..."
i=0
until curl -s -o /dev/null --max-time 2 \
      -X POST "http://127.0.0.1:${NODE_MCP_PORT}/mcp" \
      -H "Content-Type: application/json" \
      -H "Accept: application/json, text/event-stream" \
      -d '{"jsonrpc":"2.0","id":0,"method":"tools/list","params":{}}'; do
  i=$((i + 1))
  [ "$i" -gt 60 ] && { echo "[entrypoint] Node MCP not ready after 60s; starting thin proxy anyway."; break; }
  sleep 1
done
echo "[entrypoint] Node MCP is ready! (attempt $i)"

export UPSTREAM_MCP="${UPSTREAM_MCP:-http://127.0.0.1:${NODE_MCP_PORT}/mcp}"
export NODE_UI_URL="${NODE_UI_URL:-http://127.0.0.1:${NODE_UI_PORT}}"

echo "[entrypoint] Starting thin Python MCP/UI proxy on PORT=${PORT:-8080} ..."
cd "$CTX_DIR"
python3 step_3_mcp_server/step_3_mcp_dual_pathway_server.py &
PYTHON_PID=$!

# Wait for either process to exit; if one dies, terminate both and exit
wait -n "$PYTHON_PID" "$NODE_PID" 2>/dev/null || wait "$PYTHON_PID"
cleanup
