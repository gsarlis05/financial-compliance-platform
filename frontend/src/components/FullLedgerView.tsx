// The general ledger of every account on the statements screen (#269): for the period and an
// optional range of account codes, each account's opening balance, every posted line with its
// running balance, and its closing balance. Balances read "Dr" or "Cr".
import Decimal from "decimal.js";
import { Fragment, useState } from "react";
import { Link } from "react-router";
import type { FullLedger } from "../api/fullLedger";
import { useScope } from "../api/hooks";
import { useI18n } from "../i18n/I18n";
import { formatAmount } from "../money";

export function FullLedgerView({ ledger }: { ledger: FullLedger }) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const [query, setQuery] = useState("");
  const money = (value: string) => formatAmount(value, locale);
  const side = (value: string) => {
    const d = new Decimal(value);
    if (d.isZero()) {
      return money("0.00");
    }
    return `${money(d.abs().toFixed(2))} ${d.isPositive() ? t("gl.dr") : t("gl.cr")}`;
  };
  const day = (iso: string) =>
    `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
  const name = (a: FullLedger["accounts"][number]) =>
    locale === "el" && a.name_el ? a.name_el : a.name;

  // Search the lines (#287): entry no., description, reference or the other party's document
  // no.; every word, any order. Accounts without a matching line are left out while searching.
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = (ln: FullLedger["accounts"][number]["lines"][number]) => {
    const text =
      `${ln.entry_ref} ${ln.description} ${ln.reference} ${ln.external_document_no}`.toLowerCase();
    return words.every((w) => text.includes(w));
  };
  const accounts = ledger.accounts
    .map((a) => ({
      ...a,
      shown: words.length ? a.lines.filter(matches) : a.lines,
    }))
    .filter((a) => !words.length || a.shown.length);

  if (ledger.accounts.length === 0) {
    return <p className="muted">{t("gl.empty")}</p>;
  }
  return (
    <>
      <div className="form inline">
        <label>
          {t("gl.search")}
          <input
            type="search"
            value={query}
            placeholder={t("gl.searchHint")}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
      </div>
      <p
        className={ledger.agrees_with_trial_balance ? "notice" : "notice warn"}
        role={ledger.agrees_with_trial_balance ? undefined : "alert"}
      >
        {ledger.agrees_with_trial_balance ? t("gl.agrees") : t("gl.differs")}
      </p>
      <div className="table-scroll">
        <table className="full-ledger" aria-label={t("gl.title")}>
          <thead>
            <tr>
              <th scope="col">{t("gl.date")}</th>
              <th scope="col">{t("gl.entry")}</th>
              <th scope="col">{t("gl.description")}</th>
              <th scope="col">{t("gl.reference")}</th>
              <th scope="col">{t("gl.external")}</th>
              <th scope="col" className="amount">
                {t("gl.debit")}
              </th>
              <th scope="col" className="amount">
                {t("gl.credit")}
              </th>
              <th scope="col" className="amount">
                {t("gl.balance")}
              </th>
            </tr>
          </thead>
          <tbody>
            {accounts.map((a) => (
              <Fragment key={a.account_id}>
                <tr className="heading-row">
                  <th scope="rowgroup" colSpan={8}>
                    {a.code} · {name(a)}
                  </th>
                </tr>
                <tr className="muted">
                  <td>{day(ledger.date_from)}</td>
                  <td />
                  <td>{t("gl.opening")}</td>
                  <td />
                  <td />
                  <td />
                  <td />
                  <td className="amount">{side(a.opening)}</td>
                </tr>
                {a.shown.map((ln, i) => (
                  <tr key={`${ln.entry_id}-${i}`}>
                    <td>{day(ln.accounting_date)}</td>
                    <td>
                      <Link
                        to={`/w/${slug}/e/${entityId}/entries/${ln.entry_id}`}
                      >
                        {ln.entry_ref}
                      </Link>
                    </td>
                    <td>{ln.description}</td>
                    <td>{ln.reference}</td>
                    <td>{ln.external_document_no}</td>
                    <td className="amount">
                      {ln.debit === "0.00" ? "" : money(ln.debit)}
                    </td>
                    <td className="amount">
                      {ln.credit === "0.00" ? "" : money(ln.credit)}
                    </td>
                    <td className="amount">{side(ln.balance)}</td>
                  </tr>
                ))}
                <tr className="subtotal-row">
                  <td>{day(ledger.date_to)}</td>
                  <td />
                  <td>{t("gl.closing")}</td>
                  <td />
                  <td />
                  <td className="amount">{money(a.total_debit)}</td>
                  <td className="amount">{money(a.total_credit)}</td>
                  <td className="amount">{side(a.closing)}</td>
                </tr>
              </Fragment>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" colSpan={5}>
                {t("gl.grand")}
              </th>
              <td className="amount" data-testid="gl-total-debit">
                {money(ledger.total_debit)}
              </td>
              <td className="amount" data-testid="gl-total-credit">
                {money(ledger.total_credit)}
              </td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
    </>
  );
}
