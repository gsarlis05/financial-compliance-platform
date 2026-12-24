// This app's own requests: set up a company, customers' payments, finish an entry.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../src/api/client";
import { useScope } from "../../src/api/hooks";

export interface CompanyIn {
  name: string;
  registration_no: string;
  vat_no: string;
  address: string;
  email: string;
  phone: string;
  bank_name: string;
  iban: string;
}

export interface Balance {
  invoice_id: string;
  number: string;
  customer_name: string;
  issue_date: string;
  due_date: string | null;
  gross: string;
  paid: string;
  open: string;
  pending: string;
}

interface Finished {
  entry_id: string;
  status: string;
}

export function useSetUpCompany() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: CompanyIn) =>
      api<{ slug: string; entity_id: string }>("/companies", {
        method: "POST",
        body,
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["workspaces"] }),
  });
}

export function useBalances() {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["invoice-balances", entityId],
    queryFn: () => api<Balance[]>(`${base}/invoice-balances`),
    staleTime: 0,
  });
}

export function useRecordPayment() {
  const { base } = useScope();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      invoiceId,
      ...body
    }: {
      invoiceId: string;
      bank_account_id: string;
      paid_on: string;
      amount: string;
    }) =>
      api<Finished>(`${base}/invoices/${invoiceId}/payments`, {
        method: "POST",
        body,
      }),
    onSuccess: () => client.invalidateQueries(),
  });
}

export function useFinishEntry() {
  const { base } = useScope();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (entryId: string) =>
      api<Finished>(`${base}/journal-entries/${entryId}/finish`, {
        method: "POST",
        body: {},
      }),
    // A posted entry changes pay runs, balances and reports alike.
    onSuccess: () => client.invalidateQueries(),
  });
}
