// Pay runs (#298): a month of the entity worked out for every employee employed in it, previewed
// with the journal entry it would prepare, then prepared as a draft entry that follows the normal
// approval and posting. Once the run is posted, its net pay, contributions and PAYE are each paid
// once from a bank account, again as a draft entry. Nothing is submitted anywhere.
import { useState } from "react";
import { Link } from "react-router";
import { useBankAccounts, useScope } from "../api/hooks";
import {
  type PayRun,
  type PaymentKind,
  type RunAsk,
  type RunLine,
  type RunLineAsk,
  type RunPreview,
  usePayRunMutations,
  usePayRuns,
  usePayrollUrls,
} from "../api/payroll";
import { FieldError, Loading, ProblemMessage } from "../components/common";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";
import { formatAmount, sum } from "../money";
import { PayslipEmails } from "./PayslipEmails";
import { RevisedSince } from "../components/RevisedSince";

const KINDS: PaymentKind[] = ["NET", "CONTRIBUTIONS", "PROVIDENT", "PAYE"];

function thisMonth(): string {
  return new Date().toISOString().slice(0, 7);
}

function useMoney() {
  const { locale } = useI18n();
  return (value: string) => formatAmount(value, locale);
}

function useStatus() {
  const { t } = useI18n();
  return (status: string) => t(`pay.status.${status}` as MessageKey);
}

export function PayRunsTab() {
  const { t } = useI18n();
  const runs = usePayRuns();
  const money = useMoney();
  const status = useStatus();
  const [chosen, setChosen] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const current = (runs.data ?? []).find((r) => r.id === chosen) ?? null;
  return (
    <section aria-label={t("pay.runs")}>
      <p className="muted">{t("pay.runsIntro")}</p>
      <div className="actions">
        <button
          type="button"
          className="primary"
          onClick={() => {
            setCreating(true);
            setChosen(null);
          }}
        >
          {t("pay.newRun")}
        </button>
      </div>
      {creating ? (
        <NewRun
          onDone={(run) => {
            setCreating(false);
            if (run) setChosen(run.id);
          }}
        />
      ) : null}
      {runs.isPending ? <Loading /> : null}
      <ProblemMessage error={runs.error} />
      {runs.data && runs.data.length === 0 ? (
        <p className="muted">{t("pay.noRuns")}</p>
      ) : null}
      {runs.data && runs.data.length > 0 ? (
        <div className="table-scroll">
          <table className="dense" aria-label={t("pay.runs")}>
            <thead>
              <tr>
                <th scope="col">{t("pay.monthOf")}</th>
                <th scope="col" className="amount">
                  {t("pay.people")}
                </th>
                <th scope="col" className="amount">
                  {t("pay.gross")}
                </th>
                <th scope="col" className="amount">
                  {t("pay.net")}
                </th>
                <th scope="col" className="amount">
                  {t("pay.cost")}
                </th>
                <th scope="col">{t("pay.entry")}</th>
              </tr>
            </thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.id} className={r.live ? undefined : "muted"}>
                  <td>
                    <button
                      type="button"
                      className="link"
                      onClick={() => {
                        setChosen(r.id);
                        setCreating(false);
                      }}
                    >
                      {r.month.slice(0, 7)}
                    </button>
                  </td>
                  <td className="amount">{r.employees}</td>
                  <td className="amount">{money(r.totals.gross)}</td>
                  <td className="amount">{money(r.totals.net)}</td>
                  <td className="amount">{money(r.totals.cost)}</td>
                  <td>
                    <EntryLink id={r.entry_id} entryRef={r.entry_ref} /> ·{" "}
                    {status(r.entry_status)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {current ? <RunView key={current.id} run={current} /> : null}
    </section>
  );
}

function EntryLink({ id, entryRef }: { id: string; entryRef: string }) {
  const { t } = useI18n();
  const { slug, entityId } = useScope();
  return (
    <Link to={`/w/${slug}/e/${entityId}/entries/${id}`}>
      {entryRef || t("pay.draftEntry")}
    </Link>
  );
}

type Edits = Record<string, Omit<RunLineAsk, "employee_id">>;

function NewRun({ onDone }: { onDone: (run: PayRun | null) => void }) {
  const { t } = useI18n();
  const m = usePayRunMutations();
  const [month, setMonth] = useState(thisMonth());
  const [payDate, setPayDate] = useState("");
  const [edits, setEdits] = useState<Edits>({});
  const preview = m.preview.data;
  const ask = (): RunAsk => ({
    month: `${month}-01`,
    pay_date: payDate || null,
    lines: preview
      ? preview.lines.map((ln) => ({
          employee_id: ln.employee_id,
          ...(edits[ln.employee_id] ?? {
            salary: ln.salary,
            overtime: ln.overtime,
            bonus: ln.bonus,
            thirteenth: ln.thirteenth,
          }),
        }))
      : null,
  });
  const start = () => {
    setEdits({});
    m.preview.mutate({ month: `${month}-01`, pay_date: payDate || null });
  };
  const edit = (id: string, field: keyof Edits[string], value: string) => {
    const ln = preview?.lines.find((l) => l.employee_id === id);
    if (!ln) return;
    const before = edits[id] ?? {
      salary: ln.salary,
      overtime: ln.overtime,
      bonus: ln.bonus,
      thirteenth: ln.thirteenth,
    };
    setEdits({ ...edits, [id]: { ...before, [field]: value.trim() || "0" } });
  };
  return (
    <section className="card" aria-labelledby="pay-new-run">
      <h2 id="pay-new-run">{t("pay.newRun")}</h2>
      <div className="form inline">
        <label>
          {t("pay.monthOf")}
          <input
            type="month"
            value={month}
            onChange={(e) => {
              setMonth(e.target.value);
              m.preview.reset();
            }}
          />
        </label>
        <label>
          {t("pay.payDate")}
          <input
            type="date"
            value={payDate}
            onChange={(e) => setPayDate(e.target.value)}
          />
          <FieldError error={m.prepare.error} field="pay_date" />
        </label>
      </div>
      <div className="actions">
        <button type="button" disabled={!month} onClick={start}>
          {t("pay.preview")}
        </button>
        {preview ? (
          <button type="button" onClick={() => m.preview.mutate(ask())}>
            {t("pay.recalculate")}
          </button>
        ) : null}
        <button type="button" onClick={() => onDone(null)}>
          {t("pay.cancel")}
        </button>
      </div>
      {m.preview.isPending ? <Loading /> : null}
      <ProblemMessage error={m.preview.error} />
      {preview ? (
        <>
          <PreviewView preview={preview} edits={edits} onEdit={edit} />
          <ProblemMessage error={m.prepare.error} />
          <div className="actions">
            <button
              type="button"
              className="primary"
              disabled={m.prepare.isPending}
              onClick={() =>
                m.prepare.mutate(ask(), { onSuccess: (run) => onDone(run) })
              }
            >
              {t("pay.prepare")}
            </button>
          </div>
        </>
      ) : null}
    </section>
  );
}

const EDITABLE = ["salary", "overtime", "bonus", "thirteenth"] as const;
const EDIT_LABELS: Record<(typeof EDITABLE)[number], MessageKey> = {
  salary: "pay.salary",
  overtime: "pay.overtimeAmount",
  bonus: "pay.bonusAmount",
  thirteenth: "pay.thirteenthAmount",
};

function PreviewView({
  preview,
  edits,
  onEdit,
}: {
  preview: RunPreview;
  edits: Edits;
  onEdit: (id: string, field: (typeof EDITABLE)[number], value: string) => void;
}) {
  const { t } = useI18n();
  const money = useMoney();
  const assumed = preview.lines.filter((ln) => ln.assumed_months.length > 0);
  return (
    <>
      <div className="table-scroll">
        <table className="dense" aria-label={t("pay.runLines")}>
          <thead>
            <tr>
              <th scope="col">{t("pay.employee")}</th>
              {EDITABLE.map((f) => (
                <th key={f} scope="col" className="amount">
                  {t(EDIT_LABELS[f])}
                </th>
              ))}
              <th scope="col" className="amount">
                {t("pay.gross")}
              </th>
              <th scope="col" className="amount">
                {t("pay.contributions")}
              </th>
              <th scope="col" className="amount">
                {t("pay.paye")}
              </th>
              <th scope="col" className="amount">
                {t("pay.net")}
              </th>
              <th scope="col" className="amount">
                {t("pay.employer")}
              </th>
            </tr>
          </thead>
          <tbody>
            {preview.lines.map((ln) => (
              <tr key={ln.employee_id}>
                <th scope="row">
                  {ln.employee_code} · {ln.employee_name}
                  <PartMonth line={ln} />
                  <Benefits line={ln} />
                </th>
                {EDITABLE.map((f) => (
                  <td key={f} className="amount">
                    <input
                      aria-label={`${t(EDIT_LABELS[f])} ${ln.employee_code}`}
                      inputMode="decimal"
                      size={9}
                      value={edits[ln.employee_id]?.[f] ?? ln[f]}
                      onChange={(e) =>
                        onEdit(ln.employee_id, f, e.target.value)
                      }
                    />
                  </td>
                ))}
                <td className="amount">{money(ln.gross)}</td>
                <td className="amount">{money(ln.employee_contributions)}</td>
                <td className="amount">{money(ln.paye)}</td>
                <td className="amount">{money(ln.net)}</td>
                <td className="amount">{money(ln.employer_contributions)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">{t("pay.total")}</th>
              <td colSpan={4} />
              <td className="amount">{money(preview.totals.gross)}</td>
              <td className="amount">
                {money(preview.totals.employee_contributions)}
              </td>
              <td className="amount">{money(preview.totals.paye)}</td>
              <td className="amount" data-testid="run-net">
                {money(preview.totals.net)}
              </td>
              <td className="amount">
                {money(preview.totals.employer_contributions)}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
      {assumed.length > 0 ? (
        <p className="muted">
          {t("pay.assumedFor")}{" "}
          {assumed
            .map(
              (ln) =>
                `${ln.employee_code} (${ln.assumed_months
                  .map((n) => String(n).padStart(2, "0"))
                  .join(", ")})`,
            )
            .join("; ")}
        </p>
      ) : null}
      <h3>{t("pay.entryPreview")}</h3>
      <div className="table-scroll">
        <table className="dense" aria-label={t("pay.entryPreview")}>
          <thead>
            <tr>
              <th scope="col">{t("pay.account")}</th>
              <th scope="col">{t("pay.memo")}</th>
              <th scope="col" className="amount">
                {t("pay.debit")}
              </th>
              <th scope="col" className="amount">
                {t("pay.credit")}
              </th>
            </tr>
          </thead>
          <tbody>
            {preview.postings.map((p) => (
              <tr key={`${p.account_code}-${p.memo}`}>
                <td>
                  {p.account_code} {p.account_name}
                </td>
                <td>{p.memo}</td>
                <td className="amount">
                  {p.debit !== "0.00" ? money(p.debit) : ""}
                </td>
                <td className="amount">
                  {p.credit !== "0.00" ? money(p.credit) : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">
        {t("pay.rulesUsed").replace("{id}", preview.rules.id)} ·{" "}
        {preview.rules.review_note}
      </p>
    </>
  );
}

function RunView({ run }: { run: PayRun }) {
  const { t, locale } = useI18n();
  const urls = usePayrollUrls();
  const money = useMoney();
  const status = useStatus();
  return (
    <section aria-label={`${t("pay.run")} ${run.month.slice(0, 7)}`}>
      <h2>
        {t("pay.run")} {run.month.slice(0, 7)}
      </h2>
      <p>
        {t("pay.entry")}:{" "}
        <EntryLink id={run.entry_id} entryRef={run.entry_ref} /> ·{" "}
        {status(run.entry_status)} · {t("pay.payDate")} {run.pay_date} ·{" "}
        {t("pay.rulesUsed").replace("{id}", run.rules_id)} ·{" "}
        <a href={urls.payslips(run.id, locale)}>{t("pay.payslips")}</a>
      </p>
      {!run.live ? (
        <p className="notice" role="note">
          {t("pay.runEnded")}
        </p>
      ) : null}
      <RevisedSince flags={run.revised_since} />
      <div className="table-scroll">
        <table className="dense" aria-label={t("pay.runLines")}>
          <thead>
            <tr>
              <th scope="col">{t("pay.employee")}</th>
              <th scope="col" className="amount">
                {t("pay.gross")}
              </th>
              <th scope="col" className="amount">
                {t("pay.contributions")}
              </th>
              <th scope="col" className="amount">
                {t("pay.paye")}
              </th>
              <th scope="col" className="amount">
                {t("pay.net")}
              </th>
              <th scope="col" className="amount">
                {t("pay.employer")}
              </th>
              <th scope="col" className="amount">
                {t("pay.cost")}
              </th>
              <th scope="col">{t("pay.payslip")}</th>
            </tr>
          </thead>
          <tbody>
            {run.lines.map((ln) => (
              <tr key={ln.employee_id}>
                <th scope="row">
                  {ln.employee_code} · {ln.employee_name}
                  <PartMonth line={ln} />
                  <Benefits line={ln} />
                </th>
                <td className="amount">{money(ln.gross)}</td>
                <td className="amount">{money(ln.employee_contributions)}</td>
                <td className="amount">{money(ln.paye)}</td>
                <td className="amount">{money(ln.net)}</td>
                <td className="amount">{money(ln.employer_contributions)}</td>
                <td className="amount">{money(ln.cost)}</td>
                <td>
                  <a
                    href={urls.payslips(run.id, locale, ln.employee_id)}
                    aria-label={`${t("pay.payslip")} ${ln.employee_code}`}
                  >
                    PDF
                  </a>
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">{t("pay.total")}</th>
              <td className="amount">{money(run.totals.gross)}</td>
              <td className="amount">
                {money(run.totals.employee_contributions)}
              </td>
              <td className="amount">{money(run.totals.paye)}</td>
              <td className="amount">{money(run.totals.net)}</td>
              <td className="amount">
                {money(run.totals.employer_contributions)}
              </td>
              <td className="amount">{money(run.totals.cost)}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      <h3>{t("pay.payments")}</h3>
      {run.live && run.entry_status !== "POSTED" ? (
        <p className="muted">{t("pay.postFirst")}</p>
      ) : null}
      {KINDS.filter(
        (kind) =>
          kind !== "PROVIDENT" ||
          run.totals.by_code.some((c) => c.code === "PF"),
      ).map((kind) => (
        <PaymentRow key={kind} run={run} kind={kind} />
      ))}
      {run.payments.some((p) => p.kind === "NET" && p.live) ? (
        <p className="muted">{t("pay.sepaHint")}</p>
      ) : null}
      <PayslipEmails run={run} />
    </section>
  );
}

/** A part month's calendar days employed (#304). */
function PartMonth({ line }: { line: RunLine }) {
  const { t } = useI18n();
  if (line.days === null) return null;
  return (
    <span className="muted">
      {" "}
      ·{" "}
      {t("pay.partMonth")
        .replace("{days}", String(line.days))
        .replace("{of}", String(line.month_days))}
    </span>
  );
}

/** Benefits in kind of the month (#305): taxed, not paid in cash. */
function Benefits({ line }: { line: RunLine }) {
  const { t } = useI18n();
  const money = useMoney();
  if (!line.benefits || line.benefits === "0.00") return null;
  return (
    <span className="muted">
      {" "}
      · {t("pay.lineBenefits").replace("{amount}", money(line.benefits))}
    </span>
  );
}

function amountOf(run: PayRun, kind: PaymentKind): string {
  if (kind === "NET") return run.totals.net;
  if (kind === "PAYE") return run.totals.paye;
  // The provident fund is paid to the fund on its own (#305); contributions are the rest.
  const fund = kind === "PROVIDENT";
  return sum(
    run.totals.by_code
      .filter((c) => (c.code === "PF") === fund)
      .map((c) => c.total),
  ).toFixed(2);
}

function PaymentRow({ run, kind }: { run: PayRun; kind: PaymentKind }) {
  if (kind === "NET") return <NetPaymentRow run={run} />;
  return <OnePaymentRow run={run} kind={kind} />;
}

function OnePaymentRow({ run, kind }: { run: PayRun; kind: PaymentKind }) {
  const { t } = useI18n();
  const money = useMoney();
  const status = useStatus();
  const banks = useBankAccounts();
  const m = usePayRunMutations();
  const active = (banks.data ?? []).filter((b) => b.status === "ACTIVE");
  const [bank, setBank] = useState("");
  const [paidOn, setPaidOn] = useState(run.pay_date);
  const paid = run.payments.find((p) => p.kind === kind && p.live);
  const label = t(`pay.kind.${kind}` as MessageKey);
  const amount = paid ? paid.amount : amountOf(run, kind);
  const ready = run.live && run.entry_status === "POSTED";
  const chosenBank = bank || active[0]?.id || "";
  return (
    <div className="form inline" aria-label={label} role="group">
      <strong>{label}</strong> <span>{money(amount)}</span>
      {paid ? (
        <span>
          · {paid.paid_on} ·{" "}
          <EntryLink id={paid.entry_id} entryRef={paid.entry_ref} /> ·{" "}
          {status(paid.entry_status)}
        </span>
      ) : ready && Number(amount) > 0 ? (
        <>
          <label>
            {t("pay.bank")}
            <select
              value={chosenBank}
              onChange={(e) => setBank(e.target.value)}
            >
              {active.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("pay.paidOn")}
            <input
              type="date"
              value={paidOn}
              onChange={(e) => setPaidOn(e.target.value)}
            />
          </label>
          <button
            type="button"
            disabled={!chosenBank || !paidOn || m.pay.isPending}
            onClick={() =>
              m.pay.mutate({
                runId: run.id,
                kind,
                bank_account_id: chosenBank,
                paid_on: paidOn,
              })
            }
          >
            {t("pay.preparePayment")}
          </button>
          {active.length === 0 && !banks.isPending ? (
            <span className="muted">{t("pay.noBank")}</span>
          ) : null}
          <ProblemMessage error={m.pay.error} />
        </>
      ) : null}
    </div>
  );
}

/** Net pay (#304): everyone's not yet paid in one payment, or one employee's alone (a leaver's
 *  final pay, say). Each live payment says whose net pay it is. */
function NetPaymentRow({ run }: { run: PayRun }) {
  const { t } = useI18n();
  const money = useMoney();
  const status = useStatus();
  const banks = useBankAccounts();
  const m = usePayRunMutations();
  const active = (banks.data ?? []).filter((b) => b.status === "ACTIVE");
  const [bank, setBank] = useState("");
  const [paidOn, setPaidOn] = useState(run.pay_date);
  const [whose, setWhose] = useState("");
  const urls = usePayrollUrls();
  const label = t("pay.kind.NET");
  const made = run.payments.filter((p) => p.kind === "NET" && p.live);
  const unpaid = run.lines.filter((ln) => !ln.net_paid);
  const one = unpaid.find((ln) => ln.employee_id === whose);
  const amount = one
    ? one.net
    : unpaid.reduce((sum, ln) => sum + Number(ln.net), 0).toFixed(2);
  const ready = run.live && run.entry_status === "POSTED";
  const chosenBank = bank || active[0]?.id || "";
  const code = (id: string | null) =>
    run.lines.find((ln) => ln.employee_id === id)?.employee_code ?? "";
  return (
    <div className="form inline" aria-label={label} role="group">
      <strong>{label}</strong>{" "}
      {made.length === 0 ? <span>{money(run.totals.net)}</span> : null}
      {made.map((p) => (
        <span key={p.id}>
          {p.employee_id ? `${code(p.employee_id)} · ` : null}
          {money(p.amount)} · {p.paid_on} ·{" "}
          <EntryLink id={p.entry_id} entryRef={p.entry_ref} /> ·{" "}
          {status(p.entry_status)} ·{" "}
          <a href={urls.sepa(run.id, p.id)}>
            {t("pay.sepaFile")}
            {p.employee_id ? ` ${code(p.employee_id)}` : ""}
          </a>
        </span>
      ))}
      {ready && unpaid.length > 0 && Number(amount) > 0 ? (
        <>
          <label>
            {t("pay.whose")}
            <select value={whose} onChange={(e) => setWhose(e.target.value)}>
              <option value="">
                {made.length === 0 ? t("pay.everyone") : t("pay.everyoneElse")}
              </option>
              {unpaid.map((ln) => (
                <option key={ln.employee_id} value={ln.employee_id}>
                  {ln.employee_code} · {ln.employee_name}
                </option>
              ))}
            </select>
          </label>
          <span>{money(amount)}</span>
          <label>
            {t("pay.bank")}
            <select
              value={chosenBank}
              onChange={(e) => setBank(e.target.value)}
            >
              {active.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("pay.paidOn")}
            <input
              type="date"
              value={paidOn}
              onChange={(e) => setPaidOn(e.target.value)}
            />
          </label>
          <button
            type="button"
            disabled={!chosenBank || !paidOn || m.pay.isPending}
            onClick={() =>
              m.pay.mutate(
                {
                  runId: run.id,
                  kind: "NET",
                  bank_account_id: chosenBank,
                  paid_on: paidOn,
                  employee_id: whose || null,
                },
                { onSuccess: () => setWhose("") },
              )
            }
          >
            {t("pay.preparePayment")}
          </button>
          {active.length === 0 && !banks.isPending ? (
            <span className="muted">{t("pay.noBank")}</span>
          ) : null}
          <ProblemMessage error={m.pay.error} />
        </>
      ) : null}
    </div>
  );
}
