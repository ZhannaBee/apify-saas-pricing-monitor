# SaaS Pricing & Changelog Monitor

[![License: MIT](https://img.shields.io/badge/License-MIT-2b1d8f.svg)](LICENSE)

**Track competitor SaaS pricing pages and changelogs automatically — and see exactly what changed since last week. Pure HTTP, zero LLM cost, $0.01 per company.**

No headless browser. No OpenAI/Anthropic bill. No code to write. Paste competitor domains, schedule it, and get structured pricing plans, release notes, and a run-over-run diff that flags price hikes, new tiers, removed features, and new releases.

> **Quick links**
> - **Run on Apify Store:** [SaaS Pricing & Changelog Monitor](https://apify.com/heralded_bounty/apify-saas-pricing-monitor)
> - **n8n & Make automation pack ($19):** [AI Competitor Pricing & Web Intel Pack](https://9413612092659.gumroad.com/l/competitor-intel-n8n-make)
> - **CleanParse Web & Table Extractor API:** [RapidAPI](https://rapidapi.com/ZhannaBee/api/cleanparse-ai-web-table-extractor) · [GitHub](https://github.com/ZhannaBee/a2a-doc-extractor-api)
> - **Source code:** [github.com/ZhannaBee/apify-saas-pricing-monitor](https://github.com/ZhannaBee/apify-saas-pricing-monitor)

---

## At a glance

| | |
| :--- | :--- |
| **LLM / AI cost** | **$0** — deterministic parsing, no API keys of any kind |
| **How it reads pages** | **100% HTTP** (`httpx` + `BeautifulSoup4` / `lxml`), no browser rendering |
| **Price** | **$0.01 per company monitored** (pay-per-event) + Apify platform usage |
| **Setup time** | About 1 minute, no code — run it right from the Apify Console |
| **What you get** | Structured plans (price, currency, billing unit, features), latest releases, and a delta diff vs. the previous run |
| **Where it sends data** | Apify dataset → CSV / Excel / JSON, API, Google Sheets, Slack, n8n, Make, Zapier |
| **Remembers last run** | Yes — snapshots persist in a named Apify key-value store, so every run is a comparison |
| **Typical run time** | 1–3 s per company (HTTP only) |

### What a run looks like

```json
{
  "domain": "acmecloud.io",
  "status": "ok",
  "changes_detected": true,
  "plan_count": 3,
  "diff": {
    "price_changes": [
      { "plan_name": "Pro", "field": "monthly_price", "old_value": 20.0,
        "new_value": 29.0, "delta": 9.0, "pct_change": 45.0, "currency": "USD" }
    ],
    "added_plans": [],
    "removed_plans": [],
    "feature_changes": [
      { "plan_name": "Pro", "added_features": ["SSO & SAML authentication"], "removed_features": [] }
    ],
    "new_releases": [
      { "title": "v2.5.0 - Automated Workflow Rules", "date": "2026-11-28", "version": "v2.5.0" }
    ],
    "summary": [
      "Pro monthly_price changed: 20.0 -> 29.0 USD (+45.0%)",
      "Pro features updated (+1 / -0)",
      "New release: v2.5.0 - Automated Workflow Rules"
    ]
  }
}
```

---

## Why teams pick this Actor

- **The cheapest way to watch competitor pricing.** Browser + LLM pipelines pay a rendering server *and* a model per page. This Actor pays for neither: pages are fetched over plain HTTP and parsed deterministically. At **$0.01 per company**, monitoring 100 competitors twice a week costs about **$1 a week**.
- **A real diff, not just a scrape.** The first run stores a baseline snapshot (plan names, prices, billing units, feature lists, releases). Every later run reports *what changed* — so a Slack message can say "Pro went from $20 to $29 (+45%)" instead of dumping the whole pricing page again.
- **Finds the right page for you.** Pass a bare domain (`linear.app`, `resend.com`) and the Actor discovers `/pricing`, `/plans`, `/changelog`, `/releases`, RSS/Atom feeds, and structured data on your behalf.
- **Structured output from day one.** Prices are normalized to numbers with a currency and a billing unit (`per_user_per_month`, `per_year`, `custom`, `free`), plus JSON-LD offers where sites publish them.
- **Nothing to maintain.** No API keys to rotate, no selectors to babysit with an LLM, no browser farm. 33 unit tests cover the parsers, the diff engine, SSRF guard, and PPE charging.
- **Safe by design.** Enterprise-grade SSRF protection blocks private IPv4/IPv6 ranges, loopback, link-local cloud metadata (`169.254.169.254`), CGNAT and non-HTTP(S) schemes, and validates every redirect hop.
- **Pay only for what worked.** The `company-monitored` event is charged only when a company was actually fetched and analyzed. Blocked or unreachable targets cost nothing, and `maxTotalChargeUsd` is respected.

---

## 1-minute Quick Start (no code)

1. **Open the Actor** on [Apify Store](https://apify.com/heralded_bounty/apify-saas-pricing-monitor) and press **Try for free** (Apify gives new accounts free trial credits; no card needed to test).
2. In **Competitor Domains or URLs**, type the companies you want to watch — one per line, e.g. `linear.app`, `resend.com`, `https://stripe.com/pricing`.
3. Press **Start**. The first run creates the baseline and returns every plan and release it found.
4. **Schedule it**: on the run's **Scheduling** tab choose *Daily* or *Weekly*. Every following run adds a `diff` block.
5. **Read the diff**: open **Storage → Dataset**, or use the **Overview table** view. Then export to CSV/Excel/JSON, or connect a webhook.

Want only the companies that changed? Turn on **Only Output Companies With Detected Changes** (`onlyPushChanges`). The dataset then contains just the movers — perfect for alerts.

### Send changes to Slack, n8n, Make or Zapier

Every Actor run can call a webhook, so the diff can land wherever your team already works:

- **Slack (no code):** create a Slack [incoming webhook](https://api.slack.com/messaging/webhooks), then in the Actor's **Integrations → Webhooks** add a POST to that URL. Use an Apify "Actor run succeeded" webhook and the dataset link in the message.
- **n8n:** use the **Apify** node (or an **HTTP Request** node) to run the Actor and read its dataset items; add an **IF** node on `changes_detected` before the Slack/Gmail/Notion step.
- **Make (Integromat):** **HTTP → Make a request** with the run endpoint below, then iterate the returned items.
- **Zapier:** **Webhooks by Zapier → Custom Request**, or the Apify Zap.
- **Direct API (any language, cron, GitHub Actions):**

  ```bash
  curl -X POST "https://api.apify.com/v2/acts/heralded_bounty~apify-saas-pricing-monitor/run-sync-get-dataset-items?token=YOUR_APIFY_TOKEN" \
    -H "Content-Type: application/json" \
    -d '{"targets":["linear.app","resend.com"],"onlyPushChanges":false}'
  ```

The same call fits n8n's HTTP Request node, Make's HTTP module, a Google Apps Script trigger, or a scheduled GitHub Action.

> **Tip:** keep `stateStoreName` at its default (`saas-monitor-snapshots`) and reuse the same Actor (or a named key-value store) between runs — that shared store is what makes the diff possible. If you copy the input to a different Actor or store, the first run there is a new baseline.

---

## How it compares

| | **This Actor (HTTP + deterministic parser)** | **Headless browser + LLM extraction** | **Checking by hand** |
| :--- | :--- | :--- | :--- |
| Cost per page | **$0.01 per company** | Browser minutes + model tokens (typically several cents per page) | Your time |
| LLM API key needed | **No** | Yes | — |
| Typical latency per page | **~1–3 s** | ~15–40 s (render + generate) | Minutes |
| Same page, same result? | **Yes** — deterministic | No — output text can vary run to run | No |
| Diff between runs | **Built in** (prices, plans, features, releases) | You build it from free-text output | Eyeballing |
| Handles JS-only pricing pages | No (see limitations) | Yes | Yes |
| Setup | 1 minute, no code | Pipeline, prompts, retries, guardrails | — |

*Cost and latency figures for the other columns are typical ranges observed with mainstream tools, not measured by Apify; your mileage depends on the model and browser setup.*

---

## How the Delta Diff works

- **Run 1 (baseline):** fetches and parses each company, stores a canonical snapshot (pricing plans, feature lists, latest releases, `snapshot_hash`) in the named key-value store, and returns `is_first_run: true`, `changes_detected: false`.
- **Run 2 and later:** rebuilds the snapshot, compares it with the stored one, and returns:
  - `price_changes` — per plan and field (`monthly_price`, `annual_price`), with `delta` and `pct_change`
  - `added_plans` / `removed_plans` — newly launched or sunsetted tiers
  - `feature_changes` — features added to or removed from a plan
  - `new_releases` — changelog entries not present in the previous snapshot
  - `summary` — one-line human-readable bullets for alerts
- **Same content, no noise:** whitespace, navigation and other boilerplate are normalized before hashing, so purely cosmetic page edits do not raise a change.

State lives in Apify's key-value store, so scheduled runs on the platform compare against the previous run automatically. Locally the Actor falls back to a JSON file.

---

## Input configuration

```json
{
  "targets": ["linear.app", "resend.com", "https://stripe.com/pricing"],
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
| `targets` | `string[]` | *Required* | Competitor domains (`linear.app`) or explicit `/pricing` / `/changelog` URLs. Bare domains get automatic endpoint discovery. |
| `includePricing` | `boolean` | `true` | Discover and parse structured pricing plans. |
| `includeChangelog` | `boolean` | `true` | Discover and parse recent changelog / release notes. |
| `maxChangelogEntries` | `integer` | `10` | Maximum changelog items extracted per company (1–50). |
| `stateStoreName` | `string` | `"saas-monitor-snapshots"` | Named Apify key-value store for cross-run baselines. Keep it stable between runs. |
| `onlyPushChanges` | `boolean` | `false` | Push dataset records only when `changes_detected` is `true`. |
| `timeoutSeconds` | `number` | `15` | Per-request HTTP timeout in seconds (3–60). |
| `maxConcurrency` | `integer` | `5` | Max competitor domains processed in parallel (1–20). Raise it for large lists. |

---

## Output

Each dataset item is one company per run. Key fields:

| Field | Meaning |
| :--- | :--- |
| `domain` | Canonical monitored domain |
| `status` | `ok`, `ssrf_blocked`, or `fetch_failed` |
| `pricing_url` / `changelog_url` | The pages the Actor actually resolved and read |
| `pricing_plans[]` | `plan_name`, `monthly_price`, `annual_price`, `currency`, `billing_unit`, `is_custom_pricing`, `price_display`, `features[]` |
| `changelog_entries[]` | `title`, `date`, `version`, `summary`, `url` |
| `snapshot_hash` / `is_first_run` / `changes_detected` | Baseline state and change flag |
| `diff` | `price_changes`, `added_plans`, `removed_plans`, `feature_changes`, `new_releases`, `summary` |
| `warnings[]` | Non-fatal parse or discovery notes |

A full example (Run 2 with changes detected):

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
      "features": ["Up to 3 team members", "1,000 API requests/month", "Community support"]
    },
    {
      "plan_name": "Pro",
      "monthly_price": 29.0,
      "annual_price": 24.0,
      "currency": "USD",
      "billing_unit": "per_user_per_month",
      "is_custom_pricing": false,
      "price_display": "$29/mo | $24/mo billed annually",
      "features": ["Unlimited projects", "SSO & SAML authentication", "Priority email support"]
    },
    {
      "plan_name": "Enterprise",
      "monthly_price": null,
      "annual_price": null,
      "currency": "USD",
      "billing_unit": "custom",
      "is_custom_pricing": true,
      "price_display": "Custom",
      "features": ["Dedicated VPC deployment", "99.99% uptime SLA", "Dedicated solutions architect"]
    }
  ],
  "changelog_entries": [
    {
      "title": "v2.5.0 - Automated Workflow Rules",
      "date": "2026-11-28",
      "version": "v2.5.0",
      "summary": "Trigger automated actions when issue priorities change or SLAs approach breach thresholds.",
      "url": "https://acmecloud.io/changelog/v2-5-0"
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
      { "plan_name": "Pro", "added_features": ["SSO & SAML authentication"], "removed_features": [] }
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

## Pricing

| Event | Price (USD) | Charged when |
| :--- | :--- | :--- |
| `company-monitored` | `$0.01` | Once per company **successfully fetched and analyzed** (`status: ok`). Blocked or unreachable targets are never charged. |

Platform usage (memory/time) is billed separately by Apify at the usual rates and is small for an HTTP-only Actor — a run keeps no browser open. Your account's **maximum spending limit** (`maxTotalChargeUsd`) is respected: once it is reached, remaining companies are skipped and the run summary reports `limit_reached`.

---

## FAQ

**Do I need an OpenAI, Anthropic or any other API key?**
No. There are no model calls at all — the extraction is deterministic code. You only need an Apify account.

**Can I use it without writing code?**
Yes. Run it from the Apify Console with the form, schedule it there, and read/export results from the dataset. For automation, connect a webhook or the n8n/Make/Zapier recipes above.

**What counts as one `company-monitored` event?**
One competitor domain in one successful run. Ten domains once a week = 10 events = $0.10 a week. A run where a site blocks the request costs nothing for that site.

**Will the first run be empty?**
The first run is the baseline and returns all plans and releases it finds; `changes_detected` is `false` because there is nothing to compare against yet. From the second run on you get diffs.

**Why does run 2 not show changes?**
The page really has not changed, or the baseline lives in a different key-value store. Check that `stateStoreName` is the same between runs and that the runs use the same Actor.

**Does it work with JS-rendered pricing pages (SPA)?**
Sometimes — many pricing pages publish prices in JSON-LD or server-rendered HTML, which this Actor reads. Pages that only render prices after client-side JavaScript may return `plan_count: 0` or a `fetch_failed`/parse warning. That is a deliberate trade: skipping the browser is what makes it cheap and fast. For JS-only sites, pair it with a browser-based Actor or pass an alternate static pricing/API URL.

**Which currencies are supported?**
USD, EUR, GBP, KRW, JPY and other common symbols/ISO codes are recognized, and `currency` is reported per plan. Comparison is on the numeric value; conversion is not performed.

**Can I monitor hundreds of companies?**
Yes — add them to `targets` and raise `maxConcurrency` (up to 20). The dataset returns one record per company per run.

**Does it store my data anywhere else?**
No. Snapshots go to your own Apify key-value store and results to your own Apify dataset. Nothing is sent to a third-party model or service.

**Is it allowed to monitor competitor pricing?**
You are responsible for the sites you choose and their terms. The Actor fetches only public pages, with SSRF protection and no login, cookie or CAPTCHA bypass, and it never touches private endpoints. For a lawful, low-volume, scheduled watch of public pricing pages it is a standard competitive-intelligence tool. This is not legal advice.

---

## Limitations (stated plainly)

- **No JavaScript execution.** Content that appears only after client-side rendering is not seen; JSON-LD and embedded HTML are. See the FAQ above.
- **Heuristic plan parsing.** Pricing layouts vary wildly. Unusual pages may produce partial plans or a `warnings` entry; the diff still works on whatever structure is stable, but review the first baseline for your domain list.
- **Comparison is numeric, not converted.** Multi-currency plans are compared within their own currency.
- **Bare-domain discovery guesses.** Passing an explicit `/pricing` or `/changelog` URL is the most reliable input for sites with unusual routes.
- **No CAPTCHA solving, no login walls.** Sites that require either are reported, not bypassed.

---

## Local development & testing

```bash
pip install -r requirements.txt
pip install pytest pytest-asyncio

# Unit tests (parsers, diff engine, SSRF guard, PPE charging)
pytest -v

# Live 2-company smoke test: Run 1 baseline + Run 2 diff verification
python scripts/smoke_test_live.py
```

The snapshot store falls back to a local JSON file when the Actor runs outside the platform, which is how `scripts/smoke_test_live.py` verifies a baseline and a diff without touching your Apify storage.

## Related tools

- **CleanParse** — web page and table extraction API with an MCP server, on [RapidAPI](https://rapidapi.com/ZhannaBee/api/cleanparse-ai-web-table-extractor) and [GitHub](https://github.com/ZhannaBee/a2a-doc-extractor-api).
- **AI Competitor Pricing & Web Intel Pack ($19)** — ready-made n8n/LLM prompt workflows that pair with this Actor's dataset: [Gumroad](https://9413612092659.gumroad.com/l/competitor-intel-n8n-make).
- **SaaS Pricing Changelog Delta Monitor skill** — the same diff logic packaged for agent platforms: [Agensi.io](https://www.agensi.io/skills/saas-pricing-changelog-delta-monitor).

## Support

Open an issue on [GitHub](https://github.com/ZhannaBee/apify-saas-pricing-monitor/issues) or use the **Issues** tab on the Actor page — bug reports with the target domain and the returned record are answered fastest.

## License

Released under the [MIT License](LICENSE) — Copyright (c) 2026 Donghyun LEE. You may use, modify, and redistribute the code, including commercially, provided the copyright notice and permission notice are kept.

The Actor's hosted version on the [Apify Store](https://apify.com/heralded_bounty/apify-saas-pricing-monitor) is billed pay-per-event by Apify; the source in this repository is free to self-host.
