// Sales invoices (#267): drafts, send for approval, approve (number and posted entry), PDF,
// credit notes; and the company details and logo the PDF shows. Line figures are worked out here
// as the person types (Decimal, half up), the same way the server works them out again.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Decimal from "decimal.js";
import { api, apiUrl } from "./client";
import { useScope } from "./hooks";

export type Payment = "CREDIT" | "CASH";
export type InvoiceStatus = "DRAFT" | "SUBMITTED" | "ISSUED" | "CREDITED";

export interface InvoiceLineIn {
  description: string;
  quantity: string;
  unit_price: string;
  vat_code_id: string;
  revenue_account_id: string;
}

export interface InvoiceIn {
  issue_date: string;
  customer_id: string;
  customer_address: string;
  payment: Payment;
  cash_account_id: string | null;
  notes: string;
  lines: InvoiceLineIn[];
}

export interface Invoice extends InvoiceIn {
  id: string;
  status: InvoiceStatus;
  number: string;
  due_date: string | null;
  customer_name: string;
  net: string;
  vat: string;
  gross: string;
  lines: (InvoiceLineIn & { net: string; vat: string })[];
  entry_id: string | null;
  prepared_by: string;
  approved_by: string;
  self_approved: boolean;
  rejection_reason: string;
  credit_note_number: string;
  credit_reason: string;
  credit_entry_id: string | null;
}

export interface InvoiceSettings {
  address: string;
  vat_no: string;
  phone: string;
  email: string;
  bank_name: string;
  iban: string;
  bic: string;
  footer: string;
  has_logo?: boolean;
}

const half = (d: Decimal) => d.toDecimalPlaces(2, Decimal.ROUND_HALF_UP);

/** Net and VAT of a line, or null while the quantity or price is not a number. */
export function lineFigures(
  quantity: string,
  unitPrice: string,
  rate: string | null,
): { net: Decimal; vat: Decimal } | null {
  try {
    const net = half(
      new Decimal(quantity.replace(",", ".")).times(
        new Decimal(unitPrice.replace(",", ".")),
      ),
    );
    return {
      net,
      vat: rate ? half(net.times(new Decimal(rate))) : new Decimal(0),
    };
  } catch {
    return null;
  }
}

export function useInvoices() {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const key = ["invoices", entityId];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api<Invoice[]>(`${base}/invoices`),
  });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: key });
    void client.invalidateQueries({ queryKey: ["entries", entityId] });
  };
  const save = useMutation({
    mutationFn: ({ id, body }: { id: string | null; body: InvoiceIn }) =>
      id
        ? api<Invoice>(`${base}/invoices/${id}`, { method: "PUT", body })
        : api<Invoice>(`${base}/invoices`, { method: "POST", body }),
    onSuccess: refresh,
  });
  const act = useMutation({
    mutationFn: ({
      id,
      action,
      body,
    }: {
      id: string;
      action: "submit" | "approve" | "reject" | "credit";
      body?: Record<string, string | null>;
    }) =>
      api<Invoice>(`${base}/invoices/${id}/${action}`, {
        method: "POST",
        body: body ?? {},
      }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) =>
      api<undefined>(`${base}/invoices/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const pdfUrl = (id: string, lang: string) =>
    apiUrl(`${base}/invoices/${id}/pdf`, { lang });
  return { list, save, act, remove, pdfUrl };
}

export function useInvoiceSettings() {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const key = ["invoice-settings", entityId];
  const settings = useQuery({
    queryKey: key,
    queryFn: () => api<InvoiceSettings>(`${base}/invoice-settings`),
  });
  const save = useMutation({
    mutationFn: (body: InvoiceSettings) =>
      api<InvoiceSettings>(`${base}/invoice-settings`, { method: "PUT", body }),
    onSuccess: (data) => client.setQueryData(key, data),
  });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.append("file", file);
      return api<InvoiceSettings>(`${base}/invoice-settings/logo`, {
        method: "POST",
        body,
      });
    },
    onSuccess: (data) => client.setQueryData(key, data),
  });
  const logoUrl = apiUrl(`${base}/invoice-settings/logo`);
  return { settings, save, upload, logoUrl };
}
