import { Fragment, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ApiError, apiUrl } from "../api/client";
import {
  useAccounts,
  useGeneralLedger,
  useScope,
  useStatements,
} from "../api/hooks";
import type { Statement, StatementAccount, StatementRow } from "../api/types";
import { useFullLedger, useFullLedgerExport } from "../api/fullLedger";
import { AccountPicker } from "../components/AccountPicker";
import { Loading, Page, ProblemMessage } from "../components/common";
import { PeriodPicker } from "../components/PeriodPicker";
import { FullLedgerView } from "../components/FullLedgerView";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";
import { formatAmount } from "../money";

type Kind = "PL" | "BS" | "CF" | "GL";
const TABS: [Kind, MessageKey][] = [
  ["PL", "st.pl"],
  ["BS", "st.bs"],
  ["CF", "st.cf"],
  ["GL", "gl.title"],
];
type LedgerTarget = { id: string; label: string };

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

/** P&L, balance sheet and cash flow with prior-year comparatives, drill-down and export (M2-8). */
export function StatementsPage() {
  const { t, locale } = useI18n();
  const { slug, entityId, base } = useScope();
  const [dateFrom, setDateFrom] = useState(`${today().slice(0, 4)}-01-01`);
  const [dateTo, setDateTo] = useState(today());
  const [compare, setCompare] = useState(true);
  const [params] = useSearchParams();
  // "?tab=GL" opens the general ledger directly (from "Tell me", #276).
  const [tab, setTab] = useState<Kind>(() =>
    params.get("tab") === "GL" ? "GL" : "PL",
  );
  const [ledger, setLedger] = useState<LedgerTarget | null>(null);
  const comparative = compare ? "prior_year" : "none";
  const statements = useStatements(dateFrom, dateTo, comparative);
  const data = statements.data;
  const blocked =
    statements.error instanceof ApiError &&
    statements.error.code === "metrics.statements.mapping_incomplete"
      ? statements.error.fieldErrors()
      : null;
  const [codeFrom, setCodeFrom] = useState("");
  const [codeTo, setCodeTo] = useState("");
  const [accountId, setAccountId] = useState("");
  const range = { dateFrom, dateTo, codeFrom, codeTo, accountId };
  const full = useFullLedger(range, tab === "GL");
  const ledgerExport = useFullLedgerExport(range, locale);
  const shown: Statement | undefined =
    data && tab !== "GL"
      ? {
          PL: data.profit_and_loss,
          BS: data.balance_sheet,
          CF: data.cash_flow,
        }[tab]
      : undefined;
  const exportUrl = (format: string) =>
    apiUrl(`${base}/statements/export`, {
      date_from: dateFrom,
      date_to: dateTo,
      comparative,
      format,
      lang: locale,
    });

  return (
    <Page
      title={t("st.title")}
      actions={
        tab === "GL" ? (
          <span className="actions" aria-label={t("gl.export")}>
            <a className="button primary" href={ledgerExport("pdf")}>
              {t("gl.print")}
            </a>
            {["xlsx", "csv"].map((format) => (
              <a key={format} className="button" href={ledgerExport(format)}>
                {t("st.export")} {format.toUpperCase()}
              </a>
            ))}
          </span>
        ) : data ? (
          <span className="actions" aria-label={t("st.export")}>
            {["pdf", "xlsx", "csv"].map((format) => (
              <a key={format} className="button" href={exportUrl(format)}>
                {t("st.export")} {format.toUpperCase()}
              </a>
            ))}
          </span>
        ) : null
      }
    >
      <p className="muted">{t("st.help")}</p>
      <PeriodPicker
        dateFrom={dateFrom}
        dateTo={dateTo}
        onChange={(from, to) => {
          setDateFrom(from);
          setDateTo(to);
        }}
      />
      <div className="form inline">
        <label className="checkbox">
          <input
            type="checkbox"
            checked={compare}
            onChange={(e) => setCompare(e.target.checked)}
          />
          {t("st.comparative")}
        </label>
      </div>
      {statements.isPending && statements.fetchStatus !== "idle" ? (
        <Loading />
      ) : null}
      {blocked ? (
        <div
          className="notice warn"
          role="alert"
          data-testid="statements-blocked"
        >
          <p>
            {t("st.blocked")} {Object.keys(blocked).join(", ")}
          </p>
          <Link to={`/w/${slug}/e/${entityId}/mapping`}>
            {t("st.openMapping")}
          </Link>
        </div>
      ) : (
        <ProblemMessage error={statements.error} />
      )}
      {data && shown ? (
        <>
          <p
            className={data.ok ? "notice" : "notice warn"}
            role={data.ok ? undefined : "alert"}
          >
            {data.ok ? t("st.checksOk") : t("st.checksFailed")}{" "}
            {t("st.watermark")}
            {data.watermark}.
          </p>
          <Tabs tab={tab} onTab={setTab} />
          <StatementTable
            statement={shown}
            comparative={data.comparative_from !== null}
            onLedger={(account) => setLedger(account)}
          />
        </>
      ) : null}
      {tab === "GL" ? (
        <>
          <Tabs tab={tab} onTab={setTab} />
          <div className="form inline">
            <LedgerAccountPicker value={accountId} onChange={setAccountId} />
            <label>
              {t("gl.codeFrom")}
              <input
                value={codeFrom}
                maxLength={20}
                placeholder="1000"
                onChange={(e) => setCodeFrom(e.target.value)}
              />
            </label>
            <label>
              {t("gl.codeTo")}
              <input
                value={codeTo}
                maxLength={20}
                placeholder="9999"
                onChange={(e) => setCodeTo(e.target.value)}
              />
            </label>
          </div>
          {full.isPending && full.fetchStatus !== "idle" ? <Loading /> : null}
          <ProblemMessage error={full.error} />
          {full.data ? <FullLedgerView ledger={full.data} /> : null}
        </>
      ) : null}
      {ledger ? (
        <LedgerPanel
          target={ledger}
          dateFrom={dateFrom}
          dateTo={dateTo}
          onClose={() => setLedger(null)}
        />
      ) : null}
    </Page>
  );
}

/** One account, or a heading with every account under it (#273); empty for all accounts. */
function LedgerAccountPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (id: string) => void;
}) {
  const { t, locale } = useI18n();
  const accounts = useAccounts();
  const name = (en: string, el: string) => (locale === "el" && el ? el : en);
  return (
    <div className="field-caption">
      <span aria-hidden="true">{t("gl.account")}</span>
      <AccountPicker
        label={t("gl.account")}
        className="gl-account"
        choices={(accounts.data ?? []).map((a) => ({
          key: a.id,
          code: a.code,
          name: a.is_postable
            ? name(a.name, a.name_el)
            : `${name(a.name, a.name_el)} (${t("gl.heading")})`,
          group: "ACCOUNT",
        }))}
        groups={[{ key: "ACCOUNT", label: "" }]}
        value={value}
        onChange={onChange}
      />
    </div>
  );
}

function Tabs({ tab, onTab }: { tab: Kind; onTab: (kind: Kind) => void }) {
  const { t } = useI18n();
  return (
    <div role="tablist" aria-label={t("st.title")} className="segmented">
      {TABS.map(([kind, label]) => (
        <button
          key={kind}
          type="button"
          role="tab"
          aria-selected={tab === kind}
          className={tab === kind ? "active" : ""}
          onClick={() => onTab(kind)}
        >
          {t(label)}
        </button>
      ))}
    </div>
  );
}

function StatementTable({
  statement,
  comparative,
  onLedger,
}: {
  statement: Statement;
  comparative: boolean;
  onLedger: (target: LedgerTarget) => void;
}) {
  const { t, locale } = useI18n();
  const [open, setOpen] = useState<Set<string>>(new Set());
  const name = (r: { name: string; name_el: string }) =>
    locale === "el" && r.name_el ? r.name_el : r.name;
  const money = (value: string | null) =>
    value === null ? "" : formatAmount(value, locale);
  const toggle = (code: string) =>
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(code)) {
        next.delete(code);
      } else {
        next.add(code);
      }
      return next;
    });
  const columns = comparative ? 3 : 2;
  return (
    <div className="table-scroll">
      <table className="statement" aria-label={name(statement)}>
        <thead>
          <tr>
            <th scope="col">{name(statement)}</th>
            <th scope="col" className="amount">
              {t("st.current")}
            </th>
            {comparative ? (
              <th scope="col" className="amount">
                {t("st.prior")}
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {statement.rows.map((row: StatementRow) =>
            row.kind === "heading" ? (
              <tr key={row.code} className="heading">
                <th scope="colgroup" colSpan={columns}>
                  {name(row)}
                </th>
              </tr>
            ) : (
              <Fragment key={row.code}>
                <tr className={row.kind}>
                  <th scope="row">
                    {row.accounts.length ? (
                      <button
                        type="button"
                        className="link-button"
                        aria-expanded={open.has(row.code)}
                        title={t("st.drill")}
                        onClick={() => toggle(row.code)}
                      >
                        {open.has(row.code) ? "▾" : "▸"} {name(row)}
                      </button>
                    ) : (
                      name(row)
                    )}
                  </th>
                  <td className="amount">{money(row.current)}</td>
                  {comparative ? (
                    <td className="amount">{money(row.comparative)}</td>
                  ) : null}
                </tr>
                {open.has(row.code)
                  ? row.accounts.map((a: StatementAccount) => (
                      <tr
                        key={`${row.code}:${a.account_id ?? a.name}`}
                        className="account"
                      >
                        <td>
                          {a.account_id ? (
                            <button
                              type="button"
                              className="link-button"
                              onClick={() =>
                                onLedger({
                                  id: a.account_id ?? "",
                                  label: `${a.code} · ${name(a)}`,
                                })
                              }
                            >
                              {a.code} · {name(a)}
                            </button>
                          ) : (
                            <span className="muted">
                              {name(a)} ({t("st.computed")})
                            </span>
                          )}
                        </td>
                        <td className="amount">{money(a.current)}</td>
                        {comparative ? (
                          <td className="amount">{money(a.comparative)}</td>
                        ) : null}
                      </tr>
                    ))
                  : null}
              </Fragment>
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}

function LedgerPanel({
  target,
  dateFrom,
  dateTo,
  onClose,
}: {
  target: LedgerTarget;
  dateFrom: string;
  dateTo: string;
  onClose: () => void;
}) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const gl = useGeneralLedger(target.id, dateFrom, dateTo);
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    panel.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [target.id]);
  return (
    <section
      ref={panel}
      className="panel"
      aria-label={`${t("st.ledger")}: ${target.label}`}
    >
      <header className="page-header">
        <h2>
          {t("st.ledger")}: {target.label}
        </h2>
        <button type="button" onClick={onClose}>
          {t("st.close")}
        </button>
      </header>
      {gl.isPending ? <Loading /> : null}
      <ProblemMessage error={gl.error} />
      {gl.data ? (
        <div className="table-scroll">
          <p>
            {t("st.opening")}: {formatAmount(gl.data.opening_balance, locale)}
          </p>
          {gl.data.lines.length === 0 ? (
            <p className="muted">{t("st.noLines")}</p>
          ) : null}
          {gl.data.lines.length ? (
            <table>
              <thead>
                <tr>
                  <th scope="col">{t("je.date")}</th>
                  <th scope="col">{t("je.number")}</th>
                  <th scope="col">{t("je.description")}</th>
                  <th scope="col" className="amount">
                    {t("je.debit")}
                  </th>
                  <th scope="col" className="amount">
                    {t("je.credit")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {gl.data.lines.map((line, index) => (
                  <tr key={`${line.entry_id}:${index}`}>
                    <td>{line.accounting_date}</td>
                    <td>
                      <Link
                        to={`/w/${slug}/e/${entityId}/entries/${line.entry_id}`}
                      >
                        {line.entry_ref}
                      </Link>
                    </td>
                    <td>{line.description}</td>
                    <td className="amount">
                      {line.debit === "0.00"
                        ? ""
                        : formatAmount(line.debit, locale)}
                    </td>
                    <td className="amount">
                      {line.credit === "0.00"
                        ? ""
                        : formatAmount(line.credit, locale)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
          <p>
            {t("st.closing")}: {formatAmount(gl.data.closing_balance, locale)}
          </p>
        </div>
      ) : null}
    </section>
  );
}
