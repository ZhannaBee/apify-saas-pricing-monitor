"""Deterministic HTML & JSON-LD pricing table parser for B2B SaaS pages ($0 LLM)."""

from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup, Tag

from src.fetcher import make_soup
from src.models import PricingPlan

CURRENCY_SYMBOLS: dict[str, str] = {
    "$": "USD",
    "US$": "USD",
    "USD": "USD",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "¥": "JPY",
    "JPY": "JPY",
    "₩": "KRW",
    "KRW": "KRW",
    "₹": "INR",
    "INR": "INR",
    "A$": "AUD",
    "AUD": "AUD",
    "C$": "CAD",
    "CAD": "CAD",
    "CHF": "CHF",
}

KNOWN_PLAN_KEYWORDS = {
    "free",
    "hobby",
    "personal",
    "individual",
    "starter",
    "basic",
    "standard",
    "core",
    "essential",
    "essentials",
    "plus",
    "pro",
    "professional",
    "creator",
    "developer",
    "startup",
    "growth",
    "team",
    "teams",
    "business",
    "company",
    "scale",
    "organization",
    "enterprise",
    "premium",
    "ultimate",
    "advanced",
    "custom",
    "max",
    "ultra",
    "lite",
    "launch",
    "build",
    "pay as you go",
    "pay-as-you-go",
}

NON_PLAN_HEADINGS = {
    "pricing",
    "plans",
    "compare plans",
    "compare features",
    "frequently asked questions",
    "faq",
    "faqs",
    "add-ons",
    "addons",
    "trusted by",
    "ready to get started",
    "contact us",
    "need help",
    "questions",
    "feature comparison",
    "plan comparison",
    "overview",
    "features",
    "security",
    "support",
    "product",
    "company",
    "resources",
    "connect",
}

NON_PLAN_PREFIXES = (
    "all ",
    "everything in ",
    "everything from ",
    "free for ",
    "includes ",
    "included in ",
    "compare ",
    "built for ",
    "ready to ",
    "how ",
    "what ",
    "why ",
    "when ",
    "where ",
    "do you ",
    "can i ",
    "are you ",
)

BADGE_SUFFIX_RE = re.compile(
    r"\s+(?:recommended|most\s+popular|popular|best\s+value|new|featured|save\s+\d+%)\s*$",
    re.IGNORECASE,
)

CTA_PATTERNS = re.compile(
    r"^(get started|start free|start for free|try for free|sign up|contact sales|"
    r"talk to sales|book a demo|request a demo|learn more|buy now|subscribe|"
    r"upgrade|choose plan|select plan|current plan|start trial|start \d+-day trial|"
    r"see all features|view all features|most popular|recommended|popular|best value)$",
    re.IGNORECASE,
)

PRICE_TOKEN_RE = re.compile(
    r"(?P<curr>US\$|A\$|C\$|\$|€|£|¥|₩|₹|USD|EUR|GBP|CAD|AUD|CHF)\s*"
    r"(?P<amount>\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)

OVERAGE_OR_DISCOUNT_RE = re.compile(
    r"\b(extra|additional|overage|add-on|addon|save|discount|off|credit|bonus)\b",
    re.IGNORECASE,
)

CUSTOM_PRICE_RE = re.compile(
    r"\b(custom(?:\s+pricing)?|contact\s+(?:sales|us)|talk\s+to\s+(?:sales|us)|"
    r"let['’]s\s+talk|get\s+a\s+quote|request\s+(?:pricing|quote)|on\s+request)\b",
    re.IGNORECASE,
)

FREE_PRICE_RE = re.compile(r"\b(free(?:\s+forever)?|\$0(?:\.00)?|€0|£0)\b", re.IGNORECASE)

ANNUAL_HINT_RE = re.compile(
    r"\b(annual|annually|yearly|per\s+year|/\s*yr\b|/\s*year\b|billed\s+(?:annually|yearly))\b",
    re.IGNORECASE,
)
MONTHLY_HINT_RE = re.compile(
    r"\b(monthly|per\s+month|/\s*mo\b|/\s*month\b|billed\s+monthly)\b",
    re.IGNORECASE,
)


def _clean_text(text: str) -> str:
    cleaned = (text or "").replace("\u2060", "").replace("\u200b", "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_plan_name(text: str) -> str:
    cleaned = _clean_text(text)
    cleaned = BADGE_SUFFIX_RE.sub("", cleaned).strip()
    return cleaned


def _parse_amount(raw: str) -> float | None:
    try:
        return round(float(raw.replace(",", "")), 2)
    except (ValueError, AttributeError):
        return None


def _detect_billing_unit(text: str, *, is_custom: bool = False, is_free: bool = False) -> str:
    low = text.lower()
    if is_custom:
        return "custom"
    if re.search(r"(?:per|/)\s*(?:user|seat|member|editor|agent|developer)", low):
        if re.search(r"(?:per|/)\s*(?:yr|year)\b", low) and not re.search(
            r"(?:per|/)\s*(?:mo|month)\b", low
        ):
            return "per_user_per_year"
        return "per_user_per_month"
    if re.search(r"%\s*\+|per\s+(?:transaction|charge|payment)", low):
        return "per_transaction"
    if re.search(r"(?:per|/)\s*(?:yr|year)\b", low) and not re.search(
        r"(?:per|/)\s*(?:mo|month)\b", low
    ):
        return "per_year"
    if re.search(r"(?:per|/)\s*(?:mo|month)\b|\bmonthly\b", low):
        return "per_month"
    if re.search(
        r"(?:per|/)\s*(?:\d[\d,]*\s*)?(?:emails?|requests?|events?|credits?|gb|tb|million|1,?000|100k|api\s+calls?)",
        low,
    ):
        return "usage_based"
    if is_free:
        return "free"
    return "per_month"


def _extract_prices_from_text(
    text: str,
) -> tuple[float | None, float | None, str, bool, str]:
    """Extract (monthly_price, annual_price, currency, is_custom, price_display) from text."""
    cleaned = _clean_text(text)
    all_matches = list(PRICE_TOKEN_RE.finditer(cleaned))

    # Filter out overage/add-on/discount tokens unless they are the only match
    primary_matches = []
    for m in all_matches:
        after_window = cleaned[m.end() : min(len(cleaned), m.end() + 40)]
        before_window = cleaned[max(0, m.start() - 25) : m.start()]
        if OVERAGE_OR_DISCOUNT_RE.search(after_window) or OVERAGE_OR_DISCOUNT_RE.search(before_window):
            continue
        primary_matches.append(m)

    matches = primary_matches or all_matches[:1]

    if matches:
        currency = CURRENCY_SYMBOLS.get(matches[0].group("curr").upper(), "USD")
        monthly_price: float | None = None
        annual_price: float | None = None
        display_parts: list[str] = []

        for m in matches[:4]:
            amt = _parse_amount(m.group("amount"))
            if amt is None:
                continue
            start = max(0, m.start() - 30)
            end = min(len(cleaned), m.end() + 45)
            window = cleaned[start:end]
            token_disp = cleaned[m.start() : min(len(cleaned), m.end() + 28)].strip()
            if token_disp not in display_parts:
                display_parts.append(token_disp)

            is_ann = bool(ANNUAL_HINT_RE.search(window))
            is_mon = bool(MONTHLY_HINT_RE.search(window))

            if is_ann:
                if annual_price is None:
                    annual_price = amt
            else:
                if monthly_price is None:
                    monthly_price = amt

        # If a single price appeared twice (e.g. responsive duplicate) where one copy sits next to "Billed yearly"
        if monthly_price is not None and annual_price == monthly_price and ANNUAL_HINT_RE.search(cleaned):
            # Keep annual_price and leave monthly_price equal if billed-monthly not distinguished
            pass
        elif monthly_price is None and annual_price == 0.0:
            monthly_price = 0.0

        return monthly_price, annual_price, currency, False, " | ".join(display_parts[:2])

    if CUSTOM_PRICE_RE.search(cleaned):
        m = CUSTOM_PRICE_RE.search(cleaned)
        return None, None, "USD", True, m.group(0) if m else "Custom"

    if FREE_PRICE_RE.search(cleaned):
        return 0.0, 0.0, "USD", False, "Free"

    return None, None, "USD", False, ""


def _parse_json_ld_pricing(soup: BeautifulSoup) -> list[PricingPlan]:
    """Extract pricing offers from JSON-LD structured data if present."""
    plans: list[PricingPlan] = []
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue

        items = payload if isinstance(payload, list) else [payload]
        for obj in items:
            if not isinstance(obj, dict):
                continue
            graph = obj.get("@graph")
            nodes = graph if isinstance(graph, list) else [obj]
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                offers = node.get("offers")
                if not offers:
                    continue
                offer_list = offers if isinstance(offers, list) else [offers]
                for offer in offer_list:
                    if not isinstance(offer, dict):
                        continue
                    offer_type = str(offer.get("@type", "")).lower()
                    if "offer" not in offer_type and "price" not in offer:
                        continue
                    name = _normalize_plan_name(str(offer.get("name") or node.get("name") or ""))
                    if not _is_plausible_plan_name(name):
                        continue
                    price_val = _parse_amount(str(offer.get("price", "")))
                    currency = str(offer.get("priceCurrency") or "USD").upper()
                    desc = _clean_text(str(offer.get("description") or ""))
                    unit = _detect_billing_unit(desc, is_free=(price_val == 0.0))
                    plans.append(
                        PricingPlan(
                            plan_name=name,
                            monthly_price=price_val if unit != "per_year" else None,
                            annual_price=price_val if unit == "per_year" else None,
                            currency=currency,
                            billing_unit=unit,
                            is_custom_pricing=price_val is None
                            and bool(CUSTOM_PRICE_RE.search(desc)),
                            price_display=f"{currency} {price_val}"
                            if price_val is not None
                            else desc[:40],
                            features=[desc] if desc and len(desc) <= 140 else [],
                        )
                    )
    return plans


def _is_plausible_plan_name(text: str) -> bool:
    cleaned = _normalize_plan_name(text)
    if not cleaned or len(cleaned) < 2 or len(cleaned) > 40:
        return False
    if cleaned.endswith("?"):
        return False
    low = cleaned.lower()
    if low in NON_PLAN_HEADINGS or CTA_PATTERNS.match(cleaned):
        return False
    if any(low.startswith(pfx) for pfx in NON_PLAN_PREFIXES):
        return False
    if PRICE_TOKEN_RE.search(cleaned):
        return False
    if len(cleaned.split()) > 4:
        return False
    return True


def _is_known_plan_name(text: str) -> bool:
    low = _normalize_plan_name(text).lower()
    if low in KNOWN_PLAN_KEYWORDS:
        return True
    tokens = set(re.findall(r"[a-z]+", low))
    return bool(tokens & KNOWN_PLAN_KEYWORDS) and len(low.split()) <= 2


def _extract_features_from_container(container: Tag, plan_name: str) -> list[str]:
    features: list[str] = []
    seen: set[str] = set()

    for li in container.find_all("li"):
        feat = _clean_text(li.get_text(" ", strip=True))
        if not feat or len(feat) < 3 or len(feat) > 160:
            continue
        if CTA_PATTERNS.match(feat) or feat.lower() == plan_name.lower():
            continue
        key = feat.lower()
        if key not in seen:
            seen.add(key)
            features.append(feat)
        if len(features) >= 15:
            break

    return features


def _find_card_heading(container: Tag) -> str | None:
    """Identify the primary plan title inside a candidate pricing card."""
    for tag_name in ("h2", "h3", "h4", "h1"):
        for h in container.find_all(tag_name):
            txt = _normalize_plan_name(h.get_text(" ", strip=True))
            if _is_plausible_plan_name(txt):
                return txt
    for elem in container.find_all(["strong", "b", "span", "p", "div"], limit=8):
        if elem.find(["ul", "table", "h1", "h2", "h3", "h4"]):
            continue
        txt = _normalize_plan_name(elem.get_text(" ", strip=True))
        if _is_known_plan_name(txt) and _is_plausible_plan_name(txt):
            return txt
    return None


def _parse_pricing_cards(soup: BeautifulSoup) -> list[PricingPlan]:
    """Heuristic extraction of SaaS pricing cards from semantic HTML containers."""
    # Remove noisy chrome and declarative shadow DOM templates (<template>)
    for noisy in soup.find_all(
        ["script", "style", "noscript", "svg", "nav", "footer", "header", "template"]
    ):
        noisy.decompose()

    candidates: list[tuple[int, Tag, str]] = []
    for tag in soup.find_all(["article", "section", "div", "li"]):
        text = _clean_text(tag.get_text(" ", strip=True))
        if len(text) < 15 or len(text) > 2600:
            continue

        has_price = bool(PRICE_TOKEN_RE.search(text))
        has_custom = bool(CUSTOM_PRICE_RE.search(text))
        has_free = bool(FREE_PRICE_RE.search(text))
        if not (has_price or has_custom or has_free):
            continue

        # Reject containers holding multiple distinct known tier headings
        sub_headings = [
            _normalize_plan_name(h.get_text(" ", strip=True))
            for h in tag.find_all(["h2", "h3", "h4"])
            if _is_known_plan_name(h.get_text(" ", strip=True))
        ]
        if len(set(h.lower() for h in sub_headings if h)) > 1:
            continue

        plan_name = _find_card_heading(tag)
        if not plan_name:
            continue

        has_list = bool(tag.find("li"))
        has_billing_cue = bool(
            MONTHLY_HINT_RE.search(text)
            or ANNUAL_HINT_RE.search(text)
            or re.search(r"per\s+(?:user|seat|member|month|year)", text, re.I)
        )
        if not (_is_known_plan_name(plan_name) or (has_price and has_list and has_billing_cue)):
            continue

        candidates.append((len(text), tag, plan_name))

    selected_tags: list[Tag] = []
    best_by_name: dict[str, tuple[int, PricingPlan, Tag]] = {}

    for text_len, tag, plan_name in sorted(candidates, key=lambda x: x[0]):
        wrapped = [t for t in selected_tags if t in tag.descendants]
        if len(wrapped) >= 2:
            continue

        # Extract price zone excluding <ul>/<ol>/<table> feature lists
        non_list_texts: list[str] = []
        for elem in tag.find_all(string=True):
            if elem.find_parent(["ul", "ol", "table"]):
                continue
            s = _clean_text(str(elem))
            if s:
                non_list_texts.append(s)
        price_zone = " ".join(non_list_texts)
        if not price_zone:
            price_zone = _clean_text(tag.get_text(" ", strip=True))

        monthly, annual, currency, is_custom, price_display = _extract_prices_from_text(price_zone)
        if monthly is None and annual is None and not is_custom:
            if plan_name.lower() == "free":
                monthly, annual, price_display = 0.0, 0.0, "Free"
            else:
                continue

        features = _extract_features_from_container(tag, plan_name)
        billing_unit = _detect_billing_unit(
            price_zone,
            is_custom=is_custom,
            is_free=(monthly == 0.0 and not is_custom),
        )

        score = 0
        if _is_known_plan_name(plan_name):
            score += 40
        if monthly is not None or annual is not None:
            score += 30
        elif is_custom:
            score += 20
        score += min(len(features), 10) * 5
        if text_len < 1500:
            score += 10

        plan = PricingPlan(
            plan_name=plan_name,
            monthly_price=monthly,
            annual_price=annual,
            currency=currency,
            billing_unit=billing_unit,
            is_custom_pricing=is_custom,
            price_display=price_display,
            features=features,
        )

        key = plan_name.lower()
        prev = best_by_name.get(key)
        if prev is None or score > prev[0]:
            best_by_name[key] = (score, plan, tag)
            if tag not in selected_tags:
                selected_tags.append(tag)

    ordered: list[PricingPlan] = []
    seen_order: set[str] = set()
    for _, _, plan_name in candidates:
        key = plan_name.lower()
        if key in best_by_name and key not in seen_order:
            seen_order.add(key)
            ordered.append(best_by_name[key][1])

    # If multiple rich plans (with features) exist, drop zero-feature non-known noise items
    rich_count = sum(1 for p in ordered if len(p.features) >= 2)
    if rich_count >= 2:
        ordered = [p for p in ordered if len(p.features) >= 1 or _is_known_plan_name(p.plan_name)]

    return ordered


def _parse_pricing_tables(soup: BeautifulSoup) -> list[PricingPlan]:
    """Fallback parser for HTML <table> pricing comparison matrices."""
    plans: list[PricingPlan] = []
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        header_cells = rows[0].find_all(["th", "td"])
        if len(header_cells) < 2:
            continue

        col_plans: dict[int, PricingPlan] = {}
        for idx, cell in enumerate(header_cells):
            cell_text = _clean_text(cell.get_text(" ", strip=True))
            if not cell_text:
                continue
            heading = cell.find(["h2", "h3", "h4", "strong", "b"])
            raw_name = (
                _clean_text(heading.get_text(" ", strip=True))
                if heading
                else cell_text.split(" ")[0]
            )
            name = _normalize_plan_name(raw_name)
            if not _is_plausible_plan_name(name):
                continue
            if not (
                _is_known_plan_name(name)
                or PRICE_TOKEN_RE.search(cell_text)
                or CUSTOM_PRICE_RE.search(cell_text)
            ):
                continue

            monthly, annual, currency, is_custom, display = _extract_prices_from_text(cell_text)
            if monthly is None and annual is None and not is_custom and len(rows) > 1:
                row2_cells = rows[1].find_all(["th", "td"])
                if idx < len(row2_cells):
                    row2_txt = _clean_text(row2_cells[idx].get_text(" ", strip=True))
                    monthly, annual, currency, is_custom, display = _extract_prices_from_text(
                        row2_txt
                    )

            if monthly is None and annual is None and not is_custom:
                if name.lower() == "free":
                    monthly, annual, display = 0.0, 0.0, "Free"
                else:
                    continue

            unit = _detect_billing_unit(cell_text, is_custom=is_custom, is_free=(monthly == 0.0))
            col_plans[idx] = PricingPlan(
                plan_name=name,
                monthly_price=monthly,
                annual_price=annual,
                currency=currency,
                billing_unit=unit,
                is_custom_pricing=is_custom,
                price_display=display,
                features=[],
            )

        if len(col_plans) < 2:
            continue

        for row in rows[1:]:
            cells = row.find_all(["th", "td"])
            if len(cells) < 2:
                continue
            feat_label = _clean_text(cells[0].get_text(" ", strip=True))
            if not feat_label or len(feat_label) > 120 or feat_label.lower() in (
                "price",
                "pricing",
                "cost",
            ):
                continue
            for idx, plan in col_plans.items():
                if idx >= len(cells) or len(plan.features) >= 15:
                    continue
                val = _clean_text(cells[idx].get_text(" ", strip=True))
                if val in ("✓", "✔", "Yes", "yes", "Included", "●") or cells[idx].find("svg"):
                    plan.features.append(feat_label)
                elif val and val not in ("-", "—", "×", "✗", "No", "no", "N/A"):
                    if not PRICE_TOKEN_RE.search(val):
                        plan.features.append(f"{feat_label}: {val}")

        plans.extend(col_plans.values())
        if len(plans) >= 2:
            break

    return plans


def parse_pricing_html(html: str) -> list[PricingPlan]:
    """Parse structured SaaS pricing plans from HTML deterministically."""
    if not html or not html.strip():
        return []

    soup_ld = make_soup(html)
    ld_plans = _parse_json_ld_pricing(soup_ld)

    soup_cards = make_soup(html)
    card_plans = _parse_pricing_cards(soup_cards)

    if len(card_plans) >= 2:
        return card_plans

    soup_table = make_soup(html)
    table_plans = _parse_pricing_tables(soup_table)
    if len(table_plans) >= len(card_plans) and len(table_plans) >= 2:
        return table_plans

    if len(ld_plans) >= len(card_plans) and ld_plans:
        return ld_plans

    return card_plans or table_plans or ld_plans
