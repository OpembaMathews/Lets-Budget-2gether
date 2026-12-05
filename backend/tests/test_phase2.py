"""Phase 2 checks: plan fit and the split of each payment (savings first, the default)."""
from decimal import Decimal

import pytest

from app.seed import seed_income_if_missing

D = Decimal


@pytest.fixture()
def api(client, session_factory):
    """Client with the starting plan and income sources. Each section is paid by an income
    (tests/sample.py): Taiwan and most Kenya sections by the main job, School and Savings by the part-time job."""
    with session_factory() as session:
        seed_income_if_missing(session)
    return client


def month_id(api):
    return api.get("/api/months").json()[0]["id"]


def view(api):
    return api.get(f"/api/months/{month_id(api)}/income").json()


def source(api, name):
    return next(s for s in view(api)["sources"] if s["name"] == name)


def start(api, **body):
    return api.post(f"/api/months/{month_id(api)}/activate", json=body)


def pay(api, name, amount, day="2026-11-05"):
    return api.post(f"/api/months/{month_id(api)}/arrivals", json={
        "source_id": source(api, name)["id"], "amount": amount, "received_date": day})


def pending(v):
    """The payment recorded last. Payments are saved straight away, so it is confirmed."""
    newest = max(v["arrivals"], key=lambda a: a["id"])
    assert newest["confirmed"] is True
    return newest


def by_kind(arrival, kind):
    return sum((D(a["amount"]) for a in arrival["allocations"] if a["kind"] == kind), D("0"))


# ---- fit check --------------------------------------------------------------

def test_fit_counts_only_reliable_income(api):
    fit = view(api)["fit"]
    # Main job 15,000 + part-time 12,000 are reliable. Freelance 6,000 is not.
    assert fit["reliable"]["native"] == {"NTD": "27000.00"}
    assert fit["irregular"]["native"] == {"NTD": "6000.00"}
    assert fit["reliable"]["KES"] == "108000.00"
    assert fit["plan"]["KES"] == "74900.00"          # KES 36,100 + NTD 9,700 x 4
    assert fit["fits"] is True
    assert D(fit["gap_kes"]) == D("74900") - D("108000")


def test_over_planned_month_cannot_start_without_a_shortfall_source(api):
    mid = month_id(api)
    internship = source(api, "Part-time job")
    api.put(f"/api/months/{mid}/expected", json={"source_id": internship["id"], "amount": "0"})
    fit = view(api)["fit"]
    assert fit["fits"] is False
    assert fit["gap_kes"] == "14900.00"            # 74,900 - 15,000 x 4
    assert fit["flexible_lines"][0]["name"] == "Family support"   # biggest flexible line first

    blocked = start(api)
    assert blocked.status_code == 409
    assert view(api)["status"] == "planning"

    ok = start(api, shortfall_source="Last month's balance")
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "active"
    assert body["shortfall_amount"] == "14900.00"
    assert body["shortfall_source"] == "Last month's balance"


def test_a_payment_can_be_added_before_the_month_is_started_and_starts_it(api):
    assert view(api)["status"] == "planning"
    assert pay(api, "Main job", "12000").status_code == 201
    assert view(api)["status"] == "active"     # the plan fits, so the first payment started the month


def test_a_payment_is_still_saved_when_the_plan_does_not_fit(api):
    mid = month_id(api)
    for s in view(api)["sources"]:
        api.put(f"/api/months/{mid}/expected", json={"source_id": s["id"], "amount": "0"})
    assert view(api)["fit"]["fits"] is False
    assert pay(api, "Main job", "12000").status_code == 201
    v = view(api)
    assert v["status"] == "planning"            # not started: the plan is still too large
    assert len(v["arrivals"]) == 1


def test_closed_month_takes_no_payments(api, session_factory):
    from app.models import Month
    with session_factory() as session:
        session.get(Month, month_id(api)).status = "closed"
        session.commit()
    assert pay(api, "Main job", "12000").status_code == 409


def test_unconfirmed_suggestions_block_the_start(api):
    first = api.get("/api/months").json()[0]
    nxt = api.post("/api/months", json={"year": first["year"] + 1, "month": 1}).json()
    assert len(api.get(f"/api/months/{nxt['id']}/income").json()["sources"]) == 5
    blocked = api.post(f"/api/months/{nxt['id']}/activate", json={})
    assert blocked.status_code == 409
    api.post(f"/api/months/{nxt['id']}/confirm-all")
    # expected income was carried into the new month, so it fits and can start
    assert api.post(f"/api/months/{nxt['id']}/activate", json={}).status_code == 200


# ---- the split --------------------------------------------------------------

def test_savings_come_first_then_essentials(api):
    start(api)
    arrival = pending(pay(api, "Main job", "12000").json())
    allocations = arrival["allocations"]

    # every slice adds up to exactly the payment
    assert sum(D(a["amount"]) for a in allocations) == D("12000.00")

    # 1. the day job's savings plan: 20% of the whole payment, before any bill
    assert allocations[0]["kind"] == "savings"
    assert allocations[0]["amount"] == "2400.00"
    assert by_kind(arrival, "core_saving") == 0

    # 2. essentials in NTD come next, in plan order (7,700), then Kenya essentials until the money runs out
    essentials = [a for a in allocations if a["kind"] == "essential"]
    assert [a["line_name"] for a in essentials[:3]] == ["Meals", "Weekly shop", "Transport pass"]
    assert by_kind(arrival, "essential") == D("9600.00")         # 12,000 - 2,400
    assert by_kind(arrival, "flexible") == 0
    assert by_kind(arrival, "free") == 0

    # the payment could not cover every essential, and the view says how much is left
    assert D(view(api)["summary"]["essentials_left"]["KES"]) > 0


def test_each_income_pays_only_its_own_bills(api):
    start(api)
    pay(api, "Main job", "12000")
    second = pending(pay(api, "Part-time job", "16000", "2026-11-20").json())
    assert by_kind(second, "savings") == D("3200.00")           # 20% of 16,000
    assert sum(D(a["amount"]) for a in second["allocations"]) == D("16000.00")
    # the part-time job pays the School and Savings sections, nothing else, and keeps the rest
    assert {a["group_name"] for a in second["allocations"] if a["budget_line_id"]} == {"School", "Savings"}
    assert by_kind(second, "free") > 0

    summary = view(api)["summary"]
    assert summary["arrived"]["native"] == {"NTD": "28000.00"}
    # 2,400 + 3,200 from the savings plan + 750 for the KES 3,000 saving line the part-time job pays
    assert summary["savings_reserved"]["NTD"] == "6350.00"
    # the main job's first payment did not reach all of its Kenya bills; they wait for its next payment
    assert D(summary["essentials_left"]["KES"]) > 0
    pay(api, "Main job", "12000", "2026-11-25")
    summary = view(api)["summary"]
    assert summary["essentials_left"]["KES"] == "0.00"
    assert summary["essential"]["covered"]["KES"] == summary["essential"]["planned"]["KES"]
    # nothing was funded twice
    plan = {l["id"]: D(l["planned"]) for l in api.get(f"/api/months/{month_id(api)}").json()["lines"]}
    for line_id, amount in view(api)["coverage"].items():
        assert D(amount) <= plan[int(line_id)]


def test_irregular_income_saves_its_percentage_too(api):
    start(api)
    arrival = pending(pay(api, "Freelance", "14000").json())
    assert by_kind(arrival, "savings") == D("3500.00")          # 25%


def test_three_way_rule_caps_what_goes_to_lines(api):
    start(api)
    arrival = pending(pay(api, "Side projects", "10000").json())
    assert by_kind(arrival, "essential") + by_kind(arrival, "flexible") == 0   # no bills are its own
    # tick every bill for it: the rule still lets only 40% go to them
    every = [l["id"] for l in api.get(f"/api/months/{month_id(api)}").json()["lines"]]
    v = api.put(f"/api/arrivals/{arrival['id']}/lines", json={"line_ids": every}).json()
    arrival = next(a for a in v["arrivals"] if a["id"] == arrival["id"])
    assert by_kind(arrival, "savings") == D("3000.00")          # 30% saved
    to_lines = by_kind(arrival, "essential") + by_kind(arrival, "flexible")
    assert to_lines == D("4000.00")                             # 40% to obligations
    assert by_kind(arrival, "free") == D("3000.00")             # 30% personal


def test_split_can_be_adjusted_and_the_rest_becomes_free(api):
    start(api)
    arrival = pending(pay(api, "Main job", "12000").json())
    meals = next(a for a in arrival["allocations"] if a.get("line_name") == "Meals")
    changed = api.put(f"/api/arrivals/{arrival['id']}/allocations", json=[
        {"kind": "essential", "budget_line_id": meals["budget_line_id"], "amount": meals["amount"]},
        {"kind": "savings", "amount": "1000"},
    ])
    assert changed.status_code == 200
    after = pending(changed.json())
    assert by_kind(after, "free") == D("12000") - D(meals["amount"]) - D("1000")

    too_much = api.put(f"/api/arrivals/{arrival['id']}/allocations", json=[{"kind": "savings", "amount": "12000.01"}])
    assert too_much.status_code == 422

    # still to come: 3,000 more from the main job (15,000 expected, 12,000 paid) and the part-time job's 12,000
    assert changed.json()["summary"]["upcoming_reliable"]["native"] == {"NTD": "15000.00"}

    # asking again brings the suggested split back
    again = pending(api.post(f"/api/arrivals/{arrival['id']}/resuggest").json())
    assert again["allocations"][0]["amount"] == "2400.00"


def test_three_payments_in_a_row_on_different_dates(api):
    """The user's case: record one payment, then another, then see the total."""
    start(api)
    assert pay(api, "Main job", "12000", "2026-11-05").status_code == 201
    assert pay(api, "Freelance", "14000", "2026-11-10").status_code == 201
    assert pay(api, "Part-time job", "16000", "2026-11-20").status_code == 201
    v = view(api)
    assert [a["source_name"] for a in v["arrivals"]] == ["Main job", "Freelance", "Part-time job"]
    assert all(a["confirmed"] for a in v["arrivals"])
    assert v["summary"]["arrived"]["native"] == {"NTD": "42000.00"}
    assert v["summary"]["arrived"]["KES"] == "168000.00"
    # every payment still adds up to exactly what arrived, and saved its own percentage
    for a in v["arrivals"]:
        assert sum(D(x["amount"]) for x in a["allocations"]) == D(a["amount"])
    assert [kinds(a)["savings"] for a in v["arrivals"]] == [D("2400.00"), D("3500.00"), D("3200.00")]


def test_a_saved_payment_can_be_reset_without_counting_itself(api):
    start(api)
    first = pending(pay(api, "Main job", "12000").json())
    again = next(a for a in api.post(f"/api/arrivals/{first['id']}/resuggest").json()["arrivals"] if a["id"] == first["id"])
    # its own earlier split is left out when working it out again, so nothing changes
    assert [(x["kind"], x["amount"]) for x in again["allocations"]] == [
        (x["kind"], x["amount"]) for x in first["allocations"]]
    # and removing it frees everything
    after = api.delete(f"/api/arrivals/{first['id']}").json()
    assert after["arrivals"] == [] and after["summary"]["arrived"]["KES"] == "0.00"


# ---- splits stay right when payments are added out of order or removed --------

def kinds(arrival):
    out = {}
    for x in arrival["allocations"]:
        out[x["kind"]] = out.get(x["kind"], D("0")) + D(x["amount"])
    return out


def by_source(v, name):
    return next(a for a in v["arrivals"] if a["source_name"] == name)


def mid(api):
    return month_id(api)


def test_removing_a_duplicate_payment_funds_its_bills_again(api):
    """What happened to the user: a payment was recorded twice, then the copy was removed."""
    start(api)
    pay(api, "Main job", "18400", "2026-11-10")
    duplicate = pending(pay(api, "Main job", "18400", "2026-11-10").json())
    pay(api, "Part-time job", "16000", "2026-11-10")
    after = api.delete(f"/api/arrivals/{duplicate['id']}").json()

    assert len(after["arrivals"]) == 2
    s = after["summary"]
    # the bills the duplicate had covered are funded again by the remaining payments
    assert s["essentials_left"]["KES"] == "0.00"
    for a in after["arrivals"]:
        assert sum(D(x["amount"]) for x in a["allocations"]) == D(a["amount"])
    plan = {l["id"]: D(l["planned"]) for l in api.get(f"/api/months/{mid(api)}").json()["lines"]}
    for line_id, amount in after["coverage"].items():
        assert D(amount) <= plan[int(line_id)]


def test_an_earlier_payment_added_later_pays_the_bills_first(api):
    start(api)
    pay(api, "Part-time job", "16000", "2026-11-20")
    v = pay(api, "Main job", "12000", "2026-11-05").json()
    # payments are split in date order: the 5th's payment takes the bills, the 20th's gets what is left
    assert kinds(by_source(v, "Main job"))["essential"] == D("9600.00")
    assert kinds(by_source(v, "Part-time job"))["savings"] == D("3200.00")


def test_a_split_changed_by_hand_is_kept_when_others_change(api):
    start(api)
    first = pending(pay(api, "Main job", "12000", "2026-11-05").json())
    api.put(f"/api/arrivals/{first['id']}/allocations", json=[{"kind": "savings", "amount": "5000"}])
    v = pay(api, "Part-time job", "16000", "2026-11-20").json()
    mine = by_source(v, "Main job")
    assert kinds(mine) == {"savings": D("5000.00"), "free": D("7000.00")}
    # the bills the hand-made split left out are paid by the next payment
    assert kinds(by_source(v, "Part-time job"))["essential"] > 0
    # resetting it brings back the suggestion
    reset = api.post(f"/api/arrivals/{first['id']}/resuggest").json()
    assert kinds(by_source(reset, "Main job"))["savings"] == D("2400.00")
