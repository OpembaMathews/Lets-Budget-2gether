"""Chamas in the month plan: their rounds are essential bills paid from income, in their own section."""
import calendar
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


def month(api, index=0):
    mid = sorted(api.get("/api/months").json(), key=lambda m: (m["year"], m["month"]))[index]["id"]
    return api.get(f"/api/months/{mid}").json()


def day(m, d, offset=0):
    i = m["year"] * 12 + m["month"] - 1 + offset
    return f"{i // 12}-{i % 12 + 1:02d}-{d:02d}"


def chama(api, m, **extra):
    body = {"name": "Taiwan Chama", "currency_code": "NTD", "contribution": "2500", "frequency": "monthly",
            "start_date": day(m, 15), "member_count": 4, "my_turn": 1}
    body.update(extra)
    r = api.post("/api/chamas", json=body)
    assert r.status_code == 201, r.text
    return r.json()["chamas"][-1]


def chama_lines(m):
    return [l for l in m["lines"] if l["chama_id"] is not None]


def section(api, group_id):
    meta = api.get("/api/meta").json()
    for loc in meta["locations"]:
        for g in loc["groups"]:
            if g["id"] == group_id:
                return loc, g


def test_a_chama_round_is_an_essential_bill_in_its_own_section(api):
    m = month(api)
    c = chama(api, m)
    [line] = chama_lines(month(api))
    assert line["chama_id"] == c["id"] and line["name"] == "Taiwan Chama"
    assert line["planned"] == "2500.00" and line["currency_code"] == "NTD"
    assert line["priority"] == "essential" and line["kind"] == "expense" and line["line_type"] == "one_off"
    assert "your turn" in line["note"]
    loc, group = section(api, line["group_id"])
    assert group["is_chama"] is True and group["name"] == "Chamas"
    assert loc["default_currency"] == "NTD"                       # counted with the NTD location


def test_every_round_in_the_month_counts(api):
    m = month(api)
    chama(api, m, name="Loving Wife Chama", currency_code="KES", contribution="2000",
          frequency="every_2_weeks", start_date=day(m, 3), member_count=13, my_turn=8)
    [line] = chama_lines(month(api))
    # every two weeks from the 3rd: the 3rd and 17th always, and the 31st in a 31-day month
    rounds = 3 if calendar.monthrange(m["year"], m["month"])[1] == 31 else 2
    assert line["planned"] == f"{2000 * rounds}.00"
    assert line["note"].startswith("Rounds 1 (3 ")
    loc, _ = section(api, line["group_id"])
    assert loc["default_currency"] == "KES"


def test_no_line_in_a_month_without_rounds(api):
    m = month(api)
    chama(api, m, start_date=day(m, 15, offset=2))                 # starts in two months
    assert chama_lines(month(api)) == []


def test_the_income_it_is_given_to_pays_the_chama(api):
    m = month(api)
    src = next(s for s in api.get(f"/api/months/{m['id']}/income").json()["sources"] if s["name"] == "Main job")
    c = chama(api, m, paid_by_source_id=src["id"])
    v = api.post(f"/api/months/{m['id']}/arrivals",
                 json={"source_id": src["id"], "amount": "50000", "received_date": day(m, 5)}).json()
    line_id = chama_lines(month(api))[0]["id"]
    allocs = v["arrivals"][0]["allocations"]
    to_chama = [a for a in allocs if a.get("budget_line_id") == line_id]
    assert to_chama and to_chama[0]["kind"] == "essential" and to_chama[0]["line_amount"] == "2500.00"
    assert c["id"]


def test_changing_or_deleting_the_chama_updates_the_plan(api):
    m = month(api)
    c = chama(api, m)
    api.patch(f"/api/chamas/{c['id']}", json={"contribution": "3000", "name": "TW Chama"})
    [line] = chama_lines(month(api))
    assert line["planned"] == "3000.00" and line["name"] == "TW Chama"
    api.delete(f"/api/chamas/{c['id']}")
    assert chama_lines(month(api)) == []


def test_chama_lines_are_changed_from_the_chama_not_the_plan(api):
    m = month(api)
    chama(api, m)
    line = chama_lines(month(api))[0]
    assert api.patch(f"/api/lines/{line['id']}", json={"planned": "1"}).status_code == 409
    assert api.delete(f"/api/lines/{line['id']}").status_code == 409
    assert api.patch(f"/api/lines/{line['id']}", json={"note": "paid via M-Pesa"}).status_code == 200
    r = api.post(f"/api/months/{m['id']}/lines", json={
        "group_id": line["group_id"], "name": "Something", "currency_code": "NTD", "planned": "10"})
    assert r.status_code == 409


def test_a_new_month_gets_that_months_rounds(api):
    m = month(api)
    chama(api, m, start_date=day(m, 15, offset=-1))               # round 1 last month, round 2 this month
    nxt = api.post("/api/months", json={"year": m["year"] + (m["month"] == 12), "month": m["month"] % 12 + 1}).json()
    lines = [l for l in nxt["lines"] if l["chama_id"] is not None]
    assert len(lines) == 1 and lines[0]["planned"] == "2500.00" and "Round 3" in lines[0]["note"]
