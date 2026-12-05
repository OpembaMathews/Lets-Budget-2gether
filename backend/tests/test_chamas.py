"""Chamas (merry-go-rounds) and project timeframes."""
from datetime import date
from decimal import Decimal

import pytest

from app.chamas import round_date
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


def goal(api, name):
    return next(g for g in api.get("/api/goals", params={"month_id": month(api)["id"]}).json()["goals"]
                if g["name"] == name)


def new_chama(api, **extra):
    body = {
        "name": "Taiwan merry-go-round", "currency_code": "NTD", "contribution": "2500",
        "frequency": "monthly", "start_date": "2027-01-10",
        "member_count": 4, "my_turn": 3,
    }
    body.update(extra)
    r = api.post("/api/chamas", json=body)
    assert r.status_code == 201, r.text
    return r.json()["chamas"][-1]


def test_round_dates():
    assert round_date(date(2027, 1, 31), "monthly", 2) == date(2027, 2, 28)   # short month
    assert round_date(date(2027, 1, 10), "monthly", 13) == date(2028, 1, 10)
    assert round_date(date(2027, 1, 10), "weekly", 3) == date(2027, 1, 24)
    assert round_date(date(2027, 1, 10), "every_2_weeks", 2) == date(2027, 1, 24)


def test_my_payout_is_everyones_contribution_on_my_turn(api):
    c = new_chama(api)
    assert c["payout"]["amount"] == "10000.00"            # 4 members x 2,500, my own share included
    assert c["payout"]["round"] == 3 and c["payout"]["date"] == "2027-03-10"
    assert [r["is_me"] for r in c["rounds"]] == [False, False, True, False]
    assert c["end_date"] == "2027-04-10"
    assert c["next_due"]["round"] == 1 and c["paid_in"] == "0.00"


def test_paying_rounds_to_the_treasurer(api):
    c = new_chama(api)
    v = api.put(f"/api/chamas/{c['id']}/rounds/1", json={"paid": True, "paid_on": "2027-01-10"}).json()
    c = v["chamas"][0]
    assert c["paid_count"] == 1 and c["paid_in"] == "2500.00" and c["next_due"]["round"] == 2
    assert c["rounds_left"] == 3 and c["still_to_pay"] == "7500.00"   # 4 rounds, 1 paid
    c = api.put(f"/api/chamas/{c['id']}/rounds/1", json={"paid": False}).json()["chamas"][0]
    assert c["paid_count"] == 0
    assert api.put(f"/api/chamas/{c['id']}/rounds/9", json={"paid": True}).status_code == 404


def test_payout_goes_into_the_chosen_project_and_can_be_undone(api):
    solar = goal(api, "Business equipment")               # a KES project
    before = D(solar["funded"])
    c = new_chama(api, payout_goal_id=solar["id"])
    c = api.put(f"/api/chamas/{c['id']}/payout", json={"received": True, "received_on": "2027-03-10"}).json()["chamas"][0]
    assert c["payout"]["received"] is True and c["payout"]["goal_name"] == "Business equipment"
    rate = D(month(api)["fx_rate_ntd_kes"])
    assert D(goal(api, "Business equipment")["funded"]) == before + D("10000") * rate   # NTD turned into KES
    # changing the members, turn, amount or project is blocked until the payout is undone
    assert api.patch(f"/api/chamas/{c['id']}", json={"member_count": 5}).status_code == 409
    c = api.put(f"/api/chamas/{c['id']}/payout", json={"received": False}).json()["chamas"][0]
    assert c["payout"]["received"] is False
    assert D(goal(api, "Business equipment")["funded"]) == before


def test_at_least_two_members_and_my_turn_is_one_of_the_rounds(api):
    base = {"name": "X", "currency_code": "NTD", "contribution": "100", "start_date": "2027-01-01"}
    assert api.post("/api/chamas", json={**base, "member_count": 1, "my_turn": 1}).status_code == 422
    assert api.post("/api/chamas", json={**base, "member_count": 4, "my_turn": 5}).status_code == 422
    c = new_chama(api)
    assert api.patch(f"/api/chamas/{c['id']}", json={"my_turn": 9}).status_code == 422
    # fewer members drops the paid marks for rounds that no longer exist
    api.put(f"/api/chamas/{c['id']}/rounds/4", json={"paid": True})
    c = api.patch(f"/api/chamas/{c['id']}", json={"member_count": 3}).json()["chamas"][0]
    assert c["paid_count"] == 0 and len(c["rounds"]) == 3 and c["payout"]["amount"] == "7500.00"


def test_a_big_group(api):
    c = new_chama(api, member_count=30, my_turn=12, frequency="weekly")
    assert len(c["rounds"]) == 30 and c["payout"]["amount"] == "75000.00" and c["payout"]["round"] == 12


def test_next_cycle_copies_and_starts_after_the_last_round(api):
    c = new_chama(api, frequency="weekly")
    v = api.post(f"/api/chamas/{c['id']}/next-cycle", json={}).json()
    old = next(x for x in v["chamas"] if x["id"] == c["id"])
    nxt = next(x for x in v["chamas"] if x["id"] != c["id"])
    assert old["finished"] is True and nxt["finished"] is False
    assert nxt["cycle"] == 2 and nxt["start_date"] == "2027-02-07"   # 4 weekly rounds from 10 Jan, then the next week
    assert nxt["member_count"] == 4 and nxt["my_turn"] == 3
    assert nxt["paid_count"] == 0 and nxt["payout"]["received"] is False
    # members and turn can change for the new cycle
    nxt = api.patch(f"/api/chamas/{nxt['id']}", json={"member_count": 3, "my_turn": 1}).json()["chamas"]
    nxt = next(x for x in nxt if x["cycle"] == 2)
    assert nxt["payout"]["amount"] == "7500.00" and nxt["payout"]["round"] == 1


def test_this_month_shows_the_rounds_due(api):
    m = month(api)
    start = f"{m['year']}-{m['month']:02d}-01"
    c = new_chama(api, frequency="weekly", start_date=start)
    assert c["this_month"]["rounds"] == 4 and c["this_month"]["amount"] == "10000.00"


def test_project_timeframe_short_or_long_and_suggested_monthly(api):
    m = month(api)
    y, mo = m["year"], m["month"]

    def month_start(offset):
        i = y * 12 + mo - 1 + offset
        return f"{i // 12}-{i % 12 + 1:02d}-01"

    v = api.post("/api/goals", params={"month_id": m["id"]}, json={
        "name": "Solar set-up", "currency_code": "KES", "target": "60000",
        "start_date": month_start(0), "target_date": month_start(1)}).json()
    solar = next(g for g in v["goals"] if g["name"] == "Solar set-up")
    assert solar["months_planned"] == 2 and solar["term"] == "short"
    assert solar["suggested_monthly"] == "30000.00"

    v = api.post("/api/goals", params={"month_id": m["id"]}, json={
        "name": "Plot of land", "currency_code": "KES", "target": "500000",
        "start_date": month_start(0), "target_date": month_start(4)}).json()
    land = next(g for g in v["goals"] if g["name"] == "Plot of land")
    assert land["months_planned"] == 5 and land["term"] == "long"
    assert land["suggested_monthly"] == "100000.00"


def test_a_received_payout_can_be_given_to_a_project_afterwards(api):
    camera = api.post("/api/goals", json={"name": "Digital camera", "category": "Purchase", "currency_code": "NTD",
                                          "target": "10000"}).json()
    camera = next(g for g in camera["goals"] if g["name"] == "Digital camera")
    c = new_chama(api)                                     # no project chosen
    api.put(f"/api/chamas/{c['id']}/payout", json={"received": True, "received_on": "2026-12-05"})
    assert goal(api, "Digital camera")["funded"] == "0.00"
    api.patch(f"/api/chamas/{c['id']}", json={"payout_goal_id": camera["id"]})
    assert goal(api, "Digital camera")["funded"] == "10000.00"   # it moves in once chosen
    other = goal(api, "Laptop")
    api.patch(f"/api/chamas/{c['id']}", json={"payout_goal_id": other["id"]})
    assert goal(api, "Digital camera")["funded"] == "0.00"       # and moves on if changed again
    assert D(goal(api, "Laptop")["funded"]) > 0
