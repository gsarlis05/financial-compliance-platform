// The ledgers (#292): general ledger, customer, vendor, bank account, VAT entries and fixed
// asset, each for a period chosen with From/To dates (opening balance, lines with a running
// balance, closing balance), or for one posting of Posted journals ("?posting=<key>"). Each can be
// viewed here, printed (PDF) or exported (Excel, CSV); the printed copy has the same figures.
import { useState } from "react";
import { useSearchParams } from "react-router";
import { useFixedAssets } from "../api/assets";
import { useEmployees } from "../api/payroll";
import { useFullLedger, useFullLedgerExport } from "../api/fullLedger";
import { useBankAccounts, useCounterparties, useVatCodes } from "../api/hooks";
import {
  LEDGER_KINDS,
  type LedgerKind,
  useLedger,
  useLedgerExport,
} from "../api/ledgers";
import { BookView } from "../components/BookView";
import { Loading, Page, ProblemMessage } from "../components/common";
import { FullLedgerView } from "../components/FullLedgerView";
import { PeriodPicker } from "../components/PeriodPicker";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";

type Tab = "general" | LedgerKind;
export const LEDGER_TABS: [Tab, MessageKey][] = [
  ["general", "ldg.general"],
  ["customer", "ldg.customer"],
  ["vendor", "ldg.vendor"],
  ["bank", "ldg.bank"],
  ["vat", "ldg.vat"],
  ["fixed-asset", "ldg.asset"],
  ["employee", "ldg.employee"],
];

const today = () => new Date().toISOString().slice(0, 10);

export function LedgersPage() {
  const { t, locale } = useI18n();
  const [params, setParams] = useSearchParams();
  const asked = params.get("kind") ?? "general";
  const tab: Tab = (LEDGER_KINDS as readonly string[]).includes(asked)
    ? (asked as LedgerKind)
    : "general";
  const posting = params.get("posting") ?? "";
  const postingNo = params.get("no") ?? "";
  const [dateFrom, setDateFrom] = useState(`${today().slice(0, 4)}-01-01`);
  const [dateTo, setDateTo] = useState(today());
  const [subjects, setSubjects] = useState<Partial<Record<Tab, string>>>({});
  const subjectId = subjects[tab] ?? "";
  const go = (next: Record<string, string>) =>
    setParams(Object.fromEntries(Object.entries(next).filter(([, v]) => v)));
  const choose = (next: Tab) => go({ kind: next, posting, no: postingNo });

  const kind: LedgerKind = tab === "general" ? "customer" : tab;
  const scope = { dateFrom, dateTo, subjectId, posting };
  const book = useLedger(kind, scope, locale, tab !== "general");
  const bookExport = useLedgerExport(kind, scope, locale);
  const range = {
    dateFrom,
    dateTo,
    codeFrom: "",
    codeTo: "",
    accountId: "",
    posting,
  };
  const full = useFullLedger(range, tab === "general");
  const fullExport = useFullLedgerExport(range, locale);
  const exportUrl = tab === "general" ? fullExport : bookExport;
  const shown = tab === "general" ? full : book;

  return (
    <Page
      title={t("ldg.title")}
      actions={
        <span className="actions" aria-label={t("ldg.export")}>
          <a className="button primary" href={exportUrl("pdf")}>
            {t("gl.print")}
          </a>
          <a className="button" href={exportUrl("xlsx")}>
            {t("ldg.excel")}
          </a>
          <a className="button" href={exportUrl("csv")}>
            CSV
          </a>
        </span>
      }
    >
      <p className="muted">{t("ldg.intro")}</p>
      <div role="tablist" aria-label={t("ldg.title")} className="segmented">
        {LEDGER_TABS.filter(
          // The employee ledger is by period only (pay runs are not posted journals).
          ([key]) => !(posting && key === "employee"),
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? "active" : ""}
            onClick={() => choose(key)}
          >
            {t(label)}
          </button>
        ))}
      </div>
      {posting ? (
        <p className="notice">
          {t("ldg.onePosting").replace("{no}", postingNo || posting)}{" "}
          <button
            type="button"
            className="link"
            onClick={() => go({ kind: tab })}
          >
            {t("ldg.wholePeriod")}
          </button>
        </p>
      ) : (
        <PeriodPicker
          dateFrom={dateFrom}
          dateTo={dateTo}
          onChange={(from, to) => {
            setDateFrom(from);
            setDateTo(to);
          }}
        />
      )}
      {tab !== "general" ? (
        <div className="form inline">
          <SubjectPicker
            kind={tab}
            asOf={dateTo}
            value={subjectId}
            onChange={(id) => setSubjects({ ...subjects, [tab]: id })}
          />
        </div>
      ) : null}
      {shown.isPending && shown.fetchStatus !== "idle" ? <Loading /> : null}
      <ProblemMessage error={shown.error} />
      {tab === "general" && full.data ? (
        <FullLedgerView ledger={full.data} />
      ) : null}
      {tab !== "general" && book.data ? (
        <>
          {book.data.scope ? <p className="muted">{book.data.scope}</p> : null}
          <BookView
            book={book.data}
            emptyText={t(posting ? "ldg.nonePosting" : "ldg.none")}
          />
        </>
      ) : null}
    </Page>
  );
}

/** One customer, vendor, bank account, VAT code or asset, or all of them. */
function SubjectPicker({
  kind,
  asOf,
  value,
  onChange,
}: {
  kind: LedgerKind;
  asOf: string;
  value: string;
  onChange: (id: string) => void;
}) {
  const { t, locale } = useI18n();
  const parties = useCounterparties();
  const banks = useBankAccounts();
  const codes = useVatCodes();
  const assets = useFixedAssets(asOf);
  const employees = useEmployees(kind === "employee");
  const options: [string, string][] =
    kind === "customer" || kind === "vendor"
      ? (parties.data ?? [])
          .filter((p) =>
            kind === "customer" ? p.kind !== "SUPPLIER" : p.kind !== "CUSTOMER",
          )
          .map((p) => [p.id, `${p.code} · ${p.name}`])
      : kind === "bank"
        ? (banks.data ?? []).map((b) => [b.id, b.name])
        : kind === "vat"
          ? (codes.data ?? []).map((c) => [
              c.id,
              `${c.code} · ${locale === "el" && c.name_el ? c.name_el : c.name}`,
            ])
          : kind === "employee"
            ? (employees.data ?? []).map((e) => [e.id, `${e.code} · ${e.name}`])
            : (assets.data ?? []).map((a) => [a.id, `${a.code} · ${a.name}`]);
  return (
    <label>
      {t("ldg.subject")}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t("ldg.all")}</option>
        {options.map(([id, label]) => (
          <option key={id} value={id}>
            {label}
          </option>
        ))}
      </select>
    </label>
  );
}
