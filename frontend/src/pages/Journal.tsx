// The general journal (#263): one line is one whole entry. Columns, left to right: date,
// document no., account, description, VAT code, amount, net, VAT, balancing account. A positive
// amount debits the account and credits the balancing account; a negative amount does the
// opposite. Type the amount (including VAT) or the net; the other figures follow from the VAT
// code. Lines are kept as drafts until "Send for approval" turns them all into entries.
// The line (#287), left to right: posting date, document no., external document no., account
// type and no., description, VAT code, amount, VAT base amount, VAT amount, bal. account type and
// no. A type is G/L account, vendor, customer or bank (a bank account of the Bank screen); a new
// line takes the types (never the numbers) of the line above. The whole line fits the screen.
// Tabs (#275): one per journal (Purchases, Sales, Bank, General, and journals added by hand); each
// keeps its own lines and numbers its own entries. A tab, once opened, stays open while you
// switch, so nothing typed is lost; a dot marks a tab with unsaved changes. The last tab, Posted
// journals (#289), lists what was sent: see components/PostedJournals.tsx.
import Decimal from "decimal.js";
import { type SyntheticEvent, useCallback, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import { PostedJournals } from "../components/PostedJournals";
import { type SuggestField, useEntryHelpers } from "../api/entryHelpers";
import {
  useBankAccounts,
  useAccounts,
  useCounterparties,
  useScope,
  useVatCodes,
} from "../api/hooks";
import {
  type JournalLine,
  type JournalLineOut,
  type JournalTab,
  type SentEntry,
  type SideKind,
  split,
  useJournal,
  useJournals,
} from "../api/journal";
import { type AccountChoice, AccountPicker } from "../components/AccountPicker";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../components/common";
import { SuggestInput } from "../components/SuggestInput";
import { VatCodePicker } from "../components/VatCodePicker";
import { useI18n } from "../i18n/I18n";
import { formatAmount } from "../money";

interface Row extends JournalLine {
  key: string;
}

const TYPED = /^-?\d{1,15}(\.\d{1,2})?$/;
// Codes one line cannot express: a reverse charge or import VAT books VAT on both sides or at
// customs, and a settlement moves VAT between accounts (use New entry for those).
const NOT_HERE = new Set(["REVERSE_CHARGE", "SETTLEMENT"]);

let nextKey = 0;
const newKey = () => `row-${(nextKey += 1)}`;

/** "1 234,50" or "1,234.50" as typed, made "1234.50"; anything else is left as it is. */
export function cleanAmount(text: string): string {
  let s = text.trim().replace(/\s/g, "");
  if (s.includes(",") && s.includes(".")) {
    s = s.replace(/,/g, "");
  } else {
    s = s.replace(",", ".");
  }
  return s;
}

/** The next document number: the last digits counted up, keeping their width (J-0009 → J-0010). */
export function nextDocument(previous: string): string {
  const match = /^(.*?)(\d+)$/.exec(previous);
  if (!match) {
    return previous;
  }
  const [, head = "", digits = ""] = match;
  const next = String(Number(digits) + 1).padStart(digits.length, "0");
  return `${head}${next}`;
}

function today(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function blankRow(previous?: Row): Row {
  const day = today();
  return {
    key: newKey(),
    accounting_date: previous?.accounting_date ?? day,
    document_no: previous
      ? nextDocument(previous.document_no)
      : `J${day.slice(2, 4)}${day.slice(5, 7)}${day.slice(8, 10)}-01`,
    external_document_no: "",
    description: "",
    // The types follow the line above (the first line's are chosen by hand); never the numbers.
    account_kind: previous?.account_kind ?? "",
    account_ref: null,
    balancing_kind: previous?.balancing_kind ?? "",
    balancing_ref: null,
    vat_code_id: "",
    typed: "AMOUNT",
    value: null,
  };
}

function toLine(row: Row | JournalLineOut): JournalLine {
  const value = row.value === null ? "" : cleanAmount(row.value);
  return {
    accounting_date: row.accounting_date,
    document_no: row.document_no,
    external_document_no: row.external_document_no,
    description: row.description,
    account_kind: row.account_kind,
    account_ref: row.account_ref,
    balancing_kind: row.balancing_kind,
    balancing_ref: row.balancing_ref,
    vat_code_id: row.vat_code_id,
    typed: row.typed,
    value: value === "" ? null : value,
  };
}

function toRow(line: JournalLineOut): Row {
  return { ...toLine(line), key: line.id };
}

/** A line with everything an entry needs: date, both accounts and a non-zero amount. */
export function isComplete(row: JournalLine): boolean {
  const value = row.value === null ? "" : cleanAmount(row.value);
  return (
    !!row.accounting_date &&
    !!row.account_ref &&
    !!row.balancing_ref &&
    TYPED.test(value) &&
    !/^-?0+(\.0+)?$/.test(value)
  );
}

/** A line nothing was typed in (the date and document no. are filled in for you). */
export function isBlank(row: JournalLine): boolean {
  return (
    !row.account_ref &&
    !row.balancing_ref &&
    !row.vat_code_id &&
    !row.external_document_no.trim() &&
    !row.description.trim() &&
    (row.value === null || row.value.trim() === "")
  );
}

/** The lines, with a new empty one after them once the last is complete (#285): the next entry
 * can be typed straight away, without "Add line". */
export function withNextLine(rows: Row[]): Row[] {
  const last = rows.at(-1);
  if (!last) {
    return [blankRow()];
  }
  return isComplete(last) ? [...rows, blankRow(last)] : rows;
}

/** The lines to keep: empty lines at the end are left out. */
export function linesToKeep<T extends JournalLine>(rows: T[]): T[] {
  let end = rows.length;
  while (end > 0 && isBlank(rows[end - 1] as T)) {
    end -= 1;
  }
  return rows.slice(0, end);
}

const startRows = (lines: JournalLineOut[]): Row[] =>
  withNextLine(lines.map(toRow));

/** The tab of what was sent (#289), next to the journals. */
const POSTED = "posted";

export function JournalPage() {
  const { t } = useI18n();
  const { list } = useJournals();
  const [params, setParams] = useSearchParams();
  const [visited, setVisited] = useState<string[]>([]);
  const [dirty, setDirty] = useState<Record<string, boolean>>({});
  const [adding, setAdding] = useState(false);
  const tabs = list.data ?? [];
  const posted = params.get("tab") === POSTED;
  const active = posted
    ? POSTED
    : (tabs.find((x) => x.code === params.get("tab"))?.code ?? tabs[0]?.code);
  const open = tabs.filter(
    (x) => x.code === active || visited.includes(x.code),
  );

  function choose(code: string) {
    setVisited((v) => [
      ...new Set([
        ...v,
        ...(active && active !== POSTED ? [active] : []),
        code,
      ]),
    ]);
    setParams({ tab: code }, { replace: true });
  }

  return (
    <Page title={t("jn.title")}>
      <p className="muted">{t("jn.intro")}</p>
      {list.isPending ? <Loading /> : <ProblemMessage error={list.error} />}
      {tabs.length ? (
        <div className="journal-tabs">
          <div role="tablist" aria-label={t("jn.tabs")}>
            {tabs.map((x) => (
              <button
                key={x.code}
                id={`jtab-${x.code}`}
                type="button"
                role="tab"
                aria-selected={x.code === active}
                aria-controls={`jpanel-${x.code}`}
                className={x.code === active ? "active" : ""}
                onClick={() => choose(x.code)}
              >
                {x.name}
                {x.lines ? (
                  <>
                    <span className="count" aria-hidden="true">
                      {x.lines}
                    </span>
                    <span className="visually-hidden">
                      {`, ${t("jn.linesWaiting").replace("{n}", String(x.lines))}`}
                    </span>
                  </>
                ) : null}
                {dirty[x.code] ? (
                  <>
                    <span className="unsaved-dot" aria-hidden="true">
                      ●
                    </span>
                    <span className="visually-hidden">{`, ${t("jn.unsavedTab")}`}</span>
                  </>
                ) : null}
              </button>
            ))}
            <button
              id="jtab-posted"
              type="button"
              role="tab"
              aria-selected={posted}
              aria-controls="jpanel-posted"
              className={posted ? "active" : ""}
              onClick={() => choose(POSTED)}
            >
              {t("pjn.tab")}
            </button>
          </div>
          <button
            type="button"
            className="link-button"
            aria-expanded={adding}
            onClick={() => setAdding(!adding)}
          >
            + {t("jn.newJournal")}
          </button>
        </div>
      ) : null}
      {adding ? (
        <NewJournal
          onDone={(code) => {
            setAdding(false);
            if (code) {
              choose(code);
            }
          }}
        />
      ) : null}
      {open.map((x) => (
        <div
          key={x.code}
          id={`jpanel-${x.code}`}
          role="tabpanel"
          aria-labelledby={`jtab-${x.code}`}
          hidden={x.code !== active}
        >
          <JournalPanel
            tab={x}
            onDirty={(d) => setDirty((all) => ({ ...all, [x.code]: d }))}
            onRemoved={() => {
              setVisited((v) => v.filter((c) => c !== x.code));
              setParams({}, { replace: true });
            }}
          />
        </div>
      ))}
      {posted ? (
        <div id="jpanel-posted" role="tabpanel" aria-labelledby="jtab-posted">
          <PostedJournals />
        </div>
      ) : null}
    </Page>
  );
}

function NewJournal({ onDone }: { onDone: (code: string | null) => void }) {
  const { t } = useI18n();
  const { add } = useJournals();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  function submit(event: SyntheticEvent) {
    event.preventDefault();
    add.mutate(
      { code: code.trim().toUpperCase(), name: name.trim() },
      { onSuccess: (got) => onDone(got.code) },
    );
  }
  return (
    <form
      className="form inline journal-new"
      aria-label={t("jn.newJournal")}
      onSubmit={submit}
    >
      <label>
        {t("jn.code")}
        <input
          value={code}
          maxLength={10}
          placeholder="CASH"
          required
          onChange={(e) => setCode(e.target.value)}
        />
        <FieldError error={add.error} field="code" />
      </label>
      <label>
        {t("jn.name")}
        <input
          value={name}
          maxLength={100}
          placeholder={t("jn.namePlaceholder")}
          required
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <button type="submit" className="primary" disabled={add.isPending}>
        {t("jn.addJournal")}
      </button>
      <button type="button" onClick={() => onDone(null)}>
        {t("jn.cancel")}
      </button>
      <p className="muted">{t("jn.codeHelp")}</p>
      <ProblemMessage error={add.error} />
    </form>
  );
}

function JournalPanel({
  tab,
  onDirty,
  onRemoved,
}: {
  tab: JournalTab;
  onDirty: (dirty: boolean) => void;
  onRemoved: () => void;
}) {
  const { t } = useI18n();
  const { journal } = useJournal(tab.code);
  const { rename, remove } = useJournals();
  const [name, setName] = useState<string | null>(null);
  return (
    <>
      <div className="journal-manage">
        <span className="muted">
          {t("jn.numbered").split("{code}").join(tab.code)}
        </span>
        {name === null ? (
          <button
            type="button"
            className="link-button"
            onClick={() => setName(tab.name)}
          >
            {t("jn.rename")}
          </button>
        ) : (
          <form
            className="form inline"
            aria-label={t("jn.rename")}
            onSubmit={(e) => {
              e.preventDefault();
              rename.mutate(
                { code: tab.code, name },
                { onSuccess: () => setName(null) },
              );
            }}
          >
            <label>
              {t("jn.name")}
              <input
                value={name}
                maxLength={100}
                required
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <button type="submit" disabled={rename.isPending}>
              {t("jn.renameSave")}
            </button>
            <button type="button" onClick={() => setName(null)}>
              {t("jn.cancel")}
            </button>
          </form>
        )}
        {tab.standard ? null : (
          <button
            type="button"
            className="link-button"
            disabled={remove.isPending}
            onClick={() => {
              if (
                window.confirm(
                  t("jn.removeConfirm").replace("{name}", tab.name),
                )
              ) {
                remove.mutate(tab.code, { onSuccess: onRemoved });
              }
            }}
          >
            {t("jn.removeJournal")}
          </button>
        )}
      </div>
      <ProblemMessage error={rename.error ?? remove.error} />
      {journal.isPending ? (
        <Loading />
      ) : journal.data ? (
        <JournalEditor
          code={tab.code}
          initial={journal.data.lines}
          onDirty={onDirty}
        />
      ) : (
        <ProblemMessage error={journal.error} />
      )}
    </>
  );
}

function JournalEditor({
  code,
  initial,
  onDirty,
}: {
  code: string;
  initial: JournalLineOut[];
  onDirty: (dirty: boolean) => void;
}) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const { save, send } = useJournal(code);
  const accounts = useAccounts();
  const parties = useCounterparties();
  const codes = useVatCodes();
  const helpers = useEntryHelpers();
  const [rows, setRows] = useState<Row[]>(() => startRows(initial));
  const [dirty, setDirtyState] = useState(false);
  const setDirty = (value: boolean) => {
    setDirtyState(value);
    onDirty(value);
  };
  const [sent, setSent] = useState<SentEntry[] | null>(null);
  const [saved, setSaved] = useState(false);

  const name = (n: string, el: string) => (locale === "el" && el ? el : n);
  const banks = useBankAccounts();
  const byKind: Record<Exclude<SideKind, "">, AccountChoice[]> = (() => {
    const all = accounts.data ?? [];
    const usable = all.filter(
      (a) =>
        a.is_postable &&
        a.status === "ACTIVE" &&
        !a.control_type &&
        !a.vat_role,
    );
    const active = (parties.data ?? []).filter((p) => p.status === "ACTIVE");
    const party = (kinds: string[]) =>
      active
        .filter((p) => kinds.includes(p.kind))
        .map((p) => ({ key: p.id, code: p.code, name: p.name, group: "A" }));
    return {
      ACCOUNT: usable.map((a) => ({
        key: a.id,
        code: a.code,
        name: name(a.name, a.name_el),
        group: "A",
      })),
      CUSTOMER: party(["CUSTOMER", "BOTH"]),
      SUPPLIER: party(["SUPPLIER", "BOTH"]),
      // Only the bank accounts registered on the Bank screen, shown with their ledger account.
      BANK: (banks.data ?? [])
        .filter((b) => b.status === "ACTIVE")
        .map((b) => ({
          key: b.id,
          code: all.find((a) => a.id === b.ledger_account_id)?.code ?? "",
          name: b.name,
          group: "A",
        })),
    };
  })();
  const oneGroup = [{ key: "A", label: "" }];
  const KINDS = ["ACCOUNT", "SUPPLIER", "CUSTOMER", "BANK"] as const;
  /** The customer or supplier on a line, for suggesting their document numbers. */
  const partyOf = (row: Row) =>
    row.account_kind === "CUSTOMER" || row.account_kind === "SUPPLIER"
      ? row.account_ref
      : row.balancing_kind === "CUSTOMER" || row.balancing_kind === "SUPPLIER"
        ? row.balancing_ref
        : null;
  const vatCodes = (codes.data ?? []).filter(
    (v) => !NOT_HERE.has(v.treatment) && v.category !== "IMPORT",
  );
  const rateOf = (id: string) =>
    vatCodes.find((v) => v.id === id)?.rate ?? null;

  const error = send.error ?? save.error;

  const figures = (row: Row) => {
    const value = row.value === null ? "" : cleanAmount(row.value);
    return TYPED.test(value)
      ? split(value, row.typed, rateOf(row.vat_code_id))
      : null;
  };
  const all = rows.map(figures);
  const total = (field: "amount" | "net" | "vat") =>
    all.reduce(
      (acc, f) => acc.plus(f ? new Decimal(f[field]) : 0),
      new Decimal(0),
    );
  const badValue = rows.some(
    (r) =>
      r.value !== null &&
      r.value.trim() !== "" &&
      !TYPED.test(cleanAmount(r.value)),
  );

  function change(key: string, patch: Partial<Row>) {
    setRows((current) =>
      withNextLine(
        current.map((r) => (r.key === key ? { ...r, ...patch } : r)),
      ),
    );
    setDirty(true);
    setSaved(false);
    setSent(null);
  }
  function add() {
    setRows((current) => [...current, blankRow(current.at(-1))]);
    setDirty(true);
    setSaved(false);
  }
  function remove(key: string) {
    setRows((current) => current.filter((r) => r.key !== key));
    setDirty(true);
    setSaved(false);
  }
  async function keep(): Promise<boolean> {
    send.reset();
    try {
      const got = await save.mutateAsync(linesToKeep(rows).map(toLine));
      setRows(startRows(got.lines));
      setDirty(false);
      setSaved(true);
      return true;
    } catch {
      return false;
    }
  }
  async function sendAll() {
    if (!(await keep())) {
      return;
    }
    setSaved(false);
    try {
      const got = await send.mutateAsync();
      setSent(got.entries);
      setRows([blankRow()]);
      setDirty(false);
    } catch {
      // The problems are shown against their lines.
    }
  }

  const money = (value: string | Decimal) => formatAmount(value, locale);
  return (
    <>
      <div className="table-scroll">
        <table className="lines journal">
          <colgroup>
            <col className="c-date" />
            <col className="c-doc" />
            <col className="c-ext" />
            <col className="c-type" />
            <col className="c-acc" />
            <col className="c-desc" />
            <col className="c-vat" />
            <col className="c-amt" />
            <col className="c-amt" />
            <col className="c-vatamt" />
            <col className="c-type" />
            <col className="c-acc" />
            <col className="c-x" />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">{t("jn.date")}</th>
              <th scope="col">{t("jn.document")}</th>
              <th scope="col">{t("jn.external")}</th>
              <th scope="col">{t("jn.accountType")}</th>
              <th scope="col">{t("jn.account")}</th>
              <th scope="col">{t("jn.description")}</th>
              <th scope="col">{t("jn.vatCode")}</th>
              <th scope="col" className="amount">
                {t("jn.amount")}
              </th>
              <th scope="col" className="amount">
                {t("jn.net")}
              </th>
              <th scope="col" className="amount">
                {t("jn.vat")}
              </th>
              <th scope="col">{t("jn.balancingType")}</th>
              <th scope="col">{t("jn.balancing")}</th>
              <th scope="col">
                <span className="visually-hidden">{t("jn.removeHead")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => {
              const f = all[i];
              const n = i + 1;
              const shown = (field: "AMOUNT" | "NET") =>
                row.typed === field
                  ? (row.value ?? "")
                  : f
                    ? f[field === "AMOUNT" ? "amount" : "net"]
                    : "";
              const typeSelect = (
                side: "account" | "balancing",
                label: string,
              ) => {
                const kind =
                  side === "account" ? row.account_kind : row.balancing_kind;
                return (
                  <select
                    aria-label={`${label} ${n}`}
                    value={kind}
                    onChange={(e) =>
                      change(
                        row.key,
                        side === "account"
                          ? {
                              account_kind: e.target.value as SideKind,
                              account_ref: null,
                            }
                          : {
                              balancing_kind: e.target.value as SideKind,
                              balancing_ref: null,
                            },
                      )
                    }
                  >
                    {kind ? null : (
                      <option value="">{t("jn.chooseType")}</option>
                    )}
                    {KINDS.map((k) => (
                      <option key={k} value={k}>
                        {t(`jn.type.${k}`)}
                      </option>
                    ))}
                  </select>
                );
              };
              const numberPicker = (
                side: "account" | "balancing",
                label: string,
              ) => {
                const kind =
                  side === "account" ? row.account_kind : row.balancing_kind;
                const ref =
                  side === "account" ? row.account_ref : row.balancing_ref;
                return (
                  <AccountPicker
                    label={`${label} ${n}`}
                    choices={kind ? byKind[kind] : []}
                    groups={oneGroup}
                    compact
                    value={ref ?? ""}
                    onChange={(key) =>
                      change(
                        row.key,
                        side === "account"
                          ? { account_ref: key || null }
                          : { balancing_ref: key || null },
                      )
                    }
                  />
                );
              };
              return [
                <tr key={row.key}>
                  <td>
                    <input
                      type="date"
                      aria-label={`${t("jn.date")} ${n}`}
                      value={row.accounting_date ?? ""}
                      onChange={(e) =>
                        change(row.key, {
                          accounting_date: e.target.value || null,
                        })
                      }
                    />
                  </td>
                  <td>
                    <input
                      aria-label={`${t("jn.document")} ${n}`}
                      className="doc-no"
                      maxLength={50}
                      value={row.document_no}
                      onChange={(e) =>
                        change(row.key, { document_no: e.target.value })
                      }
                    />
                  </td>
                  <td>
                    <LineSuggest
                      label={`${t("jn.external")} ${n}`}
                      field="external_document_no"
                      maxLength={35}
                      value={row.external_document_no}
                      partyId={partyOf(row)}
                      onChange={(v) =>
                        change(row.key, { external_document_no: v })
                      }
                    />
                  </td>
                  <td>{typeSelect("account", t("jn.accountType"))}</td>
                  <td>{numberPicker("account", t("jn.account"))}</td>
                  <td>
                    <LineSuggest
                      label={`${t("jn.description")} ${n}`}
                      field="memo"
                      maxLength={300}
                      value={row.description}
                      partyId={null}
                      onChange={(v) => change(row.key, { description: v })}
                    />
                  </td>
                  <td>
                    <VatCodePicker
                      index={i}
                      codes={vatCodes}
                      value={row.vat_code_id}
                      onChange={(id) => change(row.key, { vat_code_id: id })}
                      required={false}
                      favourites={helpers.favourites}
                      uses={helpers.uses}
                    />
                  </td>
                  <td>
                    <input
                      aria-label={`${t("jn.amount")} ${n}`}
                      inputMode="decimal"
                      className={`amount${row.typed === "AMOUNT" ? " typed" : ""}`}
                      value={shown("AMOUNT")}
                      onChange={(e) =>
                        change(row.key, {
                          typed: "AMOUNT",
                          value: e.target.value,
                        })
                      }
                    />
                    <FieldError error={save.error} field={`lines.${i}.value`} />
                  </td>
                  <td>
                    <input
                      aria-label={`${t("jn.net")} ${n}`}
                      inputMode="decimal"
                      className={`amount${row.typed === "NET" ? " typed" : ""}`}
                      value={shown("NET")}
                      onChange={(e) =>
                        change(row.key, { typed: "NET", value: e.target.value })
                      }
                    />
                  </td>
                  <td className="amount" data-testid={`vat-${n}`}>
                    {f ? money(f.vat) : ""}
                  </td>
                  <td>{typeSelect("balancing", t("jn.balancingType"))}</td>
                  <td>{numberPicker("balancing", t("jn.balancing"))}</td>
                  <td>
                    <button
                      type="button"
                      className="link-button"
                      aria-label={t("jn.remove").replace("{n}", String(n))}
                      onClick={() => remove(row.key)}
                    >
                      ×
                    </button>
                  </td>
                </tr>,
                error instanceof ApiError &&
                error.fieldErrors()[`lines.${i}`] ? (
                  <tr key={`${row.key}-error`} className="line-error">
                    <td colSpan={13}>
                      <FieldError error={error} field={`lines.${i}`} />
                    </td>
                  </tr>
                ) : null,
              ];
            })}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" colSpan={7}>
                {t("jn.totals").replace(
                  "{n}",
                  String(linesToKeep(rows).length),
                )}
              </th>
              <td className="amount" data-testid="total-amount">
                {money(total("amount"))}
              </td>
              <td className="amount" data-testid="total-net">
                {money(total("net"))}
              </td>
              <td className="amount" data-testid="total-vat">
                {money(total("vat"))}
              </td>
              <td colSpan={3} />
            </tr>
          </tfoot>
        </table>
      </div>
      <button type="button" className="link-button" onClick={add}>
        + {t("jn.add")}
      </button>
      {badValue ? <p className="notice warn">{t("jn.badAmount")}</p> : null}
      <ProblemMessage error={error} />
      <p aria-live="polite" className="muted">
        {dirty ? t("jn.unsaved") : saved ? t("jn.saved") : ""}
      </p>
      {sent ? (
        <p className="notice" role="status">
          <span>{t("jn.sent").replace("{n}", String(sent.length))}</span>{" "}
          <Link to={`/w/${slug}/e/${entityId}/approvals`}>
            {t("jn.openApprovals")}
          </Link>{" "}
          ·{" "}
          <Link to={`/w/${slug}/e/${entityId}/entries?journal=${code}`}>
            {t("jn.openEntries")}
          </Link>
        </p>
      ) : null}
      <div className="actions">
        <button
          type="button"
          disabled={save.isPending || send.isPending || badValue}
          onClick={() => void keep()}
        >
          {t("jn.save")}
        </button>
        <button
          type="button"
          className="primary"
          disabled={save.isPending || send.isPending || badValue}
          onClick={() => void sendAll()}
        >
          {t("jn.send")}
        </button>
      </div>
    </>
  );
}

/** A text box of the journal line with suggestions of what was typed before (#287): up to five,
 * picked with the arrow keys and Enter or with the mouse. External document numbers come from the
 * line's customer or supplier when it has one. */
function LineSuggest({
  label,
  field,
  value,
  onChange,
  partyId,
  maxLength,
}: {
  label: string;
  field: SuggestField;
  value: string;
  onChange: (value: string) => void;
  partyId: string | null;
  maxLength: number;
}) {
  const helpers = useEntryHelpers();
  const { suggest: ask } = helpers;
  const suggest = useCallback(
    async (f: SuggestField, text: string) => {
      if (f !== "memo") {
        return ask(f, text, {
          limit: 5,
          counterpartyId: f === "external_document_no" ? partyId : null,
        });
      }
      // A description was kept as a line's memo or as an entry's description ("J261204-01 ·
      // Rent ..." when it came from this journal): ask for both, without the document no.
      const [memos, entries] = await Promise.all([
        ask("memo", text, { limit: 5 }),
        ask("description", text, { limit: 10 }),
      ]);
      const seen = new Set<string>();
      return [
        ...memos,
        ...entries.map((s) => ({
          ...s,
          value: s.value.replace(/^\S+ · /, ""),
        })),
      ]
        .filter((s) => {
          const fresh =
            !seen.has(s.value) &&
            s.value.toLowerCase().includes(text.trim().toLowerCase());
          seen.add(s.value);
          return fresh;
        })
        .slice(0, 5);
    },
    [ask, partyId],
  );
  return (
    <SuggestInput
      label={label}
      field={field}
      value={value}
      onChange={onChange}
      suggest={suggest}
      maxLength={maxLength}
    />
  );
}
