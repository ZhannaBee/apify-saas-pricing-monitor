"""Deterministic snapshot hashing and delta diff engine for pricing and changelogs."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from src.models import ChangelogEntry, CompanySnapshot, PricingPlan


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _release_identity(entry: ChangelogEntry) -> str:
    return f"{entry.date or ''}|{entry.version or ''}|{_norm_key(entry.title)}"


def compute_snapshot_hash(
    pricing_plans: list[PricingPlan],
    changelog_entries: list[ChangelogEntry],
) -> str:
    """Compute a stable SHA-256 hash over canonicalized pricing plans and changelog entries."""
    canonical_plans = sorted(
        [
            {
                "plan_name": _norm_key(p.plan_name),
                "monthly_price": p.monthly_price,
                "annual_price": p.annual_price,
                "currency": p.currency.upper(),
                "billing_unit": p.billing_unit,
                "is_custom_pricing": p.is_custom_pricing,
                "features": sorted({_norm_key(f) for f in p.features if f.strip()}),
            }
            for p in pricing_plans
        ],
        key=lambda x: x["plan_name"],
    )
    canonical_releases = [
        {
            "date": e.date,
            "version": e.version,
            "title": _norm_key(e.title),
        }
        for e in changelog_entries
    ]
    payload = json.dumps(
        {"plans": canonical_plans, "releases": canonical_releases},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_delta_diff(
    previous: CompanySnapshot | None,
    current: CompanySnapshot,
) -> tuple[bool, bool, dict[str, Any]]:
    """Compare previous vs current snapshot.

    Returns:
        (is_first_run, changes_detected, diff_detail)
    """
    if previous is None:
        return (
            True,
            False,
            {
                "status": "baseline_created",
                "previous_snapshot_hash": None,
                "current_snapshot_hash": current.snapshot_hash,
                "added_plans": [],
                "removed_plans": [],
                "price_changes": [],
                "feature_changes": [],
                "new_releases": [],
                "summary": ["Baseline snapshot captured. Future runs will report diffs against this state."],
            },
        )

    prev_plans = {_norm_key(p.plan_name): p for p in previous.pricing_plans}
    curr_plans = {_norm_key(p.plan_name): p for p in current.pricing_plans}

    added_plans: list[dict[str, Any]] = []
    removed_plans: list[str] = []
    price_changes: list[dict[str, Any]] = []
    feature_changes: list[dict[str, Any]] = []
    summary_lines: list[str] = []

    # Added plans
    for key, curr_p in curr_plans.items():
        if key not in prev_plans:
            added_plans.append(
                {
                    "plan_name": curr_p.plan_name,
                    "monthly_price": curr_p.monthly_price,
                    "annual_price": curr_p.annual_price,
                    "currency": curr_p.currency,
                    "billing_unit": curr_p.billing_unit,
                }
            )
            summary_lines.append(
                f"New plan added: {curr_p.plan_name} ({curr_p.price_display or curr_p.monthly_price})"
            )

    # Removed plans
    for key, prev_p in prev_plans.items():
        if key not in curr_plans:
            removed_plans.append(prev_p.plan_name)
            summary_lines.append(f"Plan removed: {prev_p.plan_name}")

    # Changed plans (price, billing unit, currency, custom flag, features)
    for key, curr_p in curr_plans.items():
        prev_p = prev_plans.get(key)
        if prev_p is None:
            continue

        for field_name in ("monthly_price", "annual_price"):
            old_val = getattr(prev_p, field_name)
            new_val = getattr(curr_p, field_name)
            if old_val != new_val:
                delta: float | None = None
                pct_change: float | None = None
                if old_val is not None and new_val is not None:
                    delta = round(new_val - old_val, 2)
                    if old_val > 0:
                        pct_change = round(((new_val - old_val) / old_val) * 100.0, 2)
                price_changes.append(
                    {
                        "plan_name": curr_p.plan_name,
                        "field": field_name,
                        "old_value": old_val,
                        "new_value": new_val,
                        "delta": delta,
                        "pct_change": pct_change,
                        "currency": curr_p.currency,
                    }
                )
                pct_str = f" ({pct_change:+.1f}%)" if pct_change is not None else ""
                summary_lines.append(
                    f"{curr_p.plan_name} {field_name} changed: {old_val} -> {new_val} {curr_p.currency}{pct_str}"
                )

        if prev_p.is_custom_pricing != curr_p.is_custom_pricing:
            price_changes.append(
                {
                    "plan_name": curr_p.plan_name,
                    "field": "is_custom_pricing",
                    "old_value": prev_p.is_custom_pricing,
                    "new_value": curr_p.is_custom_pricing,
                    "delta": None,
                    "pct_change": None,
                    "currency": curr_p.currency,
                }
            )
            summary_lines.append(
                f"{curr_p.plan_name} custom pricing flag changed: {prev_p.is_custom_pricing} -> {curr_p.is_custom_pricing}"
            )

        if prev_p.currency.upper() != curr_p.currency.upper():
            price_changes.append(
                {
                    "plan_name": curr_p.plan_name,
                    "field": "currency",
                    "old_value": prev_p.currency,
                    "new_value": curr_p.currency,
                    "delta": None,
                    "pct_change": None,
                    "currency": curr_p.currency,
                }
            )
            summary_lines.append(
                f"{curr_p.plan_name} currency changed: {prev_p.currency} -> {curr_p.currency}"
            )

        # Feature diffs
        prev_feat_map = {_norm_key(f): f for f in prev_p.features if f.strip()}
        curr_feat_map = {_norm_key(f): f for f in curr_p.features if f.strip()}
        added_feats = [v for k, v in curr_feat_map.items() if k not in prev_feat_map]
        removed_feats = [v for k, v in prev_feat_map.items() if k not in curr_feat_map]
        if added_feats or removed_feats:
            feature_changes.append(
                {
                    "plan_name": curr_p.plan_name,
                    "added_features": added_feats,
                    "removed_features": removed_feats,
                }
            )
            summary_lines.append(
                f"{curr_p.plan_name} features updated (+{len(added_feats)} / -{len(removed_feats)})"
            )

    # New changelog releases
    prev_release_ids = {_release_identity(e) for e in previous.changelog_entries}
    prev_release_titles = {_norm_key(e.title) for e in previous.changelog_entries}
    new_releases: list[dict[str, Any]] = []
    for entry in current.changelog_entries:
        rid = _release_identity(entry)
        if rid not in prev_release_ids and _norm_key(entry.title) not in prev_release_titles:
            new_releases.append(entry.to_dict())
            has_ver = bool(entry.version and entry.version.lower() in entry.title.lower())
            ver_prefix = f"{entry.version} - " if (entry.version and not has_ver) else ""
            summary_lines.append(f"New release: {ver_prefix}{entry.title}")

    changes_detected = bool(
        added_plans or removed_plans or price_changes or feature_changes or new_releases
    )

    return (
        False,
        changes_detected,
        {
            "status": "changes_detected" if changes_detected else "no_changes",
            "previous_snapshot_hash": previous.snapshot_hash,
            "current_snapshot_hash": current.snapshot_hash,
            "added_plans": added_plans,
            "removed_plans": removed_plans,
            "price_changes": price_changes,
            "feature_changes": feature_changes,
            "new_releases": new_releases,
            "summary": summary_lines if summary_lines else ["No pricing or changelog changes detected."],
        },
    )
