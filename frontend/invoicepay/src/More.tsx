// More: the less used pages; reports for the accountant; and the settings.
import { type SyntheticEvent, useState } from "react";
import { Link } from "react-router";
import { useFullLedgerExport } from "../../src/api/fullLedger";
import {
  useAccounts,
  useBankAccountMutations,
  useBankAccounts,
  useScope,
} from "../../src/api/hooks";
import { type LedgerKind, useLedgerExport } from "../../src/api/ledgers";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../../src/components/common";
import { useI18n } from "../../src/i18n/I18n";
import { today } from "./format";
import { type TextKey, useText } from "./text";

const PAGES: TextKey[] = [
  "customers",
  "approvals",
  "reports",
  "settings",
  "years",
  "data",
];

export function MorePage() {
  const text = useText();
  const { slug, entityId } = useScope();
  return (
    <Page title={text("more")}>
      <ul className="ip-list">
        {PAGES.map((page) => (
          <li key={page}>
            <Link className="ip-row" to={`/w/${slug}/e/${entityId}/${page}`}>
              <strong>{text(page)}</strong>
              <span aria-hidden="true">›</span>
            </Link>
          </li>
        ))}
      </ul>
      <section className="panel">
        <h2>{text("installTitle")}</h2>
        <p>{text("installHelp")}</p>
      </section>
    </Page>
  );
}

interface Range {
  dateFrom: string;
  dateTo: string;
}

const LEDGERS: [LedgerKind, TextKey][] = [
  ["customer", "rCustomer"],
  ["employee", "rEmployee"],
  ["vat", "rVat"],
  ["bank", "rBank"],
];

export function ReportsPage() {
  const text = useText();
  const { locale } = useI18n();
  const [range, setRange] = useState<Range>({
    dateFrom: `${today().slice(0, 4)}-01-01`,
    // The whole year: a pay run is often dated the end of the month, after today.
    dateTo: `${today().slice(0, 4)}-12-31`,
  });
  const general = useFullLedgerExport(
    { ...range, codeFrom: "", codeTo: "", accountId: "" },
    locale,
  );
  return (
    <Page title={text("reports")}>
      <p className="muted">{text("reportsHelp")}</p>
      <div className="ip-form ip-inline">
        <label>
          {text("from")}
          <input
            type="date"
            value={range.dateFrom}
            onChange={(e) => setRange({ ...range, dateFrom: e.target.value })}
          />
        </label>
        <label>
          {text("to")}
          <input
            type="date"
            value={range.dateTo}
            onChange={(e) => setRange({ ...range, dateTo: e.target.value })}
          />
        </label>
      </div>
      <ul className="ip-list">
        <ReportRow name={text("rGeneral")} url={general} />
        {LEDGERS.map(([kind, label]) => (
          <LedgerRow key={kind} kind={kind} name={text(label)} range={range} />
        ))}
      </ul>
    </Page>
  );
}

function LedgerRow({
  kind,
  name,
  range,
}: {
  kind: LedgerKind;
  name: string;
  range: Range;
}) {
  const { locale } = useI18n();
  const url = useLedgerExport(
    kind,
    { ...range, subjectId: "", posting: "" },
    locale,
  );
  return <ReportRow name={name} url={url} />;
}

function ReportRow({
  name,
  url,
}: {
  name: string;
  url: (format: string) => string;
}) {
  return (
    <li className="ip-row">
      <strong>{name}</strong>
      <div className="ip-row-actions">
        {(
          [
            ["pdf", "PDF"],
            ["xlsx", "Excel"],
            ["csv", "CSV"],
          ] as const
        ).map(([format, label]) => (
          <a
            key={format}
            className="button"
            href={url(format)}
            aria-label={`${name} ${label}`}
          >
            {label}
          </a>
        ))}
      </div>
    </li>
  );
}

export function SettingsPage() {
  const text = useText();
  const banks = useBankAccounts();
  const accounts = useAccounts();
  const add = useBankAccountMutations();
  const [name, setName] = useState("");
  const [iban, setIban] = useState("");
  const [chosen, setChosen] = useState("");
  const used = new Set((banks.data ?? []).map((b) => b.ledger_account_id));
  // The chart's bank and cash accounts (13xx) not yet linked to a bank account.
  const free = (accounts.data ?? []).filter(
    (a) => a.code.startsWith("13") && a.is_postable && !used.has(a.id),
  );
  const account = free.find((a) => a.id === chosen)?.id ?? free[0]?.id ?? "";
  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    add.mutate(
      { ledger_account_id: account, name, iban },
      {
        onSuccess: () => {
          setName("");
          setIban("");
        },
      },
    );
  };
  return (
    <Page title={text("settings")}>
      <h2>{text("bankAccounts")}</h2>
      {banks.isPending ? <Loading /> : null}
      <ProblemMessage error={banks.error} />
      <ul className="ip-list">
        {(banks.data ?? []).map((b) => (
          <li key={b.id} className="ip-row">
            <strong>{b.name}</strong>
            <span className="muted">{b.iban || "—"}</span>
          </li>
        ))}
      </ul>
      {free.length ? (
        <form className="panel ip-form" onSubmit={submit}>
          <h3>{text("addBank")}</h3>
          <label>
            {text("bankLabel")}
            <input
              value={name}
              required
              maxLength={100}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label>
            {text("iban")}
            <input
              value={iban}
              maxLength={42}
              onChange={(e) => setIban(e.target.value)}
            />
            <FieldError error={add.error} field="iban" />
          </label>
          <label>
            {text("ledgerAccount")}
            <select value={account} onChange={(e) => setChosen(e.target.value)}>
              {free.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.code} {a.name}
                </option>
              ))}
            </select>
          </label>
          <ProblemMessage error={add.error} />
          <button type="submit" className="primary" disabled={add.isPending}>
            {text("add")}
          </button>
        </form>
      ) : null}
    </Page>
  );
}
