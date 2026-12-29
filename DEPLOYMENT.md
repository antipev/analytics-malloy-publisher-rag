# Deployment & Operations Guide

How to run the Malloy Publisher UI and MCP service locally and on Google Cloud
Run, plus package supply, health checks, token rotation and client setup.

---

## 1. Live production endpoints

| Service / interface | URL | Description | Audience |
| :--- | :--- | :--- | :--- |
| **Web UI** | https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/ | Interactive Explorer, reports, package pages | **Humans / analysts** |
| **MCP endpoint** | https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp | Native Malloy Publisher MCP (context, skills, reports, queries) | **AI agents / LLMs** |
| **Google Apps Script** | https://script.google.com/macros/s/AKfycbzfCG7RNWVxVkaiHiGdeGKf9d74co43LzjjEZj_JqPH-fRKQINcSwsLJezBryfy39FQ/exec | Google Sheets frontend | **Business users** |

- Host / development root: `/home/maxantipev/analytics-malloy-publisher-rag/`
- Container root: `/app/`

---

## 2. Canonical package supply and workspace layout

All served Malloy packages are authored in the `analytics-engineering` repository
under `semantic_layer/workspace/`. This Publisher repository does not store package
sources. Before a local run or Cloud Build, sync them into the generated
(gitignored) `workspace/semantic_layer/` directory:

```bash
./scripts/sync_semantic_layer.sh
```

`workspace/publisher.config.json` points the `workspace` environment at
`./semantic_layer/<package>` for every configured package. All packages use the
shared `motherduck` connection and read `data_warehouse_demo.marts`, so
`MOTHERDUCK_TOKEN` must be present locally and is mounted from Secret Manager on
Cloud Run.

`malloy-config.json` points DuckDB tooling at the same generated workspace for
local authoring.

---

## 3. Package configuration

`workspace/publisher.config.json` defines the single `workspace` environment:

```json
{
  "frozenConfig": false,
  "environments": [
    {
      "name": "workspace",
      "connections": [
        {
          "name": "motherduck",
          "type": "motherduck",
          "motherduckConnection": {
            "accessToken": "${MOTHERDUCK_TOKEN}",
            "database": "data_warehouse_demo"
          }
        }
      ],
      "packages": [
        { "name": "comics", "location": "./semantic_layer/comics" },
        { "name": "jaffle_shop", "location": "./semantic_layer/jaffle_shop" },
        { "name": "subscription_b2b", "location": "./semantic_layer/subscription_b2b" }
      ]
    }
  ]
}
```

---

## 4. Running Malloy Publisher locally (Web UI)

```bash
export PATH="$HOME/.nvm/versions/node/v24.18.0/bin:$PATH"
./scripts/sync_semantic_layer.sh
malloy-publisher --init --root ./workspace --port 4000
```

Open `http://localhost:4000`; the `workspace` environment lists the synced
packages. Open `index.malloy` in a package to query its exported explores, or
open its reports (including the pinned `README.malloy` package page).

### Watch mode (live reload while editing models)

```bash
malloy-publisher --init --root ./workspace --port 4000 --watch-env workspace
```

### Local health endpoints

```bash
# Publisher actuator health
curl http://localhost:4000/health

# Registered environments and packages
curl http://localhost:4000/api/v0/environments
```

---

## 5. Running the complete MCP system locally

The container runs Node Publisher plus the thin Python proxy on one public port.

### Terminal 1 — Node Publisher (UI :4000, MCP :5051)

```bash
export PATH="$HOME/.nvm/versions/node/v24.18.0/bin:$PATH"
./scripts/sync_semantic_layer.sh
malloy-publisher --init --root ./workspace --host 127.0.0.1 \
  --port 4000 --mcp-port 5051 --no-mcp-config-file-enabled
```

### Terminal 2 — thin Python MCP/UI proxy (:8080)

```bash
cd context
python3 -m pip install -r requirements.txt   # if not installed yet
PORT=8080 \
UPSTREAM_MCP=http://127.0.0.1:5051/mcp \
NODE_UI_URL=http://127.0.0.1:4000 \
python3 mcp_proxy.py
```

- AI agents connect to `http://localhost:8080/mcp`; all MCP requests are
  forwarded verbatim to Node Publisher on `:5051`.
- Browsers connect to `http://localhost:8080/`; UI/REST traffic is proxied to
  Node Publisher on `:4000`.
- `http://localhost:8080/context/healthz` reports Publisher package health.

---

## 6. Google Cloud Run deployment

### Single-container architecture

`context/deploy/entrypoint.sh` starts:

1. **Node Malloy Publisher** on loopback:
   - `127.0.0.1:4000` — Web UI and REST API
   - `127.0.0.1:5051` — MCP server
2. **Thin Python FastAPI proxy** on Cloud Run `$PORT` (5050):
   - `POST /mcp` → relay to Node MCP
   - `/` and `/api/v0/*` → proxy to Node UI/REST
   - `/context/healthz` → startup probe (Publisher package status)

All MCP behavior (model context via `get_context`, skills via `get_skill` /
`get_skill_set` / `get_workflow`, reports via `list_reports`, query execution via
`execute_query`) is native to Node Publisher 0.31.2. The image needs no
build-time database token.

### Build and deploy

```bash
./scripts/sync_semantic_layer.sh

gcloud builds submit --config cloudbuild.yaml \
  --substitutions=_IMAGE=gcr.io/my-1-st-project-training/malloy-publisher-mcp:$(git rev-parse --short=12 HEAD) .

gcloud run deploy malloy-publisher-mcp \
  --image gcr.io/my-1-st-project-training/malloy-publisher-mcp:$(git rev-parse --short=12 HEAD) \
  --platform managed \
  --region northamerica-northeast1 \
  --allow-unauthenticated \
  --min-instances 0 \
  --max-instances 3 \
  --memory 4Gi \
  --cpu 2 \
  --cpu-boost \
  --no-cpu-throttling \
  --timeout 600 \
  --port 5050 \
  --startup-probe httpGet.path=/context/healthz,httpGet.port=5050,periodSeconds=5,timeoutSeconds=2,failureThreshold=24 \
  --set-env-vars=PUBLISHER_PACKAGE_LOAD_JOB_TIMEOUT_MS=600000,PUBLISHER_PACKAGE_LOAD_WORKERS=1 \
  --set-secrets=MOTHERDUCK_TOKEN=motherduck-token:latest
```

In CI this is automated by `.github/workflows/deploy-publisher.yml` in
`analytics-engineering` after a successful semantic-layer release. The workflow:

1. checks out `analytics-engineering` `main` and this repository,
2. copies `semantic_layer/workspace/` into `workspace/semantic_layer/`,
3. builds this image (no build-time secret), deploys the Cloud Run revision,
4. routes 100% of traffic explicitly and asserts the new revision is serving,
5. smoke-checks `/api/v0/status` (Publisher serving, all packages loaded, no
   `loadErrors`),
6. runs `scripts/verify_publisher_mcp.py` (skills, model context, reports,
   workflow, sample queries).

### Verify a deployment

- **Web UI:** open https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/
- **MCP:** `curl -s -X POST https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'`
- **Health:** `curl -s https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/context/healthz`
  returns package coverage (`contexts_expected == contexts_indexed`,
  `"missing":[]`, `status:"ok"`), derived from Publisher `/api/v0/status`.
- **Logs:**
  ```bash
  gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=malloy-publisher-mcp" \
    --limit 20 --format="table(timestamp, textPayload)"
  ```

### Startup probe and health endpoint

Use **`/context/healthz`**, not `/healthz`: Google Frontend answers the bare
`/healthz` path itself with a 404 before the request reaches the container.
The proxy registers both, but probes/monitors must use `/context/healthz`.

The startup probe allows 2 minutes (`periodSeconds=5`, `failureThreshold=24`),
covering the entrypoint wait for Node Publisher plus package loading. It does
not accept `successThreshold` (gcloud rejects the flag).

### Cost / scaling notes

- `--min-instances 0` allows scale-to-zero; `--cpu-boost` shortens cold starts.
- The current deploy flag uses `--no-cpu-throttling`; switching it to
  `--cpu-throttling` reduces warm-idle CPU billing. Memory is billed for the
  instance's lifetime regardless.
- The Cloud Monitoring uptime check on `/context/healthz` (every 60 s, 3
  regions) keeps one instance warm and therefore prevents true zero idle cost;
  delete the check if zero idle cost matters more than continuous package-health
  alerts.
- `gcloud run deploy` inherits an existing revision traffic pin; the workflow
  explicitly updates traffic to the new revision and asserts the routing. If a
  manual deploy appears to succeed but serves the old revision, check
  `status.traffic` and run:
  ```bash
  gcloud run services update-traffic malloy-publisher-mcp \
    --region northamerica-northeast1 --to-latest
  ```

### Token rotation

`MOTHERDUCK_TOKEN` is mounted only at Cloud Run runtime via `--set-secrets`
(`motherduck-token:latest`). Rotate:

```bash
# 1. add a new secret version (old version remains readable)
printf '%s' "$NEW_TOKEN" | gcloud secrets versions add motherduck-token \
  --project my-1-st-project-training --data-file=-
# 2. redeploy so the revision picks up :latest
gh workflow run deploy-publisher.yml --repo antipev/analytics-engineering --ref main
# 3. after green, disable the previous version
gcloud secrets versions disable <OLD_VERSION> --secret=motherduck-token \
  --project my-1-st-project-training
```

---

## 7. Connecting AI clients

### Quick test via curl

```bash
curl -X POST https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","method":"tools/list","params":{},"id":1}'
```

### Antigravity CLI (`agy`)

```bash
mkdir -p ~/.gemini/antigravity-cli
cat << 'EOF' > ~/.gemini/antigravity-cli/settings.json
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
EOF
```

Start `agy` and run `/mcp list`. The MCP server exposes native Publisher tools
such as `get_context`, `execute_query`, `get_skill`, `get_skill_set`,
`get_workflow`, `list_packages`, `list_reports` and `search_malloy_docs`.

---

## 8. Google Apps Script integration

- Deployment ID: `AKfycbzfCG7RNWVxVkaiHiGdeGKf9d74co43LzjjEZj_JqPH-fRKQINcSwsLJezBryfy39FQ`
- Script ID: `1xnakl-tht4OiX4kySkMptTz2jmMBJIjfhfAv7MdelCaf534qen4DRdfW`
- Web App URL: https://script.google.com/macros/s/AKfycbzfCG7RNWVxVkaiHiGdeGKf9d74co43LzjjEZj_JqPH-fRKQINcSwsLJezBryfy39FQ/exec
