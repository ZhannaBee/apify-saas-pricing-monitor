"""Main Apify Actor entrypoint for B2B SaaS Pricing & Changelog Diff Monitor."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from apify import Actor

from src.changelog_parser import discover_feed_url, parse_changelog_content
from src.diff_engine import compute_delta_diff, compute_snapshot_hash
from src.fetcher import (
    CHANGELOG_CANDIDATE_PATHS,
    PRICING_CANDIDATE_PATHS,
    FetchError,
    FetchResult,
    SafeHttpFetcher,
    discover_and_fetch_page,
    discover_links_from_html,
    normalize_targets,
)
from src.models import ChangelogEntry, CompanySnapshot, PricingPlan, TargetSpec
from src.pricing_parser import parse_pricing_html
from src.ssrf import SSRFError
from src.state_store import SnapshotStore, resolve_snapshot_store

logger = logging.getLogger(__name__)

PPE_EVENT_COMPANY_MONITORED = "company-monitored"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


async def monitor_company(
    target: TargetSpec,
    *,
    fetcher: SafeHttpFetcher,
    store: SnapshotStore,
    include_pricing: bool = True,
    include_changelog: bool = True,
    max_changelog_entries: int = 10,
) -> dict[str, Any]:
    """Fetch, parse, diff, and persist snapshot for one competitor SaaS company."""
    checked_at = _utc_now_iso()
    errors: list[str] = []

    pricing_hint: str | None = None
    changelog_hint: str | None = None

    # Optional homepage link discovery only when at least one endpoint is not explicitly provided
    need_discovery = (include_pricing and not target.explicit_pricing_url) or (
        include_changelog and not target.explicit_changelog_url
    )
    if need_discovery:
        try:
            home_res = await fetcher.fetch(target.base_url)
            if 200 <= home_res.status_code < 300 and home_res.text:
                pricing_hint, changelog_hint = discover_links_from_html(
                    home_res.text, home_res.final_url
                )
        except SSRFError as exc:
            return _build_error_record(
                domain=target.domain,
                checked_at=checked_at,
                error_type="ssrf_blocked",
                error_message=str(exc),
            )
        except FetchError as exc:
            errors.append(f"homepage: {exc}")

    async def _fetch_pricing() -> FetchResult | None:
        if not include_pricing:
            return None
        return await discover_and_fetch_page(
            fetcher,
            base_url=target.base_url,
            explicit_url=target.explicit_pricing_url,
            candidate_paths=PRICING_CANDIDATE_PATHS,
            discovered_hint_url=pricing_hint,
        )

    async def _fetch_changelog() -> FetchResult | None:
        if not include_changelog:
            return None
        return await discover_and_fetch_page(
            fetcher,
            base_url=target.base_url,
            explicit_url=target.explicit_changelog_url,
            candidate_paths=CHANGELOG_CANDIDATE_PATHS,
            discovered_hint_url=changelog_hint,
        )

    pricing_res: FetchResult | None = None
    changelog_res: FetchResult | None = None

    results = await asyncio.gather(_fetch_pricing(), _fetch_changelog(), return_exceptions=True)

    # Handle pricing fetch outcome
    if isinstance(results[0], SSRFError):
        return _build_error_record(
            domain=target.domain,
            checked_at=checked_at,
            error_type="ssrf_blocked",
            error_message=str(results[0]),
        )
    elif isinstance(results[0], Exception):
        errors.append(f"pricing: {results[0]}")
    else:
        pricing_res = results[0]

    # Handle changelog fetch outcome
    if isinstance(results[1], SSRFError):
        return _build_error_record(
            domain=target.domain,
            checked_at=checked_at,
            error_type="ssrf_blocked",
            error_message=str(results[1]),
        )
    elif isinstance(results[1], Exception):
        errors.append(f"changelog: {results[1]}")
    else:
        changelog_res = results[1]

    if pricing_res is None and changelog_res is None:
        return _build_error_record(
            domain=target.domain,
            checked_at=checked_at,
            error_type="fetch_failed",
            error_message="; ".join(errors) if errors else "No pricing or changelog page reachable.",
        )

    pricing_plans: list[PricingPlan] = (
        parse_pricing_html(pricing_res.text) if pricing_res is not None else []
    )
    changelog_entries: list[ChangelogEntry] = (
        parse_changelog_content(
            changelog_res.text,
            base_url=changelog_res.final_url,
            content_type=changelog_res.content_type,
            max_entries=max_changelog_entries,
        )
        if changelog_res is not None
        else []
    )

    # Fallback: if HTML changelog returned no structured entries, follow <link rel="alternate"> RSS/Atom feed
    if changelog_res is not None and not changelog_entries:
        feed_url = discover_feed_url(changelog_res.text, changelog_res.final_url)
        if feed_url and feed_url != changelog_res.final_url:
            try:
                feed_res = await fetcher.fetch(feed_url)
                if 200 <= feed_res.status_code < 300 and feed_res.text.strip():
                    changelog_entries = parse_changelog_content(
                        feed_res.text,
                        base_url=feed_res.final_url,
                        content_type=feed_res.content_type,
                        max_entries=max_changelog_entries,
                    )
            except (SSRFError, FetchError) as exc:
                errors.append(f"changelog_feed: {exc}")

    snapshot_hash = compute_snapshot_hash(pricing_plans, changelog_entries)
    current_snapshot = CompanySnapshot(
        domain=target.domain,
        pricing_url=pricing_res.final_url if pricing_res else None,
        changelog_url=changelog_res.final_url if changelog_res else None,
        pricing_plans=pricing_plans,
        changelog_entries=changelog_entries,
        snapshot_hash=snapshot_hash,
        captured_at=checked_at,
    )

    previous_snapshot = await store.get_snapshot(target.domain)
    is_first_run, changes_detected, diff_detail = compute_delta_diff(
        previous_snapshot, current_snapshot
    )

    await store.save_snapshot(current_snapshot)

    return {
        "domain": target.domain,
        "status": "ok",
        "checked_at": checked_at,
        "pricing_url": current_snapshot.pricing_url,
        "changelog_url": current_snapshot.changelog_url,
        "plan_count": len(pricing_plans),
        "changelog_count": len(changelog_entries),
        "pricing_plans": [p.to_dict() for p in pricing_plans],
        "changelog_entries": [e.to_dict() for e in changelog_entries],
        "snapshot_hash": snapshot_hash,
        "is_first_run": is_first_run,
        "changes_detected": changes_detected,
        "diff": diff_detail,
        "warnings": errors,
    }


def _build_error_record(
    *,
    domain: str,
    checked_at: str,
    error_type: str,
    error_message: str,
) -> dict[str, Any]:
    return {
        "domain": domain,
        "status": error_type,
        "checked_at": checked_at,
        "pricing_url": None,
        "changelog_url": None,
        "plan_count": 0,
        "changelog_count": 0,
        "pricing_plans": [],
        "changelog_entries": [],
        "snapshot_hash": None,
        "is_first_run": False,
        "changes_detected": False,
        "diff": {
            "status": error_type,
            "summary": [error_message],
        },
        "error": error_message,
    }


async def run_monitor(
    actor_input: dict[str, Any],
    *,
    actor: Any = Actor,
    fetcher_factory: Callable[[float], SafeHttpFetcher] | None = None,
    store: SnapshotStore | None = None,
) -> dict[str, Any]:
    """Execute a full monitoring batch with Apify PPE charging and dataset output."""
    raw_targets = actor_input.get("targets") or actor_input.get("startUrls") or []
    if isinstance(raw_targets, str):
        raw_targets = [raw_targets]

    targets = normalize_targets(list(raw_targets))
    if not targets:
        return {
            "total_targets": 0,
            "monitored_count": 0,
            "charged_events": 0,
            "changes_detected_count": 0,
            "results": [],
        }

    include_pricing = bool(actor_input.get("includePricing", True))
    include_changelog = bool(actor_input.get("includeChangelog", True))
    max_changelog_entries = max(1, min(50, int(actor_input.get("maxChangelogEntries", 10))))
    timeout_seconds = max(3.0, min(60.0, float(actor_input.get("timeoutSeconds", 15.0))))
    max_concurrency = max(1, min(20, int(actor_input.get("maxConcurrency", 5))))
    only_push_changes = bool(actor_input.get("onlyPushChanges", False))
    state_store_name = str(actor_input.get("stateStoreName", "saas-monitor-snapshots") or "")
    local_state_path = str(actor_input.get("localStatePath", ".saas_monitor_state.json"))

    active_store = store or await resolve_snapshot_store(
        actor=actor,
        store_name=state_store_name,
        local_state_path=local_state_path,
    )

    make_fetcher = fetcher_factory or (lambda t: SafeHttpFetcher(timeout_seconds=t))
    semaphore = asyncio.Semaphore(max_concurrency)
    charge_lock = asyncio.Lock()
    limit_reached = False
    charged_events = 0
    monitored_count = 0
    changes_detected_count = 0
    all_results: list[dict[str, Any]] = []

    async with make_fetcher(timeout_seconds) as fetcher:

        async def _process_one(spec: TargetSpec) -> None:
            nonlocal limit_reached, charged_events, monitored_count, changes_detected_count

            async with semaphore:
                if limit_reached:
                    return

                record = await monitor_company(
                    spec,
                    fetcher=fetcher,
                    store=active_store,
                    include_pricing=include_pricing,
                    include_changelog=include_changelog,
                    max_changelog_entries=max_changelog_entries,
                )
                all_results.append(record)

                if record["status"] == "ok":
                    async with charge_lock:
                        if limit_reached:
                            return
                        charge_res = await actor.charge(
                            event_name=PPE_EVENT_COMPANY_MONITORED,
                            count=1,
                        )
                        charged_events += 1
                        monitored_count += 1
                        if record["changes_detected"]:
                            changes_detected_count += 1
                        if getattr(charge_res, "event_charge_limit_reached", False):
                            limit_reached = True
                            logger.warning(
                                "User PPE spending limit reached after %d monitored companies.",
                                charged_events,
                            )

                should_push = (not only_push_changes) or bool(record["changes_detected"])
                if should_push:
                    await actor.push_data(record)

        await asyncio.gather(*(_process_one(spec) for spec in targets))

    return {
        "total_targets": len(targets),
        "monitored_count": monitored_count,
        "charged_events": charged_events,
        "changes_detected_count": changes_detected_count,
        "limit_reached": limit_reached,
        "results": all_results,
    }


async def main() -> None:
    """Apify Actor lifecycle entry point."""
    async with Actor:
        actor_input = await Actor.get_input() or {}
        Actor.log.info(
            "Starting B2B SaaS Pricing & Changelog Diff Monitor (targets=%d)",
            len(actor_input.get("targets") or actor_input.get("startUrls") or []),
        )
        summary = await run_monitor(actor_input, actor=Actor)
        Actor.log.info(
            "Run complete: monitored=%d/%d, changes_detected=%d, charged_events=%d",
            summary["monitored_count"],
            summary["total_targets"],
            summary["changes_detected_count"],
            summary["charged_events"],
        )
