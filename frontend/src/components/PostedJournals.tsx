// Posted journals (#289), like the general ledger registers of the owner's accounting system: one
// row per batch of lines sent from a journal tab (any other entry is a row of its own), numbered in
// the order they were made, with who sent it, its entries and how many are posted or waiting.
// Opening a row lists its entries; each shows the accounts debited and credited, who prepared and
// approved it, and whether it was edited. Edit opens the entry, where a correction is sent for
// approval (the posted entry itself never changes). The ledger buttons of an opened row show the
// general, customer, vendor, bank account, VAT and fixed asset ledgers of that posting only (#292).
import { Link, useSearchParams } from "react-router";
import { useAccounts, useScope } from "../api/hooks";
import {
  type PostedJournal,
  usePostedJournal,
  usePostedJournals,
} from "../api/postedJournals";
import type { JournalEntry } from "../api/types";
import { useI18n } from "../i18n/I18n";
import { LEDGER_TABS } from "../pages/Ledgers";
import { formatAmount } from "../money";
import { Loading, ProblemMessage, StatusBadge } from "./common";
import { ListView } from "./ListView";

const pad = (n: number) => String(n).padStart(2, "0");
export function localDate(iso: string): string {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
export function localTime(iso: string): string {
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** "48 posted, 2 waiting", leaving out what is zero. */
export function statusText(
  row: Pick<PostedJournal, "posted" | "waiting" | "sent_back">,
  t: (key: "pjn.posted" | "pjn.waiting" | "pjn.sentBack") => string,
): string {
  const parts: string[] = [];
  if (row.posted)
    parts.push(t("pjn.posted").replace("{n}", String(row.posted)));
  if (row.waiting)
    parts.push(t("pjn.waiting").replace("{n}", String(row.waiting)));
  if (row.sent_back)
    parts.push(t("pjn.sentBack").replace("{n}", String(row.sent_back)));
  return parts.join(", ");
}

export function PostedJournals() {
  const [params, setParams] = useSearchParams();
  const key = params.get("pj") ?? "";
  const choose = (next: string) =>
    setParams(next ? { tab: "posted", pj: next } : { tab: "posted" });
  return key ? (
    <PostedJournalView rowKey={key} onBack={() => choose("")} />
  ) : (
    <PostedJournalList onOpen={(row) => choose(row.key)} />
  );
}

function PostedJournalList({
  onOpen,
}: {
  onOpen: (row: PostedJournal) => void;
}) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const list = usePostedJournals();
  const entryLink = (id: string | null, ref: string) =>
    id ? <Link to={`/w/${slug}/e/${entityId}/entries/${id}`}>{ref}</Link> : "—";
  return (
    <>
      <p className="muted">{t("pjn.intro")}</p>
      {list.isPending ? <Loading /> : <ProblemMessage error={list.error} />}
      <ListView
        label={t("pjn.tab")}
        rows={list.data ?? []}
        rowKey={(r) => r.key}
        searchText={(r) =>
          `${r.no} ${localDate(r.created_at)} ${r.user} ${r.source_code} ${r.journal} ` +
          `${r.journal_name} ` +
          `${r.first_entry} ${r.last_entry} ${r.total}`
        }
        emptyText={t("pjn.none")}
        onOpen={onOpen}
        columns={[
          {
            key: "no",
            header: t("pjn.no"),
            cell: (r) => (
              <button type="button" className="link" onClick={() => onOpen(r)}>
                {r.no}
              </button>
            ),
          },
          {
            key: "date",
            header: t("pjn.date"),
            cell: (r) => localDate(r.created_at),
          },
          {
            key: "time",
            header: t("pjn.time"),
            cell: (r) => localTime(r.created_at),
          },
          { key: "user", header: t("pjn.user"), cell: (r) => r.user },
          {
            key: "source",
            header: t("pjn.source"),
            cell: (r) => r.source_code,
          },
          {
            key: "journal",
            header: t("pjn.journal"),
            cell: (r) => `${r.journal} · ${r.journal_name}`,
          },
          {
            key: "from",
            header: t("pjn.from"),
            amount: true,
            cell: (r) => entryLink(r.first_entry_id, r.first_entry),
          },
          {
            key: "to",
            header: t("pjn.to"),
            amount: true,
            cell: (r) => entryLink(r.last_entry_id, r.last_entry),
          },
          {
            key: "entries",
            header: t("pjn.entries"),
            amount: true,
            cell: (r) => r.entries,
          },
          {
            key: "total",
            header: t("pjn.total"),
            amount: true,
            cell: (r) => formatAmount(r.total, locale),
          },
          {
            key: "status",
            header: t("pjn.status"),
            cell: (r) => statusText(r, t),
          },
        ]}
      />
    </>
  );
}

function PostedJournalView({
  rowKey,
  onBack,
}: {
  rowKey: string;
  onBack: () => void;
}) {
  const { t } = useI18n();
  const { slug, entityId } = useScope();
  const root = `/w/${slug}/e/${entityId}`;
  const found = usePostedJournal(rowKey);
  const row = found.data;
  return (
    <section aria-label={t("pjn.tab")}>
      <p>
        <button type="button" className="link" onClick={onBack}>
          ← {t("pjn.back")}
        </button>
      </p>
      {found.isPending ? <Loading /> : <ProblemMessage error={found.error} />}
      {row ? (
        <>
          <h2>{t("pjn.heading").replace("{no}", String(row.no))}</h2>
          <p className="muted">
            {localDate(row.created_at)} {localTime(row.created_at)} · {row.user}{" "}
            · {row.journal} · {row.journal_name} · {statusText(row, t)}
          </p>
          <nav className="actions" aria-label={t("pjn.ledgers")}>
            {LEDGER_TABS.filter(([kind]) => kind !== "employee").map(
              ([kind, label]) => (
                <Link
                  key={kind}
                  className="button"
                  to={`${root}/ledgers?kind=${kind}&posting=${row.key}&no=${row.no}`}
                >
                  {t(label)}
                </Link>
              ),
            )}
          </nav>
          {row.items.map((entry) => (
            <PostedEntry key={entry.id} entry={entry} />
          ))}
        </>
      ) : null}
    </section>
  );
}

function PostedEntry({ entry }: { entry: JournalEntry }) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const accounts = useAccounts();
  const root = `/w/${slug}/e/${entityId}`;
  const names = new Map(
    (accounts.data ?? []).map((a) => [
      a.id,
      locale === "el" && a.name_el ? a.name_el : a.name,
    ]),
  );
  const edits = entry.edits ?? [];
  const editable =
    entry.status === "POSTED" &&
    !entry.reversed_by_entry_id &&
    entry.entry_type !== "REVERSAL" &&
    entry.source !== "SYSTEM";
  return (
    <article
      className="panel posted-entry"
      aria-label={entry.ref || entry.description}
    >
      <header className="posted-entry-head">
        <strong>{entry.ref || "—"}</strong> {entry.accounting_date} ·{" "}
        {entry.description}{" "}
        <StatusBadge prefix="je.status" status={entry.status} />
        {entry.edit_of_id ? (
          <span className="badge">
            {entry.entry_type === "REVERSAL"
              ? t("pjn.cancelsFor").replace("{ref}", entry.edit_of_ref ?? "")
              : t("pjn.editOf").replace("{ref}", entry.edit_of_ref ?? "")}
          </span>
        ) : null}
        {edits.map((e) => (
          <span key={e.corrected_id} className="badge badge-warn">
            {t("pjn.editedOn").replace("{date}", localDate(e.made_at))}{" "}
            <Link to={`${root}/entries/${e.reversal_id}`}>
              {e.reversal_ref || t("pjn.reversal")}
            </Link>{" "}
            <Link to={`${root}/entries/${e.corrected_id}`}>
              {e.corrected_ref || t("pjn.corrected")}
            </Link>
          </span>
        ))}
        <span className="actions inline">
          <Link to={`${root}/entries/${entry.id}`}>{t("pjn.open")}</Link>
          {editable ? (
            <Link className="button" to={`${root}/entries/${entry.id}?edit=1`}>
              {t("pjn.edit")}
            </Link>
          ) : null}
        </span>
      </header>
      <table className="dense">
        <thead>
          <tr>
            <th scope="col">{t("je.account")}</th>
            <th scope="col">{t("je.memo")}</th>
            <th scope="col" className="amount">
              {t("je.debit")}
            </th>
            <th scope="col" className="amount">
              {t("je.credit")}
            </th>
          </tr>
        </thead>
        <tbody>
          {entry.lines.map((l) => (
            <tr key={l.line_no}>
              <td>
                {l.account_code} · {names.get(l.account_id) ?? ""}
                {l.counterparty_code ? (
                  <span className="tag">{l.counterparty_code}</span>
                ) : null}
              </td>
              <td>
                {l.memo}
                {l.external_document_no ? (
                  <span className="tag">{l.external_document_no}</span>
                ) : null}
              </td>
              <td className="amount">
                {l.debit === "0.00" ? "" : formatAmount(l.debit, locale)}
              </td>
              <td className="amount">
                {l.credit === "0.00" ? "" : formatAmount(l.credit, locale)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">
        {t("pjn.preparedBy")}: {entry.prepared_by_name || "—"} ·{" "}
        {t("pjn.approvedBy")}:{" "}
        {entry.approved_by_name
          ? `${entry.approved_by_name}${entry.approved_at ? `, ${localDate(entry.approved_at)}` : ""}`
          : t("pjn.notApproved")}
        {edits.map((e) => (
          <span key={e.corrected_id}>
            {" · "}
            {t("pjn.editApprovedBy")}:{" "}
            {e.approved_by_name
              ? `${e.approved_by_name}${e.approved_at ? `, ${localDate(e.approved_at)}` : ""}`
              : t("pjn.notApproved")}
          </span>
        ))}
      </p>
    </article>
  );
}
