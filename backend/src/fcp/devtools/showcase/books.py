"""The showcase company's books: 23 months of realistic, entirely fictional trading.

Pure functions, no database. ``build`` returns, in date order, every event the loader replays
through the API: one entry per invoice, receipt, payment, payroll run, rent, loan instalment and
bank charge, plus the points where a VAT quarter is prepared, depreciation is run or a year is
closed. Every entry that touches the bank has the bank statement line it will be matched to.

The company, its people, customers and suppliers are invented (ADR-0010: synthetic data only);
any resemblance to a real business is a coincidence. Rates used here (VAT at 19% on the
invoices, payroll contributions) are illustrative inputs for invented data, not tax rules: the
platform's own VAT codes and rules decide how the lines are reported.
"""

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fcp.core.money import Money
from fcp.devtools.synthetic.schedules import add_months, annuity_schedule, month_end

CENT = Decimal("0.01")
BANK = "1300"
FIRST_DAY = date(2025, 1, 1)
CUTOFF = date(2026, 11, 30)  # the last day with posted books; "today" is early December 2026
VAT_RATE = Decimal("0.19")

COMPANY = "Olive Coast Roasters Ltd"
WORKSPACE = "Olive Coast Roasters (showcase)"
IBAN = "CY00SHOW0000000000000000000001"  # not a valid IBAN on purpose (fictional)


# Month weights of the whole market (Jan..Dec): Cyprus' tourist season lifts the summer.
def _ds(text: str) -> tuple[Decimal, ...]:
    return tuple(Decimal(v) for v in text.split())


SEASON = _ds("0.80 0.82 0.92 0.98 1.05 1.15 1.24 1.24 1.10 1.00 0.88 0.95")
RESORT = _ds("0.15 0.15 0.45 0.85 1.30 1.75 2.00 2.00 1.55 0.95 0.30 0.25")
BEACH = _ds("0 0 0 0.55 1.35 1.85 2.25 2.25 1.60 0.80 0 0")
STEADY = _ds("1 " * 12)
UTILITIES = _ds("1.2 1.1 1.0 0.9 1.0 1.3 1.5 1.5 1.2 1.0 1.0 1.15")


def _r(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def _weekday(day: date, forward: bool = True) -> date:
    step = timedelta(days=1 if forward else -1)
    while day.weekday() >= 5:
        day += step
    return day


@dataclass(frozen=True)
class Party:
    code: str
    name: str
    kind: str  # CUSTOMER or SUPPLIER
    terms: int
    late: int = 0  # average days paid after the due date
    weight: int = 0  # share of sales, in tenths (customers)
    season: tuple[Decimal, ...] = STEADY
    eu: bool = False
    since: date = FIRST_DAY
    until: date | None = None
    vat_no: str = ""
    email: str = ""


CUSTOMERS = (
    Party("C01", "Seafront Bay Hotel", "CUSTOMER", 30, 8, 110, RESORT),
    Party("C02", "Old Port Bistro", "CUSTOMER", 30, 4, 50),
    Party("C03", "Marina Lights Café", "CUSTOMER", 30, 2, 60),
    Party("C04", "Troodos Pine Lodge", "CUSTOMER", 30, 12, 35),
    Party("C05", "Paphos Harbour Taverna", "CUSTOMER", 30, 52, 40),
    Party("C06", "Salt Lake Café Larnaca", "CUSTOMER", 30, 6, 45),
    Party("C07", "Old Town Espresso Bar", "CUSTOMER", 14, 1, 55),
    Party("C08", "Coral Cove Beach Club", "CUSTOMER", 30, 18, 60, BEACH),
    Party("C09", "Sunset Point Resort", "CUSTOMER", 45, 10, 90, RESORT),
    Party("C10", "Kourion Heights Golf Club", "CUSTOMER", 30, 9, 30, until=date(2026, 6, 30)),
    Party("C11", "Fresh Basket Supermarkets Ltd", "CUSTOMER", 60, 16, 140),
    Party("C12", "Office Brew Services Ltd", "CUSTOMER", 30, 3, 70),
    Party("C13", "Campus Canteen Co-op", "CUSTOMER", 30, 7, 35),
    Party("C14", "Mesa Geitonia Bakery", "CUSTOMER", 30, 35, 25),
    Party(
        "C15", "Aegean Specialty Coffee IKE", "CUSTOMER", 30, 5, 50, eu=True, vat_no="EL000000000"
    ),
    Party("C16", "Rheinland Kaffeehaus GmbH", "CUSTOMER", 30, 0, 40, eu=True, vat_no="DE000000000"),
    Party("C17", "Harbour Co-working Spaces Ltd", "CUSTOMER", 30, 2, 40, since=date(2026, 3, 1)),
)

SUPPLIERS = (
    Party("S01", "Mediterranean Green Coffee Traders Ltd", "SUPPLIER", 45),
    Party("S02", "Limassol Packaging Solutions Ltd", "SUPPLIER", 30),
    Party("S03", "Island Courier Express Ltd", "SUPPLIER", 30),
    Party("S04", "Island Power & Water Services", "SUPPLIER", 20),
    Party("S05", "Netline Telecom Ltd", "SUPPLIER", 20),
    Party("S06", "Brightside Marketing Studio", "SUPPLIER", 30),
    Party("S07", "Ledgerline Accounting Services Ltd", "SUPPLIER", 30),
    Party("S08", "Harbourside Insurance Brokers Ltd", "SUPPLIER", 30),
    Party("S09", "RoastTech Equipment Ltd", "SUPPLIER", 14),
    Party("S10", "Fleet Motors Cyprus Ltd", "SUPPLIER", 7),
    Party("S11", "Kafe Office Supplies Ltd", "SUPPLIER", 30),
)


@dataclass
class Line:
    account: str
    debit: Decimal = Decimal(0)
    credit: Decimal = Decimal(0)
    party: str = ""
    reference: str = ""
    due: date | None = None
    vat: str = ""  # VAT code (CY:<code>:open); empty for lines outside VAT
    memo: str = ""


@dataclass
class Entry:
    day: date
    description: str
    lines: list[Line]
    bank_text: str = ""  # the statement line's description (entries that touch the bank)
    bank_ref: str = ""
    submit_only: bool = False  # left waiting for approval
    document: str = ""  # a synthetic invoice PDF is attached with this title

    @property
    def bank_amount(self) -> Decimal:
        return sum((ln.debit - ln.credit for ln in self.lines if ln.account == BANK), Decimal(0))

    def balanced(self) -> bool:
        return sum(ln.debit for ln in self.lines) == sum(ln.credit for ln in self.lines)


@dataclass(frozen=True)
class Event:
    """What the loader does on ``day``: post an entry, or a step that is not an entry."""

    day: date
    order: int  # within a day: entries first, then the other steps
    kind: str  # ENTRY, DEPRECIATION, VAT_QUARTER, VAT_PAYMENT, YEAR_END, TAX_PAYMENT
    entry: Entry | None = None
    on: date | None = None  # the month, quarter start or year the step is about


@dataclass(frozen=True)
class Asset:
    code: str
    name: str
    category: str
    cost: Decimal
    life_months: int
    acquired: date
    supplier: str


ASSETS = (
    Asset(
        "RST-1",
        "Coffee roaster, 30 kg batch",
        "MACHINERY",
        Decimal("92000.00"),
        120,
        date(2025, 1, 9),
        "S09",
    ),
    Asset(
        "PCK-1",
        "Packing line and grinders",
        "MACHINERY",
        Decimal("18500.00"),
        84,
        date(2025, 1, 9),
        "S09",
    ),
    Asset(
        "ESP-1",
        "Espresso machines on loan to customers (6)",
        "MACHINERY",
        Decimal("21000.00"),
        60,
        date(2025, 2, 3),
        "S09",
    ),
    Asset(
        "VAN-1",
        "Refrigerated delivery van",
        "VEHICLES",
        Decimal("31500.00"),
        60,
        date(2026, 3, 12),
        "S10",
    ),
    Asset(
        "IT-1",
        "Laptops and point-of-sale tablets",
        "IT_EQUIPMENT",
        Decimal("4200.00"),
        36,
        date(2026, 5, 6),
        "S11",
    ),
)

LOAN_PRINCIPAL = Decimal("120000.00")
LOAN_RATE_BP = 525
LOAN_MONTHS = 60
LOAN_DRAWN = date(2025, 1, 7)
LOAN_FIRST_DUE = date(2025, 2, 7)

OPENING = (  # 1 January 2025, brought forward from the previous accounts
    ("1300", Decimal("165000.00"), Decimal(0)),
    ("1100", Decimal("38000.00"), Decimal(0)),
    ("3000", Decimal(0), Decimal("25000.00")),
    ("2020", Decimal(0), Decimal("15000.00")),
    ("3200", Decimal(0), Decimal("163000.00")),
)


@dataclass
class Books:
    company: str
    customers: tuple[Party, ...]
    suppliers: tuple[Party, ...]
    events: list[Event]
    assets: tuple[Asset, ...]
    opening_bank: Decimal
    # Statement lines with no entry yet (the "to resolve" items of the last month).
    unbooked: list[tuple[date, Decimal, str, str]] = field(default_factory=list)

    @property
    def entries(self) -> list[Entry]:
        return [e.entry for e in self.events if e.entry is not None]


def _vat(code: str) -> str:
    return f"CY:{code}:open"


class _Generator:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)  # noqa: S311 - invented data, not security
        self.events: list[Event] = []
        self.invoice_no = {2025: 0, 2026: 0}

    def entries(self) -> list[Entry]:
        return [e.entry for e in self.events if e.entry is not None]

    def between(self, low: str, high: str) -> Decimal:
        """A random amount or factor between ``low`` and ``high``, to 1/1000 (no floats)."""
        lo, hi = (int(Decimal(v) * 1000) for v in (low, high))
        return Decimal(self.rng.randint(lo, hi)) / 1000

    def add(self, entry: Entry) -> None:
        if entry.day > CUTOFF:
            return
        if not entry.balanced():
            raise ValueError(f"Unbalanced showcase entry: {entry.description}")
        self.events.append(Event(entry.day, 0, "ENTRY", entry))

    def step(self, day: date, kind: str, on: date) -> None:
        if day <= CUTOFF + timedelta(days=1):
            self.events.append(Event(day, 1, kind, on=on))

    # --- sales ----------------------------------------------------------------------------------

    def sales(self) -> None:
        annual = {2025: Decimal(1_020_000), 2026: Decimal(1_135_000)}
        weights = sum(c.weight for c in CUSTOMERS if c.since == FIRST_DAY)
        month = FIRST_DAY
        while month <= CUTOFF:
            target = (
                annual[month.year] / 12 * SEASON[month.month - 1] / (sum(SEASON, Decimal(0)) / 12)
            )
            for c in CUSTOMERS:
                if month < c.since or (c.until and month > c.until):
                    continue
                expected = target * c.weight / weights * c.season[month.month - 1]
                if expected <= 0:
                    continue
                count = max(1, int((expected / 2600).to_integral_value(ROUND_HALF_UP)))
                for _ in range(count):
                    net = _r(expected / count * self.between("0.82", "1.18"))
                    day = _weekday(month + timedelta(days=self.rng.randrange(0, 27)))
                    self.invoice(c, day, net, "4000", "Roasted coffee")
            # Machine servicing for three cafés a month.
            cafes = [c for c in CUSTOMERS if c.code in ("C02", "C03", "C06", "C07", "C12", "C13")]
            for c in self.rng.sample(cafes, 3):
                day = _weekday(month + timedelta(days=self.rng.randrange(3, 26)))
                self.invoice(
                    c, day, _r(self.between("180", "650")), "4100", "Espresso machine service"
                )
            month = add_months(month, 1)

    def invoice(self, c: Party, day: date, net: Decimal, account: str, what: str) -> None:
        self.invoice_no[day.year] += 1
        number = f"INV-{day.year}-{self.invoice_no[day.year]:04d}"
        due = day + timedelta(days=c.terms)
        code = "EUGS" if c.eu else "S19"
        vat = Decimal(0) if c.eu else _r(net * VAT_RATE)
        lines = [
            Line("1200", debit=net + vat, party=c.code, reference=number, due=due),
            Line(account, credit=net, vat=_vat(code), memo=what),
        ]
        if vat:
            lines.append(Line("2120", credit=vat, vat=_vat(code)))
        self.add(Entry(day, f"{what}: {c.name}, invoice {number}", lines))
        if c.code == "C05" and day >= date(2026, 9, 1):
            return  # a slow payer: the autumn invoices are still open
        paid = _weekday(due + timedelta(days=max(-5, c.late + self.rng.randint(-4, 9))))
        self.add(
            Entry(
                paid,
                f"Receipt from {c.name}, invoice {number}",
                [
                    Line(BANK, debit=net + vat),
                    Line("1200", credit=net + vat, party=c.code, reference=number),
                ],
                bank_text=f"{c.name.upper()} {number}",
                bank_ref=number,
            )
        )

    # --- purchases ------------------------------------------------------------------------------

    def bill(  # noqa: PLR0913 - the parts of a supplier invoice
        self,
        s: Party,
        day: date,
        net: Decimal,
        account: str,
        what: str,
        number: str,
        *,
        pay_late: int = 0,
        submit_only: bool = False,
        document: bool = False,
    ) -> None:
        vat = _r(net * VAT_RATE)
        due = day + timedelta(days=s.terms)
        self.add(
            Entry(
                day,
                f"{what}: {s.name}, invoice {number}",
                [
                    Line(account, debit=net, vat=_vat("S19"), memo=what),
                    Line("1220", debit=vat, vat=_vat("S19")),
                    Line("2100", credit=net + vat, party=s.code, reference=number, due=due),
                ],
                submit_only=submit_only,
                document=f"{s.name} invoice {number}" if document else "",
            )
        )
        if submit_only:
            return
        paid = _weekday(due + timedelta(days=pay_late + self.rng.randint(-3, 2)))
        self.add(
            Entry(
                paid,
                f"Payment to {s.name}, invoice {number}",
                [
                    Line("2100", debit=net + vat, party=s.code, reference=number),
                    Line(BANK, credit=net + vat),
                ],
                bank_text=f"TRANSFER {s.name.upper()} {number}",
                bank_ref=number,
            )
        )

    def purchases(self, sales_by_month: dict[date, Decimal]) -> None:
        s = {p.code: p for p in SUPPLIERS}
        n = 100
        month = FIRST_DAY
        while month <= CUTOFF:
            sales = sales_by_month.get(month, Decimal(0))
            y = month.strftime("%y")
            for share, day in ((Decimal("0.55"), 5), (Decimal("0.45"), 19)):
                n += 1
                self.bill(
                    s["S01"],
                    _weekday(month.replace(day=day)),
                    _r(sales * Decimal("0.40") * share * self.between("0.93", "1.07")),
                    "5000",
                    "Green coffee",
                    f"MGC-{y}-{n}",
                )
            self.bill(
                s["S02"],
                _weekday(month.replace(day=8)),
                _r(sales * Decimal("0.065") * self.between("0.9", "1.1")),
                "5000",
                "Bags, labels and boxes",
                f"LPS{month:%y%m}",
            )
            self.bill(
                s["S03"],
                month_end(month) - timedelta(days=2),
                _r(sales * Decimal("0.018") * self.between("0.9", "1.1")),
                "6900",
                "Deliveries",
                f"ICX-{month:%Y%m}",
            )
            self.bill(
                s["S04"],
                _weekday(month.replace(day=12)),
                _r(1250 * UTILITIES[month.month - 1] * self.between("0.95", "1.05")),
                "6110",
                "Electricity and water",
                f"PW{month:%Y%m}-7781",
            )
            self.bill(
                s["S05"],
                _weekday(month.replace(day=3)),
                Decimal("139.00"),
                "6900",
                "Telephone and internet",
                f"NT-{month:%y%m}-0442",
            )
            self.bill(
                s["S11"],
                _weekday(month.replace(day=15)),
                _r(self.between("160", "320")),
                "6900",
                "Office and cleaning supplies",
                f"KOS/{month:%y}/{month.month * 7 + 300}",
            )
            if month.month % 2 == 0:
                self.bill(
                    s["S06"],
                    _weekday(month.replace(day=20)),
                    Decimal("1450.00"),
                    "6300",
                    "Social media and photography",
                    f"BMS-{month:%y%m}",
                )
            if month.month in (1, 4, 7, 10):
                self.bill(
                    s["S07"],
                    _weekday(month.replace(day=10)),
                    Decimal("1500.00"),
                    "6210",
                    "Quarterly bookkeeping",
                    f"LAS-{month:%y}-Q{(month.month + 2) // 3}",
                )
                self.bill(
                    s["S09"],
                    _weekday(month.replace(day=22)),
                    Decimal("620.00"),
                    "6900",
                    "Roaster maintenance",
                    f"RT-SVC-{month:%y%m}",
                )
            if month.month == 1:
                self.bill(
                    s["S08"],
                    _weekday(month.replace(day=6)),
                    Decimal("4850.00" if month.year == 2025 else "5120.00"),
                    "6500",
                    "Insurance: property, liability and goods in transit",
                    f"HIB-{month.year}-031",
                    document=True,
                )
            if month == date(2026, 3, 1):
                self.bill(
                    s["S07"],
                    date(2026, 3, 18),
                    Decimal("4800.00"),
                    "6210",
                    "Audit of the 2025 accounts",
                    "LAS-26-AUD",
                    document=True,
                )
            month = add_months(month, 1)
        # Two bills that arrived at the end of November, waiting for approval.
        self.bill(
            s["S01"],
            date(2026, 11, 27),
            Decimal("17840.00"),
            "5000",
            "Green coffee",
            "MGC-26-999",
            submit_only=True,
        )
        self.bill(
            s["S06"],
            date(2026, 11, 30),
            Decimal("2350.00"),
            "6300",
            "Christmas campaign",
            "BMS-2611X",
            submit_only=True,
        )

    def assets(self) -> None:
        s = {p.code: p for p in SUPPLIERS}
        by_invoice: dict[tuple[date, str], list[Asset]] = {}
        for a in ASSETS:
            by_invoice.setdefault((a.acquired, a.supplier), []).append(a)
        for (day, supplier), items in by_invoice.items():
            net = sum((a.cost for a in items), Decimal(0))
            vat = _r(net * VAT_RATE)
            number = f"{supplier}-{day:%y%m%d}"
            party = s[supplier]
            what = " and ".join(a.name for a in items)
            self.add(
                Entry(
                    day,
                    f"{what}: {party.name}, invoice {number}",
                    [
                        *[Line("1010", debit=a.cost, vat=_vat("S19"), memo=a.name) for a in items],
                        Line("1220", debit=vat, vat=_vat("S19")),
                        Line(
                            "2100",
                            credit=net + vat,
                            party=supplier,
                            reference=number,
                            due=day + timedelta(days=party.terms),
                        ),
                    ],
                    document=f"{party.name} invoice {number}",
                )
            )
            paid = _weekday(day + timedelta(days=party.terms))
            self.add(
                Entry(
                    paid,
                    f"Payment to {party.name}, invoice {number}",
                    [
                        Line("2100", debit=net + vat, party=supplier, reference=number),
                        Line(BANK, credit=net + vat),
                    ],
                    bank_text=f"TRANSFER {party.name.upper()} {number}",
                    bank_ref=number,
                )
            )

    # --- recurring ------------------------------------------------------------------------------

    def recurring(self) -> None:
        month = FIRST_DAY
        while month <= CUTOFF:
            label = f"{month:%B %Y}"
            rent_day = _weekday(month)
            self.add(
                Entry(
                    rent_day,
                    f"Rent of the roastery, {label}",
                    [
                        Line("6100", debit=Decimal("3600.00")),
                        Line(BANK, credit=Decimal("3600.00")),
                    ],
                    bank_text="STANDING ORDER YPSONAS INDUSTRIAL UNITS RENT",
                    bank_ref=f"RENT{month:%y%m}",
                )
            )
            gross = (
                Decimal("22400.00")
                if month.year == 2025
                else (Decimal("24300.00") if month.month < 4 else Decimal("26500.00"))
            )
            if month.month == 12:
                gross *= 2  # the thirteenth salary is paid with December's
            employer = _r(gross * Decimal("0.17"))
            withheld = _r(gross * Decimal("0.14"))
            pay_day = _weekday(month.replace(day=23 if month.month == 12 else 27), forward=False)
            self.add(
                Entry(
                    pay_day,
                    f"Salaries, {label}",
                    [
                        Line("6000", debit=gross, memo="Gross salaries"),
                        Line("6010", debit=employer, memo="Employer contributions"),
                        Line(BANK, credit=gross - withheld),
                        Line(
                            "2140",
                            credit=employer + withheld,
                            memo="Contributions and tax withheld",
                        ),
                    ],
                    bank_text=f"SALARIES {month:%m/%Y} BULK PAYMENT",
                    bank_ref=f"SAL{month:%y%m}",
                )
            )
            remit = _weekday(add_months(month, 1).replace(day=14))
            self.add(
                Entry(
                    remit,
                    f"Payroll contributions and tax withheld, {label}",
                    [
                        Line("2140", debit=employer + withheld),
                        Line(BANK, credit=employer + withheld),
                    ],
                    bank_text="SOCIAL INSURANCE AND PAYE",
                    bank_ref=f"SIP{month:%y%m}",
                )
            )
            for _ in range(2):
                fuel = _r(self.between("140", "260"))
                day = _weekday(month + timedelta(days=self.rng.randrange(2, 26)))
                self.add(
                    Entry(
                        day,
                        "Fuel for deliveries",
                        [
                            Line("6400", debit=fuel),
                            Line(BANK, credit=fuel),
                        ],
                        bank_text="CARD PURCHASE FUEL STATION",
                        bank_ref=f"FUEL{day:%y%m%d}",
                    )
                )
            if month != date(2026, 11, 1):  # November's charges are still to be booked
                charges = _r(self.between("28", "55"))
                day = _weekday(month_end(month), forward=False)
                self.add(
                    Entry(
                        day,
                        f"Bank charges, {label}",
                        [
                            Line("7010", debit=charges),
                            Line(BANK, credit=charges),
                        ],
                        bank_text=f"ACCOUNT MAINTENANCE FEES {month:%b}".upper(),
                        bank_ref=f"FEES{month:%y%m}",
                    )
                )
            self.step(month_end(month), "DEPRECIATION", month)
            month = add_months(month, 1)

    def loan(self) -> None:
        principal = LOAN_PRINCIPAL
        self.add(
            Entry(
                LOAN_DRAWN,
                "Equipment loan drawn down",
                [
                    Line(BANK, debit=principal),
                    Line("2010", credit=principal),
                ],
                bank_text="LOAN DRAWDOWN EQUIPMENT FINANCE",
                bank_ref="LOAN-EQ-1",
            )
        )
        schedule = annuity_schedule(
            Money.of(str(principal), "EUR"), LOAN_RATE_BP, LOAN_MONTHS, LOAN_FIRST_DUE
        )
        for i in schedule:
            day = _weekday(i.due_date)
            self.add(
                Entry(
                    day,
                    f"Equipment loan instalment {i.number}",
                    [
                        Line("2010", debit=i.principal.amount, memo="Principal"),
                        Line("7000", debit=i.interest.amount, memo="Interest"),
                        Line(BANK, credit=i.payment.amount),
                    ],
                    bank_text="LOAN INSTALMENT EQUIPMENT FINANCE",
                    bank_ref=f"LOAN-EQ-{i.number:03d}",
                )
            )

    def tax_steps(self) -> None:
        quarter = FIRST_DAY
        while quarter <= CUTOFF:
            end = month_end(add_months(quarter, 2))
            self.step(_weekday(end + timedelta(days=20)), "VAT_QUARTER", quarter)
            self.step(
                _weekday(add_months(end, 1).replace(day=10) + timedelta(days=31)),
                "VAT_PAYMENT",
                quarter,
            )
            quarter = add_months(quarter, 3)
        self.step(date(2026, 2, 16), "YEAR_END", date(2025, 1, 1))
        self.step(date(2026, 7, 31), "TAX_PAYMENT", date(2025, 1, 1))

    def dividend(self) -> None:
        amount = Decimal("120000.00")
        self.add(
            Entry(
                date(2026, 6, 30),
                "Dividend for 2025, approved at the annual general meeting",
                [Line("3300", debit=amount), Line(BANK, credit=amount)],
                bank_text="DIVIDEND 2025 TO SHAREHOLDERS",
                bank_ref="DIV2025",
            )
        )


def build(seed: int = 7) -> Books:
    g = _Generator(seed)
    g.add(
        Entry(
            FIRST_DAY,
            "Opening balances brought forward from the 2024 accounts",
            [Line(code, dr, cr) for code, dr, cr in OPENING],
        )
    )
    g.loan()
    g.sales()
    sales: dict[date, Decimal] = {}
    for e in g.entries():
        for ln in e.lines:
            if ln.account in ("4000", "4100"):
                key = e.day.replace(day=1)
                sales[key] = sales.get(key, Decimal(0)) + ln.credit
    g.purchases(sales)
    g.assets()
    g.recurring()
    g.tax_steps()
    g.dividend()
    events = sorted(
        g.events, key=lambda e: (e.day, e.order, e.entry.description if e.entry else e.kind)
    )
    unbooked = [
        (date(2026, 11, 26), Decimal("1000.00"), "PAPHOS HARBOUR TAVERNA ON ACCOUNT", "PHT-1126"),
        (date(2026, 11, 27), Decimal("-186.40"), "CARD PURCHASE COFFEE EXPO NICOSIA", "EXPO1127"),
        (date(2026, 11, 30), Decimal("-47.85"), "ACCOUNT MAINTENANCE FEES NOV", "FEES2611"),
    ]
    return Books(COMPANY, CUSTOMERS, SUPPLIERS, events, ASSETS, OPENING[0][1], unbooked)
