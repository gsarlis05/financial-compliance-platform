// Payroll (#297): employees, the payroll rule set in force (pending verification until a
// professional confirms it) and one month's pay of one employee. Nothing is submitted anywhere.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { useScope } from "./hooks";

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
}

export interface MonthAsk {
  month: string;
  overtime: string;
  bonus: string;
  thirteenth: string;
}

export function useEmployees() {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["payroll", entityId, "employees"],
    queryFn: () => api<Employee[]>(`${base}/payroll/employees`),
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
