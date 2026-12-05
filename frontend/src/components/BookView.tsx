// One ledger on screen (#292), as the server lays it out for print: each section (a bank account's
// recorded movements, then its statement lines not yet in the books), each block (one customer,
// vendor, bank account, VAT code or asset) with its opening balance, lines, totals and closing
// balance. Balances read "Dr" or "Cr", as on the printed copy.
import Decimal from "decimal.js";
import { Fragment } from "react";
import type { Book, BookBlock, BookColumn } from "../api/ledgers";
import { useI18n } from "../i18n/I18n";
import { formatAmount } from "../money";

const day = (iso: string) =>
  `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;

export function BookView({
  book,
  emptyText,
}: {
  book: Book;
  emptyText: string;
}) {
  const { t, locale } = useI18n();
  const money = (value: string) => formatAmount(value, locale);
  const side = (value: string) => {
    const d = new Decimal(value);
    if (d.isZero()) return money("0.00");
    return `${money(d.abs().toFixed(2))} ${d.isPositive() ? t("gl.dr") : t("gl.cr")}`;
  };
  const cell = (value: string | null, column: BookColumn) => {
    if (value === null || value === "") return "";
    if (column.kind === "date") return day(value);
    if (column.kind === "balance") return side(value);
    if (column.kind === "amount") return money(value);
    return value;
  };
  const numeric = (c: BookColumn) =>
    c.kind === "amount" || c.kind === "balance";
  const align = (i: number) => {
    const c = book.columns[i];
    return c && numeric(c) ? "amount" : "";
  };
  const firstText = Math.max(
    0,
    book.columns.findIndex((c) => c.kind === "text"),
  );
  const balanceAt = book.columns.findIndex((c) => c.kind === "balance");
  const firstDate = book.columns.findIndex((c) => c.kind === "date");
  // An opening or closing row: its date, the label in the first text column, the balance.
  const marker = (label: string, date: string, value: string) =>
    book.columns.map((_, i) => {
      if (i === firstDate) return day(date);
      if (i === firstText) return label;
      if (i === balanceAt) return side(value);
      return "";
    });

  const total = (block: BookBlock, i: number) => {
    const value = block.totals[String(i)];
    return value === undefined ? "" : money(value);
  };

  const rowsOf = (block: BookBlock) => (
    <>
      {block.opening !== null ? (
        <tr className="muted">
          {marker(t("gl.opening"), book.date_from, block.opening).map(
            (v, i) => (
              <td key={i} className={align(i)}>
                {v}
              </td>
            ),
          )}
        </tr>
      ) : null}
      {block.rows.map((row, r) => (
        <tr key={r}>
          {book.columns.map((c, i) => (
            <td key={i} className={align(i)}>
              {cell(row[i] ?? null, c)}
            </td>
          ))}
        </tr>
      ))}
      {Object.keys(block.totals).length ? (
        <tr className="subtotal-row">
          {book.columns.map((c, i) => (
            <td key={i} className={numeric(c) ? "amount" : ""}>
              {i === firstText ? t("ldg.totals") : total(block, i)}
            </td>
          ))}
        </tr>
      ) : null}
      {block.closing !== null ? (
        <tr className="subtotal-row">
          {marker(t("gl.closing"), book.date_to, block.closing).map((v, i) => (
            <td key={i} className={align(i)}>
              {v}
            </td>
          ))}
        </tr>
      ) : null}
    </>
  );

  return (
    <>
      {book.sections.map((section) => (
        <section key={section.title} aria-label={section.title}>
          <h2>{section.title}</h2>
          {section.note ? <p className="muted">{section.note}</p> : null}
          {section.blocks.length === 0 ? (
            <p className="muted">{emptyText}</p>
          ) : (
            <div className="table-scroll">
              <table className="full-ledger" aria-label={section.title}>
                <thead>
                  <tr>
                    {book.columns.map((c) => (
                      <th
                        key={c.header}
                        scope="col"
                        className={numeric(c) ? "amount" : undefined}
                      >
                        {c.header}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {section.blocks.map((block, b) => (
                    <Fragment key={`${block.heading}-${b}`}>
                      <tr className="heading-row">
                        <th scope="rowgroup" colSpan={book.columns.length}>
                          {block.heading}
                        </th>
                      </tr>
                      {rowsOf(block)}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ))}
    </>
  );
}
