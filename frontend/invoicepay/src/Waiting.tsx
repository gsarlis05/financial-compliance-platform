// Entries prepared but not posted (pay runs, salary payments), each finished with one button, and
// one entry's lines.
import { Link, useParams } from "react-router";
import { useEntries, useEntry, useScope } from "../../src/api/hooks";
import type { JournalEntry } from "../../src/api/types";
import {
  Loading,
  Page,
  ProblemMessage,
  ScrollRegion,
  StatusBadge,
} from "../../src/components/common";
import { useI18n } from "../../src/i18n/I18n";
import { formatAmount } from "../../src/money";
import { useFinishEntry } from "./api";
import { useText } from "./text";

const OPEN = ["DRAFT", "SUBMITTED", "APPROVED"];

function FinishButton({ entry }: { entry: JournalEntry }) {
  const text = useText();
  const finish = useFinishEntry();
  return (
    <>
      {OPEN.includes(entry.status) ? (
        <button
          type="button"
          className="primary"
          disabled={finish.isPending}
          onClick={() => finish.mutate(entry.id)}
        >
          {text("finish")}
        </button>
      ) : null}
      {finish.data ? (
        <p role="status">
          {text(finish.data.status === "POSTED" ? "finished" : "sent")}
        </p>
      ) : null}
      <ProblemMessage error={finish.error} />
    </>
  );
}

/** With `panel`, a titled box that is shown only when something waits. */
export function WaitingList({ panel = false }: { panel?: boolean }) {
  const text = useText();
  const { locale } = useI18n();
  const { slug, entityId } = useScope();
  const drafts = useEntries("DRAFT");
  const submitted = useEntries("SUBMITTED");
  const approved = useEntries("APPROVED");
  const lists = [drafts, submitted, approved];
  const entries = lists.flatMap((q) => q.data ?? []);
  const error = lists.find((q) => q.error)?.error;
  if (error) {
    return <ProblemMessage error={error} />;
  }
  if (lists.some((q) => q.isPending)) {
    return panel ? null : <Loading />;
  }
  if (!entries.length) {
    return panel ? null : <p className="muted">{text("nothingWaiting")}</p>;
  }
  const list = (
    <ul className="ip-list">
      {entries.map((e) => (
        <li key={e.id} className="ip-row">
          <div>
            <Link to={`/w/${slug}/e/${entityId}/entries/${e.id}`}>
              {e.description}
            </Link>
            <p className="muted">
              {e.accounting_date} · {formatAmount(e.total_debit, locale)}
            </p>
          </div>
          <div className="ip-row-actions">
            <FinishButton entry={e} />
          </div>
        </li>
      ))}
    </ul>
  );
  return panel ? (
    <section className="panel" aria-label={text("waiting")}>
      <h2>{text("waiting")}</h2>
      {list}
    </section>
  ) : (
    list
  );
}

export function ApprovalsPage() {
  const text = useText();
  return (
    <Page title={text("approvals")}>
      <WaitingList />
    </Page>
  );
}

export function EntryPage() {
  const text = useText();
  const { locale } = useI18n();
  const { entryId = "" } = useParams();
  const entry = useEntry(entryId);
  if (!entry.data) {
    return entry.error ? <ProblemMessage error={entry.error} /> : <Loading />;
  }
  const e = entry.data;
  const amount = (value: string) =>
    Number(value) ? formatAmount(value, locale) : "";
  return (
    <Page title={e.description}>
      <p>
        <StatusBadge prefix="je.status" status={e.status} /> {e.ref}{" "}
        {e.accounting_date}
      </p>
      <ScrollRegion label={text("entry")}>
        <table>
          <thead>
            <tr>
              <th scope="col">{text("account")}</th>
              <th scope="col" className="num">
                {text("debit")}
              </th>
              <th scope="col" className="num">
                {text("credit")}
              </th>
            </tr>
          </thead>
          <tbody>
            {e.lines.map((line) => (
              <tr key={line.line_no}>
                <td>
                  {line.account_code} {line.memo}
                </td>
                <td className="num">{amount(line.debit)}</td>
                <td className="num">{amount(line.credit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
      <FinishButton entry={e} />
    </Page>
  );
}
