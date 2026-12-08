"""The monthly pay calculation (#297), checked by properties and on worked examples (the
examples that test the rule values are rule cases since M9-2: taxrules/data/cases/payroll):
the year's PAYE adds up to the tax on the year's taxable income, contributions follow their
bases and caps, and the result never depends on anything but its inputs."""

from datetime import date
from decimal import Decimal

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
from fcp.modules.taxrules.api import payroll_rules_from_data

D = Decimal


R26 = payroll_rules_from_data("CY:PAY:2026")


def job(salary: str, thirteenth: bool = False, exempt: bool = False) -> Employment:
    return Employment(D(salary), thirteenth, exempt)


def amounts(slip: object) -> dict[tuple[str, str], str]:
    return {(ln.code, ln.payer): f"{ln.amount:.2f}" for ln in slip.lines}  # type: ignore[attr-defined]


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
