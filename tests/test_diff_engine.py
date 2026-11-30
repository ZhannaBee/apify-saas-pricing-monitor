"""Unit tests for snapshot hashing, Run 1 vs Run 2 delta diffs, and state stores."""

from pathlib import Path

import pytest

from src.diff_engine import compute_delta_diff, compute_snapshot_hash
from src.models import ChangelogEntry, CompanySnapshot, PricingPlan
from src.state_store import ApifyKVSnapshotStore, LocalJsonSnapshotStore


def _make_snapshot_v1() -> CompanySnapshot:
    plans = [
        PricingPlan(
            plan_name="Free",
            monthly_price=0.0,
            annual_price=0.0,
            currency="USD",
            billing_unit="free",
            features=["3 users", "Community support"],
        ),
        PricingPlan(
            plan_name="Pro",
            monthly_price=20.0,
            annual_price=16.0,
            currency="USD",
            billing_unit="per_user_per_month",
            features=["Unlimited projects", "Email support"],
        ),
    ]
    releases = [
        ChangelogEntry(
            title="v2.0.0 - Launch Dashboard",
            date="2026-11-01",
            version="v2.0.0",
            summary="Redesigned analytics dashboard.",
        )
    ]
    return CompanySnapshot(
        domain="acme.io",
        pricing_url="https://acme.io/pricing",
        changelog_url="https://acme.io/changelog",
        pricing_plans=plans,
        changelog_entries=releases,
        snapshot_hash=compute_snapshot_hash(plans, releases),
        captured_at="2026-11-01T00:00:00Z",
    )


def _make_snapshot_v2() -> CompanySnapshot:
    plans = [
        PricingPlan(
            plan_name="Free",
            monthly_price=0.0,
            annual_price=0.0,
            currency="USD",
            billing_unit="free",
            features=["3 users", "Community support"],
        ),
        PricingPlan(
            plan_name="Pro",
            monthly_price=29.0,  # +$9 (+45%)
            annual_price=24.0,  # +$8 (+50%)
            currency="USD",
            billing_unit="per_user_per_month",
            features=["Unlimited projects", "Email support", "SAML SSO"],
        ),
        PricingPlan(
            plan_name="Enterprise",
            monthly_price=None,
            annual_price=None,
            currency="USD",
            billing_unit="custom",
            is_custom_pricing=True,
            price_display="Custom",
            features=["Dedicated VPC"],
        ),
    ]
    releases = [
        ChangelogEntry(
            title="v2.1.0 - AI Issue Triage",
            date="2026-11-20",
            version="v2.1.0",
            summary="Automated routing of inbound bug reports.",
        ),
        ChangelogEntry(
            title="v2.0.0 - Launch Dashboard",
            date="2026-11-01",
            version="v2.0.0",
            summary="Redesigned analytics dashboard.",
        ),
    ]
    return CompanySnapshot(
        domain="acme.io",
        pricing_url="https://acme.io/pricing",
        changelog_url="https://acme.io/changelog",
        pricing_plans=plans,
        changelog_entries=releases,
        snapshot_hash=compute_snapshot_hash(plans, releases),
        captured_at="2026-11-20T00:00:00Z",
    )


def test_run1_baseline_and_run2_identical_no_changes() -> None:
    snap1 = _make_snapshot_v1()
    is_first, changed, diff1 = compute_delta_diff(None, snap1)
    assert is_first is True
    assert changed is False
    assert diff1["status"] == "baseline_created"

    # Identical second run
    snap1_again = _make_snapshot_v1()
    is_first2, changed2, diff2 = compute_delta_diff(snap1, snap1_again)
    assert is_first2 is False
    assert changed2 is False
    assert diff2["status"] == "no_changes"
    assert diff2["previous_snapshot_hash"] == diff2["current_snapshot_hash"]


def test_run1_vs_run2_detects_price_plan_feature_and_release_diffs() -> None:
    snap1 = _make_snapshot_v1()
    snap2 = _make_snapshot_v2()

    is_first, changed, diff = compute_delta_diff(snap1, snap2)
    assert is_first is False
    assert changed is True
    assert diff["status"] == "changes_detected"
    assert snap1.snapshot_hash != snap2.snapshot_hash

    # Price changes
    price_fields = {(c["plan_name"], c["field"]): c for c in diff["price_changes"]}
    assert ("Pro", "monthly_price") in price_fields
    assert price_fields[("Pro", "monthly_price")]["old_value"] == 20.0
    assert price_fields[("Pro", "monthly_price")]["new_value"] == 29.0
    assert price_fields[("Pro", "monthly_price")]["delta"] == 9.0
    assert price_fields[("Pro", "monthly_price")]["pct_change"] == 45.0
    assert price_fields[("Pro", "annual_price")]["delta"] == 8.0

    # Added plan
    assert len(diff["added_plans"]) == 1
    assert diff["added_plans"][0]["plan_name"] == "Enterprise"

    # Feature diff
    assert len(diff["feature_changes"]) == 1
    assert diff["feature_changes"][0]["added_features"] == ["SAML SSO"]

    # New release
    assert len(diff["new_releases"]) == 1
    assert diff["new_releases"][0]["version"] == "v2.1.0"


@pytest.mark.asyncio
async def test_local_json_and_apify_kv_snapshot_stores(tmp_path: Path) -> None:
    snap1 = _make_snapshot_v1()

    # Local JSON fallback store
    local_store = LocalJsonSnapshotStore(tmp_path / "state.json")
    assert await local_store.get_snapshot("acme.io") is None
    await local_store.save_snapshot(snap1)
    loaded = await local_store.get_snapshot("acme.io")
    assert loaded is not None
    assert loaded.snapshot_hash == snap1.snapshot_hash
    assert len(loaded.pricing_plans) == 2

    # Apify KV store adapter
    class FakeKV:
        def __init__(self) -> None:
            self.data: dict = {}

        async def get_value(self, key: str):
            return self.data.get(key)

        async def set_value(self, key: str, value: dict) -> None:
            self.data[key] = value

    kv_store = ApifyKVSnapshotStore(FakeKV())
    await kv_store.save_snapshot(snap1)
    loaded_kv = await kv_store.get_snapshot("acme.io")
    assert loaded_kv is not None
    assert loaded_kv.snapshot_hash == snap1.snapshot_hash
