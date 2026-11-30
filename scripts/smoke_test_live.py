"""Live HTTP-only smoke test against 2 real public B2B SaaS websites.

Runs Run 1 (baseline capture) and Run 2 (delta diff verification against stored snapshot)
using the local JSON state fallback, with zero external LLM calls.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.fetcher import SafeHttpFetcher, normalize_targets
from src.main import monitor_company
from src.state_store import LocalJsonSnapshotStore

DEFAULT_LIVE_TARGETS = ["linear.app", "resend.com"]


async def run_smoke(targets: list[str]) -> int:
    specs = normalize_targets(targets)
    with tempfile.TemporaryDirectory() as tmpdir:
        store = LocalJsonSnapshotStore(Path(tmpdir) / "live_smoke_state.json")

        async with SafeHttpFetcher(timeout_seconds=15.0) as fetcher:
            print("=== RUN 1: Live HTTP-only Baseline Capture ===")
            run1_results = []
            for spec in specs:
                res = await monitor_company(
                    spec,
                    fetcher=fetcher,
                    store=store,
                    include_pricing=True,
                    include_changelog=True,
                    max_changelog_entries=5,
                )
                run1_results.append(res)
                print(
                    f"[{res['domain']}] status={res['status']} "
                    f"plans={res['plan_count']} changelog={res['changelog_count']} "
                    f"pricing_url={res['pricing_url']} changelog_url={res['changelog_url']}"
                )
                if res["pricing_plans"]:
                    print("  Sample plans:", [
                        {
                            "plan": p["plan_name"],
                            "monthly": p["monthly_price"],
                            "annual": p["annual_price"],
                            "currency": p["currency"],
                            "unit": p["billing_unit"],
                            "custom": p["is_custom_pricing"],
                            "features_n": len(p["features"]),
                        }
                        for p in res["pricing_plans"][:5]
                    ])
                if res["changelog_entries"]:
                    print("  Latest releases:", [
                        {
                            "date": e["date"],
                            "version": e["version"],
                            "title": e["title"][:60],
                        }
                        for e in res["changelog_entries"][:3]
                    ])

            print("\n=== RUN 2: Delta Diff Verification (No-change check) ===")
            for spec in specs:
                res2 = await monitor_company(
                    spec,
                    fetcher=fetcher,
                    store=store,
                    include_pricing=True,
                    include_changelog=True,
                    max_changelog_entries=5,
                )
                print(
                    f"[{res2['domain']}] is_first_run={res2['is_first_run']} "
                    f"changes_detected={res2['changes_detected']} "
                    f"diff_status={res2['diff']['status']} "
                    f"hash_match={res2['diff'].get('previous_snapshot_hash') == res2['snapshot_hash']}"
                )

            ok_count = sum(
                1 for r in run1_results if r["status"] == "ok" and (r["plan_count"] > 0 or r["changelog_count"] > 0)
            )
            print(f"\nSmoke test summary: {ok_count}/{len(specs)} live SaaS sites extracted cleanly.")
            return 0 if ok_count == len(specs) else 1


if __name__ == "__main__":
    cli_targets = sys.argv[1:] or DEFAULT_LIVE_TARGETS
    raise SystemExit(asyncio.run(run_smoke(cli_targets)))
