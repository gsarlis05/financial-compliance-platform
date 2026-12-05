import Decimal from "decimal.js";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  type EntryAction,
  useAccounts,
  useCounterparties,
  useDimensions,
  ENTRY_LIMIT,
  useEntries,
  useEntry,
  useEntryMutations,
  useFiscalYears,
  useMe,
  useScope,
  useVatCodes,
  useWorkspace,
} from "../api/hooks";
import { useCurrencySettings, useSuggestRate } from "../api/currency";
import { useJournals } from "../api/journal";
import type { EntryInput, JournalEntry } from "../api/types";
import {
  Loading,
  Page,
  ProblemMessage,
  StatusBadge,
} from "../components/common";
import { DocumentsPanel } from "../components/Documents";
import { Fact, ListView } from "../components/ListView";
import { useI18n } from "../i18n/I18n";
import { formatAmount } from "../money";
import { EntryForm } from "./EntryForm";
import { localDate } from "../components/PostedJournals";
import { useEntryHelpers } from "../api/entryHelpers";

function EntryTable({ entries }: { entries: JournalEntry[] }) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  if (!entries.length) {
    return <p className="muted">{t("je.none")}</p>;
  }
  return (
    <table>
      <thead>
        <tr>
          <th scope="col">{t("je.date")}</th>
          <th scope="col">{t("je.number")}</th>
          <th scope="col">{t("je.description")}</th>
          <th scope="col" className="amount">
            {t("je.amount")}
          </th>
          <th scope="col">{t("je.status")}</th>
        </tr>
      </thead>
      <tbody>
        {entries.map((e) => (
          <tr key={e.id}>
            <td>{e.accounting_date}</td>
            <td>{e.entry_no ? `${e.journal}-${e.entry_no}` : "—"}</td>
            <td>
              <Link to={`/w/${slug}/e/${entityId}/entries/${e.id}`}>
                {e.description}
              </Link>
            </td>
            <td className="amount">{formatAmount(e.total_debit, locale)}</td>
            <td>
              <StatusBadge prefix="je.status" status={e.status} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const nonZero = (amount: string) => !new Decimal(amount).isZero();

const ENTRY_STATUSES = [
  "DRAFT",
  "SUBMITTED",
  "APPROVED",
  "POSTED",
  "REJECTED",
] as const;

/** Journal entries as a list page (#278): search, filters (journal, status, dates) and the
 * chosen entry's lines in the details pane. Filters live in the address, so they can be linked. */
export function EntriesPage() {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const navigate = useNavigate();
  const root = `/w/${slug}/e/${entityId}`;
  const [params, setParams] = useSearchParams();
  const filter = (name: string) => params.get(name) ?? "";
  const journal = filter("journal");
  const status = filter("status");
  const from = filter("from");
  const to = filter("to");
  const entries = useEntries(
    status || undefined,
    journal || undefined,
    from || undefined,
    to || undefined,
  );
  const journals = useJournals().list;
  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) {
      next.set(name, value);
    } else {
      next.delete(name);
    }
    setParams(next, { replace: true });
  }
  const set = [journal, status, from, to].filter(Boolean).length;
  const number = (e: JournalEntry) =>
    e.entry_no ? `${e.journal}-${e.entry_no}` : "—";
  const open = (e: JournalEntry) => void navigate(`${root}/entries/${e.id}`);

  return (
    <Page
      title={t("je.title")}
      actions={
        <>
          <Link className="button primary" to={`${root}/journal?tab=GJ`}>
            {t("je.new")}
          </Link>
          <Link className="button" to={`${root}/entries/new`}>
            {t("je.splitEntry")}
          </Link>
        </>
      }
    >
      {entries.isPending ? <Loading /> : null}
      <ProblemMessage error={entries.error} />
      {entries.data?.length === ENTRY_LIMIT ? (
        <p className="notice">
          {t("lv.limited").replace("{n}", String(ENTRY_LIMIT))}
        </p>
      ) : null}
      <ListView
        label={t("je.title")}
        rows={entries.data ?? []}
        rowKey={(e) => e.id}
        searchText={(e) =>
          `${number(e)} ${e.accounting_date} ${e.description} ${e.total_debit}`
        }
        emptyText={t("je.none")}
        onOpen={open}
        activeFilters={set}
        columns={[
          { key: "date", header: t("je.date"), cell: (e) => e.accounting_date },
          { key: "no", header: t("je.number"), cell: number },
          {
            key: "description",
            header: t("je.description"),
            cell: (e) => (
              <Link to={`${root}/entries/${e.id}`}>{e.description}</Link>
            ),
          },
          {
            key: "amount",
            header: t("je.amount"),
            amount: true,
            cell: (e) => formatAmount(e.total_debit, locale),
          },
          {
            key: "status",
            header: t("je.status"),
            cell: (e) => <StatusBadge prefix="je.status" status={e.status} />,
          },
        ]}
        filters={
          <div className="form">
            {journals.data ? (
              <label>
                {t("je.journal")}
                <select
                  value={journal}
                  onChange={(e) => setFilter("journal", e.target.value)}
                >
                  <option value="">{t("je.allJournals")}</option>
                  {journals.data.map((j) => (
                    <option key={j.code} value={j.code}>
                      {j.code} · {j.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <label>
              {t("je.status")}
              <select
                value={status}
                onChange={(e) => setFilter("status", e.target.value)}
              >
                <option value="">{t("lv.all")}</option>
                {ENTRY_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {t(`je.status.${s}`)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("st.from")}
              <input
                type="date"
                value={from}
                onChange={(e) => setFilter("from", e.target.value)}
              />
            </label>
            <label>
              {t("st.to")}
              <input
                type="date"
                value={to}
                onChange={(e) => setFilter("to", e.target.value)}
              />
            </label>
            {set ? (
              <button
                type="button"
                className="link-button"
                onClick={() => setParams({}, { replace: true })}
              >
                {t("lv.clear")}
              </button>
            ) : null}
          </div>
        }
        details={(e) => (
          <>
            <h2>{number(e)}</h2>
            <p>{e.description}</p>
            <dl className="details-facts">
              <Fact label={t("je.date")}>{e.accounting_date}</Fact>
              <Fact label={t("je.status")}>
                <StatusBadge prefix="je.status" status={e.status} />
              </Fact>
              <Fact label={t("je.amount")}>
                {formatAmount(e.total_debit, locale)}
              </Fact>
            </dl>
            <table className="mini" aria-label={t("lv.lines")}>
              <thead>
                <tr>
                  <th scope="col">{t("lv.account")}</th>
                  <th scope="col" className="amount">
                    {t("lv.debit")}
                  </th>
                  <th scope="col" className="amount">
                    {t("lv.credit")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {e.lines.map((ln) => (
                  <tr key={ln.line_no}>
                    <td>
                      {ln.account_code}
                      {ln.counterparty_code ? ` · ${ln.counterparty_code}` : ""}
                    </td>
                    <td className="amount">
                      {nonZero(ln.debit) ? formatAmount(ln.debit, locale) : ""}
                    </td>
                    <td className="amount">
                      {nonZero(ln.credit)
                        ? formatAmount(ln.credit, locale)
                        : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Link className="button" to={`${root}/entries/${e.id}`}>
              {t("lv.openEntry")}
            </Link>
          </>
        )}
      />
    </Page>
  );
}

export function ApprovalsPage() {
  const { t } = useI18n();
  const submitted = useEntries("SUBMITTED");
  const approved = useEntries("APPROVED");
  return (
    <Page title={t("ap.title")}>
      <h2>{t("ap.toApprove")}</h2>
      {submitted.isPending ? (
        <Loading />
      ) : (
        <EntryTable entries={submitted.data ?? []} />
      )}
      <h2>{t("ap.toPost")}</h2>
      {approved.isPending ? (
        <Loading />
      ) : (
        <EntryTable entries={approved.data ?? []} />
      )}
      <ProblemMessage error={submitted.error ?? approved.error} />
    </Page>
  );
}

export function NewEntryPage() {
  const { t } = useI18n();
  const accounts = useAccounts();
  const dimensions = useDimensions();
  const counterparties = useCounterparties();
  const vatCodes = useVatCodes();
  const foreign = useForeign();
  const helpers = useEntryHelpers();
  const years = useFiscalYears();
  const { save, act } = useEntryMutations();
  const navigate = useNavigate();
  const { slug, entityId } = useScope();
  if (accounts.isPending || years.isPending) {
    return <Loading />;
  }
  function onSave(body: EntryInput, submit: boolean) {
    save.mutate(
      { body },
      {
        onSuccess: (entry) => {
          const go = () =>
            void navigate(`/w/${slug}/e/${entityId}/entries/${entry.id}`);
          if (submit) {
            act.mutate({ id: entry.id, action: "submit" }, { onSettled: go });
          } else {
            go();
          }
        },
      },
    );
  }
  return (
    <Page title={t("je.splitEntry")}>
      <EntryForm
        accounts={accounts.data ?? []}
        dimensions={dimensions.data ?? []}
        counterparties={counterparties.data ?? []}
        vatCodes={vatCodes.data ?? []}
        fiscalYears={years.data ?? []}
        foreign={foreign}
        helpers={helpers}
        saving={save.isPending || act.isPending}
        error={save.error}
        onSave={onSave}
      />
    </Page>
  );
}

/** The entry form's foreign-currency support, when the entity has it switched on (V1-2h). */
function useForeign() {
  const { get } = useCurrencySettings();
  const suggest = useSuggestRate();
  return get.data?.multi_currency_enabled
    ? { functional: get.data.functional_currency, suggest }
    : undefined;
}

/** Read-only view with the workflow actions allowed for the entry's status. A posted entry is
 * never editable; its only action is "Reverse" (AC-F2). */
export function EntryActions({
  entry,
  myId,
  onAct,
  onePerson = false,
}: {
  entry: JournalEntry;
  myId: string | undefined;
  onAct: (action: EntryAction, reason?: string) => void;
  /** One-person workspace (V1-1): the preparer may approve their own entry. */
  onePerson?: boolean;
}) {
  const { t } = useI18n();
  const [reason, setReason] = useState("");
  const withReason = (action: EntryAction) =>
    reason.trim().length >= 5 ? onAct(action, reason) : undefined;
  switch (entry.status) {
    case "DRAFT":
    case "REJECTED":
      return (
        <div className="actions">
          <button className="primary" onClick={() => onAct("submit")}>
            {t("je.submit")}
          </button>
          <button onClick={() => onAct("void")}>{t("je.void")}</button>
        </div>
      );
    case "SUBMITTED":
      return (
        <div className="actions">
          <button
            className="primary"
            disabled={!onePerson && myId === entry.prepared_by_id}
            onClick={() => onAct("approve")}
          >
            {t("je.approve")}
          </button>
          {/* Without an approval policy (e.g. personal books) a submitted entry can be posted;
              otherwise the server explains that approval is required. */}
          <button onClick={() => onAct("post")}>{t("je.post")}</button>
          <label>
            <span className="visually-hidden">{t("je.rejectReason")}</span>
            <input
              placeholder={t("je.rejectReason")}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          <button onClick={() => withReason("reject")}>{t("je.reject")}</button>
        </div>
      );
    case "APPROVED":
      return (
        <div className="actions">
          <button className="primary" onClick={() => onAct("post")}>
            {t("je.post")}
          </button>
        </div>
      );
    case "POSTED":
      return (
        <div className="actions">
          <p className="notice">
            {t(
              entry.entry_type === "REVERSAL"
                ? "je.postedReversal"
                : entry.reversed_by_entry_id
                  ? "je.postedCorrected"
                  : "je.postedReadOnly",
            )}
          </p>
          {entry.reversed_by_entry_id ||
          entry.entry_type === "REVERSAL" ? null : (
            <>
              <label>
                <span className="visually-hidden">{t("je.reverseReason")}</span>
                <input
                  placeholder={t("je.reverseReason")}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <button onClick={() => withReason("reverse")}>
                {t("je.reverse")}
              </button>
            </>
          )}
        </div>
      );
    default:
      return null;
  }
}

export function EntryDetailPage() {
  const { t, locale } = useI18n();
  const { entryId = "" } = useParams();
  const { slug, entityId } = useScope();
  const entry = useEntry(entryId);
  const me = useMe();
  const workspace = useWorkspace(slug);
  const accounts = useAccounts();
  const dimensions = useDimensions();
  const counterparties = useCounterparties();
  const vatCodes = useVatCodes();
  const foreign = useForeign();
  const helpers = useEntryHelpers();
  const years = useFiscalYears();
  const { save, act, edit } = useEntryMutations();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState(false);
  const correcting = params.get("edit") === "1";
  const setCorrecting = (on: boolean) =>
    setParams(on ? { edit: "1" } : {}, { replace: true });
  // Before and after an edit (#289): this entry against the one it edits, or against its latest
  // corrected entry.
  const edits = entry.data?.edits ?? [];
  const latest = edits[edits.length - 1];
  const editOf =
    entry.data?.edit_of_id && entry.data.entry_type !== "REVERSAL"
      ? entry.data.edit_of_id
      : "";
  const before = useEntry(editOf);
  const after = useEntry(latest?.corrected_id ?? "");
  if (entry.isPending) {
    return <Loading />;
  }
  if (!entry.data) {
    return <ProblemMessage error={entry.error} />;
  }
  const e = entry.data;
  const editable =
    (e.status === "DRAFT" || e.status === "REJECTED") && !e.edit_of_id;
  const editWaiting = edits.some((x) => x.status !== "POSTED");
  const postedEditable =
    e.status === "POSTED" &&
    !e.reversed_by_entry_id &&
    !editWaiting &&
    e.entry_type !== "REVERSAL" &&
    e.entry_type !== "CLOSING" &&
    e.entry_type !== "OPENING" &&
    e.source !== "SYSTEM";
  const root = `/w/${slug}/e/${entityId}`;
  const names = new Map(
    (accounts.data ?? []).map((a) => [
      a.id,
      locale === "el" && a.name_el ? a.name_el : a.name,
    ]),
  );
  const onAct = (action: EntryAction, reason?: string) =>
    act.mutate(
      { id: e.id, action, ...(reason ? { reason } : {}) },
      {
        onSuccess: (result) => {
          if (action === "reverse") {
            void navigate(`/w/${slug}/e/${entityId}/entries/${result.id}`);
          }
        },
      },
    );
  return (
    <Page
      title={e.description}
      actions={
        editable && !editing ? (
          <button onClick={() => setEditing(true)}>{t("je.edit")}</button>
        ) : postedEditable && !correcting ? (
          <button className="primary" onClick={() => setCorrecting(true)}>
            {t("pjn.edit")}
          </button>
        ) : null
      }
    >
      <p>
        <StatusBadge prefix="je.status" status={e.status} /> {e.accounting_date}
        {e.self_approved ? (
          <span className="badge"> {t("approval.self")}</span>
        ) : null}
        {e.entry_no ? ` · ${e.journal}-${e.entry_no}` : ""}
        {e.unlock_request_id ? (
          <span className="badge badge-warn"> {t("je.restated")}</span>
        ) : null}
      </p>
      <p className="muted">
        {t("pjn.preparedBy")}: {e.prepared_by_name || "—"} ·{" "}
        {t("pjn.approvedBy")}:{" "}
        {e.approved_by_name
          ? `${e.approved_by_name}${e.approved_at ? `, ${localDate(e.approved_at)}` : ""}`
          : t("pjn.notApproved")}
      </p>
      {edits.map((x) => (
        <p key={x.corrected_id} className="notice">
          {t("pjn.editedOn").replace("{date}", localDate(x.made_at))}:{" "}
          <Link to={`${root}/entries/${x.reversal_id}`}>
            {x.reversal_ref || t("pjn.reversal")}
          </Link>
          {" · "}
          <Link to={`${root}/entries/${x.corrected_id}`}>
            {x.corrected_ref || t("pjn.corrected")}
          </Link>
          {" · "}
          {t("pjn.editApprovedBy")}:{" "}
          {x.approved_by_name
            ? `${x.approved_by_name}${x.approved_at ? `, ${localDate(x.approved_at)}` : ""}`
            : t("pjn.notApproved")}
        </p>
      ))}
      {editWaiting ? (
        <p className="notice warn">{t("pjn.editWaiting")}</p>
      ) : null}
      {e.edit_of_id ? (
        <p>
          <Link to={`${root}/entries/${e.edit_of_id}`}>
            {(e.entry_type === "REVERSAL"
              ? t("pjn.cancelsFor")
              : t("pjn.editOf")
            ).replace("{ref}", e.edit_of_ref ?? "")}
          </Link>
        </p>
      ) : null}
      {e.rejection_reason ? (
        <p className="notice warn">{e.rejection_reason}</p>
      ) : null}
      {e.reverses_entry_id ? (
        <p>
          {t("je.reverses")}:{" "}
          <Link to={`/w/${slug}/e/${entityId}/entries/${e.reverses_entry_id}`}>
            ↗
          </Link>
        </p>
      ) : null}
      {e.reversed_by_entry_id ? (
        <p>
          {t("je.reversedBy")}:{" "}
          <Link
            to={`/w/${slug}/e/${entityId}/entries/${e.reversed_by_entry_id}`}
          >
            ↗
          </Link>
        </p>
      ) : null}
      {correcting && postedEditable ? (
        <section aria-label={t("pjn.editTitle")}>
          <h2>{t("pjn.editTitle")}</h2>
          <p className="muted">{t("pjn.editIntro")}</p>
          <EntryForm
            accounts={accounts.data ?? []}
            dimensions={dimensions.data ?? []}
            counterparties={counterparties.data ?? []}
            vatCodes={vatCodes.data ?? []}
            fiscalYears={years.data ?? []}
            foreign={foreign}
            helpers={helpers}
            initial={e}
            saving={edit.isPending}
            error={edit.error}
            onCancel={() => setCorrecting(false)}
            onSave={(body) =>
              edit.mutate(
                { id: e.id, body },
                {
                  onSuccess: (made) =>
                    void navigate(`${root}/entries/${made.corrected.id}`),
                },
              )
            }
          />
        </section>
      ) : null}
      {before.data || after.data ? (
        <div className="entry-compare">
          <section aria-label={t("pjn.before")}>
            <h2>{t("pjn.before")}</h2>
            <LinesTable entry={before.data ?? e} names={names} />
          </section>
          <section aria-label={t("pjn.after")}>
            <h2>{t("pjn.after")}</h2>
            <LinesTable entry={after.data ?? e} names={names} />
          </section>
        </div>
      ) : null}
      {editing ? (
        <EntryForm
          accounts={accounts.data ?? []}
          dimensions={dimensions.data ?? []}
          counterparties={counterparties.data ?? []}
          vatCodes={vatCodes.data ?? []}
          fiscalYears={years.data ?? []}
          foreign={foreign}
          helpers={helpers}
          initial={e}
          saving={save.isPending}
          error={save.error}
          onSave={(body, submit) =>
            save.mutate(
              { id: e.id, body },
              {
                onSuccess: () => {
                  setEditing(false);
                  if (submit) {
                    onAct("submit");
                  }
                },
              },
            )
          }
        />
      ) : (
        <>
          {before.data || after.data ? null : (
            <LinesTable entry={e} names={names} />
          )}
          <EntryActions
            entry={e}
            myId={me.data?.id}
            onAct={onAct}
            onePerson={workspace.data?.one_person ?? false}
          />
        </>
      )}
      <ProblemMessage error={act.error} />
      <DocumentsPanel entryId={e.id} />
    </Page>
  );
}

/** The lines of an entry: account, debit, credit, memo and tags, with totals. */
function LinesTable({
  entry: e,
  names,
}: {
  entry: JournalEntry;
  names: Map<string, string>;
}) {
  const { t, locale } = useI18n();
  return (
    <table>
      <thead>
        <tr>
          <th scope="col">{t("je.account")}</th>
          <th scope="col" className="amount">
            {t("je.debit")}
          </th>
          <th scope="col" className="amount">
            {t("je.credit")}
          </th>
          <th scope="col">{t("je.memo")}</th>
        </tr>
      </thead>
      <tbody>
        {e.lines.map((l) => (
          <tr key={l.line_no}>
            <td>
              {l.account_code} · {names.get(l.account_id) ?? ""}
            </td>
            <td className="amount">
              {l.debit === "0.00" ? "" : formatAmount(l.debit, locale)}
            </td>
            <td className="amount">
              {l.credit === "0.00" ? "" : formatAmount(l.credit, locale)}
            </td>
            <td>
              {l.memo}
              {l.vat_code ? (
                <span className="tag">VAT {l.vat_code}</span>
              ) : null}
              {l.counterparty_code ? (
                <span className="tag">
                  {l.counterparty_code}
                  {l.reference ? ` · ${l.reference}` : ""}
                </span>
              ) : null}
              {l.dimensions.length ? (
                <span className="tags">
                  {l.dimensions.map((d) => (
                    <span
                      key={d.dimension_id}
                      className="tag"
                      title={d.value_name}
                    >
                      {d.dimension_code}: {d.value_code}
                    </span>
                  ))}
                </span>
              ) : null}
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <th scope="row">{t("je.totals")}</th>
          <td className="amount">{formatAmount(e.total_debit, locale)}</td>
          <td className="amount">{formatAmount(e.total_credit, locale)}</td>
          <td />
        </tr>
      </tfoot>
    </table>
  );
}
