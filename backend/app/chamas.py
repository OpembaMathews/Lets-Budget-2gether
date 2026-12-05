"""Chamas (merry-go-rounds).

Each round every member pays the same contribution to the treasurer, and one member receives
it all: members take turns in their order. My payout is the contribution times the number of
members (I pay my own share too). When I receive it, it can go straight into a project.

Members are just counted, not named: one round per member, and I note which round is mine.
A chama row is one cycle. Starting the next cycle copies it, so the number of members, my turn
and the amount can be changed before it begins.
"""
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .auth import get_db
from .managed_lines import round_date, sync_open_months
from .models import Chama, ChamaPayment, Currency, Goal, GoalEntry, Month
from .services import convert
from .split import jsonify

router = APIRouter(prefix="/api")

Frequency = Literal["weekly", "every_2_weeks", "monthly"]
ZERO = Decimal("0.00")


class ChamaIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    currency_code: str
    contribution: Decimal = Field(gt=0)
    frequency: Frequency = "monthly"
    start_date: date
    member_count: int = Field(ge=2, le=500)
    my_turn: int = Field(ge=1, le=500)
    payout_goal_id: int | None = None
    paid_by_source_id: int | None = None
    note: str | None = None


class ChamaPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    currency_code: str | None = None
    contribution: Decimal | None = Field(default=None, gt=0)
    frequency: Frequency | None = None
    start_date: date | None = None
    member_count: int | None = Field(default=None, ge=2, le=500)
    my_turn: int | None = Field(default=None, ge=1, le=500)
    payout_goal_id: int | None = None
    paid_by_source_id: int | None = None
    finished: bool | None = None
    note: str | None = None


class PaidIn(BaseModel):
    paid: bool
    paid_on: date | None = None


class ReceivedIn(BaseModel):
    received: bool
    received_on: date | None = None


class NextCycleIn(BaseModel):
    start_date: date | None = None


# ---- rounds ---------------------------------------------------------------------

def _payout_amount(chama: Chama) -> Decimal:
    return chama.contribution * chama.member_count


def _row(chama: Chama, goals: dict[int, Goal], month: Month | None) -> dict:
    paid = {p.round: p.paid_on for p in chama.payments}
    rounds = [{
        "round": n, "date": round_date(chama.start_date, chama.frequency, n),
        "is_me": n == chama.my_turn, "paid": n in paid, "paid_on": paid.get(n),
    } for n in range(1, chama.member_count + 1)]
    mine = chama.my_turn
    next_due = next((r for r in rounds if not r["paid"]), None)
    in_month = [r for r in rounds if month and (r["date"].year, r["date"].month) == (month.year, month.month)]
    goal = goals.get(chama.payout_goal_id) if chama.payout_goal_id else None
    return {
        "id": chama.id, "name": chama.name, "cycle": chama.cycle, "currency_code": chama.currency_code,
        "contribution": chama.contribution, "frequency": chama.frequency, "start_date": chama.start_date,
        "finished": chama.finished, "note": chama.note, "paid_by_source_id": chama.paid_by_source_id,
        "member_count": chama.member_count, "my_turn": chama.my_turn,
        "rounds": rounds,
        "end_date": rounds[-1]["date"] if rounds else None,
        "paid_count": len(paid),
        "paid_in": chama.contribution * len(paid),
        # what is left to finish every round of this cycle
        "rounds_left": chama.member_count - len(paid),
        "still_to_pay": chama.contribution * (chama.member_count - len(paid)),
        "next_due": next_due,
        "this_month": {
            "rounds": len(in_month),
            "amount": chama.contribution * len(in_month),
            "unpaid": chama.contribution * sum(1 for r in in_month if not r["paid"]),
        },
        "payout": {
            "amount": _payout_amount(chama),
            "round": mine,
            "date": round_date(chama.start_date, chama.frequency, mine),
            "received": chama.received_on is not None,
            "received_on": chama.received_on,
            "goal_id": goal.id if goal else None,
            "goal_name": goal.name if goal else None,
            "goal_currency": goal.currency_code if goal else None,
        },
    }


def chamas_view(db: Session, month_id: int | None = None) -> dict:
    month = db.get(Month, month_id) if month_id else None
    if month is None:
        month = db.scalars(select(Month).order_by(Month.year.desc(), Month.month.desc())).first()
    chamas = db.scalars(
        select(Chama).options(selectinload(Chama.payments))
        .order_by(Chama.finished, Chama.start_date, Chama.id)
    ).all()
    goals = {g.id: g for g in db.scalars(select(Goal))}
    return jsonify({"chamas": [_row(c, goals, month) for c in chamas]})


# ---- helpers --------------------------------------------------------------------

def _chama(db: Session, chama_id: int) -> Chama:
    chama = db.get(Chama, chama_id)
    if chama is None:
        raise HTTPException(404, "Chama not found")
    return chama


def _check_currency(db: Session, code: str) -> None:
    if db.get(Currency, code) is None:
        raise HTTPException(422, f"Unknown currency {code}")


def _check_goal(db: Session, goal_id: int | None) -> None:
    if goal_id is not None and db.get(Goal, goal_id) is None:
        raise HTTPException(404, "Project not found")


def _check_turn(chama: Chama) -> None:
    if not 1 <= chama.my_turn <= chama.member_count:
        raise HTTPException(422, f"Your turn must be a round from 1 to {chama.member_count}")
    # rounds past the member count no longer exist
    chama.payments[:] = [p for p in chama.payments if p.round <= chama.member_count]


def _rate(db: Session) -> Decimal:
    month = db.scalars(select(Month).order_by(Month.year.desc(), Month.month.desc())).first()
    return month.fx_rate_ntd_kes if month else Decimal("1")


def _remove_payout_entry(db: Session, chama: Chama) -> None:
    if chama.received_entry_id is not None:
        entry = db.get(GoalEntry, chama.received_entry_id)
        if entry is not None:
            db.delete(entry)
    chama.received_entry_id = None


def _give_payout(db: Session, chama: Chama) -> None:
    """Put the received payout into the chosen project, in that project's currency."""
    goal = db.get(Goal, chama.payout_goal_id) if chama.payout_goal_id else None
    if goal is None or chama.received_on is None:
        return
    amount = convert(_payout_amount(chama), chama.currency_code, goal.currency_code, _rate(db))
    entry = GoalEntry(goal_id=goal.id, entry_date=chama.received_on, amount=amount,
                      note=f"Chama payout: {chama.name}, cycle {chama.cycle}")
    db.add(entry)
    db.flush()
    chama.received_entry_id = entry.id


def _undo_payout(db: Session, chama: Chama) -> None:
    _remove_payout_entry(db, chama)
    chama.received_on = None


# ---- routes ---------------------------------------------------------------------

@router.get("/chamas")
def get_chamas(month_id: int | None = None, db: Session = Depends(get_db)):
    return chamas_view(db, month_id)


@router.post("/chamas", status_code=201)
def create_chama(body: ChamaIn, month_id: int | None = None, db: Session = Depends(get_db)):
    _check_currency(db, body.currency_code)
    _check_goal(db, body.payout_goal_id)
    chama = Chama(name=body.name.strip(), currency_code=body.currency_code, contribution=body.contribution,
                  frequency=body.frequency, start_date=body.start_date, member_count=body.member_count,
                  my_turn=body.my_turn, payout_goal_id=body.payout_goal_id,
                  paid_by_source_id=body.paid_by_source_id, note=body.note)
    _check_turn(chama)
    db.add(chama)
    db.flush()
    sync_open_months(db)  # its rounds go into the month plan
    db.commit()
    return chamas_view(db, month_id)


@router.patch("/chamas/{chama_id}")
def update_chama(chama_id: int, body: ChamaPatch, month_id: int | None = None, db: Session = Depends(get_db)):
    chama = _chama(db, chama_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("currency_code") is not None:
        _check_currency(db, data["currency_code"])
    move_payout = False
    if "payout_goal_id" in data:
        _check_goal(db, data["payout_goal_id"])
        # a payout already received moves with it to the newly chosen project
        move_payout = chama.received_on is not None and data["payout_goal_id"] != chama.payout_goal_id
    changes_payout = {"contribution", "currency_code", "member_count", "my_turn"}
    if chama.received_on is not None and changes_payout & {k for k, v in data.items() if v is not None}:
        raise HTTPException(409, "Your payout is marked received. Undo that before changing the amount, members or turn.")
    for key, value in data.items():
        if value is not None or key in ("payout_goal_id", "paid_by_source_id", "note"):
            setattr(chama, key, value)
    _check_turn(chama)
    if move_payout:
        _remove_payout_entry(db, chama)
        _give_payout(db, chama)
    db.flush()
    sync_open_months(db)
    db.commit()
    return chamas_view(db, month_id)


@router.put("/chamas/{chama_id}/rounds/{round_no}")
def set_round_paid(chama_id: int, round_no: int, body: PaidIn, month_id: int | None = None,
                   db: Session = Depends(get_db)):
    """Mark my contribution for one round as paid to the treasurer, or not."""
    chama = _chama(db, chama_id)
    if not 1 <= round_no <= chama.member_count:
        raise HTTPException(404, "No such round")
    existing = next((p for p in chama.payments if p.round == round_no), None)
    if body.paid and existing is None:
        chama.payments.append(ChamaPayment(round=round_no, paid_on=body.paid_on or date.today()))
    elif not body.paid and existing is not None:
        chama.payments.remove(existing)
    db.commit()
    return chamas_view(db, month_id)


@router.put("/chamas/{chama_id}/payout")
def set_payout_received(chama_id: int, body: ReceivedIn, month_id: int | None = None,
                        db: Session = Depends(get_db)):
    """Mark my payout as received. If a project is chosen, the money goes into it."""
    chama = _chama(db, chama_id)
    if body.received and chama.received_on is None:
        chama.received_on = body.received_on or date.today()
        _give_payout(db, chama)
    elif not body.received and chama.received_on is not None:
        _undo_payout(db, chama)
    db.commit()
    return chamas_view(db, month_id)


@router.post("/chamas/{chama_id}/next-cycle", status_code=201)
def next_cycle(chama_id: int, body: NextCycleIn, month_id: int | None = None, db: Session = Depends(get_db)):
    """Finish this cycle and start the next one with the same members, turn and amount, to change as needed."""
    chama = _chama(db, chama_id)
    start = body.start_date or round_date(chama.start_date, chama.frequency, chama.member_count + 1)
    nxt = Chama(name=chama.name, cycle=chama.cycle + 1, currency_code=chama.currency_code,
                contribution=chama.contribution, frequency=chama.frequency, start_date=start,
                member_count=chama.member_count, my_turn=chama.my_turn,
                payout_goal_id=chama.payout_goal_id, paid_by_source_id=chama.paid_by_source_id, note=chama.note)
    chama.finished = True
    db.add(nxt)
    db.flush()
    sync_open_months(db)
    db.commit()
    return chamas_view(db, month_id)


@router.delete("/chamas/{chama_id}")
def delete_chama(chama_id: int, month_id: int | None = None, db: Session = Depends(get_db)):
    """Delete a chama. A payout already given to a project stays in that project."""
    db.delete(_chama(db, chama_id))
    db.flush()
    sync_open_months(db)  # its lines leave the open months' plans
    db.commit()
    return chamas_view(db, month_id)
