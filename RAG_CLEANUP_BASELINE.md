# RAG cleanup baseline — pre-cleanup production snapshot

- Captured (UTC): `2026-12-29T16:47:12.393029+00:00`
- Production revision: `malloy-publisher-mcp-00054-cn6` (100% traffic)
- Service URL: `https://malloy-publisher-mcp-bolcwt6srq-nn.a.run.app`
- Publisher version: `0.31.2`; operationalState: `serving`; loadErrors: `None`
- Git branch: `chore/retire-custom-rag` created from `origin/main` (`527811c6`)
- Rollback target for cleanup steps 10.2–10.7: redeploy revision `malloy-publisher-mcp-00054-cn6` / revert cleanup commits

## Packages (served versions)

| Package | Version | Skill(s) (package origin) | Skill sets | Workflows | Reports |
|---|---:|---|---|---|---|
| `comics` | 0.1.5 | comics-model | default | — | README.malloy |
| `jaffle_shop` | 0.1.14 | jaffle-shop-model | default | — | 4_analysis/profitability_analysis.malloy, README.malloy |
| `subscription_b2b` | 0.1.7 | subscription-b2b-model | analyst, default | revenue-review | 4_analysis/subscription_b2b_analysis.malloy, README.malloy |

## Model context baseline (`get_context` full field enumeration per source)

| Package | Published explore | Measures | Dimensions | Joins |
|---|---|---:|---:|---:|
| `comics` | `comics_explore` | 7 | 32 | 0 |
| `jaffle_shop` | `cafe_bridge_explore` | 39 | 73 | 6 |
| `subscription_b2b` | `subscription_b2b_account_revenue_explore` | 5 | 23 | 2 |
| `subscription_b2b` | `subscription_b2b_subscription_lines_daily_explore` | 5 | 54 | 5 |
| `subscription_b2b` | `subscription_b2b_subscription_lines_explore` | 6 | 61 | 5 |

## Baseline query results

```json
{
  "comics": [
    {
      "Comic_Count": 3330
    }
  ],
  "jaffle_shop": [
    {
      "Total_Revenue": 7226.67,
      "Gross_Margin": 5820.95
    }
  ],
  "subscription_b2b_q1": [
    {
      "Calendar_Date": "2025-12-31T00:00:00.000Z",
      "Total_Annual_Recurring_Revenue_USD": 189800
    },
    {
      "Calendar_Date": "2026-03-31T00:00:00.000Z",
      "Total_Annual_Recurring_Revenue_USD": 327025
    },
    {
      "Calendar_Date": "2026-06-30T00:00:00.000Z",
      "Total_Annual_Recurring_Revenue_USD": 335125
    },
    {
      "Calendar_Date": "2026-09-30T00:00:00.000Z",
      "Total_Annual_Recurring_Revenue_USD": 337775
    }
  ],
  "subscription_b2b_q3": [
    {
      "Active_Paying_Customers": 8,
      "Active_Customers_In_Service": 9
    }
  ]
}
```

## Revenue-review workflow baseline

```json
{
  "name": "revenue-review",
  "skill_set_names": [
    "analyst",
    "default"
  ],
  "sets": [
    "analyst",
    "default"
  ],
  "source": {
    "environment": "workspace",
    "package": "subscription_b2b",
    "versionId": "0.1.7",
    "sourceContentSha": "8bf5918564b835d48d6b7d310aba01c5a9306196c97641b9c47adf63fe417bf0",
    "definitionSha": "sha256:275849aee5be6f7be42875af5fe610073cb4e793267d6cf25938cad12fe0d756"
  },
  "instruction_bytes": 1205
}
```

## Custom RAG gateway baseline (to be retired)

- `/context/healthz` before cleanup:
```json
{
  "status": "ok",
  "upstream": "http://127.0.0.1:5050/mcp",
  "contexts_preloaded": 3,
  "contexts_expected": 3,
  "contexts_indexed": 3,
  "indexed": [
    "workspace__comics",
    "workspace__jaffle_shop",
    "workspace__subscription_b2b"
  ],
  "missing": []
}
```
- MCP `tools/list` names (Publisher 0.31.2 native tools):
```json
[
  "compile_model",
  "execute_query",
  "get_context",
  "get_skill",
  "get_skill_set",
  "get_status",
  "get_workflow",
  "list_packages",
  "list_reports",
  "reload_package",
  "report_api",
  "search_database_schema",
  "search_malloy_docs",
  "show_report"
]
```
- Sample `get_context` retrieval response keys/source counts:
```json
{
  "comics": {
    "keys": [
      "clusters",
      "engine",
      "judge_model",
      "ranking",
      "retrieval",
      "returned",
      "skills",
      "skills_note",
      "sources",
      "total_available",
      "unresolved_targets",
      "warnings"
    ],
    "source_count": 1,
    "returned": 1,
    "entity_names": [
      "Comic_Count",
      "Comics_With_Links",
      "Comics_With_News",
      "Year",
      "Calendar_Year",
      "Calendar_Month_Year",
      "Publication_date",
      "Is_valid_date"
    ],
    "warnings_count": 2
  },
  "jaffle_shop": {
    "keys": [
      "clusters",
      "engine",
      "judge_model",
      "ranking",
      "retrieval",
      "returned",
      "skills",
      "skills_note",
      "sources",
      "total_available",
      "unresolved_targets",
      "warnings"
    ],
    "source_count": 1,
    "returned": 1,
    "entity_names": [
      "cafe_orders.Total_Revenue",
      "cafe_orders.Total_Subtotal",
      "cafe_order_items.Item_Revenue",
      "cafe_orders.Gross_Margin",
      "cafe_order_items.Item_Gross_Margin",
      "cafe_order_items._Key_cafe_orders",
      "cafe_orders.Count_order_items",
      "cafe_orders.Order_total",
      "cafe_orders.Order_total_cents",
      "cafe_orders._Key_cafe_orders"
    ],
    "warnings_count": 2
  },
  "subscription_b2b": {
    "keys": [
      "clusters",
      "coverage",
      "engine",
      "judge_model",
      "ranking",
      "retrieval",
      "returned",
      "skills",
      "skills_note",
      "sources",
      "total_available",
      "unresolved_targets",
      "warnings"
    ],
    "source_count": 3,
    "returned": 3,
    "entity_names": [
      "Total_Annual_Recurring_Revenue_USD",
      "Average_Annual_Recurring_Revenue_Per_Account_USD",
      "dim_accounts.Region",
      "Region",
      "dim_accounts.Region",
      "Total_Annual_Recurring_Revenue_USD",
      "Region",
      "dim_accounts.Region"
    ],
    "warnings_count": 1
  }
}
```

> Note: `get_context` calls are served by native Publisher 0.31.2 retrieval; the Python gateway only intercepts the legacy `malloy_getContext` name, which is not in `tools/list`.
