// The general journal (#263): one line is one whole entry. Columns, left to right: date,
// document no., account, description, VAT code, amount, net, VAT, balancing account. A positive
// amount debits the account and credits the balancing account; a negative amount does the
// opposite. Type the amount (including VAT) or the net; the other figures follow from the VAT
// code. Lines are kept as drafts until "Send for approval" turns them all into entries.
import Decimal from "decimal.js";
import { useState } from "react";
import { Link } from "react-router";
import { ApiError } from "../api/client";
import { useEntryHelpers } from "../api/entryHelpers";
import {
  useAccounts,
  useCounterparties,
  useScope,
  useVatCodes,
} from "../api/hooks";
import {
  type JournalLine,
  type JournalLineOut,
  type SentEntry,
  type SideKind,
  split,
  useJournal,
} from "../api/journal";
import { type AccountChoice, AccountPicker } from "../components/AccountPicker";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../components/common";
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
    description: "",
    account_kind: "",
    account_ref: null,
    balancing_kind: "",
    balancing_ref: null,
    vat_code_id: "",
    typed: "AMOUNT",
    value: null,
  };
}

const sideKey = (kind: SideKind, ref: string | null) =>
  kind && ref ? `${kind}:${ref}` : "";

function fromKey(key: string): { kind: SideKind; ref: string | null } {
  const [kind = "", ref = ""] = key.split(":");
  return key ? { kind: kind as SideKind, ref } : { kind: "", ref: null };
}

function toLine(row: Row | JournalLineOut): JournalLine {
  const value = row.value === null ? "" : cleanAmount(row.value);
  return {
    accounting_date: row.accounting_date,
    document_no: row.document_no,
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

const startRows = (lines: JournalLineOut[]): Row[] =>
  lines.length ? lines.map(toRow) : [blankRow()];

export function JournalPage() {
  const { journal } = useJournal();
  if (journal.isPending) {
    return <Loading />;
  }
  if (!journal.data) {
    return <ProblemMessage error={journal.error} />;
  }
  return <JournalEditor initial={journal.data.lines} />;
}

function JournalEditor({ initial }: { initial: JournalLineOut[] }) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const { save, send } = useJournal();
  const accounts = useAccounts();
  const parties = useCounterparties();
  const codes = useVatCodes();
  const helpers = useEntryHelpers();
  const [rows, setRows] = useState<Row[]>(() => startRows(initial));
  const [dirty, setDirty] = useState(false);
  const [sent, setSent] = useState<SentEntry[] | null>(null);
  const [saved, setSaved] = useState(false);

  const name = (n: string, el: string) => (locale === "el" && el ? el : n);
  const choices: AccountChoice[] = (() => {
    const usable = (accounts.data ?? []).filter(
      (a) =>
        a.is_postable &&
        a.status === "ACTIVE" &&
        !a.control_type &&
        !a.vat_role,
    );
    const active = (parties.data ?? []).filter((p) => p.status === "ACTIVE");
    return [
      ...usable.map((a) => ({
        key: `ACCOUNT:${a.id}`,
        code: a.code,
        name: name(a.name, a.name_el),
        group: "ACCOUNT",
      })),
      ...active
        .filter((p) => p.kind === "CUSTOMER" || p.kind === "BOTH")
        .map((p) => ({
          key: `CUSTOMER:${p.id}`,
          code: p.code,
          name: p.name,
          group: "CUSTOMER",
        })),
      ...active
        .filter((p) => p.kind === "SUPPLIER" || p.kind === "BOTH")
        .map((p) => ({
          key: `SUPPLIER:${p.id}`,
          code: p.code,
          name: p.name,
          group: "SUPPLIER",
        })),
    ];
  })();
  const groups = [
    { key: "ACCOUNT", label: t("jn.groupAccounts") },
    { key: "CUSTOMER", label: t("jn.groupCustomers") },
    { key: "SUPPLIER", label: t("jn.groupSuppliers") },
  ];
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
      current.map((r) => (r.key === key ? { ...r, ...patch } : r)),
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
      const got = await save.mutateAsync(rows.map(toLine));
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
    <Page title={t("jn.title")}>
      <p className="muted">{t("jn.intro")}</p>
      <div className="table-scroll">
        <table className="lines journal">
          <thead>
            <tr>
              <th scope="col">{t("jn.date")}</th>
              <th scope="col">{t("jn.document")}</th>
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
                    <AccountPicker
                      label={`${t("jn.account")} ${n}`}
                      choices={choices}
                      groups={groups}
                      value={sideKey(row.account_kind, row.account_ref)}
                      onChange={(key) => {
                        const { kind, ref } = fromKey(key);
                        change(row.key, {
                          account_kind: kind,
                          account_ref: ref,
                        });
                      }}
                    />
                  </td>
                  <td>
                    <input
                      aria-label={`${t("jn.description")} ${n}`}
                      maxLength={500}
                      value={row.description}
                      onChange={(e) =>
                        change(row.key, { description: e.target.value })
                      }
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
                      onFavourite={helpers.toggleFavourite}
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
                  <td>
                    <AccountPicker
                      label={`${t("jn.balancing")} ${n}`}
                      choices={choices}
                      groups={groups}
                      value={sideKey(row.balancing_kind, row.balancing_ref)}
                      onChange={(key) => {
                        const { kind, ref } = fromKey(key);
                        change(row.key, {
                          balancing_kind: kind,
                          balancing_ref: ref,
                        });
                      }}
                    />
                  </td>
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
                    <td colSpan={10}>
                      <FieldError error={error} field={`lines.${i}`} />
                    </td>
                  </tr>
                ) : null,
              ];
            })}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" colSpan={5}>
                {t("jn.totals").replace("{n}", String(rows.length))}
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
              <td colSpan={2} />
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
          {t("jn.sent").replace("{n}", String(sent.length))}{" "}
          <Link to={`/w/${slug}/e/${entityId}/approvals`}>
            {t("jn.openApprovals")}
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
    </Page>
  );
}
