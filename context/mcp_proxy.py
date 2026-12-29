"""
Thin Malloy Publisher MCP gateway (Cloud Run proxy).

WHY THIS PROXY EXISTS (smallest way to serve UI + MCP from one Cloud Run service):
  The Node @malloy-publisher/server process listens on two separate ports:
    * --port      REST API and web UI  (127.0.0.1:4000 in the container)
    * --mcp-port  MCP server           (127.0.0.1:5051 in the container)
  A Cloud Run service routes external traffic to only ONE container port
  (public PORT 5050, set by `gcloud run deploy --port 5050`).
  Therefore a small HTTP router on the public port is required to expose both
  surfaces on one URL:
    * POST/GET /mcp       -> relayed verbatim to Node MCP (UPSTREAM_MCP)
    * / and /api/v0/*     -> reverse-proxied to Node UI/REST (NODE_UI_URL)
    * /context/healthz    -> startup probe: reports Publisher package coverage
  The old Dockerfile.mcp + Dockerfile.ui design deployed MCP and UI as two
  separate Cloud Run services. This thin proxy is the minimum replacement that
  keeps one Cloud Run service (one URL, one deployment, lower cost); splitting
  back into two services would remove this file but add that second service.

The Node Publisher owns all MCP behavior (tools/list, get_context,
execute_query, get_skill, get_skill_set, get_workflow, reports, ...). No MCP,
model, or business logic lives in this proxy.
"""

import json
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import Response, StreamingResponse

PORT = int(os.environ.get("PORT", "8080"))
UPSTREAM = os.environ.get("UPSTREAM_MCP", "http://127.0.0.1:5051/mcp")
NODE_UI_URL = os.environ.get("NODE_UI_URL", "http://127.0.0.1:4000")
HEALTH_TIMEOUT = float(os.environ.get("HEALTH_TIMEOUT", "5"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=300)
    yield
    await app.state.http_client.aclose()


app = FastAPI(
    title="Malloy Publisher MCP Proxy",
    description="Thin reverse proxy to the Malloy Publisher Node server (native MCP tools only).",
    lifespan=lifespan,
)


async def _relay_to_upstream(raw_body: bytes, request: Request) -> Response:
    """Relay a request verbatim to the Node Publisher MCP endpoint."""
    client: httpx.AsyncClient = request.app.state.http_client
    headers = {
        "Content-Type": "application/json",
        "Accept": request.headers.get("accept", "application/json, text/event-stream"),
    }
    try:
        r = await client.post(UPSTREAM, content=raw_body, headers=headers)
        media_type = (r.headers.get("content-type") or "text/event-stream").split(";")[0]
        return Response(content=r.content, status_code=r.status_code, media_type=media_type)
    except httpx.RequestError as exc:
        err_payload = {
            "jsonrpc": "2.0",
            "error": {
                "code": -32603,
                "message": f"Upstream Node Malloy Publisher unavailable: {str(exc)}",
            },
        }
        return Response(
            content=json.dumps(err_payload),
            status_code=502,
            media_type="application/json",
        )


def _package_contexts(status: dict) -> tuple[list[str], list[str], list[str]]:
    """Derive loaded/missing context ids from Publisher /api/v0/status."""
    expected, indexed, missing = [], [], []
    load_errors = status.get("loadErrors") or []
    errored = set()
    for err in load_errors:
        if isinstance(err, dict):
            name = err.get("package") or err.get("name")
            if name:
                errored.add(name)
        elif isinstance(err, str):
            # e.g. "jaffle_shop — Package-load worker timed out..."
            errored.add(err.split()[0])

    for env in status.get("environments") or []:
        env_name = env.get("name") or "workspace"
        for pkg in env.get("packages") or []:
            if isinstance(pkg, dict):
                name = pkg.get("name")
                state = pkg.get("status") if isinstance(pkg.get("status"), dict) else {}
                loaded = pkg.get("loaded", state.get("loaded", True))
                serving = pkg.get("serving", state.get("serving", True))
            else:
                name = pkg
                loaded = serving = True
            if not name:
                continue
            cid = f"{env_name}__{name}"
            expected.append(cid)
            if loaded and serving and name not in errored:
                indexed.append(cid)
            else:
                missing.append(cid)
    return expected, indexed, missing


@app.get("/context/healthz")
@app.get("/healthz")
async def health_check(request: Request):
    """Liveness/readiness probe: Python gateway + upstream Node Publisher health."""
    client: httpx.AsyncClient = request.app.state.http_client
    try:
        resp = await client.get(f"{NODE_UI_URL}/api/v0/status", timeout=HEALTH_TIMEOUT)
        resp.raise_for_status()
        status = resp.json()
    except Exception as exc:
        payload = {
            "status": "degraded",
            "mode": "proxy",
            "upstream": UPSTREAM,
            "error": str(exc),
            "contexts_preloaded": 0,
            "contexts_expected": 0,
            "contexts_indexed": 0,
            "indexed": [],
            "missing": [],
        }
        # Keep 200 for the liveness probe; the degraded status and error are in the body.
        return Response(
            content=json.dumps(payload, separators=(",", ":")),
            status_code=200,
            media_type="application/json",
        )

    expected, indexed, missing = _package_contexts(status)
    load_errors = status.get("loadErrors") or []
    ok = (
        status.get("operationalState") == "serving"
        and not load_errors
        and not missing
    )
    payload = {
        "status": "ok" if ok else "degraded",
        "mode": "proxy",
        "upstream": UPSTREAM,
        "contexts_preloaded": len(indexed),
        "contexts_expected": len(expected),
        "contexts_indexed": len(indexed),
        "indexed": indexed,
        "missing": missing,
        "publisher": {
            "version": status.get("version"),
            "operationalState": status.get("operationalState"),
            "loadErrors": load_errors,
        },
    }
    # Always 200 when the upstream answers: /context/healthz is the startup probe,
    # and the monitoring content matcher asserts `"missing":[]`.
    return Response(
        content=json.dumps(payload, separators=(",", ":")),
        status_code=200,
        media_type="application/json",
    )


@app.get("/mcp")
async def mcp_get(request: Request):
    """Liveness / Stream test for /mcp."""
    return await _relay_to_upstream(b"", request)


@app.post("/mcp")
async def mcp_endpoint(request: Request):
    """Relay every MCP request verbatim to the Node Publisher MCP server."""
    raw = await request.body()
    return await _relay_to_upstream(raw, request)


@app.api_route("/", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
async def root_proxy(request: Request):
    return await proxy_to_node_ui(request, "")


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
async def proxy_to_node_ui(request: Request, full_path: str = ""):
    """Transparently proxy all non-MCP requests to the Node Publisher UI & REST API."""
    client: httpx.AsyncClient = request.app.state.http_client
    target_url = f"{NODE_UI_URL}/{full_path}" if full_path else NODE_UI_URL
    if request.url.query:
        target_url += f"?{request.url.query}"

    headers = dict(request.headers)
    headers.pop("host", None)

    content = await request.body()
    try:
        req = client.build_request(
            method=request.method,
            url=target_url,
            headers=headers,
            content=content,
            timeout=300,
        )
        resp = await client.send(req, stream=True)
        return StreamingResponse(
            resp.aiter_raw(),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            background=resp.aclose,
        )
    except httpx.RequestError as exc:
        return Response(
            content=json.dumps({"error": f"Upstream UI unavailable: {str(exc)}"}),
            status_code=502,
            media_type="application/json",
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
