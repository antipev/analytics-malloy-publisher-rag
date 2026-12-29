# Malloy Publisher Service

One Google Cloud Run service serving the canonical Malloy semantic packages from
[`analytics-engineering`](https://github.com/antipev/analytics-engineering) to
both human analysts (Web UI) and AI agents (native Malloy Publisher MCP).

Malloy Publisher 0.31.2 owns all model context, bundled/package skills,
workflows, reports and query execution natively. This repository contains only
the Cloud Run packaging and a thin Python reverse proxy for the single port.

## Endpoints

| Audience | URL | What it provides |
| :--- | :--- | :--- |
| **Humans / analysts** | https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/ | Web UI: Explorer, reports, package READMEs |
| **AI agents / LLMs** | https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp | Native MCP: `get_context`, `execute_query`, `get_skill`, `get_skill_set`, `get_workflow`, `list_reports`, … |
| **Spreadsheet users** | https://script.google.com/macros/s/AKfycbzfCG7RNWVxVkaiHiGdeGKf9d74co43LzjjEZj_JqPH-fRKQINcSwsLJezBryfy39FQ/exec | Google Sheets integration |

## How it works — why the thin proxy is required

Malloy Publisher is one Node process but exposes **two ports**:
`--port` for the Web UI/REST API and `--mcp-port` for MCP. A Cloud Run service
routes traffic to only **one** container port (`PORT=5050`). The thin FastAPI
proxy (`context/mcp_proxy.py`) is therefore the smallest way to serve **both**
UI and MCP from one Cloud Run service:

- `POST/GET /mcp` → relayed to internal Node MCP (`127.0.0.1:5051`)
- `/` and `/api/v0/*` → reverse-proxied to Node UI/REST (`127.0.0.1:4000`)
- `/context/healthz` → startup probe; reports Publisher package coverage

```mermaid
flowchart LR
    User["Human (browser)"] -->|"GET /"| CloudRun["Cloud Run :5050"]
    Agent["AI agent"] -->|"POST /mcp"| CloudRun
    subgraph Container["One container"]
        Proxy["Thin Python proxy<br/>/mcp relay · UI proxy · /context/healthz"]
        MCP["Node Publisher MCP<br/>127.0.0.1:5051"]
        UI["Node Publisher UI/REST<br/>127.0.0.1:4000"]
        MD["MotherDuck"]
        CloudRun --> Proxy
        Proxy --> MCP
        Proxy --> UI
        MCP --> MD
        UI --> MD
    end
```

Separate UI and MCP Cloud Run services are **not** used. This thin proxy is the
smallest way to serve both from one Cloud Run service; splitting into two
services would remove it but add a second service, URL/auth setup, deploy path
and cost. `context/mcp_proxy.py` contains no model or business logic.

## Packages and configuration

Package sources live in `analytics-engineering/semantic_layer/workspace/`. Sync
them into the generated `workspace/semantic_layer/` directory before local runs
or builds:

```bash
./scripts/sync_semantic_layer.sh
```

`workspace/publisher.config.json` defines environment `workspace` and the
shared `motherduck` connection reading `data_warehouse_demo.marts`. It resolves
`${MOTHERDUCK_TOKEN}`, set locally or mounted from Secret Manager on Cloud Run.

## Run locally

### Web UI only

```bash
export PATH="$HOME/.nvm/versions/node/v24.18.0/bin:$PATH"
./scripts/sync_semantic_layer.sh
malloy-publisher --init --root ./workspace --port 4000
```

Open `http://localhost:4000`. For live reload while editing models add
`--watch-env workspace`.

### Complete MCP + UI stack

Terminal 1 — Node Publisher:

```bash
export PATH="$HOME/.nvm/versions/node/v24.18.0/bin:$PATH"
./scripts/sync_semantic_layer.sh
malloy-publisher --init --root ./workspace --host 127.0.0.1 \
  --port 4000 --mcp-port 5051 --no-mcp-config-file-enabled
```

Terminal 2 — thin proxy on public port 8080:

```bash
cd context
python3 -m pip install -r requirements.txt
PORT=8080 UPSTREAM_MCP=http://127.0.0.1:5051/mcp \
  NODE_UI_URL=http://127.0.0.1:4000 python3 mcp_proxy.py
```

Connect agents to `http://localhost:8080/mcp` and open
`http://localhost:8080/` for the UI.

## Build and deploy to Cloud Run

The `analytics-engineering` workflow
`.github/workflows/deploy-publisher.yml` automates this: it syncs the packages,
builds the image, deploys the revision, routes 100% traffic, checks
`/api/v0/status`, and runs the native MCP verification script.

Manual equivalent:

```bash
./scripts/sync_semantic_layer.sh

gcloud builds submit --config cloudbuild.yaml \
  --substitutions=_IMAGE=gcr.io/my-1-st-project-training/malloy-publisher-mcp:$(git rev-parse --short=12 HEAD) .

gcloud run deploy malloy-publisher-mcp \
  --image gcr.io/my-1-st-project-training/malloy-publisher-mcp:$(git rev-parse --short=12 HEAD) \
  --platform managed --region northamerica-northeast1 --allow-unauthenticated \
  --min-instances 0 --max-instances 3 --memory 4Gi --cpu 2 --cpu-boost \
  --no-cpu-throttling --timeout 600 --port 5050 \
  --startup-probe httpGet.path=/context/healthz,httpGet.port=5050,periodSeconds=5,timeoutSeconds=2,failureThreshold=24 \
  --set-env-vars=PUBLISHER_PACKAGE_LOAD_JOB_TIMEOUT_MS=600000,PUBLISHER_PACKAGE_LOAD_WORKERS=1 \
  --set-secrets=MOTHERDUCK_TOKEN=motherduck-token:latest
```

### Health and operational notes

Use **`/context/healthz`**, not `/healthz` (Google Frontend answers bare
`/healthz` with 404). It returns:

```json
{"status":"ok","mode":"proxy","contexts_preloaded":3,"contexts_expected":3,
 "contexts_indexed":3,"indexed":["workspace__…"],"missing":[],
 "publisher":{"version":"0.31.2","operationalState":"serving","loadErrors":[]}}
```

- The startup probe budget is 2 minutes (`periodSeconds=5`,
  `failureThreshold=24`); gcloud rejects `successThreshold` on startup probes.
- `--min-instances 0` allows scale to zero. Current deploy uses
  `--no-cpu-throttling`; changing it to `--cpu-throttling` reduces warm-idle CPU
  billing (memory is billed while an instance exists). The Cloud Monitoring
  uptime check on `/context/healthz` keeps one instance warm and prevents true
  zero idle cost.
- A manual deploy can inherit an old revision traffic pin; check
  `status.traffic` and fix with:
  `gcloud run services update-traffic malloy-publisher-mcp --region northamerica-northeast1 --to-latest`.

### Token rotation

`MOTHERDUCK_TOKEN` is mounted at Cloud Run runtime only (`--set-secrets`):

```bash
printf '%s' "$NEW_TOKEN" | gcloud secrets versions add motherduck-token \
  --project my-1-st-project-training --data-file=-
gh workflow run deploy-publisher.yml --repo antipev/analytics-engineering --ref main
# after green:
gcloud secrets versions disable <OLD_VERSION> --secret=motherduck-token \
  --project my-1-st-project-training
```

## Connect AI clients

```bash
curl -X POST https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","method":"tools/list","params":{},"id":1}'
```

Antigravity CLI (`agy`) config:

```json
{
  "mcpServers": {
    "malloy-cloud": {
      "url": "https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp",
      "headers": { "Accept": "application/json, text/event-stream" }
    }
  }
}
```

## Google Apps Script

- Deployment ID: `AKfycbzfCG7RNWVxVkaiHiGdeGKf9d74co43LzjjEZj_JqPH-fRKQINcSwsLJezBryfy39FQ`
- Script ID: `1xnakl-tht4OiX4kySkMptTz2jmMBJIjfhfAv7MdelCaf534qen4DRdfW`
- Web App URL: https://script.google.com/macros/s/AKfycbzfCG7RNWVxVkaiHiGdeGKf9d74co43LzjjEZj_JqPH-fRKQINcSwsLJezBryfy39FQ/exec
