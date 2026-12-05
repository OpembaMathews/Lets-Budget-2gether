"""The savings wallet.

There is one savings plan: the percentage set on each income source, taken from every payment
before the bills. What a payment has left after everything else can be saved too, or given to a
project. Projects on the savings plan take their monthly share of the wallet in priority order;
the rest stays in the wallet. Chamas are not savings: their rounds are paid as bills.
"""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import get_db
from .goals import OPEN, goals_view
from .income import load_month
from .models import Month
from .split import jsonify, rule_savings

router = APIRouter(prefix="/api")
ZERO = Decimal("0.00")


def _suggestions(goals: list[dict]) -> list[dict]:
    """Projects that could use a leftover, the most pressing first: behind schedule, then the
    soonest finish date, then priority."""
    wanting = [g for g in goals if g["status"] in OPEN and g["status"] != "on_hold" and Decimal(g["needed"]) > 0]

    def why(g: dict) -> str:
        if g["on_time"] is False:
            return "behind schedule"
        if g["target_date"]:
            return f"finish by {g['target_date']}"
        return "next in priority"

    wanting.sort(key=lambda g: (g["on_time"] is not False, g["target_date"] or "9999", g["rank"]))
    return [{"id": g["id"], "name": g["name"], "currency_code": g["currency_code"], "needed": g["needed"],
             "reason": why(g)} for g in wanting[:5]]


@router.get("/savings")
def get_savings(month_id: int | None = None, db: Session = Depends(get_db)):
    if month_id is None:
        month_id = db.scalars(select(Month.id).order_by(Month.year.desc(), Month.month.desc())).first()
    month = load_month(db, month_id)
    goals = goals_view(db, month_id)
    names = {g["id"]: g["name"] for g in goals["goals"]}

    payments, saved, leftover_saved, leftover_given, leftover_free = [], {}, {}, {}, {}

    def add(bucket: dict, code: str, amount: Decimal) -> None:
        bucket[code] = bucket.get(code, ZERO) + amount

    for arrival in sorted(month.arrivals, key=lambda a: (a.received_date, a.id)):
        if not arrival.confirmed:
            continue
        code = arrival.currency_code
        by_kind: dict[str, Decimal] = {}
        for alloc in arrival.allocations:
            by_kind[alloc.kind] = by_kind.get(alloc.kind, ZERO) + alloc.amount
        rule = arrival.source.rule
        left = by_kind.get("leftover", ZERO) + by_kind.get("free", ZERO)
        add(saved, code, by_kind.get("savings", ZERO))
        if by_kind.get("leftover", ZERO) > 0:
            add(leftover_given if arrival.leftover_to == "project" else leftover_saved, code, by_kind["leftover"])
        add(leftover_free, code, by_kind.get("free", ZERO))
        payments.append({
            "arrival_id": arrival.id, "source": arrival.source.name, "date": arrival.received_date,
            "currency_code": code, "amount": arrival.amount,
            "save_percent": rule.save_percent if rule and rule.rule_type in ("percent_first", "three_way") else None,
            "expected_saving": rule_savings(arrival.source, arrival.amount),
            "saved": by_kind.get("savings", ZERO),
            "bills": by_kind.get("essential", ZERO) + by_kind.get("flexible", ZERO),
            "projects": by_kind.get("project", ZERO),
            "left_over": left,
            "leftover_to": arrival.leftover_to if left > 0 else None,
            "leftover_goal_id": arrival.leftover_goal_id,
            "leftover_goal_name": names.get(arrival.leftover_goal_id),
        })

    return jsonify({
        "month": goals["month"],
        "wallet": goals["savings_wallet"],
        "this_month": {
            "saved": saved, "leftover_saved": leftover_saved, "leftover_given": leftover_given,
            "free": leftover_free,
        },
        "payments": payments,
        "shared": [{"id": g["id"], "name": g["name"], "currency_code": g["currency_code"],
                    "amount": g["savings_this_month"], "monthly_amount": g["monthly_amount"], "needed": g["needed"]}
                   for g in goals["goals"] if Decimal(g["savings_this_month"]) > 0],
        "savings_plan_projects": [
            {"id": g["id"], "name": g["name"], "currency_code": g["currency_code"], "monthly_amount": g["monthly_amount"],
             "needed": g["needed"], "status": g["status"]}
            for g in goals["goals"] if g["funding"] == "savings" and g["status"] in OPEN],
        "suggestions": _suggestions(goals["goals"]),
        # saving goals are envelopes in the wallet: their money stays yours
        "envelopes": [
            {"id": g["id"], "name": g["name"], "currency_code": g["currency_code"], "balance": g["balance"],
             "target": g["target"], "target_months": g["target_months"], "full": g["full"],
             "account_name": g["account_name"], "monthly_amount": g["monthly_amount"], "status": g["status"],
             "withdrawn": g["withdrawn"]}
            for g in goals["goals"] if g["kind"] == "saving_goal" and g["status"] != "cancelled"],
        "today": date.today(),
    })
