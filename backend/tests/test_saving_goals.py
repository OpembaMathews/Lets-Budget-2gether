"""Saving goals are envelopes in the savings wallet: their money stays yours, can be taken out,
fills again, stops when full, can aim at months of essential bills, and names where it is kept."""
from decimal import Decimal

import pytest

from app.seed import seed_goals_if_missing, seed_income_if_missing, seed_recipients_if_missing

D = Decimal


@pytest.fixture()
def api(client, session_factory):
    with session_factory() as session:
        seed_income_if_missing(session)
        seed_recipients_if_missing(session)
        seed_goals_if_missing(session)
    return client


def month(api):
    mid = api.get("/api/months").json()[0]["id"]
    return api.get(f"/api/months/{mid}").json()


def goals(api):
    return api.get("/api/goals", params={"month_id": month(api)["id"]}).json()


def goal(api, name):
    return next(g for g in goals(api)["goals"] if g["name"] == name)


def new_goal(api, **extra):
    body = {"name": "Emergency", "kind": "saving_goal", "category": "Emergency", "currency_code": "NTD",
            "target": "10000", "monthly_amount": "2000", "status": "active"}
    body.update(extra)
    r = api.post("/api/goals", json=body)
    assert r.status_code == 201, r.text
    return next(g for g in r.json()["goals"] if g["name"] == body["name"])


def take_out(api, g, amount, note="Doctor"):
    return api.post(f"/api/goals/{g['id']}/entries",
                    json={"entry_date": "2026-11-20", "amount": amount, "note": note, "kind": "withdrawal"})


def test_money_can_be_taken_out_and_the_goal_fills_again(api):
    g = new_goal(api, opening_amount="6000")
    assert goal(api, "Emergency")["balance"] == "6000.00"
    assert take_out(api, g, "2500").status_code == 201
    g = goal(api, "Emergency")
    assert g["balance"] == "3500.00" and g["withdrawn"] == "2500.00" and g["needed"] == "6500.00"
    assert any(h["amount"] == "-2500.00" and "Doctor" in h["source"] for h in g["history"])


def test_more_than_it_holds_cannot_be_taken_out(api):
    g = new_goal(api, opening_amount="1000")
    assert take_out(api, g, "1000.01").status_code == 422


def test_only_saving_goals_keep_money_to_take_out(api):
    laptop = goal(api, "Laptop")
    assert take_out(api, laptop, "10").status_code == 422


def test_a_full_goal_stops_taking_savings_until_money_comes_out(api):
    g = new_goal(api, opening_amount="10000")
    assert goal(api, "Emergency")["full"] is True
    m = month(api)
    src = next(s for s in api.get(f"/api/months/{m['id']}/income").json()["sources"] if s["name"] == "Main job")
    order = [g["id"]] + [x["id"] for x in goals(api)["goals"] if x["id"] != g["id"]]
    api.put("/api/goals/order", json={"ids": order})              # first in line for savings
    api.post(f"/api/months/{m['id']}/arrivals", json={"source_id": src["id"], "amount": "12000", "received_date": "2026-11-05"})
    assert goal(api, "Emergency")["from_savings"] == "0.00"       # full: nothing taken
    take_out(api, g, "3000")
    after = goal(api, "Emergency")
    assert after["full"] is False and after["from_savings"] == "2000.00"   # fills again, up to its monthly amount


def test_a_target_can_be_months_of_essential_bills(api):
    g = new_goal(api, target_months=3, target="0")
    m = month(api)
    rate = D(m["fx_rate_ntd_kes"])
    essentials = sum(D(l["planned"]) if l["currency_code"] == "NTD" else D(l["planned"]) / rate
                     for l in m["lines"] if l["priority"] == "essential")
    assert D(goal(api, "Emergency")["target"]) == (essentials * 3).quantize(D("0.01"))
    assert g["target_months"] == 3
    api.patch(f"/api/goals/{g['id']}", json={"target_months": None})
    assert goal(api, "Emergency")["target"] == "0.00"            # back to the typed amount


def test_a_goal_names_where_its_money_is_kept(api):
    accounts = {a["name"]: a["id"] for a in api.get("/api/meta").json()["accounts"]}
    g = new_goal(api, opening_amount="4000", account_id=accounts["Taiwan bank account"])
    assert goal(api, "Emergency")["account_name"] == "Taiwan bank account"
    m = month(api)
    balances = api.get(f"/api/months/{m['id']}/review").json()["balances"]["accounts"]
    tw = next(a for a in balances if a["name"] == "Taiwan bank account")
    assert tw["in_goals"] == "4000.00"
    assert api.patch(f"/api/goals/{g['id']}", json={"account_id": 99999}).status_code == 404


def test_the_wallet_counts_saving_goals_as_money_still_yours(api):
    new_goal(api, opening_amount="5000")
    s = api.get("/api/savings", params={"month_id": month(api)["id"]}).json()
    assert D(s["wallet"]["in_goals"]["NTD"]) >= D("5000")
    env = next(e for e in s["envelopes"] if e["name"] == "Emergency")
    assert env["balance"] == "5000.00" and env["full"] is False
