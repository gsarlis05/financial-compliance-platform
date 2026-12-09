// The tax calendar (M9-6, #319; brief 28): due dates fed from the computations (VAT returns, pay
// runs, corporate tax), each with the source of its due-date rule or the reason its date is not
// known; a date is never taken from memory. Paid when the matching payment is posted. The tax
// payments entered by hand stay, listed below.
import { useEffect } from "react";
import { Link } from "react-router";
import { useScope } from "../api/hooks";
import {
  type DueItem,
  useCheckTaxDue,
  useTaxCalendar,
} from "../api/taxCalendar";
import { Loading, Page, ProblemMessage } from "../components/common";
import { dayMonthYear } from "../components/ReviewNote";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";
import { formatAmount } from "../money";

/** The item's texts in the screen's language: the Greek ones where the server gives them. */
function texts(i: DueItem, locale: string) {
  const el = locale === "el";
  return {
    label: (el && i.label_el) || i.label,
    notes: el && i.notes_el?.length ? i.notes_el : i.notes,
    subject: (el && i.subject_label_el) || i.subject_label,
    reason: (el && i.unknown_reason_el) || i.unknown_reason,
  };
}

function Basis({ item }: { item: DueItem }) {
  const { t, locale } = useI18n();
  if (item.basis === "RULE" && item.rule) {
    return (
      <div className="stack">
        <span>{t("tc.basis.RULE").replace("{rule}", item.rule.id)}</span>
        <ul>
          {item.rule.sources.map((s, i) => (
            <li key={`${item.key}-${i}`}>
              {s.url ? (
                <a href={s.url} rel="noreferrer noopener" target="_blank">
                  {s.title || s.url}
                </a>
              ) : (
                s.title
              )}
              {s.publisher ? ` · ${s.publisher}` : ""}
              {s.locator ? ` · ${s.locator}` : ""}
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div>
      <div>{t(`tc.basis.${item.basis}` as MessageKey)}</div>
      {item.unknown_reason && (
        <div className="muted">{texts(item, locale).reason}</div>
      )}
    </div>
  );
}

function Items({ items }: { items: DueItem[] }) {
  const { t, locale } = useI18n();
  if (!items.length) return <p>{t("tc.none")}</p>;
  return (
    <div className="table-scroll">
      <table>
        <caption>{t("tc.items")}</caption>
        <thead>
          <tr>
            <th scope="col">{t("tc.due")}</th>
            <th scope="col">{t("tc.what")}</th>
            <th scope="col">{t("tc.amount")}</th>
            <th scope="col">{t("tc.status")}</th>
            <th scope="col">{t("tc.from")}</th>
            <th scope="col">{t("tc.basis")}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((i) => (
            <tr key={i.key}>
              <td>
                {i.due_date ? dayMonthYear(i.due_date) : t("tc.dateUnknown")}
              </td>
              <td>
                {texts(i, locale).label}
                {texts(i, locale).notes.map((n) => (
                  <div key={n} className="muted">
                    {n}
                  </div>
                ))}
              </td>
              <td className="amount">
                {i.amount === null ? "—" : formatAmount(i.amount, locale)}
                {i.amount !== null && i.nature === "EXPECTED" && (
                  <div className="muted">{t("tc.expected")}</div>
                )}
              </td>
              <td>
                {t(`tc.status.${i.status}` as MessageKey)}
                {i.done_on && ` ${dayMonthYear(i.done_on)}`}
                {i.payment_ref && ` · ${i.payment_ref}`}
              </td>
              <td>{texts(i, locale).subject}</td>
              <td>
                <Basis item={i} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TaxCalendarPage() {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const calendar = useTaxCalendar();
  const check = useCheckTaxDue();
  const { mutate } = check;
  useEffect(() => mutate(), [mutate]);
  return (
    <Page title={t("tc.title")}>
      <p>{t("tc.intro")}</p>
      {calendar.isPending ? (
        <Loading />
      ) : calendar.error ? (
        <ProblemMessage error={calendar.error} />
      ) : (
        <>
          <section className="stack" aria-labelledby="tc-items">
            <h2 id="tc-items">{t("tc.items")}</h2>
            <Items items={calendar.data.items} />
          </section>
          <section className="stack" aria-labelledby="tc-manual">
            <h2 id="tc-manual">{t("tc.manual")}</h2>
            {calendar.data.manual.length ? (
              <ul>
                {calendar.data.manual.map((m) => (
                  <li key={m.id}>
                    {dayMonthYear(m.due_date)} · {m.kind} · {m.period_label} ·{" "}
                    {formatAmount(m.amount, locale)}
                    {m.paid_on
                      ? ` · ${t("tc.status.PAID")} ${dayMonthYear(m.paid_on)}`
                      : ""}
                  </li>
                ))}
              </ul>
            ) : (
              <p>{t("tc.manualNone")}</p>
            )}
            <Link to={`/w/${slug}/e/${entityId}/commitments`}>
              {t("tc.manualEdit")}
            </Link>
          </section>
        </>
      )}
    </Page>
  );
}
