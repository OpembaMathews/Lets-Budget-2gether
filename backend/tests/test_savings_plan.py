"""One savings plan: the percentage of each payment, taken first. Leftovers can be saved or given to a project."""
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


def pay(api, name, amount, day="2026-11-05"):
    m = month(api)
    src = next(s for s in api.get(f"/api/months/{m['id']}/income").json()["sources"] if s["name"] == name)
    v = api.post(f"/api/months/{m['id']}/arrivals", json={"source_id": src["id"], "amount": amount, "received_date": day})
    assert v.status_code == 201, v.text
    return max(v.json()["arrivals"], key=lambda a: a["id"])


def kinds(arrival):
    out = {}
    for x in arrival["allocations"]:
        out[x["kind"]] = out.get(x["kind"], D("0")) + D(x["amount"])
    return out


def savings(api):
    return api.get("/api/savings", params={"month_id": month(api)["id"]}).json()


def test_the_percentage_is_saved_before_any_bill_even_in_a_tight_month(api):
    a = pay(api, "Main job", "12000")                     # less than the bills
    assert a["allocations"][0]["kind"] == "savings" and a["allocations"][0]["amount"] == "2400.00"
    s = savings(api)
    [p] = s["payments"]
    assert D(p["save_percent"]) == 20 and p["saved"] == "2400.00" and p["expected_saving"] == "2400.00"
    assert s["this_month"]["saved"] == {"NTD": "2400.00"}


def test_the_wallet_keeps_what_projects_on_the_savings_plan_do_not_take(api):
    pay(api, "Main job", "12000")
    w = savings(api)["wallet"]
    saved, kept, shared = (D(w[k]["NTD"]) for k in ("saved", "kept", "shared"))
    assert saved == D("2400.00") and saved == kept + shared and shared > 0   # the sample projects take some


def test_a_leftover_can_be_saved_and_undone(api):
    a = pay(api, "Main job", "80000")                     # far more than everything: a leftover
    free = kinds(a)["free"]
    assert free > 0
    m = month(api)
    v = api.put(f"/api/arrivals/{a['id']}/leftover", json={"to": "savings"}).json()
    after = next(x for x in v["arrivals"] if x["id"] == a["id"])
    assert "free" not in kinds(after) and kinds(after)["leftover"] == free
    s = savings(api)
    assert s["payments"][0]["leftover_to"] == "savings"
    assert s["this_month"]["leftover_saved"] == {"NTD": str(free)}
    assert D(s["wallet"]["saved"]["NTD"]) == D("16000.00") + free          # 20% of 80,000 plus the leftover
    v = api.put(f"/api/arrivals/{a['id']}/leftover", json={"to": None}).json()   # undo: free again
    assert kinds(next(x for x in v["arrivals"] if x["id"] == a["id"]))["free"] == free
    assert m["id"]


def test_a_leftover_can_be_given_to_a_project(api):
    a = pay(api, "Main job", "80000")
    free = kinds(a)["free"]
    goals = api.get("/api/goals", params={"month_id": month(api)["id"]}).json()["goals"]
    laptop = next(g for g in goals if g["name"] == "Laptop")
    before = D(laptop["funded"])
    r = api.put(f"/api/arrivals/{a['id']}/leftover", json={"to": "project", "goal_id": laptop["id"]})
    assert r.status_code == 200
    goals = api.get("/api/goals", params={"month_id": month(api)["id"]}).json()["goals"]
    laptop = next(g for g in goals if g["name"] == "Laptop")
    rate = D(month(api)["fx_rate_ntd_kes"])
    assert D(laptop["from_leftover"]) == (free * rate).quantize(D("0.01"))   # NTD into the KES project
    assert D(laptop["funded"]) == before + D(laptop["from_leftover"])
    s = savings(api)
    assert s["payments"][0]["leftover_goal_name"] == "Laptop"
    assert s["this_month"]["leftover_given"] == {"NTD": str(free)}
    # the wallet is not counted: the money went straight to the project
    assert D(s["wallet"]["saved"]["NTD"]) == D("16000.00")


def test_giving_a_leftover_needs_a_project(api):
    a = pay(api, "Main job", "80000")
    assert api.put(f"/api/arrivals/{a['id']}/leftover", json={"to": "project"}).status_code == 422


def test_a_hand_made_split_keeps_its_slices_when_its_leftover_is_saved(api):
    a = pay(api, "Main job", "12000")
    api.put(f"/api/arrivals/{a['id']}/allocations", json=[{"kind": "savings", "amount": "5000"}])
    v = api.put(f"/api/arrivals/{a['id']}/leftover", json={"to": "savings"}).json()
    mine = next(x for x in v["arrivals"] if x["id"] == a["id"])
    assert kinds(mine) == {"savings": D("5000.00"), "leftover": D("7000.00")}


def test_suggestions_put_the_most_pressing_project_first(api):
    s = savings(api)
    assert s["suggestions"], "the sample has projects that still need money"
    first = s["suggestions"][0]
    assert first["reason"] == "behind schedule" or first["reason"].startswith("finish by") or first["reason"] == "next in priority"
    assert all(D(x["needed"]) > 0 for x in s["suggestions"])


def test_chamas_are_not_savings(api):
    m = month(api)
    api.post("/api/chamas", json={"name": "Taiwan Chama", "currency_code": "NTD", "contribution": "2500",
                                  "frequency": "monthly", "start_date": f"{m['year']}-{m['month']:02d}-15",
                                  "member_count": 4, "my_turn": 1})
    pay(api, "Main job", "12000")
    assert savings(api)["this_month"]["saved"] == {"NTD": "2400.00"}       # only the percentage
