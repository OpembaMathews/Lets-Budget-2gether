"""Chamas in the month plan.

A chama's contributions are paid from income, like a bill: each month that has rounds gets one
plan line per chama, an essential expense in the chama's currency, so the bills-first split pays
it before anything is saved. The line sits in a "Chamas" section of the location that uses that
currency (KES in Kenya, NTD in Taiwan), so location totals and sends stay right; the month plan
shows all chama lines together in their own block.

The lines are kept by the app, never typed: the budget is the contribution times the rounds
dated in that month. The actual is left to work as on every line (what income has given it),
because a typed actual would tell the split to pay less; which rounds were paid to the treasurer
is shown beside it from the chama. The lines are worked out again whenever a chama changes, a
month is created, or the app starts.
"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .models import BudgetLine, Chama, LineGroup, Location, Month, SendPurpose

MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
SECTION_NAME = "Chamas"


def round_date(start: date, frequency: str, n: int) -> date:
    """The date of round n (1 is the first)."""
    if frequency == "weekly":
        return start + timedelta(weeks=n - 1)
    if frequency == "every_2_weeks":
        return start + timedelta(weeks=2 * (n - 1))
    index = start.year * 12 + start.month - 1 + n - 1
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def rounds_in_month(chama: Chama, year: int, month: int) -> list[tuple[int, date]]:
    out = []
    for n in range(1, chama.member_count + 1):
        when = round_date(chama.start_date, chama.frequency, n)
        if (when.year, when.month) == (year, month):
            out.append((n, when))
    return out


def _section(db: Session, currency: str) -> LineGroup:
    """The Chamas section in the location for this currency, made the first time it is needed."""
    location = db.scalars(
        select(Location).where(Location.default_currency == currency).order_by(Location.sort_order, Location.id)
    ).first() or db.scalars(select(Location).order_by(Location.sort_order, Location.id)).first()
    group = db.scalars(
        select(LineGroup).where(LineGroup.location_id == location.id, LineGroup.is_chama)
    ).first()
    if group is None:
        last = db.scalar(select(func.max(LineGroup.sort_order))) or 0
        group = LineGroup(name=SECTION_NAME, location_id=location.id, sort_order=last + 1, is_chama=True)
        db.add(group)
        db.flush()
    return group


def _has_sends(db: Session, line: BudgetLine) -> bool:
    return db.scalar(select(func.count()).select_from(SendPurpose).where(SendPurpose.budget_line_id == line.id)) > 0


def sync_month(db: Session, month: Month) -> bool:
    """Make the month's chama lines match the chamas. Returns whether anything changed."""
    if month.status == "closed" or db.scalars(select(Location)).first() is None:
        return False
    chamas = db.scalars(select(Chama).options(selectinload(Chama.payments)).order_by(Chama.start_date, Chama.id)).all()
    chama_groups = {g.id for g in db.scalars(select(LineGroup).where(LineGroup.is_chama))}
    lines = {l.chama_id: l for l in month.lines if l.chama_id is not None}
    changed = False

    for order, chama in enumerate(chamas, start=1):
        due = rounds_in_month(chama, month.year, month.month)
        line = lines.pop(chama.id, None)
        if not due:
            if line is not None:
                changed |= _drop(db, month, line)
            continue
        planned = chama.contribution * len(due)
        mine = [n for n, _ in due if n == chama.my_turn]
        note = ("Round " if len(due) == 1 else "Rounds ") + ", ".join(
            f"{n} ({d.day} {MONTHS[d.month]})" for n, d in due) + (" · your turn" if mine else "")
        name = chama.name if chama.cycle == 1 else f"{chama.name} (cycle {chama.cycle})"
        group = _section(db, chama.currency_code)
        wanted = {
            "group_id": group.id, "name": name, "currency_code": chama.currency_code, "line_type": "one_off",
            "kind": "expense", "priority": "essential", "planned": planned,
            "weekly_amount": None, "needs_review": False, "note": note, "sort_order": 10000 + order,
        }
        if line is None:
            month.lines.append(BudgetLine(chama_id=chama.id, **wanted))
            changed = True
        else:
            for key, value in wanted.items():
                if getattr(line, key) != value:
                    setattr(line, key, value)
                    changed = True

    # Lines of chamas that are gone, and anything else left in a Chamas section
    for line in list(lines.values()) + [l for l in month.lines if l.chama_id is None and l.group_id in chama_groups]:
        changed |= _drop(db, month, line)

    if changed:
        db.flush()
        if month.arrivals:
            from .split import resplit_month  # payments are shared out again over the new lines
            resplit_month(month)
    return changed


def _drop(db: Session, month: Month, line: BudgetLine) -> bool:
    """Take a chama line out of the month. One that money was already sent for is kept at zero."""
    if _has_sends(db, line):
        if line.planned == 0:
            return False
        line.planned = Decimal("0")
        return True
    month.lines.remove(line)
    db.delete(line)
    return True


def sync_open_months(db: Session) -> None:
    """Bring every month that is not closed up to date with the chamas."""
    from .income import load_month

    for month_id in db.scalars(select(Month.id).where(Month.status != "closed")).all():
        sync_month(db, load_month(db, month_id))
