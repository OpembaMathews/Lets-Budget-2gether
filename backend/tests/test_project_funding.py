"""Where a project's money comes from: the savings plan, or the main wallet."""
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
    mid = sorted(api.get("/api/months").json(), key=lambda m: (m["year"], m["month"]))[0]["id"]
    return api.get(f"/api/months/{mid}").json()


def day(m, d, offset=0):
    i = m["year"] * 12 + m["month"] - 1 + offset
    return f"{i // 12}-{i % 12 + 1:02d}-{d:02d}"


def goals(api):
    return api.get("/api/goals", params={"month_id": month(api)["id"]}).json()


def goal(api, name):
    return next(g for g in goals(api)["goals"] if g["name"] == name)


def kept_project_lines(m):
    return [l for l in m["lines"] if l["goal_id"] is not None and l["note"] and "main wallet" in l["note"]]


def new_project(api, **extra):
    m = month(api)
    body = {"name": "Solar set-up", "category": "Purchase", "currency_code": "KES", "target": "60000",
            "monthly_amount": "30000", "status": "active", "funding": "wallet",
            "start_date": day(m, 1), "target_date": day(m, 1, offset=1)}
    body.update(extra)
    r = api.post("/api/goals", json=body)
    assert r.status_code == 201, r.text
    return next(g for g in r.json()["goals"] if g["name"] == body["name"])


def test_savings_plan_is_the_default(api):
    assert all(g["funding"] == "savings" for g in goals(api)["goals"])
    assert kept_project_lines(month(api)) == []


def test_a_wallet_project_gets_a_line_in_its_own_section(api):
    p = new_project(api)
    [line] = kept_project_lines(month(api))
    assert line["goal_id"] == p["id"] and line["planned"] == "30000.00" and line["currency_code"] == "KES"
    assert line["kind"] == "saving"
    meta = api.get("/api/meta").json()
    group = next(g for loc in meta["locations"] for g in loc["groups"] if g["id"] == line["group_id"])
    assert group["is_project"] is True and group["name"] == "Projects"


def test_only_active_projects_inside_their_dates_get_a_line(api):
    m = month(api)
    p = new_project(api, start_date=day(m, 1, offset=2), target_date=day(m, 1, offset=4))   # starts later
    assert kept_project_lines(month(api)) == []
    api.patch(f"/api/goals/{p['id']}", json={"start_date": day(m, 1)})
    assert len(kept_project_lines(month(api))) == 1
    api.patch(f"/api/goals/{p['id']}", json={"status": "on_hold"})
    assert kept_project_lines(month(api)) == []
    api.patch(f"/api/goals/{p['id']}", json={"status": "active", "funding": "savings"})
    assert kept_project_lines(month(api)) == []                  # back on the savings plan: no line


def test_wallet_money_comes_after_the_bills_and_counts_toward_the_project(api):
    m = month(api)
    src = next(s for s in api.get(f"/api/months/{m['id']}/income").json()["sources"] if s["name"] == "Main job")
    p = new_project(api, monthly_amount="2000", currency_code="NTD", paid_by_source_id=src["id"])
    v = api.post(f"/api/months/{m['id']}/arrivals",
                 json={"source_id": src["id"], "amount": "80000", "received_date": day(m, 5)}).json()
    allocs = v["arrivals"][0]["allocations"]
    line_id = kept_project_lines(month(api))[0]["id"]
    mine = [a for a in allocs if a.get("budget_line_id") == line_id]
    assert mine and mine[0]["kind"] == "project" and mine[0]["line_amount"] == "2000.00"
    kinds = [a["kind"] for a in allocs]
    assert kinds.index("project") > max(i for i, k in enumerate(kinds) if k in ("essential", "flexible"))
    assert goal(api, "Solar set-up")["this_month"] == "2000.00"
    assert p["id"]


def test_a_wallet_project_does_not_also_take_savings(api):
    m = month(api)
    new_project(api, name="Camera", currency_code="NTD", monthly_amount="1000", target="9000")
    for g in goals(api)["goals"]:                                  # only the new one wants money
        if g["name"] != "Camera":
            api.patch(f"/api/goals/{g['id']}", json={"status": "on_hold"})
    src = next(s for s in api.get(f"/api/months/{m['id']}/income").json()["sources"] if s["name"] == "Main job")
    api.post(f"/api/months/{m['id']}/arrivals",
             json={"source_id": src["id"], "amount": "80000", "received_date": day(m, 5)})
    assert goal(api, "Camera")["from_savings"] == "0.00"


def test_lines_kept_for_projects_are_not_edited_in_the_plan(api):
    new_project(api)
    line = kept_project_lines(month(api))[0]
    assert api.patch(f"/api/lines/{line['id']}", json={"planned": "1"}).status_code == 409
    assert api.delete(f"/api/lines/{line['id']}").status_code == 409


def test_deleting_a_wallet_project_takes_its_line_out(api):
    p = new_project(api)
    api.delete(f"/api/goals/{p['id']}")
    assert kept_project_lines(month(api)) == []


def test_categories_come_from_a_fixed_list(api):
    assert api.post("/api/goals", json={"name": "X", "target": "1", "category": "Whatever"}).status_code == 422
    p = new_project(api, category="Business")
    assert p["category"] == "Business"
