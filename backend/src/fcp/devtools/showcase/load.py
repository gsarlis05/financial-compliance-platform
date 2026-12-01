"""Load the showcase company into a workspace owned by a real user, through the public API.

Everything goes through the same HTTP API the screens use (in-process, Django's test client), so
permissions, row-level security, the database guards and the audit trail all apply. The
workspace is a one-person workspace: its owner prepares and approves, and every approval is
recorded as self-approved, as in version 1 on the owner's computer.

What it leaves behind, as of 1 December 2026:
- 2025 closed, with its corporate tax estimate; 2026 posted to 30 November, January to September
  locked and October soft-closed;
- seven VAT quarters prepared, finalised, recorded as filed (fictional references) and settled;
- 23 monthly bank statements imported, matched and reconciled to October; three November lines
  left to resolve, and two supplier bills waiting for approval;
- the fixed-asset register with monthly depreciation, the equipment loan, a 2026 budget, goals,
  a 13-week cash forecast, a plan to the end of 2028 with its projection, three scenarios and the
  October management pack.

Synthetic data only (ADR-0010).
"""

import io
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from fcp.devtools.demo.camt import Txn, camt053
from fcp.devtools.demo.walkthrough import DemoClient, DemoStepError
from fcp.devtools.synthetic.schedules import add_months, month_end
from fcp.modules.identity.api import User

from . import books as b

Say = Callable[[str], None]
CENT = Decimal("0.01")


@dataclass
class Result:
    slug: str
    entity_id: str
    posted: int = 0
    steps: list[str] = field(default_factory=list)


def _pdf(title: str, lines: list[str]) -> bytes:
    """A one-page invoice image for an entry (fictional, marked as such)."""
    from reportlab.lib.pagesizes import A4  # noqa: PLC0415
    from reportlab.pdfgen import canvas  # noqa: PLC0415

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=True)
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(72, 770, title)
    pdf.setFont("Helvetica", 10)
    pdf.drawString(72, 752, "Fictional document for the Olive Coast Roasters showcase.")
    y = 720
    for text in lines:
        pdf.drawString(72, y, text)
        y -= 16
    pdf.save()
    return buffer.getvalue()


class Loader:
    def __init__(self, user: User, host: str, say: Say) -> None:
        self.c = DemoClient(user, host)
        self.say = say
        self.result = Result("", "")
        self.bank_lines: list[Txn] = []
        self.registered: set[str] = set()

    # --- helpers --------------------------------------------------------------------------------

    def step(self, message: str) -> None:
        self.result.steps.append(message)
        self.say(f"✔ {message}")

    def lines(self, entry: b.Entry) -> list[dict[str, Any]]:
        out = []
        for ln in entry.lines:
            row: dict[str, Any] = {
                "account_id": self.acc[ln.account],
                "debit": f"{ln.debit:.2f}",
                "credit": f"{ln.credit:.2f}",
                "memo": ln.memo,
                "reference": ln.reference,
            }
            if ln.party:
                row["counterparty_id"] = self.party[ln.party]
            if ln.due:
                row["due_date"] = ln.due.isoformat()
            if ln.vat:
                row["vat_code_id"] = ln.vat
            out.append(row)
        return out

    def through(self, entry_id: str, *, submit_only: bool = False) -> dict[str, Any]:
        path = f"{self.base}/journal-entries/{entry_id}"
        self.c.call("POST", f"{path}/submit")
        if submit_only:
            return {}
        self.c.call("POST", f"{path}/approve")
        posted: dict[str, Any] = self.c.call("POST", f"{path}/post")
        self.result.posted += 1
        return posted

    def post(self, entry: b.Entry) -> str:
        made = self.c.call(
            "POST",
            f"{self.base}/journal-entries",
            {
                "accounting_date": entry.day.isoformat(),
                "description": entry.description,
                "lines": self.lines(entry),
            },
            201,
        )
        self.through(made["id"], submit_only=entry.submit_only)
        if entry.bank_text and not entry.submit_only:
            self.bank_lines.append(
                Txn(
                    entry.day,
                    entry.bank_amount,
                    entry.bank_text,
                    entry.bank_ref,
                    "",
                    f"OC{len(self.bank_lines) + 1:05d}",
                )
            )
        if entry.document:
            amount = sum((ln.credit for ln in entry.lines if ln.account == "2100"), Decimal(0))
            body = _pdf(
                entry.document,
                [
                    entry.description,
                    f"Date {entry.day:%d/%m/%Y}",
                    f"Total EUR {amount:,.2f} including VAT",
                ],
            )
            name = entry.document.lower().replace(" ", "-").replace("/", "-")[:80] + ".pdf"
            self.c.upload_document(f"{self.base}/documents", body, name, entry_id=made["id"])
        return str(made["id"])

    def balance(self, code: str, day: date) -> Decimal:
        tb = self.c.call("GET", f"{self.base}/reports/trial-balance?as_of={day.isoformat()}")
        row = next((r for r in tb["rows"] if r["code"] == code), None)
        return Decimal(row["balance"]) if row else Decimal(0)

    def simple(  # noqa: PLR0913 - a two-line entry and its bank line
        self,
        day: date,
        text: str,
        debit: str,
        credit: str,
        amount: Decimal,
        *,
        bank_text: str = "",
        bank_ref: str = "",
        vat: str = "",
    ) -> None:
        self.post(
            b.Entry(
                day,
                text,
                [b.Line(debit, debit=amount, vat=vat), b.Line(credit, credit=amount)],
                bank_text=bank_text,
                bank_ref=bank_ref,
            )
        )

    # --- set-up ---------------------------------------------------------------------------------

    def setup(self, books: b.Books) -> None:
        ws = self.c.call(
            "POST",
            "/api/workspaces",
            {"name": b.WORKSPACE, "kind": "BUSINESS", "entity_name": books.company},
            201,
        )
        self.slug = ws["slug"]
        entity = self.c.call("GET", f"/api/w/{self.slug}/entities")[0]
        self.entity_id = entity["id"]
        self.base = f"/api/w/{self.slug}/entities/{self.entity_id}"
        self.result.slug, self.result.entity_id = self.slug, self.entity_id
        self.c.call("PUT", f"/api/w/{self.slug}/one-person", {"enabled": True})
        accounts = self.c.call(
            "POST", f"{self.base}/accounts/apply-template", {"template": "cy_business"}, 201
        )
        self.acc = {a["code"]: a["id"] for a in accounts}
        self.years = {
            y: self.c.call("POST", f"{self.base}/fiscal-years", {"start_date": f"{y}-01-01"}, 201)
            for y in (2025, 2026)
        }
        self.c.call(
            "POST", f"{self.base}/account-mapping/apply-defaults", {"template": "cy_business"}
        )
        self.party: dict[str, str] = {}
        for p in (*books.customers, *books.suppliers):
            made = self.c.call(
                "POST",
                f"{self.base}/counterparties",
                {
                    "code": p.code,
                    "name": p.name,
                    "kind": p.kind,
                    "payment_terms_days": p.terms,
                    "vat_no": p.vat_no,
                    "country": p.vat_no[:2].replace("EL", "GR") if p.eu else "CY",
                },
                201,
            )
            self.party[p.code] = made["id"]
        self.c.call(
            "POST",
            f"{self.base}/vat-period-schemes",
            {
                "months": 3,
                "effective_from": "2025-01-01",
                "note": "Quarterly VAT periods (showcase)",
            },
            201,
        )
        self.step(
            f"workspace {self.slug}: {books.company}, one-person; chart of accounts, "
            f"FY2025 and FY2026, {len(self.party)} customers and suppliers, quarterly VAT"
        )

    # --- steps between entries ------------------------------------------------------------------

    def depreciation(self, books: b.Books, month: date) -> None:
        for a in books.assets:
            if a.code in self.registered or a.acquired > month_end(month):
                continue
            self.c.call(
                "POST",
                f"{self.base}/fixed-assets",
                {
                    "code": a.code,
                    "name": a.name,
                    "category": a.category,
                    "cost": f"{a.cost:.2f}",
                    "useful_life_months": a.life_months,
                    "acquired_on": a.acquired.isoformat(),
                    "available_on": a.acquired.isoformat(),
                    "asset_account_id": self.acc["1010"],
                    "accumulated_account_id": self.acc["1019"],
                    "expense_account_id": self.acc["6600"],
                },
                201,
            )
            self.registered.add(a.code)
        if not self.registered:
            return
        run = self.c.call(
            "POST", f"{self.base}/depreciation-runs", {"month": month.isoformat()}, 201
        )
        if run.get("entry_id"):
            self.through(run["entry_id"])

    def vat_quarter(self, quarter: date, day: date) -> None:
        report = self.c.call(
            "POST", f"{self.base}/vat-reports", {"period_start": quarter.isoformat()}, 201
        )
        url = f"{self.base}/vat-reports/{report['id']}"
        reviewed = self.c.call("POST", f"{url}/review", {})
        if reviewed["status"] != "REVIEWED":
            raise DemoStepError(f"VAT {quarter}: not reviewed: {reviewed.get('blockers')}")
        self.c.call("POST", f"{url}/finalise", {})
        label = f"{quarter.year}-Q{(quarter.month + 2) // 3}"
        self.c.call(
            "POST",
            f"{url}/filed",
            {
                "filed_on": day.isoformat(),
                "reference": f"EXAMPLE-{label}",
                "evidence": "Showcase: a fictional reference; nothing was sent anywhere",
            },
        )
        settled = self.c.call("POST", f"{url}/settlement", {}, 201)
        self.through(settled["entry_id"])

    def vat_payment(self, quarter: date) -> None:
        end = month_end(add_months(quarter, 2))
        owed = -self.balance("2120", end)  # a credit balance is VAT payable
        if owed <= 0:
            return  # a refund position is carried forward to the next quarter
        day = b._weekday(add_months(end, 1).replace(day=10) + timedelta(days=31))
        label = f"{quarter.year}-Q{(quarter.month + 2) // 3}"
        self.simple(
            day,
            f"VAT payment {label}",
            "2120",
            b.BANK,
            owed,
            bank_text="TAX DEPARTMENT VAT PAYMENT",
            bank_ref=f"VAT{label}",
            vat="CY:SETTLE:open",
        )

    def year_end(self, year: int) -> None:
        start, end = date(year, 1, 1), date(year, 12, 31)
        got = self.c.call(
            "GET", f"{self.base}/statements?date_from={start}&date_to={end}&comparative=none"
        )
        profit = Decimal(
            next(r["current"] for r in got["profit_and_loss"]["rows"] if r["code"] == "PL.RESULT")
        )
        rules = self.c.call("GET", f"{self.base}/tax-rules")
        rule = next(
            r
            for r in rules
            if date.fromisoformat(r["effective_from"]) <= end
            and (r["effective_to"] is None or date.fromisoformat(r["effective_to"]) >= end)
        )
        tax = (max(profit, Decimal(0)) * Decimal(rule["rate"])).quantize(CENT, ROUND_HALF_UP)
        self.simple(
            end,
            f"Corporate income tax {year} (estimate at the rate in the platform's tax rules)",
            "7500",
            "2130",
            tax,
        )
        fy = self.years[year]
        closing = self.c.call(
            "POST",
            f"{self.base}/fiscal-years/{fy['id']}/close",
            {"retained_earnings_account_id": self.acc["3200"]},
            201,
        )
        self.c.call("POST", f"{self.base}/journal-entries/{closing['id']}/approve", {})
        self.c.call("POST", f"{self.base}/journal-entries/{closing['id']}/post", {})
        self.lock(year, 12)
        self.step(
            f"{year}: profit before tax {profit:,.2f}, tax estimate {tax:,.2f}; year closed "
            "and its periods locked"
        )

    def tax_payment(self, year: int, day: date) -> None:
        owed = -self.balance("2130", day)
        if owed > 0:
            self.simple(
                day,
                f"Corporate income tax {year} paid",
                "2130",
                b.BANK,
                owed,
                bank_text="TAX DEPARTMENT INCOME TAX",
                bank_ref=f"CIT{year}",
            )

    def lock(self, year: int, last: int, soft: int | None = None) -> None:
        fy = next(
            y
            for y in self.c.call("GET", f"{self.base}/fiscal-years")
            if y["start_date"] == f"{year}-01-01"
        )
        for p in fy["periods"]:
            if p["is_adjustment"]:
                continue
            url = f"{self.base}/periods/{p['id']}/status"
            if p["number"] <= last and p["status"] != "LOCKED":
                if p["status"] == "OPEN":
                    self.c.call("POST", url, {"status": "SOFT_CLOSED"})
                self.c.call("POST", url, {"status": "LOCKED"})
            elif soft and p["number"] == soft:
                self.c.call("POST", url, {"status": "SOFT_CLOSED"})

    # --- after the books ------------------------------------------------------------------------

    def bank(self, books: b.Books) -> None:
        settings.BANKING_PROCESS_INLINE = True  # parse here; the worker may not be running
        account = self.c.call(
            "POST",
            f"{self.base}/bank-accounts",
            {"ledger_account_id": self.acc[b.BANK], "name": "Current account, Limassol branch"},
            201,
        )
        url = f"{self.base}/bank-accounts/{account['id']}"
        extra = [Txn(d, a, t, r, "", f"OCX{i}") for i, (d, a, t, r) in enumerate(books.unbooked)]
        txns = sorted([*self.bank_lines, *extra], key=lambda t: (t.booking_date, t.bank_ref))
        opening, month, matched, total = books.opening_bank, b.FIRST_DAY, 0, 0
        while month <= b.CUTOFF:
            end = month_end(month)
            batch = [t for t in txns if month <= t.booking_date <= end]
            content = camt053(
                batch,
                iban=b.IBAN,
                opening=opening,
                statement_id=f"OCR-{month:%Y-%m}",
                period=(month, end),
            )
            got = self.c.upload(
                f"{url}/imports", content, "CAMT053", f"statement-{month:%Y-%m}.xml"
            )
            if got["status"] != "DONE":
                raise DemoStepError(f"Statement {month:%Y-%m} was not imported: {got}")
            matched += self.c.call("POST", f"{url}/auto-match", {})["matched"]
            total += len(batch)
            opening += sum((t.amount for t in batch), Decimal(0))
            if end < date(2026, 11, 1):
                done = self.c.call("POST", f"{url}/reconcile", {"as_of": end.isoformat()})
                if not done["reconciled"]:
                    raise DemoStepError(f"{end}: the bank does not reconcile: {done}")
            month = add_months(month, 1)
        self.step(
            f"23 monthly bank statements imported ({total} lines), {matched} matched "
            f"automatically, reconciled to 31/10/2026; {total - matched} left to resolve"
        )

    def allocate(self) -> None:
        count = 0
        for party_id in self.party.values():
            count += len(
                self.c.call(
                    "POST",
                    f"{self.base}/counterparties/{party_id}/auto-allocate",
                    {"as_of": b.CUTOFF.isoformat()},
                )
            )
        self.step(f"{count} receipts and payments allocated to their invoices")

    def registers(self) -> None:
        for body in (
            {
                "name": "Roastery rent",
                "category": "RENT",
                "amount": "3600.00",
                "day_of_month": 1,
                "adjust": "FOLLOWING",
            },
            {
                "name": "Salaries (net)",
                "category": "PAYROLL",
                "amount": "22790.00",
                "day_of_month": 27,
                "adjust": "PRECEDING",
            },
            {
                "name": "Social insurance and PAYE",
                "category": "SOCIAL_INSURANCE",
                "amount": "8215.00",
                "day_of_month": 14,
                "adjust": "FOLLOWING",
            },
            {
                "name": "Electricity and water (estimate)",
                "category": "UTILITIES",
                "amount": "1500.00",
                "day_of_month": 2,
                "adjust": "FOLLOWING",
                "contractual": False,
            },
            {
                "name": "Telephone and internet",
                "category": "SUBSCRIPTION",
                "amount": "165.41",
                "day_of_month": 23,
                "adjust": "FOLLOWING",
            },
        ):
            self.c.call(
                "POST",
                f"{self.base}/obligations",
                {
                    "direction": "OUTFLOW",
                    "frequency": "MONTHLY",
                    "start_date": "2025-01-01",
                    "contractual": True,
                    **body,
                },
                201,
            )
        self.c.call(
            "POST",
            f"{self.base}/debt-instruments",
            {
                "name": "Equipment loan",
                "kind": "TERM_LOAN",
                "principal": "120000.00",
                "start_date": "2025-01-07",
                "maturity_date": "2030-01-07",
                "rate_type": "FIXED",
                "fixed_rate": "0.0525",
                "day_count": "30_360",
                "repayment_type": "ANNUITY",
                "note": "Financed the roaster and packing line",
            },
            201,
        )
        self.c.call(
            "POST",
            f"{self.base}/debt-instruments",
            {
                "name": "Overdraft facility",
                "kind": "OVERDRAFT",
                "facility_limit": "40000.00",
                "start_date": "2025-01-01",
                "rate_type": "FIXED",
                "fixed_rate": "0.075",
                "note": "Unused",
            },
            201,
        )
        self.c.call(
            "POST",
            f"{self.base}/tax-payments",
            {
                "kind": "VAT",
                "period_label": "2026-Q4",
                "amount": "21500.00",
                "due_date": "2027-02-10",
                "nature": "EXPECTED",
                "reference": "Estimate from October and November",
            },
            201,
        )
        self.c.call(
            "PUT",
            f"{self.base}/cash-forecast-settings",
            {"minimum_cash": "60000.00", "unreconciled_warning_days": 7},
        )
        forecast = self.c.call("POST", f"{self.base}/cash-forecasts", {"as_of": "2026-12-01"}, 201)
        self.step(
            f"loans, obligations and tax payments registered; 13-week cash forecast from "
            f"01/12/2026: opening {forecast['opening_cash']}, week 13 "
            f"{forecast['weeks'][-1]['closing']}"
        )

    def budget(self) -> str:
        made = self.c.call(
            "POST",
            f"{self.base}/budgets",
            {"name": "Budget 2026", "fiscal_year_id": self.years[2026]["id"]},
            201,
        )
        version = made["open_version_id"]
        lines = [
            {
                "taxonomy_code": "REV.SALES",
                "method": "SEASONAL",
                "params": {"annual": "1180000.00"},
            },
            {"taxonomy_code": "REV.SERVICES", "method": "EVEN", "params": {"annual": "14400.00"}},
            {"taxonomy_code": "COGS", "method": "SEASONAL", "params": {"annual": "545000.00"}},
            {"taxonomy_code": "OPEX.PAYROLL", "method": "EVEN", "params": {"annual": "372000.00"}},
            {
                "taxonomy_code": "OPEX.RENT",
                "method": "DRIVER",
                "params": {"quantity": "1", "rate": "3600.00"},
            },
            {"taxonomy_code": "OPEX.UTILITIES", "method": "EVEN", "params": {"annual": "15600.00"}},
            {"taxonomy_code": "OPEX.MARKETING", "method": "EVEN", "params": {"annual": "9600.00"}},
            {
                "taxonomy_code": "OPEX.PROFESSIONAL",
                "method": "EVEN",
                "params": {"annual": "10800.00"},
            },
            {"taxonomy_code": "OPEX.OTHER", "method": "EVEN", "params": {"annual": "38000.00"}},
        ]
        self.c.call("PUT", f"{self.base}/budget-versions/{version}/lines", {"lines": lines})
        self.c.call("POST", f"{self.base}/budget-versions/{version}/submit", {})
        self.c.call(
            "POST",
            f"{self.base}/budget-versions/{version}/approve",
            {"comment": "Approved at the January board meeting"},
        )
        self.step("budget 2026 approved: sales 1,180,000, payroll 372,000")
        return str(version)

    def goals(self) -> None:
        for name, metric, kind, target in (
            ("Revenue 1.2 million", "REVENUE", "ABSOLUTE", "1200000"),
            ("EBITDA margin 12%", "kpi:EBITDA_MARGIN", "ABSOLUTE", "0.12"),
            ("Keep at least 80k in the bank", "CASH", "MAINTAIN_MIN", "80000"),
            ("Customers pay within 40 days", "kpi:DSO", "ABSOLUTE", "40"),
            ("Net profit up 10%", "NET_PROFIT", "CHANGE_PCT", "0.10"),
        ):
            made = self.c.call(
                "POST",
                f"{self.base}/goals",
                {
                    "name": name,
                    "metric": metric,
                    "target_type": kind,
                    "target": target,
                    "period_start": "2026-01-01",
                    "period_end": "2026-12-31",
                },
                201,
            )
            self.c.call("POST", f"{self.base}/goals/{made['id']}/evaluations", {}, 201)
        period = {"preset": "YTD", "month": "2026-11-01", "comparison": "BUDGET"}
        self.c.call("POST", f"{self.base}/dashboard/refresh", period)
        alerts = self.c.call("GET", f"{self.base}/alerts")
        self.step(f"5 goals for 2026 evaluated; {len(alerts)} alert(s); dashboard refreshed")

    def plan(self) -> None:
        made = self.c.call(
            "POST",
            f"{self.base}/assumption-sets",
            {
                "name": "Plan 2027-2028",
                "cutover": "2026-11-30",
                "months": 24,
                "start_from": "ACTUALS",
                "revenue_growth": "8",
            },
            201,
        )
        self.c.call("POST", f"{self.base}/assumption-sets/{made['id']}/approve", {})
        run = self.c.call(
            "POST", f"{self.base}/projections", {"assumption_set_id": made["id"]}, 201
        )
        if run["status"] != "VALID":
            raise DemoStepError(f"Projection {run['status']}: {run.get('error')}")
        self.c.call("POST", f"{self.base}/calc-runs/{run['id']}/publish", {})
        self.c.call(
            "PUT", f"{self.base}/rolling-forecast", {"assumption_set_id": made["id"], "horizon": 12}
        )
        self.c.call("POST", f"{self.base}/rolling-forecast/refresh", {})
        for name, about, overrides in (
            (
                "Seafront Bay Hotel lost",
                "Our largest hotel customer moves to another roaster from March 2027",
                [
                    {
                        "type": "PCT_CHANGE",
                        "rationale": "About 9% of sales",
                        "params": {"driver": "revenue", "percent": "-9", "start_month": "2027-03"},
                    }
                ],
            ),
            (
                "Customers pay 15 days later",
                "Hotels and the supermarket chain stretch their payments",
                [
                    {
                        "type": "TIMING_SHIFT",
                        "rationale": "Slower collections",
                        "params": {
                            "mode": "DAYS",
                            "driver": "dso",
                            "days": "15",
                            "start_month": "2027-01",
                        },
                    }
                ],
            ),
            (
                "Second roaster in 2027",
                "A second 30 kg roaster, financed by a new loan, and two more staff",
                [
                    {
                        "type": "CAPEX",
                        "rationale": "Capacity for new export customers",
                        "params": {
                            "amount": "110000",
                            "month": "2027-04",
                            "useful_life_months": 120,
                            "funding": "LOAN",
                            "term_months": 60,
                            "annual_rate": "5.5",
                            "structure": "ANNUITY",
                        },
                    },
                    {
                        "type": "PCT_CHANGE",
                        "rationale": "Export orders from the new capacity",
                        "params": {"driver": "revenue", "percent": "12", "start_month": "2027-06"},
                    },
                ],
            ),
        ):
            sc = self.c.call(
                "POST",
                f"{self.base}/scenarios",
                {"name": name, "base_set_id": made["id"], "description": about},
                201,
            )
            for ov in overrides:
                self.c.call("POST", f"{self.base}/scenarios/{sc['id']}/overrides", ov, 201)
            self.c.call("POST", f"{self.base}/scenarios/{sc['id']}/share", {})
        self.step(
            "plan December 2026 to November 2028 approved, projection published, rolling forecast "
            "current; 3 scenarios shared"
        )

    def pack(self, version: str) -> None:
        url = f"{self.base}/report-packs"
        pack = self.c.call(
            "POST",
            url,
            {
                "period_kind": "MONTH",
                "month": "2026-10-01",
                "title": "Management pack, October 2026",
            },
            201,
        )
        budget = pack["snapshot"]["blocks"]["budget"]
        if budget["status"] == "ok":
            for report in budget["data"]["reports"]:
                if report["comparison"] != "ACTUAL_VS_BUDGET":
                    continue
                for row in report["rows"]:
                    if row["requires_explanation"] and not row["explanation"]:
                        self.c.call(
                            "POST",
                            f"{self.base}/budget-versions/{version}/explanations",
                            {
                                "line_id": row["line_id"],
                                "month": "2026-10-01",
                                "view": report["view"],
                                "comparison": "ACTUAL_VS_BUDGET",
                                "comment": "Autumn hotel orders came in above plan; payroll "
                                "includes the roaster assistant hired in April.",
                            },
                            201,
                        )
        self.c.call("POST", f"{url}/{pack['id']}/regenerate", {})
        self.c.call(
            "POST",
            f"{url}/{pack['id']}/comments",
            {
                "section": "commentary",
                "text": "A strong October: sales ahead of last year, the van paid off its first "
                "delivery round, and two VAT quarters settled on time.",
            },
        )
        self.c.call("POST", f"{url}/{pack['id']}/submit", {})
        final = self.c.call("POST", f"{url}/{pack['id']}/finalise", {"note": "Signed off"})
        self.c.call(
            "POST",
            url,
            {
                "period_kind": "MONTH",
                "month": "2026-11-01",
                "title": "Management pack, November 2026 (draft)",
            },
            201,
        )
        self.step(f"October pack {final['status'].lower()}; November pack started as a draft")


def run(user: User, *, seed: int = 7, host: str = "localhost", say: Say = print) -> Result:
    books = b.build(seed)
    load = Loader(user, host, say)
    load.setup(books)
    vat_days: dict[date, date] = {}
    for n, ev in enumerate(books.events, start=1):
        on = ev.on or ev.day
        if ev.entry is not None:
            load.post(ev.entry)
        elif ev.kind == "DEPRECIATION":
            load.depreciation(books, on)
        elif ev.kind == "VAT_QUARTER":
            load.vat_quarter(on, ev.day)
            vat_days[on] = ev.day
        elif ev.kind == "VAT_PAYMENT" and on in vat_days:
            load.vat_payment(on)
        elif ev.kind == "YEAR_END":
            load.year_end(on.year)
        elif ev.kind == "TAX_PAYMENT":
            load.tax_payment(on.year, ev.day)
        if n % 250 == 0:
            say(f"  … {n} of {len(books.events)} ({ev.day:%d/%m/%Y})")
    load.step(
        f"{load.result.posted} entries posted from 01/01/2025 to 30/11/2026; "
        f"{len(vat_days)} VAT quarters filed and settled"
    )
    load.lock(2026, 9, soft=10)
    load.bank(books)
    load.allocate()
    load.registers()
    version = load.budget()
    load.goals()
    load.plan()
    load.pack(version)
    check = load.c.call("POST", f"/api/w/{load.slug}/integrity-checks", None, 201)
    load.step(f"integrity checks: {check['status'].lower()}")
    return load.result
