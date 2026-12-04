// The home page (#277): a greeting with the one thing that most needs attention, tiles that count
// the work waiting (each opens the list it counts), the common actions, and who owes whom by age.
import { useQueries } from "@tanstack/react-query";
import Decimal from "decimal.js";
import { Link } from "react-router";
import { api } from "../api/client";
import {
  useAgeing,
  useBankAccounts,
  useEntries,
  useMe,
  useScope,
} from "../api/hooks";
import { useInvoices } from "../api/invoices";
import { useJournals } from "../api/journal";
import { type Ageing, BUCKETS, type StatementLine } from "../api/types";
import { Page } from "../components/common";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";
import { formatAmount } from "../money";

const pad = (n: number) => String(n).padStart(2, "0");
function localToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** What is overdue in an ageing: every bucket except "not yet due". */
export function overdue(ageing: Ageing | undefined): Decimal | null {
  if (!ageing) {
    return null;
  }
  return BUCKETS.filter((b) => b !== "current").reduce(
    (sum, b) => sum.plus(new Decimal(ageing.totals[b])),
    new Decimal(0),
  );
}

interface Tile {
  key: string;
  label: MessageKey;
  value: string | null; // null while loading
  attention: boolean;
  to: string;
}

function greeting(hour: number): MessageKey {
  return hour < 12
    ? "home.morning"
    : hour < 18
      ? "home.afternoon"
      : "home.evening";
}

export function HomePage() {
  const { t, locale } = useI18n();
  const { slug, entityId, base } = useScope();
  const root = `/w/${slug}/e/${entityId}`;
  const me = useMe();
  const today = localToday();
  const submitted = useEntries("SUBMITTED");
  const approved = useEntries("APPROVED");
  const journals = useJournals().list;
  const invoices = useInvoices().list;
  const receivables = useAgeing(today, "RECEIVABLE");
  const payables = useAgeing(today, "PAYABLE");
  const banks = useBankAccounts();
  const unmatched = useQueries({
    queries: (banks.data ?? []).map((b) => ({
      queryKey: ["bank-lines", entityId, b.id, "UNMATCHED"],
      queryFn: () =>
        api<StatementLine[]>(`${base}/bank-accounts/${b.id}/lines`, {
          query: { status: "UNMATCHED" },
        }),
    })),
  });

  const count = (n: number | undefined) => (n === undefined ? null : String(n));
  const money = (d: Decimal | null) =>
    d === null ? null : formatAmount(d.toFixed(2), locale);
  const waiting = submitted.data?.length;
  const toPost = approved.data?.length;
  const lines = journals.data?.reduce((sum, j) => sum + j.lines, 0);
  const unfinished = invoices.data?.filter(
    (i) => i.status === "DRAFT" || i.status === "SUBMITTED",
  ).length;
  const owedToUs = overdue(receivables.data);
  const weOwe = overdue(payables.data);
  const bankLines =
    banks.data && unmatched.every((q) => q.data)
      ? unmatched.reduce((sum, q) => sum + (q.data?.length ?? 0), 0)
      : undefined;

  const tiles: Tile[] = [
    { key: "approvals", label: "home.waiting", value: count(waiting),
      attention: !!waiting, to: `${root}/approvals` },
    { key: "post", label: "home.toPost", value: count(toPost),
      attention: !!toPost, to: `${root}/approvals` },
    { key: "journal", label: "home.journalLines", value: count(lines),
      attention: !!lines, to: `${root}/journal` },
    { key: "invoices", label: "home.invoices", value: count(unfinished),
      attention: !!unfinished, to: `${root}/invoices` },
    { key: "receivables", label: "home.overdueIn", value: money(owedToUs),
      attention: !!owedToUs && owedToUs.gt(0), to: `${root}/receivables` },
    { key: "payables", label: "home.overdueOut", value: money(weOwe),
      attention: !!weOwe && weOwe.gt(0), to: `${root}/receivables` },
    { key: "bank", label: "home.bankLines", value: count(bankLines),
      attention: !!bankLines, to: `${root}/bank` },
  ]; // prettier-ignore

  const name = me.data?.display_name || me.data?.email || "";
  const headline = waiting
    ? t("home.headlineApprovals").replace("{n}", String(waiting))
    : owedToUs?.gt(0)
      ? t("home.headlineOverdue").replace("{amount}", money(owedToUs) ?? "")
      : t("home.headlineClear");

  return (
    <Page
      title={t("home.title")}
      actions={
        <>
          <Link className="button primary" to={`${root}/invoices`}>
            {t("home.newInvoice")}
          </Link>
          <Link className="button" to={`${root}/journal?tab=GJ`}>
            {t("home.newEntry")}
          </Link>
          <Link className="button" to={`${root}/journal?tab=PJ`}>
            {t("home.purchases")}
          </Link>
          <Link className="button" to={`${root}/bank`}>
            {t("home.bank")}
          </Link>
          <Link className="button" to={`${root}/statements?tab=GL`}>
            {t("home.ledger")}
          </Link>
        </>
      }
    >
      <section className="headline" aria-label={t("home.headline")}>
        <p className="greeting">
          {t(greeting(new Date().getHours()))}
          {name ? `, ${name}` : ""}
        </p>
        <p className="headline-text">{headline}</p>
      </section>
      <h2>{t("home.activities")}</h2>
      <ul className="tiles">
        {tiles.map((tile) => (
          <li key={tile.key}>
            <Link
              to={tile.to}
              className={tile.attention ? "tile attention" : "tile"}
              data-testid={`tile-${tile.key}`}
            >
              <span className="tile-label">{t(tile.label)}</span>
              <span className="tile-value">{tile.value ?? "…"}</span>
            </Link>
          </li>
        ))}
      </ul>
      <div className="home-charts">
        <AgeingBars
          title={t("home.receivablesAge")}
          ageing={receivables.data}
          to={`${root}/receivables`}
        />
        <AgeingBars
          title={t("home.payablesAge")}
          ageing={payables.data}
          to={`${root}/receivables`}
        />
      </div>
    </Page>
  );
}

/** Amounts by age as bars, each with its label and amount written out (no colour needed). */
function AgeingBars({
  title,
  ageing,
  to,
}: {
  title: string;
  ageing: Ageing | undefined;
  to: string;
}) {
  const { t, locale } = useI18n();
  const values = BUCKETS.map((b) =>
    ageing ? new Decimal(ageing.totals[b]) : new Decimal(0),
  );
  const largest = Decimal.max(...values, new Decimal(0));
  return (
    <section className="panel ageing-bars" aria-label={title}>
      <h3>
        <Link to={to}>{title}</Link>
      </h3>
      {ageing ? (
        <ul>
          {BUCKETS.map((b, i) => {
            const value = values[i] ?? new Decimal(0);
            const width = largest.gt(0)
              ? value.div(largest).times(100).toDecimalPlaces(1).toNumber()
              : 0;
            return (
              <li key={b} className={b === "current" ? "" : "late"}>
                <span className="bar-label">{t(`ar.bucket.${b}`)}</span>
                <span className="bar-track" aria-hidden="true">
                  <span className="bar" style={{ width: `${width}%` }} />
                </span>
                <span className="bar-value">
                  {formatAmount(value.toFixed(2), locale)}
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="muted">…</p>
      )}
    </section>
  );
}
