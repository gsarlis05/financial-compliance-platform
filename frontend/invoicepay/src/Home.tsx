// Home: what customers owe, the invoices and pay run in hand, and what waits for the person.
import Decimal from "decimal.js";
import { Link } from "react-router";
import { useScope } from "../../src/api/hooks";
import { useInvoices } from "../../src/api/invoices";
import { usePayRuns } from "../../src/api/payroll";
import { Page, ProblemMessage } from "../../src/components/common";
import { useI18n } from "../../src/i18n/I18n";
import { formatAmount, today } from "./format";
import { type Balance, useBalances } from "./api";
import { type TextKey, useText } from "./text";
import { WaitingList } from "./Waiting";

const sumOpen = (rows: Balance[]) =>
  rows
    .reduce((sum, r) => sum.plus(new Decimal(r.open)), new Decimal(0))
    .toFixed(2);

export function HomePage() {
  const text = useText();
  const { locale } = useI18n();
  const { slug, entityId } = useScope();
  const root = `/w/${slug}/e/${entityId}`;
  const balances = useBalances();
  const invoices = useInvoices().list;
  const runs = usePayRuns();
  const now = today();
  const owed = balances.data ?? [];
  const late = owed.filter((b) => b.due_date !== null && b.due_date < now);
  const overdue = sumOpen(late);
  const drafts = invoices.data?.filter(
    (i) => i.status === "DRAFT" || i.status === "SUBMITTED",
  ).length;
  const latest = (runs.data ?? [])
    .filter((r) => r.live)
    .reduce<string>((max, r) => (r.month > max ? r.month : max), "");
  const month = latest
    ? new Intl.DateTimeFormat(locale, {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
      }).format(new Date(`${latest}T00:00:00Z`))
    : text("noPayRun");
  const tiles: [TextKey, string | null, string, boolean][] = [
    [
      "owed",
      balances.data ? formatAmount(sumOpen(owed), locale) : null,
      "payments",
      false,
    ],
    [
      "overdue",
      balances.data ? formatAmount(overdue, locale) : null,
      "payments",
      overdue !== "0.00",
    ],
    [
      "drafts",
      drafts === undefined ? null : String(drafts),
      "invoices",
      !!drafts,
    ],
    ["lastPay", runs.data ? month : null, "payroll", false],
  ];
  return (
    <Page
      title={text("home")}
      actions={
        <>
          <Link className="button primary" to={`${root}/invoices`}>
            {text("newInvoice")}
          </Link>
          <Link className="button" to={`${root}/payroll`}>
            {text("runPayroll")}
          </Link>
        </>
      }
    >
      <ProblemMessage error={balances.error ?? invoices.error ?? runs.error} />
      <ul className="tiles ip-tiles">
        {tiles.map(([label, value, to, attention]) => (
          <li key={label}>
            <Link
              to={`${root}/${to}`}
              className={attention ? "tile attention" : "tile"}
            >
              <span className="tile-label">{text(label)}</span>
              <span className="tile-value">{value ?? "…"}</span>
            </Link>
          </li>
        ))}
      </ul>
      <h2>{text("waiting")}</h2>
      <WaitingList />
    </Page>
  );
}
