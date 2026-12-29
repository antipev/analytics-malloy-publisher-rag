# Malloy Publisher Service & Semantic Layer

A single Google Cloud Run service that serves the canonical Malloy semantic
packages authored in
[`analytics-engineering`](https://github.com/antipev/analytics-engineering) for
both human analysts (Malloy Publisher web UI) and AI agents (native Publisher MCP).

Malloy Publisher 0.31.2 provides all model context, bundled/package skills,
workflows, reports and query execution natively. This repository contains the
Cloud Run packaging plus a thin Python reverse proxy for the single public port.

---

## Live production endpoints

| Audience | Access point | What it provides |
| :--- | :--- | :--- |
| **Humans & analysts** | **[Web UI](https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/)** | Interactive Explorer, reports/dashboards, package pages and READMEs |
| **AI agents & LLMs** | **[MCP endpoint](https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp)** | Native Malloy Publisher MCP: model context, skills, reports and queries |
| **Spreadsheet users** | **[Google Apps Script](https://script.google.com/macros/s/AKfycbzfCG7RNWVxVkaiHiGdeGKf9d74co43LzjjEZj_JqPH-fRKQINcSwsLJezBryfy39FQ/exec)** | Google Sheets integration |

---

## How it works

One Cloud Run container runs two processes:

```mermaid
flowchart LR
    User["Human (browser)"] -->|"GET /"| CloudRun["Cloud Run :5050"]
    Agent["AI agent"] -->|"POST /mcp"| CloudRun

    subgraph Container["Inside the container"]
        Proxy["Thin Python FastAPI proxy<br/>/mcp relay · UI proxy · /context/healthz"]
        MCP["Node Malloy Publisher MCP<br/>127.0.0.1:5051"]
        UI["Node Malloy Publisher UI/REST<br/>127.0.0.1:4000"]
        MD["MotherDuck"]

        CloudRun --> Proxy
        Proxy -->|"/mcp"| MCP
        Proxy -->|"UI / REST"| UI
        MCP --> MD
        UI --> MD
    end
```

- **Node Publisher** owns every MCP tool: `get_context`, `execute_query`,
  `compile_model`, `reload_package`, `get_skill`, `get_skill_set`,
  `get_workflow`, `list_packages`, `list_reports`, `show_report`, etc.
- **Why the thin proxy is required:** Malloy Publisher's Node process listens on
  two ports (`--port` for UI/REST and `--mcp-port` for MCP), while a Cloud Run
  service routes traffic to only one container port (`--port 5050`). This thin
  Python proxy is therefore **the smallest way to serve both UI and MCP from one
  Cloud Run service**: it relays `/mcp` to the internal MCP port, proxies `/` and
  `/api/v0/*` to the internal UI/REST port, and keeps `/context/healthz` for the
  startup probe. There is no custom retrieval engine or search index in the
  proxy.
- **No separate MCP/UI Dockerfiles are needed:** `Dockerfile.mcp` and
  `Dockerfile.ui` existed for the old two-Cloud-Run-service design. The unified
  container (`Dockerfile` + `context/mcp_proxy.py`) replaces both; splitting
  into two services would remove the proxy but add a second service, URL/auth
  setup, deploy path and cost.
- Packages are synced from `analytics-engineering/semantic_layer/workspace/` at
  build time into the gitignored `workspace/semantic_layer/` directory.

---

## Documentation

| Guide | Purpose |
| :--- | :--- |
| **[`DEPLOYMENT.md`](./DEPLOYMENT.md)** | Local run, Cloud Run deployment, probes, token rotation and connecting AI clients |

---

## Quick start

### Run locally (Web UI)

```bash
export PATH="$HOME/.nvm/versions/node/v24.18.0/bin:$PATH"
./scripts/sync_semantic_layer.sh
malloy-publisher --init --root ./workspace --port 4000
```

Open `http://localhost:4000`.

### Connect Antigravity CLI / Claude to the live service

```json
{
  "mcpServers": {
    "malloy-cloud": {
      "url": "https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp",
      "headers": {
        "Accept": "application/json, text/event-stream"
      }
    }
  }
}
```

### Verify live MCP via curl

```bash
curl -X POST https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {}
  }'
```

---

## Official resources

- [Malloy documentation](https://docs.malloydata.dev/)
- [Malloy modeling best practices](https://docs.malloydata.dev/documentation/language/modeling)
- [Malloy Publisher](https://github.com/malloydata/malloy-publisher)
