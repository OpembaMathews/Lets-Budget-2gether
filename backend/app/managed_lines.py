"""Month-plan lines the app keeps for you: chama rounds, and projects paid from the main wallet.

Chamas: a chama's contributions are paid from income, like a bill. Each month that has rounds
gets one line per chama, an essential expense in the chama's currency, so the bills-first split
pays it before anything is saved. Its budget is the contribution times the rounds in that month.

Projects paid from the main wallet: each month from the project's start to its finish, an active
project gets a saving line for its monthly amount, linked to the project, so the split pays it
from income after the bills, in project priority order. (Projects funded by the savings plan get
no line: they take a share of the savings from each payment instead, see goals.py.)

Each kind sits in its own section ("Chamas", "Projects") of the location that uses the line's
currency (KES in Kenya, NTD in Taiwan), so location totals and sends stay right; the month plan
shows them on their own tabs. The lines are never typed: they are worked out again whenever a
chama or project changes, a month is created, or the app starts. The actual is left to work as on
every line, because a typed actual would tell the split to pay less.
"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .models import BudgetLine, Chama, Goal, LineGroup, Location, Month, SendPurpose

MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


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


def _section(db: Session, currency: str, flag: str, name: str) -> LineGroup:
    """The app's own section (flag "is_chama" or "is_project") in the location for this currency."""
    location = db.scalars(
        select(Location).where(Location.default_currency == currency).order_by(Location.sort_order, Location.id)
    ).first() or db.scalars(select(Location).order_by(Location.sort_order, Location.id)).first()
    column = getattr(LineGroup, flag)
    group = db.scalars(select(LineGroup).where(LineGroup.location_id == location.id, column)).first()
    if group is None:
        last = db.scalar(select(func.max(LineGroup.sort_order))) or 0
        group = LineGroup(name=name, location_id=location.id, sort_order=last + 1, **{flag: True})
        db.add(group)
        db.flush()
    return group


def _in_window(goal: Goal, year: int, month: int) -> bool:
    index = year * 12 + month
    if goal.start_date and index < goal.start_date.year * 12 + goal.start_date.month:
        return False
    if goal.target_date and index > goal.target_date.year * 12 + goal.target_date.month:
        return False
    return True


def _wanted_lines(db: Session, month: Month) -> dict[tuple[str, int], dict]:
    """Every line the app should keep in this month, keyed by ("chama"|"goal", id)."""
    wanted: dict[tuple[str, int], dict] = {}
    chamas = db.scalars(select(Chama).options(selectinload(Chama.payments)).order_by(Chama.start_date, Chama.id)).all()
    for order, chama in enumerate(chamas, start=1):
        due = rounds_in_month(chama, month.year, month.month)
        if not due:
            continue
        mine = any(n == chama.my_turn for n, _ in due)
        note = ("Round " if len(due) == 1 else "Rounds ") + ", ".join(
            f"{n} ({d.day} {MONTHS[d.month]})" for n, d in due) + (" · your turn" if mine else "")
        wanted[("chama", chama.id)] = {
            "group_id": _section(db, chama.currency_code, "is_chama", "Chamas").id,
            "name": chama.name if chama.cycle == 1 else f"{chama.name} (cycle {chama.cycle})",
            "currency_code": chama.currency_code, "line_type": "one_off", "kind": "expense",
            "priority": "essential", "planned": chama.contribution * len(due), "weekly_amount": None,
            "needs_review": False, "note": note, "sort_order": 10000 + order, "chama_id": chama.id, "goal_id": None,
            "paid_by_source_id": chama.paid_by_source_id,
        }

    goals = db.scalars(select(Goal).where(Goal.funding == "wallet", Goal.status == "active")
                       .order_by(Goal.rank, Goal.id)).all()
    for goal in goals:
        if not goal.monthly_amount or not _in_window(goal, month.year, month.month):
            continue
        finish = f" · until {MONTHS[goal.target_date.month]} {goal.target_date.year}" if goal.target_date else ""
        wanted[("goal", goal.id)] = {
            "group_id": _section(db, goal.currency_code, "is_project", "Projects").id,
            "name": goal.name, "currency_code": goal.currency_code, "line_type": "one_off", "kind": "saving",
            "priority": "flexible", "planned": goal.monthly_amount, "weekly_amount": None, "needs_review": False,
            "note": f"From your main wallet, after the bills{finish}", "sort_order": 20000 + goal.rank,
            "chama_id": None, "goal_id": goal.id, "paid_by_source_id": goal.paid_by_source_id,
        }
    return wanted


def _key(line: BudgetLine, managed_groups: set[int]) -> tuple[str, int] | None:
    """Which kept line this is, if it is one of the app's."""
    if line.chama_id is not None:
        return ("chama", line.chama_id)
    if line.group_id in managed_groups:
        return ("goal", line.goal_id) if line.goal_id is not None else ("orphan", line.id)
    return None


def sync_month(db: Session, month: Month) -> bool:
    """Make the month's kept lines match the chamas and projects. Returns whether anything changed."""
    if month.status == "closed" or db.scalars(select(Location)).first() is None:
        return False
    wanted = _wanted_lines(db, month)
    managed_groups = {g.id for g in db.scalars(select(LineGroup).where(LineGroup.is_chama | LineGroup.is_project))}
    changed = False

    for line in list(month.lines):
        key = _key(line, managed_groups)
        if key is None:
            continue
        fields = wanted.pop(key, None)
        if fields is None:
            changed |= _drop(db, month, line)
            continue
        for name, value in fields.items():
            if getattr(line, name) != value:
                setattr(line, name, value)
                changed = True
    for fields in wanted.values():
        month.lines.append(BudgetLine(**fields))
        changed = True

    if changed:
        db.flush()
        if month.arrivals:
            from .split import resplit_month  # payments are shared out again over the new lines
            resplit_month(month)
    return changed


def _drop(db: Session, month: Month, line: BudgetLine) -> bool:
    """Take a kept line out of the month. One that money was already sent for is kept at zero."""
    sent = db.scalar(select(func.count()).select_from(SendPurpose).where(SendPurpose.budget_line_id == line.id))
    if sent:
        if line.planned == 0:
            return False
        line.planned = Decimal("0")
        return True
    month.lines.remove(line)
    db.delete(line)
    return True


def sync_open_months(db: Session) -> None:
    """Bring every month that is not closed up to date with the chamas and projects."""
    from .income import load_month

    for month_id in db.scalars(select(Month.id).where(Month.status != "closed")).all():
        sync_month(db, load_month(db, month_id))
