"""The monthly pay calculation (#297), checked by hand on worked examples and by properties:
the year's PAYE adds up to the tax on the year's taxable income, contributions follow their
bases and caps, and the result never depends on anything but its inputs."""

import json
from datetime import date
from decimal import Decimal
from importlib import resources

from hypothesis import given, settings
from hypothesis import strategies as st

from fcp.modules.payroll.calc import (
    Days,
    Employment,
    Pay,
    YearToDate,
    cents,
    days_employed,
    income_tax,
    month_salary,
    months_worked,
    payslip,
    thirteenth_salary,
    year_at_salary,
)
from fcp.modules.taxrules.payroll_rules import PayrollRules, parse, parse_extras

D = Decimal


def rules(set_id: str) -> PayrollRules:
    data = json.loads(
        resources.files("fcp.modules.taxrules").joinpath("data", "cy_payroll.json").read_text()
    )
    [r] = [r for r in data["rule_sets"] if r["id"] == set_id]
    monthly, annual, ghs, contributions, bands, deductible, own = parse(r["id"], r)
    end = date.fromisoformat(r["effective_to"]) if r["effective_to"] else None
    return PayrollRules(r["id"], "CY", date.fromisoformat(r["effective_from"]), end, monthly,
                        annual, ghs, contributions, bands, deductible, own, False,
                        r["verification_note"], tuple(r["sources"]),
                        *parse_extras(r["id"], r))  # fmt: skip


R26, R25 = rules("CY:PAY:2026"), rules("CY:PAY:2025")


def job(salary: str, thirteenth: bool = False, exempt: bool = False) -> Employment:
    return Employment(D(salary), thirteenth, exempt)


def amounts(slip: object) -> dict[tuple[str, str], str]:
    return {(ln.code, ln.payer): f"{ln.amount:.2f}" for ln in slip.lines}  # type: ignore[attr-defined]


def test_a_month_of_3000_in_2026_worked_by_hand() -> None:
    slip = payslip(R26, job("3000"), 1, Pay(D("3000")), YearToDate())
    assert amounts(slip) == {
        ("SI", "EMPLOYEE"): "264.00", ("SI", "EMPLOYER"): "264.00",
        ("GHS", "EMPLOYEE"): "79.50", ("GHS", "EMPLOYER"): "87.00",
        ("COHESION", "EMPLOYER"): "60.00", ("REDUNDANCY", "EMPLOYER"): "36.00",
        ("HRDF", "EMPLOYER"): "15.00", ("HOLIDAY", "EMPLOYER"): "240.00",
    }  # fmt: skip
    # Taxable 3000 - 264 - 79.50 = 2656.50; a year of it 31,878.00; tax 20% of 9,878 = 1,975.60.
    assert (slip.taxable, slip.annual_taxable_estimate) == (D("2656.50"), D("31878.00"))
    assert slip.annual_tax_estimate == D("1975.60")
    assert slip.paye == D("164.63")
    assert (slip.net, slip.employer_contributions, slip.cost) == (
        D("2491.87"), D("702.00"), D("3702.00"),
    )  # fmt: skip


def test_the_ceiling_caps_insurable_earnings_not_cohesion_or_ghs() -> None:
    slip = payslip(R26, job("8000"), 1, Pay(D("8000")), YearToDate())
    got = amounts(slip)
    assert got[("SI", "EMPLOYEE")] == "505.30"  # 8.8% of the 5,742 ceiling
    assert got[("COHESION", "EMPLOYER")] == "160.00"  # 2% of all 8,000
    assert got[("GHS", "EMPLOYEE")] == "212.00"  # 2.65% of all 8,000
    # 8000 - 505.30 - 212 = 7,282.70 a month; 87,392.40 a year;
    # 2,000 + 2,500 + 9,000 + 35% of 15,392.40 = 18,887.34; a twelfth is 1,573.945.
    assert slip.annual_tax_estimate == D("18887.34")
    assert slip.paye == D("1573.95")


def test_2025_uses_the_bands_before_the_reform() -> None:
    slip = payslip(R25, job("3000"), 1, Pay(D("3000")), YearToDate())
    # 31,878 a year: 20% of 8,500 + 25% of 3,878 = 1,700 + 969.50.
    assert slip.annual_tax_estimate == D("2669.50")
    assert amounts(slip)[("SI", "EMPLOYEE")] == "264.00"


def test_holiday_fund_exemption_and_13th_salary_ceiling() -> None:
    exempt = payslip(R26, job("3000", exempt=True), 1, Pay(D("3000")), YearToDate())
    assert ("HOLIDAY", "EMPLOYER") not in amounts(exempt)
    december = payslip(R26, job("6000", thirteenth=True), 12,
                       Pay(D("6000"), thirteenth=D("6000")), YearToDate())  # fmt: skip
    # The 13th salary is insured as a period of its own, up to the monthly ceiling again.
    si = next(ln for ln in december.lines if ln.code == "SI")
    assert si.base == D("11484.00")
    assert next(ln for ln in december.lines if ln.code == "COHESION").base == D("12000")


def test_ghs_stops_at_its_annual_cap() -> None:
    work = job("20000")
    ytd = year_at_salary(R26, work, 10)  # nine months of 20,000: 180,000
    assert ytd.ghs_base == D("180000")
    october = payslip(R26, work, 10, Pay(D("20000")), ytd)
    ghs = [ln for ln in october.lines if ln.code == "GHS"]
    assert {ln.amount for ln in ghs} == {D("0.00")}


def test_the_income_tax_bands_slice_by_slice() -> None:
    assert income_tax(R26, D("22000")) == 0
    assert income_tax(R26, D("32000")) == D("2000")
    assert income_tax(R26, D("72000")) == D("13500")
    assert income_tax(R26, D("100000")) == D("23300")


@settings(max_examples=60, deadline=None)
@given(
    salary=st.integers(min_value=500, max_value=15000),
    bonuses=st.dictionaries(st.integers(1, 12), st.integers(0, 20000), max_size=3),
    thirteenth=st.booleans(),
)
def test_a_years_paye_is_the_tax_on_the_years_taxable_income(
    salary: int, bonuses: dict[int, int], thirteenth: bool
) -> None:
    work = job(str(salary), thirteenth=thirteenth)
    ytd = YearToDate()
    for month in range(1, 13):
        extra = D(salary) if thirteenth and month == 12 else D(0)
        slip = payslip(R26, work, month, Pay(D(salary), bonus=D(bonuses.get(month, 0)),
                                             thirteenth=extra), ytd)  # fmt: skip
        assert slip.paye >= 0
        assert slip.net == slip.gross - slip.employee_contributions - slip.paye
        ytd = slip.after()
    assert ytd.paye == cents(income_tax(R26, ytd.taxable))


# --- part months (#304) -----------------------------------------------------------------------


def test_calendar_days_employed_in_a_month() -> None:
    march = date(2026, 3, 1)
    assert days_employed(march, date(2025, 6, 1), None) == Days(31, 31)
    assert days_employed(march, date(2026, 3, 17), None) == Days(15, 31)  # 17th to 31st
    assert days_employed(march, date(2025, 6, 1), date(2026, 3, 10)) == Days(10, 31)
    assert days_employed(march, date(2026, 3, 5), date(2026, 3, 5)) == Days(1, 31)
    assert days_employed(date(2028, 2, 1), date(2028, 2, 15), None) == Days(15, 29)  # leap year
    assert days_employed(march, date(2026, 4, 1), None).employed == 0


def test_a_part_months_salary_is_its_share_of_the_calendar_days() -> None:
    assert month_salary(D("3100.00"), Days(15, 31)) == D("1500.00")
    assert month_salary(D("3000.00"), Days(10, 30)) == D("1000.00")
    assert month_salary(D("2000.00"), Days(1, 31)) == D("64.52")  # 64.516.. half up
    assert month_salary(D("2500.00"), Days(28, 28)) == D("2500.00")  # whole month unchanged


def test_a_leavers_paye_estimate_stops_at_the_month_of_leaving() -> None:
    ytd = year_at_salary(R26, job("5000"), 4)  # January to March at 5,000
    stays = payslip(R26, job("5000"), 4, Pay(D("5000")), ytd)
    leaves = payslip(R26, Employment(D("5000"), False, False, last_month=4), 4, Pay(D("5000")), ytd)
    # The leaver's year is four months of pay, not twelve.
    assert leaves.annual_taxable_estimate == ytd.taxable + leaves.taxable
    assert stays.annual_taxable_estimate > leaves.annual_taxable_estimate
    assert leaves.paye < stays.paye
    # A leaver's 13th salary for the months worked is expected until it is paid.
    with_13th = Employment(D("5000"), True, False, last_month=4, thirteenth=D("1666.67"))
    expecting = payslip(R26, with_13th, 3, Pay(D("5000")), year_at_salary(R26, job("5000"), 3))
    paying = payslip(R26, with_13th, 4, Pay(D("5000"), thirteenth=D("1666.67")), ytd)
    assert expecting.annual_taxable_estimate > ytd.taxable + leaves.taxable
    assert paying.annual_taxable_estimate == ytd.taxable + paying.taxable


def test_the_13th_salary_is_for_the_months_worked() -> None:
    assert months_worked(2026, date(2020, 1, 1), None) == 12
    assert months_worked(2026, date(2026, 2, 1), None) == 11
    assert thirteenth_salary(D("8000.00"), D(11)) == D("7333.33")
    leaver = months_worked(2026, date(2025, 6, 1), date(2026, 4, 10))  # 3 months + 10/30
    assert thirteenth_salary(D("3000.00"), leaver) == D("833.33")
    assert thirteenth_salary(D("2500.00"), D(12)) == D("2500.00")
