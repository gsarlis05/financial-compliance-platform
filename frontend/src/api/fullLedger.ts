// The general ledger of every account (#269): openings, every posted line with a running
// balance (debit positive), closings and totals, checked against the trial balance.
import { useQuery } from "@tanstack/react-query";
import { api, apiUrl } from "./client";
import { useScope } from "./hooks";

export interface FullLedgerLine {
  entry_id: string;
  entry_ref: string;
  accounting_date: string;
  description: string;
  reference: string;
  external_document_no: string;
  debit: string;
  credit: string;
  balance: string;
}

export interface FullLedgerAccount {
  account_id: string;
  code: string;
  name: string;
  name_el: string;
  opening: string;
  lines: FullLedgerLine[];
  total_debit: string;
  total_credit: string;
  closing: string;
}

export interface FullLedger {
  date_from: string;
  date_to: string;
  accounts: FullLedgerAccount[];
  total_debit: string;
  total_credit: string;
  agrees_with_trial_balance: boolean;
}

export interface LedgerRange {
  dateFrom: string;
  dateTo: string;
  codeFrom: string;
  codeTo: string;
  /** One account, or a heading with every account under it; "" for all (#273). */
  accountId: string;
  /** One row of Posted journals: only its entries (#292). */
  posting?: string;
}

const query = (r: LedgerRange) => ({
  date_from: r.dateFrom,
  date_to: r.dateTo,
  code_from: r.codeFrom.trim(),
  code_to: r.codeTo.trim(),
  account_id: r.accountId,
  posting: r.posting,
});

export function useFullLedger(range: LedgerRange, enabled: boolean) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["full-ledger", entityId, range],
    queryFn: () =>
      api<FullLedger>(`${base}/reports/full-ledger`, { query: query(range) }),
    enabled: enabled && !!range.dateFrom && !!range.dateTo,
  });
}

export function useFullLedgerExport(range: LedgerRange, lang: string) {
  const { base } = useScope();
  return (format: string) =>
    apiUrl(`${base}/reports/full-ledger/export`, {
      ...query(range),
      format,
      lang,
    });
}
