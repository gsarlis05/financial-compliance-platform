// Sales invoices (#267): a list, an editor for drafts (customer, cash or on credit, lines with
// their net and VAT worked out as you type), send for approval, approve (which numbers the invoice
// and posts its entry), the PDF, and a credit note for an issued invoice. A second tab holds the
// company details and logo the PDF shows.
import Decimal from "decimal.js";
import { type ChangeEvent, useState } from "react";
import { Link } from "react-router";
import { useEntryHelpers } from "../api/entryHelpers";
import {
  useAccounts,
  useCounterparties,
  useScope,
  useVatCodes,
} from "../api/hooks";
import {
  type Invoice,
  type InvoiceIn,
  type InvoiceSettings,
  lineFigures,
  useInvoiceSettings,
  useInvoices,
} from "../api/invoices";
import { type AccountChoice, AccountPicker } from "../components/AccountPicker";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../components/common";
import { VatCodePicker } from "../components/VatCodePicker";
import { FastTab } from "../components/FastTab";
import { Fact, ListView } from "../components/ListView";
import { useI18n } from "../i18n/I18n";
import { formatAmount } from "../money";

const NOT_ON_INVOICES = new Set(["REVERSE_CHARGE", "SETTLEMENT"]);

function today(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const dmy = (iso: string | null) =>
  iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "";

export function InvoicesPage() {
  const { t } = useI18n();
  const [tab, setTab] = useState<"invoices" | "settings">("invoices");
  return (
    <Page title={t("inv.title")}>
      <div role="tablist" aria-label={t("inv.title")} className="segmented">
        {(
          [
            ["invoices", "inv.tabInvoices"],
            ["settings", "inv.tabSettings"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? "active" : ""}
            onClick={() => setTab(key)}
          >
            {t(label)}
          </button>
        ))}
      </div>
      {tab === "invoices" ? <InvoiceList /> : <SettingsForm />}
    </Page>
  );
}

function InvoiceList() {
  const { t, locale } = useI18n();
  const { list, pdfUrl } = useInvoices();
  const [open, setOpen] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [payment, setPayment] = useState("");
  if (list.isPending) {
    return <Loading />;
  }
  const invoices = list.data ?? [];
  const chosen = invoices.find((i) => i.id === open);
  return (
    <>
      <p className="muted">{t("inv.help")}</p>
      <button type="button" className="primary" onClick={() => setOpen("new")}>
        {t("inv.new")}
      </button>
      <ProblemMessage error={list.error} />
      {open === "new" ? (
        <InvoiceEditor key="new" invoice={null} onClose={(id) => setOpen(id)} />
      ) : chosen ? (
        chosen.status === "DRAFT" || chosen.status === "SUBMITTED" ? (
          <InvoiceEditor
            key={chosen.id}
            invoice={chosen}
            onClose={(id) => setOpen(id)}
          />
        ) : (
          <IssuedInvoice key={chosen.id} invoice={chosen} />
        )
      ) : null}
      <ListView<Invoice>
        label={t("inv.list")}
        rows={invoices.filter(
          (i) =>
            (!status || i.status === status) &&
            (!payment || i.payment === payment),
        )}
        rowKey={(i) => i.id}
        emptyText={t("inv.none")}
        onOpen={(i) => setOpen(i.id)}
        searchText={(i) =>
          `${i.number} ${i.customer_name} ${i.issue_date} ${i.gross}`
        }
        activeFilters={(status ? 1 : 0) + (payment ? 1 : 0)}
        columns={[
          {
            key: "number",
            header: t("inv.number"),
            cell: (i) => (
              <button
                type="button"
                className="link-button"
                onClick={() => setOpen(i.id)}
              >
                {i.number || t("inv.draftNo")}
              </button>
            ),
          },
          {
            key: "date",
            header: t("inv.date"),
            cell: (i) => dmy(i.issue_date),
          },
          {
            key: "customer",
            header: t("inv.customer"),
            cell: (i) => i.customer_name,
          },
          {
            key: "payment",
            header: t("inv.payment"),
            cell: (i) => t(i.payment === "CASH" ? "inv.cash" : "inv.onCredit"),
          },
          {
            key: "total",
            header: t("inv.total"),
            amount: true,
            cell: (i) => formatAmount(i.gross, locale),
          },
          {
            key: "status",
            header: t("inv.status"),
            cell: (i) => (
              <span className={`badge badge-${i.status.toLowerCase()}`}>
                {t(`inv.status.${i.status}`)}
              </span>
            ),
          },
        ]}
        filters={
          <div className="form">
            <label>
              {t("inv.status")}
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                <option value="">{t("lv.all")}</option>
                {(["DRAFT", "SUBMITTED", "ISSUED", "CREDITED"] as const).map(
                  (s) => (
                    <option key={s} value={s}>
                      {t(`inv.status.${s}`)}
                    </option>
                  ),
                )}
              </select>
            </label>
            <label>
              {t("inv.payment")}
              <select
                value={payment}
                onChange={(e) => setPayment(e.target.value)}
              >
                <option value="">{t("lv.all")}</option>
                <option value="CREDIT">{t("inv.onCredit")}</option>
                <option value="CASH">{t("inv.cash")}</option>
              </select>
            </label>
          </div>
        }
        details={(i) => (
          <>
            <h2>{i.number || t("inv.draftNo")}</h2>
            <p>{i.customer_name}</p>
            <dl className="details-facts">
              <Fact label={t("inv.date")}>{dmy(i.issue_date)}</Fact>
              <Fact label={t("inv.payment")}>
                {t(i.payment === "CASH" ? "inv.cash" : "inv.onCredit")}
                {i.due_date ? ` · ${t("inv.due")} ${dmy(i.due_date)}` : ""}
              </Fact>
              <Fact label={t("inv.net")}>{formatAmount(i.net, locale)}</Fact>
              <Fact label={t("lv.vat")}>{formatAmount(i.vat, locale)}</Fact>
              <Fact label={t("inv.total")}>
                {formatAmount(i.gross, locale)}
              </Fact>
              <Fact label={t("inv.status")}>{t(`inv.status.${i.status}`)}</Fact>
            </dl>
            <div className="actions">
              <button type="button" onClick={() => setOpen(i.id)}>
                {t("lv.open")}
              </button>
              {i.status === "ISSUED" || i.status === "CREDITED" ? (
                <a className="button" href={pdfUrl(i.id, locale)}>
                  PDF
                </a>
              ) : null}
            </div>
          </>
        )}
      />
    </>
  );
}

interface Row {
  key: string;
  description: string;
  quantity: string;
  unit_price: string;
  vat_code_id: string;
  revenue_account_id: string;
}

let rowSeq = 0;
const nextKey = () => `l${(rowSeq += 1)}`;

function InvoiceEditor({
  invoice,
  onClose,
}: {
  invoice: Invoice | null;
  onClose: (id: string | null) => void;
}) {
  const { t, locale } = useI18n();
  const { save, act, remove, pdfUrl } = useInvoices();
  const accounts = useAccounts().data ?? [];
  const parties = useCounterparties().data ?? [];
  const codes = (useVatCodes().data ?? []).filter(
    (v) => !NOT_ON_INVOICES.has(v.treatment) && v.category !== "IMPORT",
  );
  const helpers = useEntryHelpers();
  const sales = accounts.find((a) => a.code === "4000");
  const bank = accounts.find((a) => a.code === "1300");
  const name = (n: string, el: string) => (locale === "el" && el ? el : n);
  const usable = accounts.filter((a) => a.is_postable && a.status === "ACTIVE");
  const income: AccountChoice[] = usable
    .filter((a) => a.type === "INCOME")
    .map((a) => ({
      key: a.id,
      code: a.code,
      name: name(a.name, a.name_el),
      group: "A",
    }));
  const cashAccounts: AccountChoice[] = usable
    .filter((a) => a.type === "ASSET" && !a.control_type && !a.vat_role)
    .map((a) => ({
      key: a.id,
      code: a.code,
      name: name(a.name, a.name_el),
      group: "A",
    }));
  const customers: AccountChoice[] = parties
    .filter(
      (p) =>
        p.status === "ACTIVE" && (p.kind === "CUSTOMER" || p.kind === "BOTH"),
    )
    .map((p) => ({ key: p.id, code: p.code, name: p.name, group: "A" }));
  const one = [{ key: "A", label: "" }];

  const [form, setForm] = useState<Omit<InvoiceIn, "lines">>(() => ({
    issue_date: invoice?.issue_date ?? today(),
    customer_id: invoice?.customer_id ?? "",
    customer_address: invoice?.customer_address ?? "",
    payment: invoice?.payment ?? "CREDIT",
    cash_account_id: invoice?.cash_account_id ?? null,
    notes: invoice?.notes ?? "",
  }));
  const blank = (): Row => ({
    key: nextKey(),
    description: "",
    quantity: "1",
    unit_price: "",
    vat_code_id: "CY:S19:open",
    revenue_account_id: sales?.id ?? "",
  });
  const [rows, setRows] = useState<Row[]>(() =>
    invoice ? invoice.lines.map((l) => ({ ...l, key: nextKey() })) : [blank()],
  );
  const [saved, setSaved] = useState<Invoice | null>(invoice);
  const error = save.error ?? act.error ?? remove.error;
  const rateOf = (id: string) => codes.find((v) => v.id === id)?.rate ?? null;
  const figures = rows.map((r) =>
    lineFigures(r.quantity, r.unit_price, rateOf(r.vat_code_id)),
  );
  const sum = (field: "net" | "vat") =>
    figures.reduce((acc, f) => acc.plus(f ? f[field] : 0), new Decimal(0));
  const money = (d: Decimal | string) => formatAmount(d, locale);

  const patch = (key: string, change: Partial<Row>) =>
    setRows((all) => all.map((r) => (r.key === key ? { ...r, ...change } : r)));
  const body = (): InvoiceIn => ({
    ...form,
    cash_account_id:
      form.payment === "CASH"
        ? (form.cash_account_id ?? bank?.id ?? null)
        : null,
    lines: rows.map((line) => ({
      description: line.description,
      vat_code_id: line.vat_code_id,
      revenue_account_id: line.revenue_account_id || sales?.id || "",
      quantity: line.quantity.replace(",", "."),
      unit_price: line.unit_price.replace(",", "."),
    })),
  });
  async function keep(): Promise<Invoice | null> {
    act.reset();
    try {
      const got = await save.mutateAsync({
        id: saved?.id ?? null,
        body: body(),
      });
      setSaved(got);
      return got;
    } catch {
      return null;
    }
  }
  async function run(action: "submit" | "approve") {
    const kept = saved?.status === "SUBMITTED" ? saved : await keep();
    if (!kept) {
      return;
    }
    try {
      const got = await act.mutateAsync({ id: kept.id, action });
      setSaved(got);
      if (got.status === "ISSUED") {
        onClose(got.id);
      }
    } catch {
      // shown below
    }
  }

  const locked = saved?.status === "SUBMITTED";
  return (
    <section className="panel invoice-editor" aria-label={t("inv.editor")}>
      <header className="page-header">
        <h2>
          {saved?.number ||
            (saved?.status === "SUBMITTED"
              ? t("inv.waiting")
              : t("inv.draftNo"))}
        </h2>
        <button type="button" onClick={() => onClose(null)}>
          {t("inv.close")}
        </button>
      </header>
      {saved?.rejection_reason ? (
        <p className="notice warn">
          {t("inv.sentBack")}: {saved.rejection_reason}
        </p>
      ) : null}
      <fieldset disabled={locked} className="form">
        <FastTab
          title={t("ft.general")}
          summary={[
            customers.find((c) => c.key === form.customer_id)?.name,
            dmy(form.issue_date),
            t(form.payment === "CASH" ? "inv.cash" : "inv.onCredit"),
          ]
            .filter(Boolean)
            .join(" · ")}
        >
          <div className="form inline">
            <label>
              {t("inv.date")}
              <input
                type="date"
                value={form.issue_date}
                onChange={(e) =>
                  setForm({ ...form, issue_date: e.target.value })
                }
              />
            </label>
            <div>
              <span className="label">{t("inv.customer")}</span>
              <AccountPicker
                label={t("inv.customer")}
                choices={customers}
                groups={one}
                value={form.customer_id}
                onChange={(id) => setForm({ ...form, customer_id: id })}
              />
              <FieldError error={error} field="customer_id" />
            </div>
            <fieldset className="radio-row">
              <legend>{t("inv.payment")}</legend>
              {(["CREDIT", "CASH"] as const).map((p) => (
                <label key={p} className="checkbox">
                  <input
                    type="radio"
                    name="payment"
                    checked={form.payment === p}
                    onChange={() => setForm({ ...form, payment: p })}
                  />
                  {t(p === "CASH" ? "inv.cash" : "inv.onCredit")}
                </label>
              ))}
            </fieldset>
            {form.payment === "CASH" ? (
              <div>
                <span className="label">{t("inv.cashAccount")}</span>
                <AccountPicker
                  label={t("inv.cashAccount")}
                  choices={cashAccounts}
                  groups={one}
                  value={form.cash_account_id ?? bank?.id ?? ""}
                  onChange={(id) =>
                    setForm({ ...form, cash_account_id: id || null })
                  }
                />
                <FieldError error={error} field="cash_account_id" />
              </div>
            ) : null}
          </div>
          <label>
            {t("inv.address")}
            <textarea
              rows={2}
              maxLength={500}
              value={form.customer_address}
              onChange={(e) =>
                setForm({ ...form, customer_address: e.target.value })
              }
            />
          </label>
        </FastTab>
        <FastTab
          title={t("inv.lines")}
          summary={`${t("ft.lineCount").replace("{n}", String(rows.length))} · ${money(sum("net").plus(sum("vat")))}`}
        >
          <div className="table-scroll">
            <table className="lines" aria-label={t("inv.lines")}>
              <thead>
                <tr>
                  <th scope="col">{t("inv.description")}</th>
                  <th scope="col">{t("inv.quantity")}</th>
                  <th scope="col">{t("inv.unitPrice")}</th>
                  <th scope="col">{t("inv.vatCode")}</th>
                  <th scope="col">{t("inv.revenue")}</th>
                  <th scope="col" className="amount">
                    {t("inv.net")}
                  </th>
                  <th scope="col" className="amount">
                    {t("inv.vat")}
                  </th>
                  <th scope="col">
                    <span className="visually-hidden">
                      {t("inv.removeHead")}
                    </span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={r.key}>
                    <td data-label={t("inv.description")}>
                      <input
                        aria-label={`${t("inv.description")} ${i + 1}`}
                        maxLength={300}
                        value={r.description}
                        onChange={(e) =>
                          patch(r.key, { description: e.target.value })
                        }
                      />
                      <FieldError
                        error={error}
                        field={`lines.${i}.description`}
                      />
                    </td>
                    <td data-label={t("inv.quantity")}>
                      <input
                        aria-label={`${t("inv.quantity")} ${i + 1}`}
                        className="amount qty"
                        inputMode="decimal"
                        value={r.quantity}
                        onChange={(e) =>
                          patch(r.key, { quantity: e.target.value })
                        }
                      />
                      <FieldError error={error} field={`lines.${i}.quantity`} />
                    </td>
                    <td data-label={t("inv.unitPrice")}>
                      <input
                        aria-label={`${t("inv.unitPrice")} ${i + 1}`}
                        className="amount"
                        inputMode="decimal"
                        value={r.unit_price}
                        onChange={(e) =>
                          patch(r.key, { unit_price: e.target.value })
                        }
                      />
                    </td>
                    <td data-label={t("inv.vatCode")}>
                      <VatCodePicker
                        index={i}
                        codes={codes}
                        value={r.vat_code_id}
                        onChange={(id) => patch(r.key, { vat_code_id: id })}
                        required
                        favourites={helpers.favourites}
                        uses={helpers.uses}
                      />
                      <FieldError
                        error={error}
                        field={`lines.${i}.vat_code_id`}
                      />
                    </td>
                    <td data-label={t("inv.revenue")}>
                      <AccountPicker
                        label={`${t("inv.revenue")} ${i + 1}`}
                        choices={income}
                        groups={one}
                        value={r.revenue_account_id || sales?.id || ""}
                        onChange={(id) =>
                          patch(r.key, { revenue_account_id: id })
                        }
                      />
                      <FieldError
                        error={error}
                        field={`lines.${i}.revenue_account_id`}
                      />
                    </td>
                    <td
                      data-label={t("inv.net")}
                      className="amount"
                      data-testid={`net-${i + 1}`}
                    >
                      {figures[i] ? money(figures[i].net) : ""}
                    </td>
                    <td
                      data-label={t("inv.vat")}
                      className="amount"
                      data-testid={`vat-${i + 1}`}
                    >
                      {figures[i] ? money(figures[i].vat) : ""}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="link-button"
                        aria-label={t("inv.remove").replace(
                          "{n}",
                          String(i + 1),
                        )}
                        onClick={() =>
                          setRows(rows.filter((x) => x.key !== r.key))
                        }
                      >
                        ×
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row" colSpan={5}>
                    {t("inv.totals")}
                  </th>
                  <td
                    data-label={t("inv.net")}
                    className="amount"
                    data-testid="inv-net"
                  >
                    {money(sum("net"))}
                  </td>
                  <td
                    data-label={t("inv.vat")}
                    className="amount"
                    data-testid="inv-vat"
                  >
                    {money(sum("vat"))}
                  </td>
                  <td />
                </tr>
                <tr>
                  <th scope="row" colSpan={5}>
                    {t("inv.total")}
                  </th>
                  <td
                    className="amount strong"
                    colSpan={2}
                    data-testid="inv-gross"
                  >
                    {money(sum("net").plus(sum("vat")))}
                  </td>
                  <td />
                </tr>
              </tfoot>
            </table>
          </div>
          <button
            type="button"
            className="link-button"
            onClick={() => setRows([...rows, blank()])}
          >
            + {t("inv.addLine")}
          </button>
        </FastTab>
        <FastTab
          title={t("ft.notes")}
          open={!!form.notes}
          summary={form.notes ? form.notes.slice(0, 60) : t("ft.none")}
        >
          <label>
            {t("inv.notes")}
            <textarea
              rows={2}
              maxLength={1000}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
            />
          </label>
        </FastTab>
      </fieldset>
      <ProblemMessage error={error} />
      <div className="actions">
        {!locked ? (
          <button
            type="button"
            disabled={save.isPending}
            onClick={() => void keep()}
          >
            {t("inv.saveDraft")}
          </button>
        ) : null}
        {!locked ? (
          <button
            type="button"
            disabled={save.isPending}
            onClick={() => void run("submit")}
          >
            {t("inv.submit")}
          </button>
        ) : null}
        <button
          type="button"
          className="primary"
          disabled={save.isPending || act.isPending}
          onClick={() => void run("approve")}
        >
          {t("inv.approve")}
        </button>
        {saved?.status === "SUBMITTED" ? (
          <button
            type="button"
            onClick={() =>
              act.mutate(
                {
                  id: saved.id,
                  action: "reject",
                  body: { reason: t("inv.backReason") },
                },
                { onSuccess: (got) => setSaved(got) },
              )
            }
          >
            {t("inv.sendBack")}
          </button>
        ) : null}
        {saved ? (
          <a className="button" href={pdfUrl(saved.id, locale)}>
            {t("inv.previewPdf")}
          </a>
        ) : null}
        {saved && !locked ? (
          <button
            type="button"
            className="danger"
            onClick={() =>
              remove.mutate(saved.id, { onSuccess: () => onClose(null) })
            }
          >
            {t("inv.delete")}
          </button>
        ) : null}
      </div>
    </section>
  );
}

function IssuedInvoice({ invoice }: { invoice: Invoice }) {
  const { t, locale } = useI18n();
  const { slug, entityId } = useScope();
  const { act, pdfUrl } = useInvoices();
  const [reason, setReason] = useState("");
  const [on, setOn] = useState(today());
  const money = (v: string) => formatAmount(v, locale);
  const entry = (id: string | null, label: string) =>
    id ? (
      <Link to={`/w/${slug}/e/${entityId}/entries/${id}`}>{label}</Link>
    ) : null;
  return (
    <section className="panel" aria-label={invoice.number}>
      <header className="page-header">
        <h2>
          {invoice.number} · {invoice.customer_name}
        </h2>
        <a className="button primary" href={pdfUrl(invoice.id, locale)}>
          {t("inv.pdf")}
        </a>
      </header>
      <FastTab
        title={t("ft.general")}
        summary={`${dmy(invoice.issue_date)} · ${money(invoice.gross)}`}
      >
        <p>
          {dmy(invoice.issue_date)} ·{" "}
          {invoice.payment === "CASH"
            ? t("inv.cash")
            : `${t("inv.onCredit")}, ${t("inv.due")} ${dmy(invoice.due_date)}`}{" "}
          · {t("inv.total")} {money(invoice.gross)} ({t("inv.net")}{" "}
          {money(invoice.net)}, {t("inv.vat")} {money(invoice.vat)})
        </p>
      </FastTab>
      <FastTab
        title={t("ft.posting")}
        summary={invoice.self_approved ? t("inv.selfApproved") : undefined}
      >
        <p className="muted">
          {t("inv.posted")} {entry(invoice.entry_id, t("inv.openEntry"))}
          {invoice.self_approved ? ` · ${t("inv.selfApproved")}` : ""}
        </p>
      </FastTab>
      <FastTab
        title={t("inv.creditNote")}
        open={invoice.status === "CREDITED"}
        summary={
          invoice.status === "CREDITED"
            ? invoice.credit_note_number
            : t("ft.none")
        }
      >
        {invoice.status === "CREDITED" ? (
          <p className="notice warn">
            {t("inv.credited")
              .replace("{number}", invoice.credit_note_number)
              .replace("{reason}", invoice.credit_reason)}{" "}
            {entry(invoice.credit_entry_id, t("inv.openEntry"))}
          </p>
        ) : (
          <form
            className="form inline"
            aria-label={t("inv.creditNote")}
            onSubmit={(e) => {
              e.preventDefault();
              act.mutate({
                id: invoice.id,
                action: "credit",
                body: { reason, on },
              });
            }}
          >
            <label>
              {t("inv.creditReason")}
              <input
                value={reason}
                maxLength={500}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  setReason(e.target.value)
                }
              />
            </label>
            <label>
              {t("inv.creditDate")}
              <input
                type="date"
                value={on}
                onChange={(e) => setOn(e.target.value)}
              />
            </label>
            <button type="submit" disabled={!reason.trim() || act.isPending}>
              {t("inv.creditNote")}
            </button>
            <ProblemMessage error={act.error} />
          </form>
        )}
      </FastTab>
    </section>
  );
}

function SettingsForm() {
  const { t } = useI18n();
  const { settings, save, upload, logoUrl } = useInvoiceSettings();
  if (settings.isPending) {
    return <Loading />;
  }
  return (
    <SettingsFields
      initial={settings.data}
      onSave={(body) => save.mutate(body)}
      saving={save.isPending}
      saved={save.isSuccess}
      error={save.error ?? upload.error ?? settings.error}
      hasLogo={!!settings.data?.has_logo}
      logoUrl={`${logoUrl}?v=${upload.submittedAt}`}
      onLogo={(file) => upload.mutate(file)}
      t={t}
    />
  );
}

const FIELDS: [keyof InvoiceSettings, string, number][] = [
  ["address", "inv.s.address", 500],
  ["vat_no", "inv.s.vatNo", 30],
  ["phone", "inv.s.phone", 40],
  ["email", "inv.s.email", 320],
  ["bank_name", "inv.s.bank", 120],
  ["iban", "inv.s.iban", 40],
  ["bic", "inv.s.bic", 11],
  ["footer", "inv.s.footer", 500],
];

function SettingsFields({
  initial,
  onSave,
  saving,
  saved,
  error,
  hasLogo,
  logoUrl,
  onLogo,
  t,
}: {
  initial: InvoiceSettings | undefined;
  onSave: (body: InvoiceSettings) => void;
  saving: boolean;
  saved: boolean;
  error: unknown;
  hasLogo: boolean;
  logoUrl: string;
  onLogo: (file: File) => void;
  t: ReturnType<typeof useI18n>["t"];
}) {
  const [values, setValues] = useState<InvoiceSettings>(() => ({
    address: initial?.address ?? "",
    vat_no: initial?.vat_no ?? "",
    phone: initial?.phone ?? "",
    email: initial?.email ?? "",
    bank_name: initial?.bank_name ?? "",
    iban: initial?.iban ?? "",
    bic: initial?.bic ?? "",
    footer: initial?.footer ?? "",
  }));
  return (
    <form
      className="form"
      aria-label={t("inv.tabSettings")}
      onSubmit={(e) => {
        e.preventDefault();
        onSave(values);
      }}
    >
      <p className="muted">{t("inv.s.help")}</p>
      {FIELDS.map(([key, label, max]) => (
        <label key={key}>
          {t(label as Parameters<typeof t>[0])}
          {key === "address" || key === "footer" ? (
            <textarea
              rows={2}
              maxLength={max}
              value={values[key]}
              onChange={(e) => setValues({ ...values, [key]: e.target.value })}
            />
          ) : (
            <input
              maxLength={max}
              value={values[key] as string}
              onChange={(e) => setValues({ ...values, [key]: e.target.value })}
            />
          )}
        </label>
      ))}
      <div className="actions">
        <button type="submit" className="primary" disabled={saving}>
          {t("inv.s.save")}
        </button>
        {saved ? <span role="status">{t("inv.s.saved")}</span> : null}
      </div>
      <label>
        {t("inv.s.logo")}
        <input
          type="file"
          accept="image/png,image/jpeg"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) {
              onLogo(file);
            }
          }}
        />
      </label>
      {hasLogo ? (
        <img className="invoice-logo" src={logoUrl} alt={t("inv.s.logoAlt")} />
      ) : null}
      <ProblemMessage error={error} />
    </form>
  );
}
