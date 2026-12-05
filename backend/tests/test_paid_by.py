"""Which income pays which bills: sections (or single lines) name an income, and each payment pays
only the bills ticked for it. A new payment starts with its own income's bills ticked."""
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


def income(api):
    return api.get(f"/api/months/{month(api)['id']}/income").json()


def source_id(api, name):
    return next(s["id"] for s in income(api)["sources"] if s["name"] == name)


def pay(api, name, amount, day="2026-11-05"):
    m = month(api)
    v = api.post(f"/api/months/{m['id']}/arrivals",
                 json={"source_id": source_id(api, name), "amount": amount, "received_date": day})
    assert v.status_code == 201, v.text
    return max(v.json()["arrivals"], key=lambda a: a["id"])


def line(m, name, currency=None):
    return next(l for l in m["lines"] if l["name"] == name and (currency is None or l["currency_code"] == currency))


def group_of(api, name):
    meta = api.get("/api/meta").json()
    return next(g for loc in meta["locations"] for g in loc["groups"] if g["name"] == name)


def paid(arrival):
    return {a["line_name"] for a in arrival["allocations"] if a["budget_line_id"]}


def test_a_new_payment_starts_with_its_own_incomes_bills_ticked(api):
    a = pay(api, "Part-time job", "16000")
    bills = {b["id"]: b for b in income(api)["bills"]}
    ticked_groups = {bills[i]["group_name"] for i in a["paid_line_ids"]}
    assert ticked_groups <= {"School", "Savings"}
    assert all(x["group_name"] in ("School", "Savings") for x in a["allocations"] if x["budget_line_id"])


def test_a_bill_no_income_pays_is_never_paid(api):
    api.patch(f"/api/groups/{group_of(api, 'Parents')['id']}", json={"paid_by_source_id": None})
    a = pay(api, "Main job", "80000")                      # plenty of money
    assert not any(x["group_name"] == "Parents" for x in a["allocations"] if x["budget_line_id"])
    bills = income(api)["bills"]
    assert all(b["paid_by_source_id"] is None for b in bills if b["group_name"] == "Parents")


def test_ticking_decides_what_a_payment_pays(api):
    a = pay(api, "Main job", "80000")
    m = month(api)
    meals, fees = line(m, "Meals"), line(m, "School Fees")   # fees belong to the part-time job
    v = api.put(f"/api/arrivals/{a['id']}/lines", json={"line_ids": [meals["id"], fees["id"]]}).json()
    mine = next(x for x in v["arrivals"] if x["id"] == a["id"])
    assert paid(mine) == {"Meals", "School Fees"}
    assert sorted(mine["paid_line_ids"]) == sorted([meals["id"], fees["id"]])
    kinds = {x["kind"] for x in mine["allocations"]}
    assert kinds == {"savings", "essential", "free"}       # the rest is left over, not spent
    # suggesting again ticks its own bills once more
    v = api.post(f"/api/arrivals/{a['id']}/resuggest").json()
    mine = next(x for x in v["arrivals"] if x["id"] == a["id"])
    assert "School Fees" not in paid(mine) and "Meals" in paid(mine)


def test_a_line_can_be_paid_by_a_different_income_than_its_section(api):
    m = month(api)
    fees = line(m, "School Fees")
    r = api.patch(f"/api/lines/{fees['id']}", json={"paid_by_source_id": source_id(api, "Main job")})
    assert r.status_code == 200 and r.json()["paid_by_source_id"] == source_id(api, "Main job")
    a = pay(api, "Main job", "80000")
    assert "School Fees" in paid(a)
    b = next(x for x in income(api)["bills"] if x["id"] == fees["id"])
    assert b["own_choice"] is True
    # back to following its section
    api.patch(f"/api/lines/{fees['id']}", json={"paid_by_source_id": None})
    b = next(x for x in income(api)["bills"] if x["id"] == fees["id"])
    assert b["own_choice"] is False and b["paid_by_source_id"] == source_id(api, "Part-time job")


def test_each_income_shows_what_it_is_asked_to_carry(api):
    carry = {c["name"]: c for c in income(api)["carry"]}
    main = carry["Main job"]
    assert main["expected"] == "15000.00" and main["saving"] == "3000.00"      # 20% of 15,000
    assert D(main["spare"]) == D(main["expected"]) - D(main["saving"]) - D(main["bills"])
    assert D(carry["Freelance"]["bills"]) == 0                                  # nothing given to it


def test_a_lower_actual_frees_its_cash(api):
    """Cereals budget 2,000, actual typed as 1,500: the spare 500 stays with the payment."""
    pay(api, "Main job", "30000")
    m = month(api)
    before = D(income(api)["summary"]["free"]["native"]["NTD"])
    cereals = line(m, "Cereals", "KES")
    api.patch(f"/api/lines/{cereals['id']}", json={"actual": "1500"})
    after = D(income(api)["summary"]["free"]["native"]["NTD"])
    rate = D(m["fx_rate_ntd_kes"])
    assert after - before == (D("500") / rate).quantize(D("0.01"))


def test_ticked_project_lines_are_paid_in_project_priority_order(api):
    m = month(api)
    goals = api.get("/api/goals", params={"month_id": m["id"]}).json()["goals"]
    land = next(g for g in goals if g["name"] == "Land savings")
    tools = next(g for g in goals if g["name"] == "Business equipment")
    group_id = group_of(api, "Household")["id"]
    for g in (tools, land):
        api.post(f"/api/months/{m['id']}/lines", json={
            "group_id": group_id, "name": g["name"], "currency_code": "KES", "kind": "saving",
            "planned": "10000", "goal_id": g["id"]})
    order = [land["id"]] + [g["id"] for g in goals if g["id"] != land["id"]]
    api.put("/api/goals/order", json={"ids": order})
    a = pay(api, "Main job", "80000")
    projects = [x["line_name"] for x in a["allocations"] if x["kind"] == "project"]
    assert projects.index("Land savings") < projects.index("Business equipment")
