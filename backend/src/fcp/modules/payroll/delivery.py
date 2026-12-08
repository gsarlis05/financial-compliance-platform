"""Getting net pay and payslips to employees (#306); nothing leaves without a user's action.

- **SEPA file.** A live net-pay payment of a pay run as a SEPA credit transfer file (ISO 20022
  ``pain.001.001.03``, category purpose and purpose ``SALA``), for the user to upload to the bank.
  The app initiates no payment. One transfer per employee the payment covers (their net pay, to
  the IBAN on the employee), from the IBAN of the bank account the payment was prepared from,
  on the payment's date, booked as one batch. Names and texts are written in the SEPA Latin
  character set (Greek transliterated). The message id is fixed per payment, so a bank that
  checks duplicates refuses the same file twice. Missing IBANs are named and nothing is produced.
- **Payslips by e-mail.** Only for a posted pay run, only to employees with an e-mail address,
  and only when the request confirms the send (the page asks first). Each employee gets their own
  payslip as a PDF attachment; the message itself has no amounts. Every attempt is recorded
  (sent or failed, with the error) and audited.
"""

import json
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from importlib import resources
from uuid import UUID
from xml.etree import ElementTree as ET

from django.core.mail import EmailMessage
from django.utils import timezone

from fcp.core.errors import ConflictError, NotFoundError, ValidationFailedError
from fcp.core.export.book import Lang
from fcp.modules.audit_log.api import record as audit
from fcp.modules.banking.api import bank_account_iban
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import Employee, PayRunLine, PayRunPayment, PayslipEmail
from .payslips import payslips_pdf
from .runs import RunView, run
from .services import MANAGE

PAIN = "urn:iso:std:iso:20022:tech:xsd:pain.001.001.03"
MAX_EMAILS = 200  # employees per send

_TEXT: dict[str, dict[str, str]] = json.loads(
    resources.files(__package__).joinpath("report_text.json").read_text("utf-8")
)["email"]


def _invalid(name: str, message: str) -> ValidationFailedError:
    return ValidationFailedError(message, field_errors={name: [message]})


def _audit(ctx: WorkspaceContext, action: str, subject: str, subject_id: UUID, entity_id: UUID,
           **changes: object) -> None:  # fmt: skip
    audit(tenant_id=ctx.tenant.id, actor_user_id=ctx.user.id, action=f"payroll.{action}",
          subject_type=subject, subject_id=subject_id, entity_id=entity_id,
          changes={k: str(v) for k, v in changes.items()})  # fmt: skip


# --- the SEPA character set ----------------------------------------------------------------------

# Greek letters (alpha to omega, final sigma included) in Latin, after accents are taken off.
_LATIN = ("a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "x", "o", "p", "r",
          "s", "s", "t", "y", "f", "ch", "ps", "o")  # fmt: skip
_GREEK = dict(zip(range(0x3B1, 0x3CA), _LATIN, strict=True))
_ALLOWED = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/-?:().,'+ ")


def sepa_text(text: str, limit: int) -> str:
    """``text`` in the SEPA Latin character set: accents taken off, Greek transliterated, any
    other character a space; spaces collapsed; at most ``limit`` characters."""
    out = []
    for ch in unicodedata.normalize("NFD", text):
        if unicodedata.combining(ch):
            continue
        latin = _GREEK.get(ord(ch.lower()))
        if latin is not None:
            out.append(latin.capitalize() if ch.isupper() else latin)
        else:
            out.append(ch if ch in _ALLOWED else " ")
    return " ".join("".join(out).split())[:limit].strip()


# --- the SEPA file -------------------------------------------------------------------------------


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, tag, attrs)
    if text is not None:
        el.text = text
    return el


def _path(parent: ET.Element, tags: str, text: str) -> None:
    *outer, last = tags.split("/")
    for tag in outer:
        parent = _sub(parent, tag)
    _sub(parent, last, text)


@dataclass(frozen=True)
class Transfer:
    line: PayRunLine
    iban: str
    amount: Decimal


def _transfers(view: RunView, payment: PayRunPayment, covers: frozenset[UUID]) -> list[Transfer]:
    lines = [ln for ln in view.lines if ln.employee_id in covers and ln.net > 0]
    missing = [ln.employee.code for ln in lines if not ln.employee.iban]
    if missing:
        raise _invalid("iban", f"Enter the IBAN of {', '.join(sorted(missing))} first.")
    transfers = [Transfer(ln, ln.employee.iban, ln.net) for ln in lines]
    if sum((t.amount for t in transfers), Decimal(0)) != payment.amount:
        raise ConflictError("The payment's amount no longer matches its employees' net pay.")
    return transfers


def _document(entity_name: str, view: RunView, payment: PayRunPayment, debtor_iban: str,
              transfers: list[Transfer], created: datetime) -> bytes:  # fmt: skip
    doc = ET.Element("Document", {"xmlns": PAIN})
    root = _sub(doc, "CstmrCdtTrfInitn")
    count, total = str(len(transfers)), f"{payment.amount:.2f}"
    name = sepa_text(entity_name, 70) or "Employer"
    month = f"{view.run.month:%m/%Y}"
    header = _sub(root, "GrpHdr")
    _sub(header, "MsgId", f"FCP-{payment.id.hex[:24]}")
    _sub(header, "CreDtTm", created.replace(microsecond=0, tzinfo=None).isoformat())
    _sub(header, "NbOfTxs", count)
    _sub(header, "CtrlSum", total)
    _path(header, "InitgPty/Nm", name)
    info = _sub(root, "PmtInf")
    _sub(info, "PmtInfId", f"PAY-{view.run.month:%Y%m}-{payment.id.hex[:16]}")
    _sub(info, "PmtMtd", "TRF")
    _sub(info, "BtchBookg", "true")
    _sub(info, "NbOfTxs", count)
    _sub(info, "CtrlSum", total)
    kind = _sub(info, "PmtTpInf")
    _path(kind, "SvcLvl/Cd", "SEPA")
    _path(kind, "CtgyPurp/Cd", "SALA")
    _sub(info, "ReqdExctnDt", payment.paid_on.isoformat())
    _path(info, "Dbtr/Nm", name)
    _path(info, "DbtrAcct/Id/IBAN", debtor_iban)
    _path(info, "DbtrAgt/FinInstnId/Othr/Id", "NOTPROVIDED")  # IBAN only: no BIC needed
    _sub(info, "ChrgBr", "SLEV")
    for t in transfers:
        tx = _sub(info, "CdtTrfTxInf")
        e2e = sepa_text(f"SAL-{view.run.month:%Y%m}-{t.line.employee.code}", 35)
        _path(tx, "PmtId/EndToEndId", e2e)
        _sub(_sub(tx, "Amt"), "InstdAmt", f"{t.amount:.2f}", Ccy="EUR")
        _path(tx, "Cdtr/Nm", sepa_text(t.line.employee.name, 70) or t.line.employee.code)
        _path(tx, "CdtrAcct/Id/IBAN", t.iban)
        _path(tx, "Purp/Cd", "SALA")
        _path(tx, "RmtInf/Ustrd", sepa_text(f"Salary {month} {entity_name}", 140))
    ET.indent(doc)
    body: bytes = ET.tostring(doc, encoding="utf-8", xml_declaration=False)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + body


def sepa_file(ctx: WorkspaceContext, entity_id: UUID, run_id: UUID,
              payment_id: UUID) -> tuple[bytes, str]:  # fmt: skip
    """A live net-pay payment as a ``pain.001`` file and its file name; audited."""
    entity = get_entity(ctx, entity_id, MANAGE)
    if entity.functional_currency != "EUR":
        raise _invalid("payment_id", "A SEPA file is in euro; this entity's currency is not.")
    view = run(ctx, entity.id, run_id)
    found = next((p for p in view.payments if p.payment.id == payment_id), None)
    if found is None:
        raise NotFoundError("Payment not found in this pay run.")
    if found.payment.kind != PayRunPayment.Kind.NET or not found.live:
        raise _invalid("payment_id", "Only a live net-pay payment has a SEPA file.")
    debtor = bank_account_iban(ctx, entity.id, found.payment.bank_account_id)
    if not debtor:
        raise _invalid("bank_account_id", "Enter the IBAN of the bank account it is paid from.")
    transfers = _transfers(view, found.payment, found.covers)
    xml = _document(entity.legal_name, view, found.payment, debtor, transfers, timezone.now())
    who = f"-{found.payment.employee.code}" if found.payment.employee_id else ""  # type: ignore[union-attr]
    filename = f"sepa-net-pay-{view.run.month:%Y-%m}{who}.xml"
    _audit(ctx, "exported", "report", run_id, entity.id, filename=filename,
           payment=payment_id, transfers=len(transfers))  # fmt: skip
    return xml, filename


# --- payslips by e-mail --------------------------------------------------------------------------


@dataclass(frozen=True)
class Recipient:
    employee: Employee
    last: PayslipEmail | None  # the latest attempt for this run


def recipients(ctx: WorkspaceContext, entity_id: UUID, run_id: UUID) -> list[Recipient]:
    """The run's employees, with their e-mail address and the latest payslip e-mail sent."""
    entity = get_entity(ctx, entity_id, MANAGE)
    view = run(ctx, entity.id, run_id)
    latest: dict[UUID, PayslipEmail] = {}
    for e in PayslipEmail.objects.filter(run_id=run_id).order_by("created_at"):
        latest[e.employee_id] = e
    return [Recipient(ln.employee, latest.get(ln.employee_id)) for ln in view.lines]


def _message(entity_name: str, view: RunView, employee: Employee, lang: Lang) -> tuple[str, str]:
    t = _TEXT[lang]
    month = f"{view.run.month:%m/%Y}"
    return (t["subject"].format(month=month, entity=entity_name),
            t["body"].format(month=month, entity=entity_name, name=employee.name))  # fmt: skip


def email_payslips(ctx: WorkspaceContext, entity_id: UUID, run_id: UUID, employee_ids: list[UUID],
                   *, lang: Lang, confirmed: bool) -> list[PayslipEmail]:  # fmt: skip
    """E-mail each employee their payslip of a posted run, once the user has confirmed the send.
    Everything is checked before anything is sent; each attempt is recorded and audited."""
    if not confirmed:
        raise _invalid("confirm", "Confirm the send: payslips go to each employee's e-mail.")
    entity = get_entity(ctx, entity_id, MANAGE)
    view = run(ctx, entity.id, run_id)
    if not view.live or view.entry_status != "POSTED":
        raise ConflictError("Payslips are e-mailed once the pay run's entry is posted.")
    wanted = list(dict.fromkeys(employee_ids))
    if not wanted or len(wanted) > MAX_EMAILS:
        raise _invalid("employee_ids", f"Choose 1 to {MAX_EMAILS} employees.")
    lines = {ln.employee_id: ln for ln in view.lines}
    if any(i not in lines for i in wanted):
        raise _invalid("employee_ids", "Every employee must be in this pay run.")
    missing = [lines[i].employee.code for i in wanted if not lines[i].employee.email]
    if missing:
        raise _invalid("employee_ids", f"No e-mail address for {', '.join(missing)}.")
    sent = []
    for i in wanted:
        employee = lines[i].employee
        pdf, filename = payslips_pdf(ctx, entity.id, run_id, employee_id=i, lang=lang,
                                     generated=timezone.localtime())  # fmt: skip
        subject, body = _message(entity.legal_name, view, employee, lang)
        record = PayslipEmail(tenant=ctx.tenant, run_id=run_id, employee=employee,
                              address=employee.email, lang=lang, sent_by=ctx.user)  # fmt: skip
        try:
            message = EmailMessage(subject, body, to=[employee.email])
            message.attach(filename, pdf, "application/pdf")
            message.send(fail_silently=False)
            record.status = PayslipEmail.Status.SENT
        except Exception as failure:  # noqa: BLE001 (any transport error is recorded and shown)
            record.status = PayslipEmail.Status.FAILED
            record.error = f"{type(failure).__name__}: {failure}"[:500]
        record.save()
        _audit(ctx, "payslip.emailed", "employee", employee.id, entity.id, run=run_id,
               status=record.status, month=f"{view.run.month:%m/%Y}")  # fmt: skip
        sent.append(record)
    return sent
