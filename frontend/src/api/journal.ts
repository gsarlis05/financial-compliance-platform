// The general journal (#263): one line is one whole entry. Lines are kept as drafts per person
// and per journal (tab, #275: Purchases, Sales, Bank, General, and journals added by hand);
// "Send for approval" turns a tab's lines into entries of that journal at once. The figures are worked out here as
// the person types (the same rules as the server, which works them out again when it keeps them).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Decimal from "decimal.js";
import { api } from "./client";
import { useScope } from "./hooks";

export type SideKind = "" | "ACCOUNT" | "CUSTOMER" | "SUPPLIER" | "BANK";
export type Typed = "AMOUNT" | "NET";

export interface JournalLine {
  accounting_date: string | null;
  document_no: string;
  external_document_no: string;
  description: string;
  account_kind: SideKind;
  account_ref: string | null;
  balancing_kind: SideKind;
  balancing_ref: string | null;
  vat_code_id: string;
  typed: Typed;
  value: string | null;
}

export interface JournalLineOut extends JournalLine {
  id: string;
  amount: string | null;
  net: string | null;
  vat: string | null;
}

export interface Journal {
  lines: JournalLineOut[];
  total_amount: string;
  total_net: string;
  total_vat: string;
}

export interface SentEntry {
  id: string;
  accounting_date: string;
  description: string;
  amount: string;
}

export interface Figures {
  amount: string;
  net: string;
  vat: string;
}

const half = (d: Decimal) => d.toDecimalPlaces(2, Decimal.ROUND_HALF_UP);

/** The amount, net and VAT from the typed figure, rounded half up to the cent (signed). */
export function split(
  value: string,
  typed: Typed,
  rate: string | null,
): Figures | null {
  let typedValue: Decimal;
  try {
    typedValue = half(new Decimal(value.replace(",", ".")));
  } catch {
    return null;
  }
  const sign = typedValue.isNegative() ? -1 : 1;
  const size = typedValue.abs();
  const r = rate ? new Decimal(rate) : new Decimal(0);
  let net: Decimal;
  let vat: Decimal;
  if (r.isZero()) {
    net = size;
    vat = new Decimal(0);
  } else if (typed === "NET") {
    net = size;
    vat = half(size.times(r));
  } else {
    net = half(size.dividedBy(r.plus(1)));
    vat = size.minus(net);
  }
  const signed = (d: Decimal) => d.times(sign).toFixed(2);
  return {
    amount: signed(net.plus(vat)),
    net: signed(net),
    vat: signed(vat),
  };
}

export interface JournalTab {
  code: string;
  name: string;
  standard: boolean;
  lines: number;
}

export function useJournals() {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const key = ["journals", entityId];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api<JournalTab[]>(`${base}/journals`),
  });
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const add = useMutation({
    mutationFn: (body: { code: string; name: string }) =>
      api<JournalTab>(`${base}/journals`, { method: "POST", body }),
    onSuccess: refresh,
  });
  const rename = useMutation({
    mutationFn: ({ code, name }: { code: string; name: string }) =>
      api<JournalTab>(`${base}/journals/${code}`, {
        method: "PUT",
        body: { name },
      }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (code: string) =>
      api<undefined>(`${base}/journals/${code}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  return { list, add, rename, remove };
}

export function useJournal(code: string) {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const key = ["journal", entityId, code];
  const query = { journal: code };
  const journal = useQuery({
    queryKey: key,
    queryFn: () => api<Journal>(`${base}/journal`, { query }),
  });
  const counts = () =>
    client.invalidateQueries({ queryKey: ["journals", entityId] });
  const save = useMutation({
    mutationFn: (lines: JournalLine[]) =>
      api<Journal>(`${base}/journal`, {
        method: "PUT",
        body: { lines },
        query,
      }),
    onSuccess: (data) => {
      client.setQueryData(key, data);
      void counts();
    },
  });
  const send = useMutation({
    mutationFn: () =>
      api<{ entries: SentEntry[] }>(`${base}/journal/send`, {
        method: "POST",
        body: {},
        query,
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: ["entries", entityId] });
      void counts();
    },
  });
  return { journal, save, send };
}
