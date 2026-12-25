"""API tests for GET /api/withdrawal."""


def test_defaults_used_when_no_query_params(client):
    r = client.get("/api/withdrawal")
    assert r.status_code == 200
    data = r.get_json()
    assert data["assumptions"]["annual_rate_pct"] == 4.0
    assert data["assumptions"]["expected_return_pct"] == 6.0
    assert data["assumptions"]["inflation_pct"] == 3.0
    assert data["assumptions"]["years"] == 30
    assert data["starting_balance"] == 0.0


def test_starting_balance_matches_holdings_total(client, insert_holding):
    insert_holding(owner="Bill", account_type="IRA", current_value=100_000)
    insert_holding(owner="Akiko", account_type="Roth IRA", current_value=50_000)

    r = client.get("/api/withdrawal")
    assert r.get_json()["starting_balance"] == 150_000.0


def test_query_params_override_defaults(client, insert_holding):
    insert_holding(owner="Bill", account_type="IRA", current_value=200_000)
    r = client.get("/api/withdrawal?rate=5&return_rate=7&inflation_rate=2&years=10")
    data = r.get_json()
    assert data["assumptions"] == {
        "annual_rate_pct": 5.0,
        "expected_return_pct": 7.0,
        "inflation_pct": 2.0,
        "years": 10,
        "ordinary_tax_pct": 22.0,
        "gains_tax_pct": 15.0,
    }
    assert len(data["rows"]) == 10


def test_persisted_assumptions_used_as_defaults(client, insert_holding):
    insert_holding(owner="Bill", account_type="IRA", current_value=100_000)
    client.put("/api/settings", json={"withdrawal_rate": 3.5, "withdrawal_years": 20})

    r = client.get("/api/withdrawal")
    data = r.get_json()
    assert data["assumptions"]["annual_rate_pct"] == 3.5
    assert data["assumptions"]["years"] == 20


def test_invalid_rate_rejected(client):
    r = client.get("/api/withdrawal?rate=abc")
    assert r.status_code == 400


def test_invalid_years_rejected(client):
    r = client.get("/api/withdrawal?years=0")
    assert r.status_code == 400


def test_taxable_withdrawal_uses_gains_rate(client, insert_holding):
    insert_holding(owner="Bill", account_type="Broker", current_value=100_000)
    client.put("/api/settings", json={
        "withdrawal_rate": 4,
        "withdrawal_return_rate": 0,
        "withdrawal_inflation_rate": 0,
        "withdrawal_years": 1,
        "tax_rate_ordinary": 22,
        "tax_rate_gains": 10,
    })
    row = client.get("/api/withdrawal").get_json()["rows"][0]
    assert row["withdrawal"] == 4_000
    assert row["tax"] == 400
    assert row["spendable"] == 3_600
    assert row["rmd"] == 0


def test_income_uses_saved_social_security_when_no_birthdate(client):
    client.put("/api/settings", json={
        "ss_annual_bill": 15000,
        "ss_annual_akiko": 0,
        "ss_start_age_bill": 67,
        "tax_rate_ordinary": 10,
    })
    data = client.get("/api/withdrawal?years=1&inflation_rate=0&return_rate=0&rate=0").get_json()
    row = data["income"]["rows"][0]
    assert row["social_security"] == 15_000
    assert row["rmd"] == 0
    assert row["federal_tax"] == 1_275
    assert row["net"] == 13_725
    assert data["income"]["assumptions"]["ss_taxable_fraction"] == 0.85


def test_income_query_params_override_saved_benefits(client):
    client.put("/api/settings", json={"ss_annual_bill": 15000})
    row = client.get(
        "/api/withdrawal?years=1&inflation_rate=0&ordinary_tax=20&ss_bill=10000&ss_akiko=0"
    ).get_json()["income"]["rows"][0]
    assert row["social_security"] == 10_000
    assert row["federal_tax"] == 1_700
    assert row["net"] == 8_300


def test_income_waits_for_claiming_age_when_birthdate_is_set(client):
    from datetime import date

    from portfolio.timezone_util import today_iso

    born = date(date.fromisoformat(today_iso()).year - 40, 1, 1)
    client.put("/api/settings", json={
        "birthdate_bill": born.isoformat(),
        "ss_annual_bill": 20000,
    })
    row = client.get(
        "/api/withdrawal?years=1&inflation_rate=0&ss_bill=20000&ss_start_bill=67"
    ).get_json()["income"]["rows"][0]
    assert row["social_security"] == 0
    assert row["net"] == 0


def test_invalid_social_security_rejected(client):
    assert client.get("/api/withdrawal?ss_bill=-5").status_code == 400
    assert client.get("/api/withdrawal?ss_start_bill=61").status_code == 400
    assert client.get("/api/withdrawal?ss_akiko=300000").status_code == 400


def test_pretax_query_tax_rate_overrides_saved_default(client, insert_holding):
    insert_holding(owner="Bill", account_type="IRA", current_value=100_000)
    row = client.get(
        "/api/withdrawal?rate=4&return_rate=0&inflation_rate=0&years=1&ordinary_tax=10&gains_tax=15"
    ).get_json()["rows"][0]
    assert row["sources"]["pretax"] == 4_000
    assert row["tax"] == 400
    assert row["spendable"] == 3_600
