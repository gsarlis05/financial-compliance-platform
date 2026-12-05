"""Pay runs and their payments (#298).

- **A pay run** is one month of one legal entity: a line per employee (salary, overtime, bonus,
  13th salary) worked out with the payroll rule set in force on the first day of the month. By
  default it holds every employee employed in the month at their monthly salary, with the 13th
  salary in December for those who are paid one.
- **The year to date** of each employee comes from the live pay runs of the same year; a month of
  the year without a pay run (before the payroll was kept here) is assumed paid at the regular
  salary, and the preview says which months were assumed.
- **Preparing** a run creates one **draft** journal entry through the ledger's public interface:
  Dr 6000 gross pay, Dr 6010 the employer's contributions, Cr 2140 net pay, PAYE and each
  contribution (one line each, with a reference such as ``PAYROLL-SI``). It follows the normal
  approval and posting; this module never posts. A month has one live run; if its entry is voided,
  rejected or reversed, the run is cancelled when the month is prepared again.
- **A payment** (net pay, contributions or PAYE) is prepared once the run's entry is posted, as a
  draft entry from a bank account: Dr 2140, Cr the bank's ledger account. Each kind is paid once;
  a payment whose entry ended can be prepared again.

Nothing is submitted anywhere; the rates are pending a professional's verification.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from fcp.core.errors import ConflictError, NotFoundError, ValidationFailedError
from fcp.modules.audit_log.api import record as audit
from fcp.modules.banking.api import active_bank_account
from fcp.modules.calendar.api import month_end
from fcp.modules.ledger.api import (
    Account,
    EntryInput,
    JournalEntry,
    LineInput,
    account_list,
    create_entry_draft,
)
from fcp.modules.taxrules.api import PayrollRules
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .calc import (
    PROVIDENT,
    ZERO,
    Days,
    Pay,
    Payslip,
    YearToDate,
    days_employed,
    month_salary,
    payslip,
)
from .models import Employee, PayRun, PayRunLine, PayRunPayment
from .services import MANAGE, READ, employee, employment, rules_for_month

SALARIES, EMPLOYER, LIABILITIES = "6000", "6010", "2140"
ENDED = (JournalEntry.Status.VOID, JournalEntry.Status.REJECTED)


def _invalid(name: str, message: str) -> ValidationFailedError:
    return ValidationFailedError(message, field_errors={name: [message]})


def _ended(entry: JournalEntry | None) -> bool:
    return entry is None or entry.status in ENDED or entry.reversed_by_entry_id is not None


def _entries(ids: Iterable[UUID]) -> dict[UUID, JournalEntry]:
    found = JournalEntry.objects.filter(id__in=list(ids)).select_related("journal")
    return {e.id: e for e in found}


def _ref(entry: JournalEntry | None) -> str:
    return f"{entry.journal.code}-{entry.entry_no}" if entry and entry.entry_no else ""


def _employed(e: Employee, first: date) -> bool:
    return e.started_on <= month_end(first) and (e.left_on is None or e.left_on >= first)


def _days(e: Employee, first: date) -> Days:
    return days_employed(first, e.started_on, e.left_on)


# --- the year to date -----------------------------------------------------------------------


def _live_runs(entity_id: UUID, year: int, before: date) -> dict[int, PayRun]:
    """The live pay runs of the year before ``before``, by month number."""
    found = list(
        PayRun.objects.filter(legal_entity_id=entity_id, month__year=year, month__lt=before,
                              cancelled_at__isnull=True).prefetch_related("lines")
    )  # fmt: skip
    entries = _entries(r.entry_id for r in found)
    return {r.month.month: r for r in found if not _ended(entries.get(r.entry_id))}


def _year_to_date(
    rules: PayrollRules, e: Employee, first: date, runs: dict[int, PayRun]
) -> tuple[YearToDate, list[int]]:
    """The employee's year before ``first``, and the months assumed paid at the salary."""
    ytd, assumed = YearToDate(), []
    work = employment(e, first.year)
    start = e.started_on.month if e.started_on.year == first.year else 1
    for month in range(start, first.month):
        run = runs.get(month)
        if run is not None:
            line = next((ln for ln in run.lines.all() if ln.employee_id == e.id), None)
            if line is not None:
                ytd = YearToDate(ytd.taxable + line.taxable, ytd.paye + line.paye,
                                 ytd.ghs_base + line.ghs_base,
                                 ytd.thirteenth_paid or line.thirteenth > 0)  # fmt: skip
        elif e.left_on is None or date(first.year, month, 1) <= e.left_on:
            days = _days(e, date(first.year, month, 1))
            pay = Pay(month_salary(e.monthly_salary, days),
                      benefits=month_salary(e.benefits_in_kind, days))  # fmt: skip
            ytd = payslip(rules, work, month, pay, ytd).after()
            assumed.append(month)
    return ytd, assumed


def employee_month(
    ctx: WorkspaceContext, entity_id: UUID, employee_id: UUID, month: date, pay: Pay
) -> tuple[Payslip, list[int]]:
    """One month's pay of one employee after the year's pay runs; nothing is saved."""
    e = employee(ctx, entity_id, employee_id)
    first = month.replace(day=1)
    if not _employed(e, first):
        raise _invalid("month", "The employee is not employed in this month.")
    rules = rules_for_month(ctx, entity_id, first)
    ytd, assumed = _year_to_date(rules, e, first, _live_runs(e.legal_entity_id, first.year, first))
    return payslip(rules, employment(e, first.year), first.month, pay, ytd), assumed


# --- preview and prepare ----------------------------------------------------------------------


@dataclass(frozen=True)
class LineRequest:
    employee_id: UUID
    salary: Decimal | None = None  # None: the monthly salary
    overtime: Decimal = ZERO
    bonus: Decimal = ZERO
    thirteenth: Decimal | None = None  # None: the default (December, if paid one)
    benefits: Decimal | None = None  # None: the employee's monthly benefits in kind


@dataclass(frozen=True)
class RunLine:
    employee: Employee
    slip: Payslip
    assumed_months: list[int]
    days: Days | None = None  # the calendar days employed, when not the whole month

    @property
    def ghs_base(self) -> Decimal:
        return next((ln.base for ln in self.slip.lines if ln.code == "GHS"), ZERO)


@dataclass(frozen=True)
class Posting:
    account: Account
    debit: Decimal
    credit: Decimal
    memo: str
    reference: str = ""


@dataclass(frozen=True)
class CodeTotal:
    code: str
    employee: Decimal
    employer: Decimal

    @property
    def total(self) -> Decimal:
        return self.employee + self.employer


@dataclass(frozen=True)
class RunPreview:
    month: date
    pay_date: date
    rules: PayrollRules
    lines: list[RunLine]
    postings: list[Posting] = field(default_factory=list)

    def _sum(self, attr: str) -> Decimal:
        return sum((getattr(ln.slip, attr) for ln in self.lines), ZERO)

    @property
    def gross(self) -> Decimal:
        return self._sum("gross")

    @property
    def employee_contributions(self) -> Decimal:
        return self._sum("employee_contributions")

    @property
    def employer_contributions(self) -> Decimal:
        return self._sum("employer_contributions")

    @property
    def paye(self) -> Decimal:
        return self._sum("paye")

    @property
    def net(self) -> Decimal:
        return self._sum("net")

    @property
    def by_code(self) -> list[CodeTotal]:
        return by_code((c.code, c.payer, c.amount) for ln in self.lines for c in ln.slip.lines)


def by_code(items: Iterable[tuple[str, str, Decimal]]) -> list[CodeTotal]:
    """Contribution totals by code, in the order they first appear."""
    totals: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for code, payer, amount in items:
        totals[code][payer] += amount
    return [CodeTotal(code, t["EMPLOYEE"], t["EMPLOYER"]) for code, t in totals.items()]


def _accounts(ctx: WorkspaceContext, entity_id: UUID) -> dict[str, Account]:
    found = {a.code: a for a in account_list(ctx, entity_id) if a.status == Account.Status.ACTIVE}
    missing = [c for c in (SALARIES, EMPLOYER, LIABILITIES) if c not in found]
    if missing:
        raise _invalid(
            "accounts",
            "The chart of accounts needs active accounts " + ", ".join(missing) + " (salaries "
            "6000, employer contributions 6010, payroll liabilities 2140) to prepare pay runs.",
        )
    return found


def _postings(accounts: dict[str, Account], preview: RunPreview) -> list[Posting]:
    label = f"{preview.month:%m/%Y}"
    liabilities = accounts[LIABILITIES]
    rows = [
        Posting(accounts[SALARIES], preview.gross, ZERO, f"Gross pay {label}"),
        Posting(accounts[EMPLOYER], preview.employer_contributions, ZERO,
                f"Employer contributions {label}"),
        Posting(liabilities, ZERO, preview.net, f"Net pay {label}", "PAYROLL-NET"),
        Posting(liabilities, ZERO, preview.paye, f"PAYE {label}", "PAYROLL-PAYE"),
        *[Posting(liabilities, ZERO, t.total, f"{t.code} {label}", f"PAYROLL-{t.code}")
          for t in preview.by_code],
    ]  # fmt: skip
    return [p for p in rows if p.debit or p.credit]


def _requests(
    entity_id: UUID, first: date, lines: Sequence[LineRequest] | None
) -> list[tuple[Employee, LineRequest]]:
    staff = {e.id: e for e in Employee.objects.filter(legal_entity_id=entity_id).order_by("code")}
    if lines is None:
        return [(e, LineRequest(e.id)) for e in staff.values() if _employed(e, first)]
    chosen: list[tuple[Employee, LineRequest]] = []
    for req in lines:
        e = staff.get(req.employee_id)
        if e is None:
            raise _invalid("lines", "An employee of the run is not an employee of this entity.")
        if any(c.id == e.id for c, _ in chosen):
            raise _invalid("lines", f"{e.code} is in the run twice.")
        if not _employed(e, first):
            raise _invalid("lines", f"{e.code} {e.name} is not employed in {first:%m/%Y}.")
        chosen.append((e, req))
    return sorted(chosen, key=lambda pair: pair[0].code)


def preview_run(
    ctx: WorkspaceContext, entity_id: UUID, month: date, *, pay_date: date | None = None,
    lines: Sequence[LineRequest] | None = None, permission: str = READ,
) -> RunPreview:  # fmt: skip
    """The month's pay run as it would be prepared; nothing is saved."""
    entity = get_entity(ctx, entity_id, permission)
    first = month.replace(day=1)
    rules = rules_for_month(ctx, entity_id, first)
    requests = _requests(entity.id, first, lines)
    if not requests:
        raise _invalid("lines", f"No employee is employed in {first:%m/%Y}.")
    runs = _live_runs(entity.id, first.year, first)
    result: list[RunLine] = []
    for e, req in requests:
        work = employment(e, first.year)
        thirteenth = req.thirteenth
        if thirteenth is None:
            # December, or a leaver's last month: the 13th salary for the months worked.
            due = first.month == work.last_month
            paid = e.thirteenth_salary and due and work.thirteenth is not None
            thirteenth = work.thirteenth if paid and work.thirteenth else ZERO
        days = _days(e, first)
        salary = month_salary(e.monthly_salary, days) if req.salary is None else req.salary
        benefits = (month_salary(e.benefits_in_kind, days) if req.benefits is None
                    else req.benefits)  # fmt: skip
        pay = Pay(salary, req.overtime, req.bonus, thirteenth, benefits)
        ytd, assumed = _year_to_date(rules, e, first, runs)
        slip = payslip(rules, work, first.month, pay, ytd)
        result.append(RunLine(e, slip, assumed, None if days.full else days))
    preview = RunPreview(first, pay_date or month_end(first), rules, result)
    if preview.gross <= 0:
        raise _invalid("lines", "The run pays nothing.")
    return RunPreview(first, preview.pay_date, rules, result,
                      _postings(_accounts(ctx, entity.id), preview))  # fmt: skip


@dataclass(frozen=True)
class PaymentView:
    payment: PayRunPayment
    entry_status: str
    entry_ref: str
    covers: frozenset[UUID] = frozenset()  # net pay: the employees whose net pay it is

    @property
    def live(self) -> bool:
        return self.payment.cancelled_at is None and self.entry_status not in (
            "VOID", "REJECTED", "REVERSED", "MISSING")  # fmt: skip


@dataclass(frozen=True)
class RunView:
    run: PayRun
    entry_status: str  # the entry's status; REVERSED once reversed; MISSING if not found
    entry_ref: str
    lines: list[PayRunLine]
    payments: list[PaymentView]

    @property
    def live(self) -> bool:
        return self.run.cancelled_at is None and self.entry_status not in (
            "VOID", "REJECTED", "REVERSED", "MISSING")  # fmt: skip

    @property
    def by_code(self) -> list[CodeTotal]:
        return by_code(
            (c["code"], c["payer"], Decimal(c["amount"]))
            for ln in self.lines for c in ln.contributions
        )  # fmt: skip

    @property
    def net_paid(self) -> frozenset[UUID]:
        """The employees whose net pay a live net-pay payment covers."""
        return frozenset().union(
            *(
                p.covers
                for p in self.payments
                if p.live and p.payment.kind == PayRunPayment.Kind.NET
            )
        )


def _status(entry: JournalEntry | None) -> str:
    if entry is None:
        return "MISSING"
    return "REVERSED" if entry.reversed_by_entry_id is not None else str(entry.status)


def _covers(p: PayRunPayment, staff: dict[UUID, frozenset[UUID]]) -> frozenset[UUID]:
    if p.kind != PayRunPayment.Kind.NET:
        return frozenset()
    # A net-pay payment made before #304 recorded no ``covers``: it paid the whole run.
    return frozenset(UUID(i) for i in p.covers) if p.covers else staff.get(p.run_id, frozenset())


def run_views(found: list[PayRun]) -> list[RunView]:
    payments = list(PayRunPayment.objects.filter(run__in=found).order_by("created_at"))
    entries = _entries([r.entry_id for r in found] + [p.entry_id for p in payments])
    by_run: dict[UUID, list[PaymentView]] = defaultdict(list)
    staff = {r.id: frozenset(ln.employee_id for ln in r.lines.all()) for r in found}
    for p in payments:
        entry = entries.get(p.entry_id)
        by_run[p.run_id].append(PaymentView(p, _status(entry), _ref(entry), _covers(p, staff)))
    return [
        RunView(r, _status(entries.get(r.entry_id)), _ref(entries.get(r.entry_id)),
                sorted(r.lines.all(), key=lambda ln: ln.employee.code), by_run[r.id])
        for r in found
    ]  # fmt: skip


def runs(ctx: WorkspaceContext, entity_id: UUID) -> list[RunView]:
    """The entity's pay runs, newest first, with the status of their entries."""
    entity = get_entity(ctx, entity_id, READ)
    found = list(
        PayRun.objects.filter(legal_entity_id=entity.id)
        .prefetch_related("lines__employee")
        .order_by("-month", "-created_at")
    )
    return run_views(found)


def run(ctx: WorkspaceContext, entity_id: UUID, run_id: UUID) -> RunView:
    entity = get_entity(ctx, entity_id, READ)
    found = (
        PayRun.objects.filter(legal_entity_id=entity.id, id=run_id)
        .prefetch_related("lines__employee")
        .first()
    )
    if found is None:
        raise NotFoundError("Pay run not found.")
    return run_views([found])[0]


def _cancel(obj: PayRun | PayRunPayment) -> None:
    obj.cancelled_at = timezone.now()
    obj.save(update_fields=["cancelled_at"])


def _release(entity_id: UUID, first: date) -> None:
    """Cancel the month's run if its entry ended; refuse while it is still live."""
    current = (
        PayRun.objects.select_for_update()
        .filter(legal_entity_id=entity_id, month=first, cancelled_at__isnull=True)
        .first()
    )
    if current is None:
        return
    view = run_views([current])[0]
    if view.live:
        where = f" as {view.entry_ref}" if view.entry_ref else ""
        raise ConflictError(
            f"The pay run for {first:%m/%Y} is already prepared{where}; its entry is "
            f"{view.entry_status.lower()}. Void, reject or reverse that entry to run the month "
            "again."
        )
    if any(p.live for p in view.payments):
        raise ConflictError(
            f"The pay run for {first:%m/%Y} has payments whose entries are still live. Reverse "
            "or void them before running the month again."
        )
    for p in view.payments:
        if p.payment.cancelled_at is None:
            _cancel(p.payment)
    _cancel(current)


def _audit(ctx: WorkspaceContext, action: str, subject: str, subject_id: UUID,
           entity_id: UUID, **changes: object) -> None:  # fmt: skip
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action=f"payroll.{action}",
        subject_type=subject,
        subject_id=subject_id,
        entity_id=entity_id,
        changes={k: str(v) for k, v in changes.items()},
    )


@transaction.atomic
def prepare_run(
    ctx: WorkspaceContext, entity_id: UUID, month: date, *, pay_date: date | None = None,
    lines: Sequence[LineRequest] | None = None,
) -> RunView:  # fmt: skip
    """Prepare the month's pay run as a draft journal entry (see the module text)."""
    entity = get_entity(ctx, entity_id, MANAGE)
    first = month.replace(day=1)
    _release(entity.id, first)
    preview = preview_run(ctx, entity.id, first, pay_date=pay_date, lines=lines,
                          permission=MANAGE)  # fmt: skip
    count = len(preview.lines)
    entry = create_entry_draft(ctx, entity.id, EntryInput(
        accounting_date=preview.pay_date,
        description=f"Payroll {first:%m/%Y} ({count} employee{'' if count == 1 else 's'}, "
                    f"rule set {preview.rules.id})",
        lines=[LineInput(p.account.id, debit=f"{p.debit:.2f}", credit=f"{p.credit:.2f}",
                         memo=p.memo, reference=p.reference) for p in preview.postings],
    ))  # fmt: skip
    try:
        with transaction.atomic():
            new = PayRun.objects.create(
                tenant=ctx.tenant, legal_entity_id=entity.id, month=first,
                pay_date=preview.pay_date, rules=preview.rules.as_refs(), entry_id=entry.id,
                gross=preview.gross, employee_contributions=preview.employee_contributions,
                employer_contributions=preview.employer_contributions, paye=preview.paye,
                net=preview.net, prepared_by=ctx.user,
            )  # fmt: skip
    except IntegrityError:
        raise ConflictError(f"The pay run for {first:%m/%Y} was just prepared.") from None
    PayRunLine.objects.bulk_create(
        PayRunLine(
            tenant=ctx.tenant, run=new, employee=ln.employee, salary=ln.slip.pay.salary,
            overtime=ln.slip.pay.overtime, bonus=ln.slip.pay.bonus,
            thirteenth=ln.slip.pay.thirteenth, gross=ln.slip.gross,
            contributions=[{"code": c.code, "payer": c.payer, "base": f"{c.base:.2f}",
                            "rate": str(c.rate), "amount": f"{c.amount:.2f}"}
                           for c in ln.slip.lines],
            employee_contributions=ln.slip.employee_contributions,
            employer_contributions=ln.slip.employer_contributions, taxable=ln.slip.taxable,
            ghs_base=ln.ghs_base, paye=ln.slip.paye, net=ln.slip.net,
            days=ln.days.employed if ln.days else None, benefits=ln.slip.pay.benefits,
        )
        for ln in preview.lines
    )  # fmt: skip
    _audit(ctx, "run.prepared", "pay_run", new.id, entity.id, month=first.isoformat(),
           employees=count, gross=f"{new.gross:.2f}", net=f"{new.net:.2f}",
           paye=f"{new.paye:.2f}", rules=preview.rules.id, entry=entry.id)  # fmt: skip
    return run(ctx, entity.id, new.id)


# --- payments ---------------------------------------------------------------------------------

KIND_LABELS: dict[str, str] = {
    PayRunPayment.Kind.NET: "net pay",
    PayRunPayment.Kind.CONTRIBUTIONS: "contributions",
    PayRunPayment.Kind.PROVIDENT: "provident fund contributions",
    PayRunPayment.Kind.PAYE: "PAYE",
}


def _payment_postings(
    view: RunView, kind: str, paying: list[PayRunLine]
) -> list[tuple[Decimal, str, str]]:
    """(amount, memo, reference) of each line debited to payroll liabilities."""
    label = f"{view.run.month:%m/%Y}"
    if kind == PayRunPayment.Kind.NET:
        who = f" {paying[0].employee.code}" if len(paying) == 1 else ""
        net = sum((ln.net for ln in paying), ZERO)
        rows = [(net, f"Net pay {label}{who}", "PAYROLL-NET")]
    elif kind == PayRunPayment.Kind.PAYE:
        rows = [(view.run.paye, f"PAYE {label}", "PAYROLL-PAYE")]
    else:
        # The provident fund is paid to the fund, the other contributions to the authorities.
        fund = kind == PayRunPayment.Kind.PROVIDENT
        rows = [(t.total, f"{t.code} {label}", f"PAYROLL-{t.code}") for t in view.by_code
                if (t.code == PROVIDENT) == fund]  # fmt: skip
    return [r for r in rows if r[0] > 0]


def _paying(view: RunView, employee_id: UUID | None) -> list[PayRunLine]:
    """The lines whose net pay a new payment pays: one employee's, or everyone's not yet paid."""
    paid = view.net_paid
    if employee_id is None:
        return [ln for ln in view.lines if ln.employee_id not in paid]
    line = next((ln for ln in view.lines if ln.employee_id == employee_id), None)
    if line is None:
        raise _invalid("employee_id", "The employee is not in this pay run.")
    if employee_id in paid:
        raise ConflictError(f"The net pay of {line.employee.code} {line.employee.name} is "
                            "already prepared or paid.")  # fmt: skip
    return [line]


@transaction.atomic
def prepare_payment(  # noqa: PLR0913 (keyword-only details of the payment)
    ctx: WorkspaceContext, entity_id: UUID, run_id: UUID, *, kind: str, bank_account_id: UUID,
    paid_on: date, employee_id: UUID | None = None,
) -> RunView:  # fmt: skip
    """Prepare the payment of a posted run's net pay (everyone's not yet paid, or one
    employee's), contributions or PAYE as a draft entry."""
    entity = get_entity(ctx, entity_id, MANAGE)
    if kind not in PayRunPayment.Kind.values:
        raise _invalid("kind", "Choose NET, CONTRIBUTIONS, PROVIDENT or PAYE.")
    if employee_id is not None and kind != PayRunPayment.Kind.NET:
        raise _invalid("employee_id", "Only net pay is paid to one employee.")
    locked = PayRun.objects.select_for_update().filter(legal_entity_id=entity.id, id=run_id).first()
    if locked is None:
        raise NotFoundError("Pay run not found.")
    view = run(ctx, entity.id, run_id)
    if not view.live or view.entry_status != JournalEntry.Status.POSTED:
        raise ConflictError("The pay run's entry must be posted before its payments.")
    net = kind == PayRunPayment.Kind.NET
    for p in view.payments:
        if p.payment.kind != kind or p.payment.cancelled_at is not None:
            continue
        if p.live and not net:
            where = f" as {p.entry_ref}" if p.entry_ref else ""
            raise ConflictError(f"The {KIND_LABELS[kind]} of this run is already prepared{where}.")
        if not p.live:
            _cancel(p.payment)
    paying = _paying(view, employee_id) if net else []
    if net and not paying:
        raise ConflictError("The net pay of everyone in this run is already prepared or paid.")
    rows = _payment_postings(view, kind, paying)
    if not rows:
        raise _invalid("kind", f"There is no {KIND_LABELS[kind]} to pay in this run.")
    bank = active_bank_account(ctx, entity.id, bank_account_id)
    liabilities = _accounts(ctx, entity.id)[LIABILITIES]
    amount = sum((r[0] for r in rows), ZERO)
    label = f"{view.run.month:%m/%Y}"
    what = KIND_LABELS[kind]
    if employee_id is not None:
        what += f" of {paying[0].employee.code} {paying[0].employee.name}"
    entry = create_entry_draft(ctx, entity.id, EntryInput(
        accounting_date=paid_on,
        description=f"Payroll {label}: {what} paid from {bank.name}"[:200],
        lines=[*[LineInput(liabilities.id, debit=f"{a:.2f}", memo=m, reference=r)
                 for a, m, r in rows],
               LineInput(bank.ledger_account_id, credit=f"{amount:.2f}",
                         memo=f"Payroll {label}: {what}"[:200])],
    ))  # fmt: skip
    payment = PayRunPayment.objects.create(
        tenant=ctx.tenant, run=locked, kind=kind, bank_account_id=bank_account_id,
        paid_on=paid_on, amount=amount, entry_id=entry.id, prepared_by=ctx.user,
        employee_id=employee_id, covers=[str(ln.employee_id) for ln in paying],
    )  # fmt: skip
    _audit(ctx, "payment.prepared", "pay_run_payment", payment.id, entity.id, run=locked.id,
           kind=kind, amount=f"{amount:.2f}", entry=entry.id,
           employees=len(paying) if net else "")  # fmt: skip
    return run(ctx, entity.id, run_id)
