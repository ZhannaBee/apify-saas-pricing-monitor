"""Structured data models for B2B SaaS pricing, changelog, snapshots, and diffs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class PricingPlan:
    """Normalized representation of a single SaaS pricing tier."""

    plan_name: str
    monthly_price: float | None = None
    annual_price: float | None = None
    currency: str = "USD"
    billing_unit: str = "per_month"
    is_custom_pricing: bool = False
    price_display: str = ""
    features: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PricingPlan:
        return cls(
            plan_name=str(data.get("plan_name", "")),
            monthly_price=data.get("monthly_price"),
            annual_price=data.get("annual_price"),
            currency=str(data.get("currency", "USD")),
            billing_unit=str(data.get("billing_unit", "per_month")),
            is_custom_pricing=bool(data.get("is_custom_pricing", False)),
            price_display=str(data.get("price_display", "")),
            features=list(data.get("features") or []),
        )


@dataclass(slots=True)
class ChangelogEntry:
    """Normalized representation of a single changelog or release entry."""

    title: str
    date: str | None = None
    version: str | None = None
    summary: str = ""
    url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChangelogEntry:
        return cls(
            title=str(data.get("title", "")),
            date=data.get("date"),
            version=data.get("version"),
            summary=str(data.get("summary", "")),
            url=data.get("url"),
        )


@dataclass(slots=True)
class CompanySnapshot:
    """Persistent state snapshot stored per competitor domain."""

    domain: str
    pricing_url: str | None
    changelog_url: str | None
    pricing_plans: list[PricingPlan] = field(default_factory=list)
    changelog_entries: list[ChangelogEntry] = field(default_factory=list)
    snapshot_hash: str = ""
    captured_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "pricing_url": self.pricing_url,
            "changelog_url": self.changelog_url,
            "pricing_plans": [p.to_dict() for p in self.pricing_plans],
            "changelog_entries": [e.to_dict() for e in self.changelog_entries],
            "snapshot_hash": self.snapshot_hash,
            "captured_at": self.captured_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CompanySnapshot:
        return cls(
            domain=str(data.get("domain", "")),
            pricing_url=data.get("pricing_url"),
            changelog_url=data.get("changelog_url"),
            pricing_plans=[PricingPlan.from_dict(p) for p in data.get("pricing_plans", [])],
            changelog_entries=[
                ChangelogEntry.from_dict(e) for e in data.get("changelog_entries", [])
            ],
            snapshot_hash=str(data.get("snapshot_hash", "")),
            captured_at=str(data.get("captured_at", "")),
        )


@dataclass(slots=True)
class TargetSpec:
    """Parsed user target grouping optional explicit pricing/changelog URLs under one domain."""

    domain: str
    base_url: str
    explicit_pricing_url: str | None = None
    explicit_changelog_url: str | None = None
