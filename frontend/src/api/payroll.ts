// Payroll (#297, #298): employees, the payroll rule set in force (pending verification until a
// professional confirms it), one month's pay of one employee, and pay runs: a month of the entity
// prepared as a draft journal entry, then its payments from a bank account. Nothing is submitted.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiUrl } from "./client";
import type { Book } from "./ledgers";
import { useScope } from "./hooks";
import type { RuleRevision } from "./rulesRegistry";

export interface EmployeeInput {
  code: string;
  name: string;
  started_on: string;
  left_on: string | null;
  monthly_salary: string;
  social_insurance_no: string;
  tax_id: string;
  thirteenth_salary: boolean;
  holiday_fund_exempt: boolean;
  /** Provident fund rates as fractions of the basic salary, e.g. "0.05" (#305). */
  provident_employee_rate: string;
  provident_employer_rate: string;
  /** Monthly benefits in kind: taxable, not paid in cash. */
  benefits_in_kind: string;
  /** Where net pay goes, in the SEPA file (#306). */
  iban: string;
  /** Where payslips are e-mailed, when a user sends them. */
  email: string;
}

export interface Employee extends EmployeeInput {
  id: string;
}

export interface PayrollSource {
  publisher: string;
  title: string;
  url: string;
  note: string;
}

export interface PayrollRules {
  id: string;
  effective_from: string;
  effective_to: string | null;
  monthly_ceiling: string;
  annual_ceiling: string;
  ghs_annual_cap: string;
  contributions: {
    code: string;
    payer: "EMPLOYEE" | "EMPLOYER";
    rate: string;
    base: string;
    unless_exempt: boolean;
  }[];
  bands: { up_to: string | null; rate: string }[];
  verified: boolean;
  review_status: string;
  review_note: string;
  verification_note: string;
  sources: PayrollSource[];
}

export interface PayLine {
  code: string;
  payer: "EMPLOYEE" | "EMPLOYER";
  base: string;
  rate: string;
  amount: string;
}

export interface MonthPay {
  employee_id: string;
  month: string;
  salary: string;
  overtime: string;
  bonus: string;
  thirteenth: string;
  gross: string;
  lines: PayLine[];
  employee_contributions: string;
  employer_contributions: string;
  taxable: string;
  annual_taxable_estimate: string;
  annual_tax_estimate: string;
  paye: string;
  net: string;
  cost: string;
  rules: PayrollRules;
  assumption: string;
  assumed_months: number[];
  /** Calendar days employed in a part month (#304); null for the whole month. */
  days: number | null;
  month_days: number;
  benefits: string;
  /** The year's personal deductions taken off the PAYE estimate (#305). */
  annual_deductions: string;
}

export interface MonthAsk {
  month: string;
  overtime: string;
  bonus: string;
  thirteenth: string;
}

export function useEmployees(enabled = true) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["payroll", entityId, "employees"],
    queryFn: () => api<Employee[]>(`${base}/payroll/employees`),
    enabled,
  });
}

export function usePayrollRules(day: string) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["payroll", entityId, "rules", day],
    queryFn: () =>
      api<PayrollRules>(`${base}/payroll/rules`, { query: { day } }),
    enabled: !!day,
  });
}

export function useMonthPay(employeeId: string | null, ask: MonthAsk) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["payroll", entityId, "month", employeeId, ask],
    queryFn: () =>
      api<MonthPay>(`${base}/payroll/employees/${employeeId}/month`, {
        query: { ...ask },
      }),
    enabled: !!employeeId && !!ask.month,
    retry: false,
  });
}

export function useEmployeeMutations() {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const refresh = () =>
    client.invalidateQueries({ queryKey: ["payroll", entityId] });
  return {
    add: useMutation({
      mutationFn: (body: EmployeeInput) =>
        api<Employee>(`${base}/payroll/employees`, { method: "POST", body }),
      onSuccess: refresh,
    }),
    correct: useMutation({
      mutationFn: ({ id, ...body }: EmployeeInput & { id: string }) =>
        api<Employee>(`${base}/payroll/employees/${id}`, {
          method: "PUT",
          body,
        }),
      onSuccess: refresh,
    }),
  };
}

export type DeductionKind =
  | "CHILDREN"
  | "HOUSING_INTEREST"
  | "RENT"
  | "GREEN"
  | "HOME_INSURANCE"
  | "OTHER";

export interface Deduction {
  kind: DeductionKind;
  amount: string;
  note: string;
}

export interface Deductions {
  year: number;
  items: Deduction[];
  total: string;
}

/** An employee's personal tax deductions for a year, as declared (#305). */
export function useDeductions(employeeId: string, year: number) {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const url = `${base}/payroll/employees/${employeeId}/deductions`;
  const query = useQuery({
    queryKey: ["payroll", entityId, "deductions", employeeId, year],
    queryFn: () => api<Deductions>(url, { query: { year: String(year) } }),
  });
  const save = useMutation({
    mutationFn: (items: Deduction[]) =>
      api<Deductions>(url, {
        method: "PUT",
        query: { year: String(year) },
        body: { items },
      }),
    onSuccess: () =>
      client.invalidateQueries({ queryKey: ["payroll", entityId] }),
  });
  return { query, save };
}

export interface RunLineAsk {
  employee_id: string;
  salary?: string | null;
  overtime: string;
  bonus: string;
  thirteenth?: string | null;
}

export interface RunAsk {
  month: string;
  pay_date?: string | null;
  lines?: RunLineAsk[] | null;
}

export interface RunLine {
  employee_id: string;
  employee_code: string;
  employee_name: string;
  salary: string;
  overtime: string;
  bonus: string;
  thirteenth: string;
  gross: string;
  contributions: PayLine[];
  employee_contributions: string;
  employer_contributions: string;
  taxable: string;
  paye: string;
  net: string;
  cost: string;
  assumed_months: number[];
  /** Calendar days employed in a part month (#304); null for the whole month. */
  days: number | null;
  month_days: number;
  /** A live net-pay payment covers this employee. */
  net_paid: boolean;
  /** Benefits in kind: taxable, not paid in cash (#305). */
  benefits: string;
}

export interface RunTotals {
  gross: string;
  employee_contributions: string;
  employer_contributions: string;
  paye: string;
  net: string;
  cost: string;
  by_code: {
    code: string;
    employee: string;
    employer: string;
    total: string;
  }[];
}

export interface RunPreview {
  month: string;
  pay_date: string;
  lines: RunLine[];
  totals: RunTotals;
  postings: {
    account_code: string;
    account_name: string;
    debit: string;
    credit: string;
    memo: string;
    reference: string;
  }[];
  rules: PayrollRules;
}

export type PaymentKind = "NET" | "CONTRIBUTIONS" | "PROVIDENT" | "PAYE";

export interface RunPayment {
  id: string;
  kind: PaymentKind;
  bank_account_id: string;
  paid_on: string;
  amount: string;
  entry_id: string;
  entry_status: string;
  entry_ref: string;
  live: boolean;
  /** Net pay of this employee alone (#304). */
  employee_id: string | null;
  /** Net pay: the employees it pays. */
  covers: string[];
}

export interface PayRun {
  id: string;
  month: string;
  pay_date: string;
  rules_id: string;
  rules_verified: boolean;
  entry_id: string;
  entry_status: string;
  entry_ref: string;
  live: boolean;
  employees: number;
  totals: RunTotals;
  lines: RunLine[];
  payments: RunPayment[];
  revised_since?: RuleRevision[];
}

export function usePayRuns() {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["payroll", entityId, "runs"],
    queryFn: () => api<PayRun[]>(`${base}/payroll/runs`),
  });
}

export function usePayRunMutations() {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  // A pay run and its payments prepare journal entries, so the lists of entries change too.
  const refresh = () =>
    Promise.all(
      ["payroll", "entries"].map((key) =>
        client.invalidateQueries({ queryKey: [key, entityId] }),
      ),
    );
  return {
    preview: useMutation({
      mutationFn: (body: RunAsk) =>
        api<RunPreview>(`${base}/payroll/runs/preview`, {
          method: "POST",
          body,
        }),
    }),
    prepare: useMutation({
      mutationFn: (body: RunAsk) =>
        api<PayRun>(`${base}/payroll/runs`, { method: "POST", body }),
      onSuccess: refresh,
    }),
    pay: useMutation({
      mutationFn: ({
        runId,
        ...body
      }: {
        runId: string;
        kind: PaymentKind;
        bank_account_id: string;
        paid_on: string;
        employee_id?: string | null;
      }) =>
        api<PayRun>(`${base}/payroll/runs/${runId}/payments`, {
          method: "POST",
          body,
        }),
      onSuccess: refresh,
    }),
  };
}

/** The month's figures for the Social Insurance and income tax returns (#299): never submitted. */
export function usePayrollFigures(month: string, lang: string) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["payroll", entityId, "figures", month, lang],
    queryFn: () =>
      api<Book>(`${base}/payroll/figures`, { query: { month, lang } }),
    enabled: !!month,
    retry: false,
  });
}

export function usePayrollAnnual(year: string, lang: string) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["payroll", entityId, "annual", year, lang],
    queryFn: () =>
      api<Book>(`${base}/payroll/annual`, { query: { year, lang } }),
    enabled: /^\d{4}$/.test(year),
    retry: false,
  });
}

export function usePayrollUrls() {
  const { base } = useScope();
  return {
    figures: (month: string, lang: string, format: string) =>
      apiUrl(`${base}/payroll/figures/export`, { month, lang, format }),
    annual: (year: string, lang: string, format: string) =>
      apiUrl(`${base}/payroll/annual/export`, { year, lang, format }),
    certificates: (year: string, lang: string, employeeId?: string) =>
      apiUrl(`${base}/payroll/certificates`, {
        year,
        lang,
        employee_id: employeeId,
      }),
    payslips: (runId: string, lang: string, employeeId?: string) =>
      apiUrl(`${base}/payroll/runs/${runId}/payslips`, {
        lang,
        employee_id: employeeId,
      }),
    sepa: (runId: string, paymentId: string) =>
      apiUrl(`${base}/payroll/runs/${runId}/payments/${paymentId}/sepa`),
  };
}

export interface PayslipEmail {
  employee_id: string;
  address: string;
  status: "SENT" | "FAILED";
  error: string;
  sent_at: string;
}

export interface PayslipRecipient {
  employee_id: string;
  employee_code: string;
  employee_name: string;
  /** Empty: the employee cannot be e-mailed. */
  email: string;
  last: PayslipEmail | null;
}

/** Payslips by e-mail (#306): who can be sent one, and sending, which the user confirms. */
export function usePayslipEmails(runId: string, enabled: boolean) {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const url = `${base}/payroll/runs/${runId}/payslip-emails`;
  const key = ["payroll", entityId, "payslip-emails", runId];
  const recipients = useQuery({
    queryKey: key,
    queryFn: () => api<PayslipRecipient[]>(url),
    enabled,
  });
  const send = useMutation({
    mutationFn: (body: {
      employee_ids: string[];
      lang: string;
      confirm: boolean;
    }) => api<PayslipEmail[]>(url, { method: "POST", body }),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  return { recipients, send };
}
