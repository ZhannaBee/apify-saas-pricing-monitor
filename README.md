# B2B SaaS Pricing & Changelog Diff Monitor

> **Quick Links & Related Tools:**
> - **Run on Apify Store:** [Apify SaaS Pricing Monitor](https://apify.com/heralded_bounty/apify-saas-pricing-monitor)
> - **n8n & Make Automation Pack ($19):** [AI Competitor Pricing & Web Intel Pack on Gumroad](https://9413612092659.gumroad.com/l/competitor-intel-n8n-make)
> - **CleanParse Web & Table Extractor API:** [RapidAPI](https://rapidapi.com/ZhannaBee/api/cleanparse-ai-web-table-extractor) · [GitHub](https://github.com/ZhannaBee/a2a-doc-extractor-api)

**Fast, HTTP-only competitive intelligence for B2B SaaS teams — with deterministic Delta Diff tracking and $0 external LLM costs.**

Track competitor pricing tiers, billing changes, new plans, and product changelog releases across your market automatically. Built for scheduled daily or weekly runs on Apify with persistent snapshot memory.

---

## Why Use This Actor?

- **100% Pure HTTP (`httpx` + `BeautifulSoup4` / `lxml`)**: No heavy headless browsers, no flaky LLM hallucinations, and zero external API keys required.
- **Automatic Endpoint Discovery**: Pass bare domains like `linear.app` or `resend.com` (or explicit `/pricing` and `/changelog` URLs) — the Actor automatically discovers `/pricing`, `/plans`, `/changelog`, `/releases`, and RSS/Atom feeds.
- **Core Moat — Stateful Delta Diff Engine**: Persists canonical snapshot hashes, plan prices, feature lists, and release entries in a named Apify Key-Value Store (with automatic local JSON fallback when running offline). Every subsequent run automatically reports:
  - Price increases/decreases with exact `delta` and `pct_change`
  - Newly launched or sunsetted pricing tiers (`added_plans` / `removed_plans`)
  - Plan feature additions and removals (`feature_changes`)
  - Brand-new changelog releases (`new_releases`)
- **Enterprise-Safe SSRF Protection**: Blocks private IPv4/IPv6 ranges, loopback, link-local cloud metadata (`169.254.169.254`), CGNAT, non-HTTP(S) schemes, and validates every HTTP redirect hop before connecting.
- **Transparent Pay-Per-Event (PPE) Billing**: Charged **$0.01 per `company-monitored`** event — only billed when a competitor company is successfully fetched and analyzed. Respects user spending limits (`maxTotalChargeUsd`).

---

## Top Use Cases

1. **Competitive Pricing Alerts (Slack / Make / n8n / Zapier)**  
   Schedule this Actor weekly with `"onlyPushChanges": true` and trigger a webhook whenever a competitor raises prices, introduces a new Enterprise tier, or changes seat-based billing.
2. **Product Marketing & Battlecard Automation**  
   Keep competitive battlecards automatically synced with your competitors' latest changelog releases and feature packaging shifts.
3. **SaaS Investor & Market Intelligence Pipelines**  
   Track pricing power and shipping velocity across 50–500 B2B SaaS companies at a fraction of browser-scraping cost.
4. **RevOps & Pricing Strategy Benchmarks**  
   Export structured monthly/annual pricing tables into Google Sheets, Snowflake, or Airtable for longitudinal SaaS pricing analysis.

---

## Input Configuration

```json
{
  "targets": [
    "linear.app",
    "resend.com",
    "https://stripe.com/pricing"
  ],
  "includePricing": true,
  "includeChangelog": true,
  "maxChangelogEntries": 10,
  "stateStoreName": "saas-monitor-snapshots",
  "onlyPushChanges": false,
  "timeoutSeconds": 15,
  "maxConcurrency": 5
}
```

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `targets` | `string[]` | *Required* | Competitor domains (`linear.app`) or explicit `/pricing` / `/changelog` URLs. |
| `includePricing` | `boolean` | `true` | Discover and parse structured pricing plans. |
| `includeChangelog` | `boolean` | `true` | Discover and parse recent changelog / release notes. |
| `maxChangelogEntries` | `integer` | `10` | Maximum changelog items extracted per company (1–50). |
| `stateStoreName` | `string` | `"saas-monitor-snapshots"` | Named Apify Key-Value Store for cross-run baseline persistence. |
| `onlyPushChanges` | `boolean` | `false` | Push dataset records only when `changes_detected` is `true`. |
| `timeoutSeconds` | `number` | `15` | Per-request HTTP timeout in seconds (3–60). |
| `maxConcurrency` | `integer` | `5` | Max competitor domains processed in parallel (1–20). |

---

## Sample Output JSON (Run 2 — Changes Detected)

```json
{
  "domain": "acmecloud.io",
  "status": "ok",
  "checked_at": "2026-11-30T09:00:00Z",
  "pricing_url": "https://acmecloud.io/pricing",
  "changelog_url": "https://acmecloud.io/changelog",
  "plan_count": 3,
  "changelog_count": 2,
  "pricing_plans": [
    {
      "plan_name": "Starter",
      "monthly_price": 0.0,
      "annual_price": 0.0,
      "currency": "USD",
      "billing_unit": "free",
      "is_custom_pricing": false,
      "price_display": "$0 / month",
      "features": [
        "Up to 3 team members",
        "1,000 API requests/month",
        "Community support"
      ]
    },
    {
      "plan_name": "Pro",
      "monthly_price": 29.0,
      "annual_price": 24.0,
      "currency": "USD",
      "billing_unit": "per_user_per_month",
      "is_custom_pricing": false,
      "price_display": "$29/mo | $24/mo billed annually",
      "features": [
        "Unlimited projects",
        "SSO & SAML authentication",
        "Priority email support"
      ]
    },
    {
      "plan_name": "Enterprise",
      "monthly_price": null,
      "annual_price": null,
      "currency": "USD",
      "billing_unit": "custom",
      "is_custom_pricing": true,
      "price_display": "Custom",
      "features": [
        "Dedicated VPC deployment",
        "99.99% uptime SLA",
        "Dedicated solutions architect"
      ]
    }
  ],
  "changelog_entries": [
    {
      "title": "v2.5.0 - Automated Workflow Rules",
      "date": "2026-11-28",
      "version": "v2.5.0",
      "summary": "Trigger automated actions when issue priorities change or SLAs approach breach thresholds.",
      "url": "https://acmecloud.io/changelog/v2-5-0"
    },
    {
      "title": "v2.4.0 - Audit Log Exports",
      "date": "2026-11-10",
      "version": "v2.4.0",
      "summary": "Export workspace audit logs in CSV and JSONL formats for SOC 2 compliance.",
      "url": "https://acmecloud.io/changelog/v2-4-0"
    }
  ],
  "snapshot_hash": "8f4b2e91c7c1...",
  "is_first_run": false,
  "changes_detected": true,
  "diff": {
    "status": "changes_detected",
    "previous_snapshot_hash": "1c0a9d4431e2...",
    "current_snapshot_hash": "8f4b2e91c7c1...",
    "added_plans": [],
    "removed_plans": [],
    "price_changes": [
      {
        "plan_name": "Pro",
        "field": "monthly_price",
        "old_value": 20.0,
        "new_value": 29.0,
        "delta": 9.0,
        "pct_change": 45.0,
        "currency": "USD"
      }
    ],
    "feature_changes": [
      {
        "plan_name": "Pro",
        "added_features": [
          "SSO & SAML authentication"
        ],
        "removed_features": []
      }
    ],
    "new_releases": [
      {
        "title": "v2.5.0 - Automated Workflow Rules",
        "date": "2026-11-28",
        "version": "v2.5.0",
        "summary": "Trigger automated actions when issue priorities change or SLAs approach breach thresholds.",
        "url": "https://acmecloud.io/changelog/v2-5-0"
      }
    ],
    "summary": [
      "Pro monthly_price changed: 20.0 -> 29.0 USD (+45.0%)",
      "Pro features updated (+1 / -0)",
      "New release: v2.5.0 - Automated Workflow Rules"
    ]
  },
  "warnings": []
}
```

---

## Pay-Per-Event Pricing

| Event Name | Price (USD) | Trigger |
| :--- | :--- | :--- |
| `company-monitored` | `$0.01` | Charged once per successfully fetched & analyzed SaaS domain. Blocked/unreachable targets are never charged. |

---

## Local Development & Testing

```bash
pip install -r requirements.txt
pip install pytest pytest-asyncio

# Run full unit test suite
pytest -v

# Run live 2-company smoke test (Run 1 baseline + Run 2 diff verification)
python scripts/smoke_test_live.py
```
