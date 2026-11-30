"""End-to-end Actor tests: PPE Actor.charge() counts, Run 1 vs Run 2 diffs, and schemas."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from src.fetcher import SafeHttpFetcher
from src.main import PPE_EVENT_COMPANY_MONITORED, run_monitor
from src.state_store import LocalJsonSnapshotStore


@dataclass
class FakeChargeResult:
    charged_count: int = 1
    event_charge_limit_reached: bool = False


class FakeActor:
    """In-memory test double for Apify Actor verifying PPE charges and dataset pushes."""

    def __init__(self, *, max_charges: int | None = None) -> None:
        self.charge_calls: list[tuple[str, int]] = []
        self.pushed_items: list[dict[str, Any]] = []
        self.max_charges = max_charges

    def is_at_home(self) -> bool:
        return False

    async def charge(self, event_name: str, *, count: int = 1) -> FakeChargeResult:
        self.charge_calls.append((event_name, count))
        limit_hit = self.max_charges is not None and len(self.charge_calls) >= self.max_charges
        return FakeChargeResult(charged_count=count, event_charge_limit_reached=limit_hit)

    async def push_data(self, data: dict[str, Any]) -> None:
        self.pushed_items.append(data)


async def _public_resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def _build_mock_pages(pro_price: int, include_new_release: bool) -> dict[str, str]:
    new_article = (
        """
        <article>
          <time datetime="2026-11-25">Nov 25, 2026</time>
          <h2>v3.1.0 - Automated Billing Alerts</h2>
          <p>Receive instant webhooks when usage exceeds configured thresholds.</p>
        </article>
        """
        if include_new_release
        else ""
    )
    return {
        "https://alpha.example": "<html><body><a href='/pricing'>Pricing</a><a href='/changelog'>Changelog</a></body></html>",
        "https://alpha.example/pricing": f"""
        <html><body>
          <div class="card"><h3>Free</h3><p>$0 / month</p><ul><li>1 seat</li></ul></div>
          <div class="card"><h3>Pro</h3><p>${pro_price} / user / month</p><ul><li>Unlimited seats</li></ul></div>
        </body></html>
        """,
        "https://alpha.example/changelog": f"""
        <html><body>
          {new_article}
          <article>
            <time datetime="2026-11-01">Nov 1, 2026</time>
            <h2>v3.0.0 - Initial GA</h2>
            <p>General availability release.</p>
          </article>
        </body></html>
        """,
        "https://beta.example": "<html><body><a href='/pricing'>Pricing</a></body></html>",
        "https://beta.example/pricing": """
        <html><body>
          <div class="card"><h3>Starter</h3><p>$15 / month</p><ul><li>10k events</li></ul></div>
          <div class="card"><h3>Scale</h3><p>$99 / month</p><ul><li>1M events</li></ul></div>
        </body></html>
        """,
    }


def _make_fetcher_factory(pages: dict[str, str]):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url).rstrip("/")
        if url in pages:
            return httpx.Response(200, text=pages[url], headers={"content-type": "text/html"})
        return httpx.Response(404, text="Not Found")

    def factory(timeout: float) -> SafeHttpFetcher:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return SafeHttpFetcher(timeout_seconds=timeout, resolver=_public_resolver, client=client)

    return factory


@pytest.mark.asyncio
async def test_ppe_charge_count_excludes_ssrf_and_detects_run2_diff(tmp_path: Path) -> None:
    state_file = tmp_path / "snapshots.json"

    # --- RUN 1 (baseline): 2 valid SaaS domains + 1 SSRF-blocked internal IP ---
    actor_run1 = FakeActor()
    pages_v1 = _build_mock_pages(pro_price=20, include_new_release=False)
    summary1 = await run_monitor(
        {
            "targets": ["alpha.example", "beta.example", "http://127.0.0.1/pricing"],
            "localStatePath": str(state_file),
            "maxConcurrency": 3,
        },
        actor=actor_run1,
        fetcher_factory=_make_fetcher_factory(pages_v1),
        store=LocalJsonSnapshotStore(state_file),
    )

    # Actor.charge() must be called EXACTLY twice (only for valid monitored companies, never for SSRF-blocked)
    assert summary1["monitored_count"] == 2
    assert summary1["charged_events"] == 2
    assert actor_run1.charge_calls == [
        (PPE_EVENT_COMPANY_MONITORED, 1),
        (PPE_EVENT_COMPANY_MONITORED, 1),
    ]
    by_dom1 = {r["domain"]: r for r in actor_run1.pushed_items}
    assert by_dom1["alpha.example"]["is_first_run"] is True
    assert by_dom1["alpha.example"]["changes_detected"] is False
    assert by_dom1["127.0.0.1"]["status"] == "ssrf_blocked"

    # --- RUN 2 (alpha raises Pro price $20 -> $30 and ships v3.1.0; beta unchanged) ---
    actor_run2 = FakeActor()
    pages_v2 = _build_mock_pages(pro_price=30, include_new_release=True)
    summary2 = await run_monitor(
        {
            "targets": ["alpha.example", "beta.example"],
            "onlyPushChanges": True,
            "localStatePath": str(state_file),
            "maxConcurrency": 2,
        },
        actor=actor_run2,
        fetcher_factory=_make_fetcher_factory(pages_v2),
        store=LocalJsonSnapshotStore(state_file),
    )

    assert summary2["monitored_count"] == 2
    assert summary2["charged_events"] == 2
    assert summary2["changes_detected_count"] == 1
    assert len(actor_run2.charge_calls) == 2

    # Because onlyPushChanges=True, only alpha.example should be pushed to dataset
    assert len(actor_run2.pushed_items) == 1
    alpha_rec = actor_run2.pushed_items[0]
    assert alpha_rec["domain"] == "alpha.example"
    assert alpha_rec["changes_detected"] is True
    assert alpha_rec["diff"]["price_changes"][0]["old_value"] == 20.0
    assert alpha_rec["diff"]["price_changes"][0]["new_value"] == 30.0
    assert alpha_rec["diff"]["price_changes"][0]["pct_change"] == 50.0
    assert alpha_rec["diff"]["new_releases"][0]["version"] == "v3.1.0"


@pytest.mark.asyncio
async def test_ppe_respects_user_spending_limit(tmp_path: Path) -> None:
    actor = FakeActor(max_charges=1)
    pages = _build_mock_pages(pro_price=20, include_new_release=False)
    summary = await run_monitor(
        {
            "targets": ["alpha.example", "beta.example"],
            "maxConcurrency": 1,  # Sequential so limit stops second target cleanly
        },
        actor=actor,
        fetcher_factory=_make_fetcher_factory(pages),
        store=LocalJsonSnapshotStore(tmp_path / "limit.json"),
    )

    assert summary["limit_reached"] is True
    assert summary["charged_events"] == 1
    assert len(actor.charge_calls) == 1


def test_apify_actor_config_schemas_valid() -> None:
    root = Path(__file__).resolve().parent.parent
    actor_json = json.loads((root / ".actor" / "actor.json").read_text(encoding="utf-8"))
    input_schema = json.loads((root / ".actor" / "input_schema.json").read_text(encoding="utf-8"))
    output_schema = json.loads((root / ".actor" / "output_schema.json").read_text(encoding="utf-8"))
    ppe_json = json.loads((root / ".actor" / "pay_per_event.json").read_text(encoding="utf-8"))
    dataset_schema = json.loads((root / ".actor" / "dataset_schema.json").read_text(encoding="utf-8"))

    assert actor_json["actorSpecification"] == 1
    assert actor_json["input"] == "./input_schema.json"
    assert actor_json["output"] == "./output_schema.json"
    assert actor_json["storages"]["dataset"] == "./dataset_schema.json"

    assert input_schema["schemaVersion"] == 1
    assert "targets" in input_schema["properties"]

    assert output_schema["actorOutputSchemaVersion"] == 1
    assert set(output_schema.keys()) <= {
        "$schema",
        "actorOutputSchemaVersion",
        "title",
        "description",
        "properties",
    }
    assert "monitoringResults" in output_schema["properties"]
    for prop in output_schema["properties"].values():
        assert set(prop.keys()) <= {"title", "type", "description", "template"}
        assert prop["type"] == "string"
        assert "template" in prop
    assert (
        output_schema["properties"]["monitoringResults"]["template"]
        == "{{links.apiDefaultDatasetUrl}}/items"
    )
    assert "overviewTable" in output_schema["properties"]
    assert (
        output_schema["properties"]["overviewTable"]["template"]
        == "{{links.apiDefaultDatasetUrl}}/items?view=overview"
    )

    assert PPE_EVENT_COMPANY_MONITORED in ppe_json
    assert ppe_json[PPE_EVENT_COMPANY_MONITORED]["eventPriceUsd"] > 0

    assert dataset_schema["actorSpecification"] == 1
    assert dataset_schema["fields"]["type"] == "object"
    assert "domain" in dataset_schema["fields"]["properties"]
    assert "changes_detected" in dataset_schema["fields"]["properties"]
    assert "overview" in dataset_schema["views"]
