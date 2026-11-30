"""Unit tests for deterministic SaaS pricing parser."""

from src.pricing_parser import parse_pricing_html

SAMPLE_SAAS_PRICING_HTML = """
<!doctype html>
<html>
<head><title>AcmeCloud Pricing</title></head>
<body>
  <nav><a href="/pricing">Pricing</a><a href="/changelog">Changelog</a></nav>
  <main>
    <h1>Simple, transparent pricing</h1>
    <section class="pricing-grid">
      <div class="pricing-card">
        <h3>Free</h3>
        <div class="price">$0 <span>/ month</span></div>
        <p>For side projects and evaluation.</p>
        <ul>
          <li>Up to 3 team members</li>
          <li>1,000 API calls per month</li>
          <li>Community forum support</li>
        </ul>
        <a href="/signup">Get started</a>
      </div>

      <div class="pricing-card featured">
        <h3>Pro</h3>
        <div class="price">
          <span>$25 / user / month billed monthly</span>
          <span>$20 / user / month billed annually</span>
        </div>
        <ul>
          <li>Unlimited projects</li>
          <li>Role-based access control</li>
          <li>Priority email support</li>
        </ul>
        <a href="/signup?plan=pro">Start free trial</a>
      </div>

      <div class="pricing-card">
        <h3>Enterprise</h3>
        <div class="price">Custom pricing</div>
        <p>Contact sales for volume discounts.</p>
        <ul>
          <li>SAML SSO &amp; SCIM provisioning</li>
          <li>Dedicated VPC deployment</li>
          <li>99.99% uptime SLA</li>
        </ul>
        <a href="/contact">Contact sales</a>
      </div>
    </section>

    <section class="faq">
      <h2>Frequently Asked Questions</h2>
      <p>Can I cancel anytime? Yes.</p>
    </section>
  </main>
  <footer>© 2026 AcmeCloud Inc.</footer>
</body>
</html>
"""

SAMPLE_TABLE_PRICING_HTML = """
<html><body>
  <table>
    <thead>
      <tr>
        <th>Feature</th>
        <th><h3>Starter</h3> €19 / month</th>
        <th><h3>Growth</h3> €79 / month</th>
      </tr>
    </thead>
    <tbody>
      <tr><td>Team seats</td><td>5 seats</td><td>25 seats</td></tr>
      <tr><td>Webhooks</td><td>✓</td><td>✓</td></tr>
      <tr><td>SSO</td><td>—</td><td>Yes</td></tr>
    </tbody>
  </table>
</body></html>
"""

SAMPLE_JSON_LD_HTML = """
<html>
<head>
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    "name": "WidgetCRM",
    "offers": [
      {
        "@type": "Offer",
        "name": "Basic",
        "price": "15",
        "priceCurrency": "USD",
        "description": "Per user per month"
      },
      {
        "@type": "Offer",
        "name": "Scale",
        "price": "49",
        "priceCurrency": "USD",
        "description": "Per user per month with analytics"
      }
    ]
  }
  </script>
</head>
<body><p>Minimal shell</p></body>
</html>
"""


def test_parse_standard_saas_pricing_cards() -> None:
    plans = parse_pricing_html(SAMPLE_SAAS_PRICING_HTML)
    by_name = {p.plan_name.lower(): p for p in plans}

    assert set(by_name.keys()) == {"free", "pro", "enterprise"}

    free = by_name["free"]
    assert free.monthly_price == 0.0
    assert free.currency == "USD"
    assert "Up to 3 team members" in free.features
    assert "Get started" not in free.features

    pro = by_name["pro"]
    assert pro.monthly_price == 25.0
    assert pro.annual_price == 20.0
    assert pro.currency == "USD"
    assert pro.billing_unit == "per_user_per_month"
    assert "Unlimited projects" in pro.features
    assert "Role-based access control" in pro.features

    ent = by_name["enterprise"]
    assert ent.is_custom_pricing is True
    assert ent.monthly_price is None
    assert ent.billing_unit == "custom"
    assert "99.99% uptime SLA" in ent.features


def test_parse_pricing_table_fallback_with_euro() -> None:
    plans = parse_pricing_html(SAMPLE_TABLE_PRICING_HTML)
    by_name = {p.plan_name.lower(): p for p in plans}

    assert "starter" in by_name
    assert "growth" in by_name
    assert by_name["starter"].monthly_price == 19.0
    assert by_name["starter"].currency == "EUR"
    assert "Webhooks" in by_name["starter"].features
    assert "SSO" not in by_name["starter"].features
    assert "SSO" in by_name["growth"].features
    assert by_name["growth"].monthly_price == 79.0


def test_parse_json_ld_pricing_fallback() -> None:
    plans = parse_pricing_html(SAMPLE_JSON_LD_HTML)
    assert len(plans) == 2
    assert plans[0].plan_name == "Basic"
    assert plans[0].monthly_price == 15.0
    assert plans[0].billing_unit == "per_user_per_month"
    assert plans[1].plan_name == "Scale"
    assert plans[1].monthly_price == 49.0


def test_pricing_parser_handles_shadow_dom_badges_overages_and_faq_noise() -> None:
    html = """
    <html><body>
      <div class="pricing">
        <div class="card">
          <h3>Pro <span>Recommended</span></h3>
          <div class="price">
            <template shadowrootmode="open"><style>:host{display:block}</style><span>$</span><span>2</span><span>0</span></template>
            <span>$20 / month</span>
            <p>$0.90 per 1,000 extra emails</p>
          </div>
          <ul>
            <li>50,000 emails / mo</li>
            <li>Dedicated support</li>
          </ul>
        </div>
        <div class="card">
          <h3>Scale <span>Most Popular</span></h3>
          <div class="price">$90 / month</div>
          <ul>
            <li>100,000 emails / mo</li>
            <li>SSO included</li>
          </ul>
        </div>
        <div class="faq">
          <h3>How are inboxes priced?</h3>
          <p>Inboxes cost $1 per inbox.</p>
        </div>
        <div class="note">
          <h3>All Free features</h3>
          <p>Included free forever.</p>
        </div>
      </div>
    </body></html>
    """
    plans = parse_pricing_html(html)
    names = [p.plan_name for p in plans]
    assert names == ["Pro", "Scale"]
    assert plans[0].monthly_price == 20.0
    assert plans[0].annual_price is None  # $0.90 overage must NOT be mistaken for annual price
    assert plans[1].monthly_price == 90.0

