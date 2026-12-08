"""Net pay as a SEPA file and payslips by e-mail (#306): the file is a pain.001 credit transfer
of the payment's employees from the bank account's IBAN, never sent by the app; payslips go only
to confirmed employees of a posted run, each attempt recorded and audited."""

from decimal import Decimal
from typing import Any
from uuid import UUID
from xml.etree import ElementTree as ET

import pytest

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent
from fcp.modules.payroll.delivery import sepa_text

from ..ledger.conftest import books, join
from ..ledger.test_closing import no_approval
from ..ledger.test_entries import act
from .test_employees import body

pytestmark = pytest.mark.django_db
__all__ = ["books"]

NS = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.03"}
COMPANY_IBAN = "CY17002001280000001200527600"
ELENI_IBAN, NIKOS_IBAN = "DE89370400440532013000", "GR1601101250000000012300695"


def parse(content: bytes) -> ET.Element:
    """Our own generated file, not untrusted input."""
    return ET.fromstring(content)  # noqa: S314


@pytest.fixture
def paid(books: dict[str, Any]) -> dict[str, Any]:
    """January 2026 posted for Eleni and Nikos; everyone's net pay prepared from the bank."""
    no_approval(books)
    c, base = books["client"], books["base"]
    eleni = c.post_json(f"{base}/payroll/employees",
                        body(iban="de89 3704 0044 0532 0130 00", email="eleni@example.test",
                             name="Ελένη Demo")).json()  # fmt: skip
    nikos = c.post_json(f"{base}/payroll/employees",
                        body(code="E02", name="Nikos Demo", monthly_salary="2000.00",
                             iban=NIKOS_IBAN)).json()  # fmt: skip
    bank = c.post_json(f"{base}/bank-accounts",
                       {"ledger_account_id": books["accounts"]["1300"]["id"],
                        "name": "Current account", "iban": COMPANY_IBAN}).json()  # fmt: skip
    run = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"}).json()
    assert act(books, run["entry_id"], "post").status_code == 200
    url = f"{base}/payroll/runs/{run['id']}/payments"
    made = c.post_json(url, {"kind": "NET", "bank_account_id": bank["id"],
                             "paid_on": "2026-01-30"})  # fmt: skip
    assert made.status_code == 201, made.content
    [payment] = made.json()["payments"]
    return {**books, "eleni": eleni, "nikos": nikos, "bank": bank, "run": made.json(),
            "payment": payment}  # fmt: skip


def test_employees_keep_a_checked_iban_and_an_address(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    spaced = "de89 3704 0044 0532 0130 00"
    made = c.post_json(f"{base}/payroll/employees",
                       body(iban=spaced, email="eleni@example.test"))  # fmt: skip
    assert made.status_code == 201, made.content
    assert (made.json()["iban"], made.json()["email"]) == (ELENI_IBAN, "eleni@example.test")
    wrong = c.post_json(f"{base}/payroll/employees",
                        body(code="E02", iban="DE89370400440532013001"))  # fmt: skip
    assert (wrong.status_code, list(wrong.json()["errors"])) == (422, ["iban"])
    bad = c.post_json(f"{base}/payroll/employees", body(code="E03", email="not-an-address"))
    assert (bad.status_code, list(bad.json()["errors"])) == (422, ["email"])


def test_the_text_is_written_in_the_sepa_character_set() -> None:
    assert sepa_text("Ελένη Χατζη", 70) == (
        "Eleni Chatzi")  # fmt: skip
    assert sepa_text("Café & Sons Ltd  <ok>", 70) == "Cafe Sons Ltd ok"
    assert sepa_text("x" * 50, 35) == "x" * 35


def test_net_pay_as_a_sepa_file(paid: dict[str, Any]) -> None:
    c, base = paid["client"], paid["base"]
    url = f"{base}/payroll/runs/{paid['run']['id']}/payments/{paid['payment']['id']}/sepa"
    got = c.get(url)
    assert got.status_code == 200, got.content
    assert got["Content-Disposition"].endswith('sepa-net-pay-2026-01.xml"')
    doc = parse(got.content)
    nets = {ln["employee_code"]: ln["net"] for ln in paid["run"]["lines"]}

    def text(path: str, at: ET.Element = doc) -> str:
        found = at.find(path, NS)
        assert found is not None, path
        return found.text or ""

    assert text("p:CstmrCdtTrfInitn/p:GrpHdr/p:NbOfTxs") == "2"
    assert text("p:CstmrCdtTrfInitn/p:GrpHdr/p:CtrlSum") == paid["payment"]["amount"]
    info = doc.find("p:CstmrCdtTrfInitn/p:PmtInf", NS)
    assert info is not None
    assert text("p:ReqdExctnDt", info) == "2026-01-30"
    assert text("p:DbtrAcct/p:Id/p:IBAN", info) == COMPANY_IBAN
    assert text("p:PmtTpInf/p:CtgyPurp/p:Cd", info) == "SALA"
    txs = info.findall("p:CdtTrfTxInf", NS)
    got_txs = {
        text("p:PmtId/p:EndToEndId", t): (
            text("p:Cdtr/p:Nm", t), text("p:CdtrAcct/p:Id/p:IBAN", t), text("p:Amt/p:InstdAmt", t))
        for t in txs
    }  # fmt: skip
    assert got_txs == {"SAL-202601-E01": ("Eleni Demo", ELENI_IBAN, nets["E01"]),
                       "SAL-202601-E02": ("Nikos Demo", NIKOS_IBAN, nets["E02"])}  # fmt: skip
    assert sum(Decimal(v[2]) for v in got_txs.values()) == Decimal(paid["payment"]["amount"])
    # The same payment, the same message id: a bank that checks duplicates refuses it twice.
    again = parse(c.get(url).content)
    assert text("p:CstmrCdtTrfInitn/p:GrpHdr/p:MsgId", again) == text(
        "p:CstmrCdtTrfInitn/p:GrpHdr/p:MsgId")  # fmt: skip
    set_context(tenant_id=UUID(paid["ws"]["id"]))
    exported = AuditEvent.objects.filter(action="payroll.exported",
                                         changes__filename="sepa-net-pay-2026-01.xml")  # fmt: skip
    assert exported.count() == 2


def test_no_file_without_every_iban_or_for_other_payments(
    paid: dict[str, Any], make_user: Any, api_client: Any
) -> None:
    c, base, run = paid["client"], paid["base"], paid["run"]
    url = f"{base}/payroll/runs/{run['id']}/payments"
    nikos = paid["nikos"]
    fields = {k: v for k, v in nikos.items() if k != "id"}
    assert c.put_json(f"{base}/payroll/employees/{nikos['id']}",
                      {**fields, "iban": ""}).status_code == 200  # fmt: skip
    missing = c.get(f"{url}/{paid['payment']['id']}/sepa")
    assert missing.status_code == 422
    assert "E02" in missing.json()["errors"]["iban"][0]
    paye = c.post_json(url, {"kind": "PAYE", "bank_account_id": paid["bank"]["id"],
                             "paid_on": "2026-02-10"}).json()  # fmt: skip
    paye_id = next(p["id"] for p in paye["payments"] if p["kind"] == "PAYE")
    assert c.get(f"{url}/{paye_id}/sepa").status_code == 422
    viewer = join(c, paid["ws"]["slug"], make_user("viewer@example.test"), api_client,
                  "read_only")  # fmt: skip
    assert viewer.get(f"{url}/{paid['payment']['id']}/sepa").status_code == 403
    # A voided payment has no file.
    assert act(paid, paid["payment"]["entry_id"], "void").status_code == 200
    assert c.get(f"{url}/{paid['payment']['id']}/sepa").status_code == 422


def test_payslips_are_emailed_only_when_confirmed(paid: dict[str, Any], mailoutbox: Any) -> None:
    c, base, run = paid["client"], paid["base"], paid["run"]
    url = f"{base}/payroll/runs/{run['id']}/payslip-emails"
    who = c.get(url)
    assert who.status_code == 200, who.content
    assert [(r["employee_code"], r["email"], r["last"]) for r in who.json()] == [
        ("E01", "eleni@example.test", None), ("E02", "", None)]  # fmt: skip
    eleni, nikos = paid["eleni"]["id"], paid["nikos"]["id"]

    assert c.post_json(url, {"employee_ids": [eleni]}).status_code == 422  # not confirmed
    no_address = c.post_json(url, {"employee_ids": [eleni, nikos], "confirm": True})
    assert no_address.status_code == 422
    assert "E02" in no_address.json()["errors"]["employee_ids"][0]
    assert mailoutbox == []  # nothing is sent unless everything is right

    sent = c.post_json(url, {"employee_ids": [eleni], "confirm": True, "lang": "el"})
    assert sent.status_code == 200, sent.content
    assert [(e["address"], e["status"]) for e in sent.json()] == [("eleni@example.test", "SENT")]
    [mail] = mailoutbox
    assert mail.to == ["eleni@example.test"]
    assert "01/2026" in mail.subject
    [(filename, content, kind)] = mail.attachments
    assert (filename, kind) == ("payslips-2026-01-E01.pdf", "application/pdf")
    assert content.startswith(b"%PDF")
    net = next(ln["net"] for ln in run["lines"] if ln["employee_code"] == "E01")
    assert net not in mail.body  # the message itself has no amounts
    last = c.get(url).json()[0]["last"]
    assert (last["status"], last["address"]) == ("SENT", "eleni@example.test")
    set_context(tenant_id=UUID(paid["ws"]["id"]))
    assert AuditEvent.objects.filter(action="payroll.payslip.emailed").count() == 1


def test_a_failed_send_is_recorded(paid: dict[str, Any], monkeypatch: Any) -> None:
    from django.core.mail import EmailMessage  # noqa: PLC0415

    def refuse(self: Any, fail_silently: bool = False) -> int:
        raise ConnectionRefusedError("SMTP down")

    monkeypatch.setattr(EmailMessage, "send", refuse)
    c, base, run = paid["client"], paid["base"], paid["run"]
    url = f"{base}/payroll/runs/{run['id']}/payslip-emails"
    sent = c.post_json(url, {"employee_ids": [paid["eleni"]["id"]], "confirm": True})
    assert sent.status_code == 200
    [e] = sent.json()
    assert (e["status"], e["error"]) == ("FAILED", "ConnectionRefusedError: SMTP down")


def test_a_draft_run_is_not_emailed(books: dict[str, Any]) -> None:
    no_approval(books)
    c, base = books["client"], books["base"]
    eleni = c.post_json(f"{base}/payroll/employees", body(email="eleni@example.test")).json()
    run = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"}).json()
    sent = c.post_json(f"{base}/payroll/runs/{run['id']}/payslip-emails",
                       {"employee_ids": [eleni["id"]], "confirm": True})  # fmt: skip
    assert sent.status_code == 409
