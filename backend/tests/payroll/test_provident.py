"""Provident fund, benefits in kind and personal deductions in the pay calculation (#305),
worked by hand: the fund is on the basic salary, benefits in kind are taxed but not paid,
deductions are capped by the rule set's shares of income, and annual personal deductions
lower the year's taxable income."""

from decimal import Decimal

from fcp.modules.payroll.calc import Employment, Pay, YearToDate, income_tax, payslip

from .test_calc import R26, amounts

D = Decimal


def test_the_rule_sets_carry_the_deduction_caps() -> None:
    assert (R26.deduction_cap, R26.provident_fund_cap) == (D("0.2"), D("0.1"))
    assert R26.benefits_in_kind_bases == ()
    refs = R26.as_refs()
    assert (refs["deduction_cap"], refs["provident_fund_cap"]) == ("0.2", "0.1")


def test_a_provident_fund_on_the_basic_salary() -> None:
    job = Employment(D("3000"), False, False, provident_employee=D("0.05"),
                     provident_employer=D("0.06"))  # fmt: skip
    slip = payslip(R26, job, 1, Pay(D("3000"), overtime=D("200")), YearToDate())
    got = amounts(slip)
    # On the basic salary (3,000), not the overtime.
    assert (got[("PF", "EMPLOYEE")], got[("PF", "EMPLOYER")]) == ("150.00", "180.00")
    assert slip.employee_contributions == D("281.60") + D("84.80") + D("150.00")
    # SI (on 3,200: 281.60), GHS (84.80) and the fund (150) come off taxable income.
    assert slip.taxable == D("3200") - D("281.60") - D("84.80") - D("150.00")
    assert slip.net == slip.gross - slip.employee_contributions - slip.paye


def test_the_fund_and_all_deductions_are_capped() -> None:
    job = Employment(D("3000"), False, False, provident_employee=D("0.15"))
    slip = payslip(R26, job, 1, Pay(D("3000")), YearToDate())
    assert amounts(slip)[("PF", "EMPLOYEE")] == "450.00"  # deducted from pay in full
    # For tax the fund counts up to 10% (300); with SI and GHS (343.50) that is 643.50, over
    # the 20% cap on all deductions (600).
    assert slip.taxable == D("2400.00")


def test_benefits_in_kind_are_taxed_but_not_paid() -> None:
    job = Employment(D("3000"), False, False, benefits=D("500"))
    plain = payslip(R26, Employment(D("3000"), False, False), 1, Pay(D("3000")), YearToDate())
    slip = payslip(R26, job, 1, Pay(D("3000"), benefits=D("500")), YearToDate())
    assert slip.gross == D("3000")
    assert amounts(slip) == amounts(plain)  # no contributions on them (no bases in the rules)
    assert slip.taxable == plain.taxable + D("500")
    assert slip.annual_taxable_estimate == plain.annual_taxable_estimate + 12 * D(
        "500"
    )  # the rest of the year includes them
    assert slip.net == slip.gross - slip.employee_contributions - slip.paye
    assert slip.paye > plain.paye


def test_annual_personal_deductions_lower_the_years_tax() -> None:
    job = Employment(D("3000"), False, False, annual_deductions=D("1200"))
    plain = payslip(R26, Employment(D("3000"), False, False), 1, Pay(D("3000")), YearToDate())
    slip = payslip(R26, job, 1, Pay(D("3000")), YearToDate())
    assert slip.annual_deductions == D("1200")
    assert slip.annual_tax_estimate == income_tax(
        R26, slip.annual_taxable_estimate - D("1200")
    ).quantize(D("0.01"))
    assert slip.paye < plain.paye
    # Never more than the income itself.
    huge = payslip(R26, Employment(D("3000"), False, False, annual_deductions=D("999999")), 1,
                   Pay(D("3000")), YearToDate())  # fmt: skip
    assert huge.annual_deductions == huge.annual_taxable_estimate
    assert huge.annual_tax_estimate == huge.paye == D(0)
