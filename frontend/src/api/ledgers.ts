// The ledgers (#292): customer, vendor, bank account, VAT entries and fixed asset, each for a
// period (opening balance, lines with a running balance, closing balance) or for one posting of
// Posted journals, to view, print (PDF) or export (Excel, CSV). The employee ledger (#299) has
// the same shape and is served by payroll. The server lays out the book; the
// page and the printed copy show the same columns and figures.
import { useQuery } from "@tanstack/react-query";
import { api, apiUrl } from "./client";
import { useScope } from "./hooks";

export const LEDGER_KINDS = [
  "customer",
  "vendor",
  "bank",
  "vat",
  "fixed-asset",
  "employee",
] as const;
export type LedgerKind = (typeof LEDGER_KINDS)[number];

export interface BookColumn {
  header: string;
  kind: "text" | "date" | "amount" | "balance";
}

export interface BookBlock {
  heading: string;
  opening: string | null;
  closing: string | null;
  /** Cells as text: dates ISO, amounts "0.00"; null when empty. */
  rows: (string | null)[][];
  /** Column index -> total. */
  totals: Record<string, string>;
}

export interface BookSection {
  title: string;
  note: string;
  blocks: BookBlock[];
}

export interface Book {
  entity_name: string;
  title: string;
  scope: string;
  date_from: string;
  date_to: string;
  columns: BookColumn[];
  sections: BookSection[];
}

export interface LedgerScope {
  dateFrom: string;
  dateTo: string;
  /** One customer, vendor, bank account, VAT code or asset; "" for all. */
  subjectId: string;
  /** One row of Posted journals; "" for the period. */
  posting: string;
}

/** The employee ledger is served by payroll (#299); the others by the ledger. */
const path = (kind: LedgerKind) =>
  kind === "employee" ? "/payroll/ledger" : `/ledgers/${kind}`;

const query = (s: LedgerScope, lang: string) =>
  s.posting
    ? { posting: s.posting, subject_id: s.subjectId, lang }
    : {
        date_from: s.dateFrom,
        date_to: s.dateTo,
        subject_id: s.subjectId,
        lang,
      };

export function useLedger(
  kind: LedgerKind,
  scope: LedgerScope,
  lang: string,
  on = true,
) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["ledger", entityId, kind, scope, lang],
    queryFn: () =>
      api<Book>(`${base}${path(kind)}`, { query: query(scope, lang) }),
    enabled: on && (!!scope.posting || (!!scope.dateFrom && !!scope.dateTo)),
  });
}

export function useLedgerExport(
  kind: LedgerKind,
  scope: LedgerScope,
  lang: string,
) {
  const { base } = useScope();
  return (format: string) =>
    apiUrl(`${base}${path(kind)}/export`, {
      ...query(scope, lang),
      format,
    });
}
