// The tax calendar fed from computations (M9-6, #319): one item per due date per computation
// (VAT returns, pay runs, corporate tax), each with the source of its due-date rule or the reason
// its date is not known, beside the tax payments entered by hand.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { useScope } from "./hooks";

export interface DueRuleRef {
  id: string;
  hash: string;
  sources: {
    publisher?: string;
    title?: string;
    url?: string;
    locator?: string;
    note?: string;
  }[];
}

export interface DueItem {
  key: string;
  obligation: string;
  label: string;
  period_start: string;
  period_end: string;
  due_date: string | null;
  basis: "RULE" | "ENTERED" | "UNKNOWN";
  rule: DueRuleRef | null;
  unknown_reason: string;
  amount: string | null;
  nature: "COMMITTED" | "EXPECTED";
  subject_type: string;
  subject_id: string;
  subject_label: string;
  status: "OPEN" | "DONE" | "PAID" | "NOTHING_DUE";
  done_on: string | null;
  payment_ref: string;
  notes: string[];
  // The same texts in Greek; empty when only the English exists.
  label_el?: string;
  unknown_reason_el?: string;
  subject_label_el?: string;
  notes_el?: string[];
}

export interface ManualTaxPayment {
  id: string;
  series_id: string;
  kind: string;
  period_label: string;
  due_date: string;
  amount: string;
  nature: "COMMITTED" | "EXPECTED";
  reference: string;
  paid_on: string | null;
  note: string;
}

export interface TaxCalendar {
  items: DueItem[];
  manual: ManualTaxPayment[];
}

export function useTaxCalendar() {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["tax-calendar", entityId],
    queryFn: () => api<TaxCalendar>(`${base}/tax-calendar`),
  });
}

// Raises the reminders (alerts, and their emails, which carry no amounts) for items that fall
// due within a week or are overdue.
export function useCheckTaxDue() {
  const { base } = useScope();
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api<{ raised: number }>(`${base}/alerts/check-tax-due`, {
        method: "POST",
        body: {},
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["alerts"] }),
  });
}
