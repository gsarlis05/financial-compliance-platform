// Payroll (#297): the employees and, for one of them, a month's pay: gross, each contribution of
// the employee and of the employer with its base and rate, PAYE, net pay and what the month costs.
// The rates are a dated rule set with its sources, pending a professional's verification; the
// page says so. Nothing is submitted anywhere. Pay runs and their payments are a second tab (#298);
// payslips, the monthly return figures (a third tab) and the employee ledger (Reports → Ledgers)
// are #299; the year end (annual figures and certificates, a fourth tab) is #303. A provident
// fund, benefits in kind and the year's personal deductions are per employee (#305).
import { useState } from "react";
import {
  type Deduction,
  type DeductionKind,
  type Employee,
  type EmployeeInput,
  type MonthPay,
  useDeductions,
  useEmployeeMutations,
  useEmployees,
  useMonthPay,
  usePayrollRules,
} from "../api/payroll";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../components/common";
import { ListView } from "../components/ListView";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";
import { formatAmount } from "../money";
import { PayrollFiguresTab } from "./PayrollFigures";
import { PayrollYearEndTab } from "./PayrollYearEnd";
import { PayRunsTab } from "./PayRuns";

const today = () => new Date().toISOString().slice(0, 10);

const EMPTY: EmployeeInput = {
  code: "",
  name: "",
  started_on: today(),
  left_on: null,
  monthly_salary: "",
  social_insurance_no: "",
  tax_id: "",
  thirteenth_salary: false,
  holiday_fund_exempt: false,
  provident_employee_rate: "0",
  provident_employer_rate: "0",
  benefits_in_kind: "0.00",
  iban: "",
  email: "",
};

/** "8.8%" from "0.088". */
export function percent(rate: string, locale: string): string {
  const value = Number(rate) * 100;
  return `${value.toLocaleString(locale === "el" ? "el-GR" : "en-GB", { maximumFractionDigits: 2 })}%`;
}

export function PayrollPage() {
  const { t } = useI18n();
  const employees = useEmployees();
  const rules = usePayrollRules(today());
  const [chosen, setChosen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [tab, setTab] = useState<"employees" | "runs" | "figures" | "yearEnd">(
    "employees",
  );
  const current = (employees.data ?? []).find((e) => e.id === chosen) ?? null;
  return (
    <Page
      title={t("pay.title")}
      actions={
        <button
          type="button"
          className="primary"
          onClick={() => {
            setAdding(true);
            setChosen(null);
            setTab("employees");
          }}
        >
          {t("pay.add")}
        </button>
      }
    >
      <p className="muted">{t("pay.intro")}</p>
      {rules.data && !rules.data.verified ? (
        <p className="notice warn" role="note">
          {t("pay.pending")} {rules.data.review_note}
        </p>
      ) : null}
      <div role="tablist" aria-label={t("pay.title")} className="segmented">
        {(
          [
            ["employees", "pay.employees"],
            ["runs", "pay.runs"],
            ["figures", "pay.figures"],
            ["yearEnd", "pay.yearEnd"],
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
      {tab === "runs" ? <PayRunsTab /> : null}
      {tab === "figures" ? <PayrollFiguresTab /> : null}
      {tab === "yearEnd" ? <PayrollYearEndTab /> : null}
      {tab === "employees" && employees.isPending ? <Loading /> : null}
      <ProblemMessage error={employees.error} />
      {tab === "employees" ? (
        <>
          {adding ? (
            <EmployeeForm
              initial={EMPTY}
              onDone={(e) => {
                setAdding(false);
                if (e) setChosen(e.id);
              }}
            />
          ) : null}
          <ListView
            label={t("pay.employees")}
            rows={employees.data ?? []}
            rowKey={(e) => e.id}
            searchText={(e) => `${e.code} ${e.name}`}
            emptyText={t("pay.none")}
            onOpen={(e) => {
              setChosen(e.id);
              setAdding(false);
            }}
            columns={[
              {
                key: "code",
                header: t("pay.code"),
                cell: (e) => (
                  <button
                    type="button"
                    className="link"
                    onClick={() => setChosen(e.id)}
                  >
                    {e.code}
                  </button>
                ),
              },
              { key: "name", header: t("pay.name"), cell: (e) => e.name },
              {
                key: "started",
                header: t("pay.startedOn"),
                cell: (e) => e.started_on,
              },
              {
                key: "left",
                header: t("pay.leftOn"),
                cell: (e) => e.left_on ?? "",
              },
              {
                key: "salary",
                header: t("pay.salary"),
                amount: true,
                cell: (e) => <Money value={e.monthly_salary} />,
              },
              {
                key: "13th",
                header: t("pay.thirteenth"),
                cell: (e) => (e.thirteenth_salary ? t("pay.yes") : ""),
              },
            ]}
          />
          {current ? (
            <EmployeeView key={current.id} employee={current} />
          ) : null}
        </>
      ) : null}
    </Page>
  );
}

function Money({ value }: { value: string }) {
  const { locale } = useI18n();
  return <>{formatAmount(value, locale)}</>;
}

const DECIMAL = new Set([
  "monthly_salary",
  "provident_employee_rate",
  "provident_employer_rate",
  "benefits_in_kind",
]);

function EmployeeForm({
  initial,
  id,
  onDone,
}: {
  initial: EmployeeInput;
  id?: string;
  onDone: (saved: Employee | null) => void;
}) {
  const { t } = useI18n();
  const m = useEmployeeMutations();
  const [form, setForm] = useState<EmployeeInput>(initial);
  const save = id ? m.correct : m.add;
  const set = (patch: Partial<EmployeeInput>) => setForm({ ...form, ...patch });
  const text = (
    field:
      | "code"
      | "name"
      | "monthly_salary"
      | "social_insurance_no"
      | "tax_id"
      | "provident_employee_rate"
      | "provident_employer_rate"
      | "benefits_in_kind"
      | "iban"
      | "email",
    label: MessageKey,
    max: number,
  ) => (
    <label>
      {t(label)}
      <input
        value={form[field]}
        maxLength={max}
        inputMode={DECIMAL.has(field) ? "decimal" : undefined}
        onChange={(e) => set({ [field]: e.target.value })}
      />
      <FieldError error={save.error} field={field} />
    </label>
  );
  const submit = () => {
    const body = { ...form, left_on: form.left_on || null };
    if (id) {
      m.correct.mutate({ id, ...body }, { onSuccess: (e) => onDone(e) });
    } else {
      m.add.mutate(body, { onSuccess: (e) => onDone(e) });
    }
  };
  return (
    <section className="card" aria-labelledby="pay-form">
      <h2 id="pay-form">{t(id ? "pay.correct" : "pay.add")}</h2>
      <div className="form inline">
        {text("code", "pay.code", 20)}
        {text("name", "pay.name", 200)}
        <label>
          {t("pay.startedOn")}
          <input
            type="date"
            value={form.started_on}
            onChange={(e) => set({ started_on: e.target.value })}
          />
        </label>
        <label>
          {t("pay.leftOn")}
          <input
            type="date"
            value={form.left_on ?? ""}
            onChange={(e) => set({ left_on: e.target.value || null })}
          />
          <FieldError error={save.error} field="left_on" />
        </label>
        {text("monthly_salary", "pay.salary", 13)}
        {text("social_insurance_no", "pay.siNo", 20)}
        {text("tax_id", "pay.taxId", 20)}
        <label className="checkbox">
          <input
            type="checkbox"
            checked={form.thirteenth_salary}
            onChange={(e) => set({ thirteenth_salary: e.target.checked })}
          />
          {t("pay.thirteenthPaid")}
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={form.holiday_fund_exempt}
            onChange={(e) => set({ holiday_fund_exempt: e.target.checked })}
          />
          {t("pay.holidayExempt")}
        </label>
        {text("provident_employee_rate", "pay.pfEmployee", 6)}
        {text("provident_employer_rate", "pay.pfEmployer", 6)}
        {text("benefits_in_kind", "pay.benefitsInKind", 13)}
        {text("iban", "pay.iban", 42)}
        {text("email", "pay.email", 254)}
      </div>
      <p className="muted">{t("pay.pfHint")}</p>
      <ProblemMessage error={save.error} />
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={save.isPending}
          onClick={submit}
        >
          {t("pay.save")}
        </button>
        <button type="button" onClick={() => onDone(null)}>
          {t("pay.cancel")}
        </button>
      </div>
    </section>
  );
}

function EmployeeView({ employee }: { employee: Employee }) {
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [ask, setAsk] = useState({
    month: today().slice(0, 7),
    overtime: "0",
    bonus: "0",
    thirteenth: "0",
  });
  const pay = useMonthPay(employee.id, { ...ask, month: `${ask.month}-01` });
  const { id, ...initial } = employee;
  return (
    <section aria-label={`${employee.code} ${employee.name}`}>
      <h2>
        {employee.code} · {employee.name}{" "}
        <button type="button" className="link" onClick={() => setEditing(true)}>
          {t("pay.correct")}
        </button>
      </h2>
      {editing ? (
        <EmployeeForm
          id={id}
          initial={initial}
          onDone={() => setEditing(false)}
        />
      ) : null}
      <h3>{t("pay.month")}</h3>
      <div className="form inline">
        <label>
          {t("pay.monthOf")}
          <input
            type="month"
            value={ask.month}
            onChange={(e) => setAsk({ ...ask, month: e.target.value })}
          />
        </label>
        {(["overtime", "bonus", "thirteenth"] as const).map((field) => (
          <label key={field}>
            {t(`pay.${field}Amount` as MessageKey)}
            <input
              inputMode="decimal"
              value={ask[field]}
              onChange={(e) =>
                setAsk({ ...ask, [field]: e.target.value.trim() || "0" })
              }
            />
          </label>
        ))}
      </div>
      {pay.isPending && pay.fetchStatus !== "idle" ? <Loading /> : null}
      <ProblemMessage error={pay.error} />
      {pay.data ? <MonthView pay={pay.data} /> : null}
      <DeductionsEditor
        key={`${id}-${ask.month.slice(0, 4)}`}
        employeeId={id}
        year={Number(ask.month.slice(0, 4))}
      />
    </section>
  );
}

type Rows = Record<DeductionKind, Deduction>;

/** A row for every kind, with what is declared. */
function declared(items: Deduction[]): Rows {
  const rows = {} as Rows;
  for (const kind of DEDUCTION_KINDS) {
    rows[kind] = items.find((d) => d.kind === kind) ?? {
      kind,
      amount: "",
      note: "",
    };
  }
  return rows;
}

const DEDUCTION_KINDS: DeductionKind[] = [
  "CHILDREN",
  "HOUSING_INTEREST",
  "RENT",
  "GREEN",
  "HOME_INSURANCE",
  "OTHER",
];

/** The year's personal deductions as declared (#305): an amount per kind; eligibility and
 * limits are for the user to check, the app does not decide them. */
export function DeductionsEditor({
  employeeId,
  year,
}: {
  employeeId: string;
  year: number;
}) {
  const { t } = useI18n();
  const { query, save } = useDeductions(employeeId, year);
  const [draft, setDraft] = useState<Rows | null>(null);
  if (query.isPending) return <Loading />;
  if (query.error) return <ProblemMessage error={query.error} />;
  const rows = draft ?? declared(query.data.items);
  const set = (kind: DeductionKind, patch: Partial<Deduction>) =>
    setDraft({ ...rows, [kind]: { ...rows[kind], ...patch } });
  const submit = () =>
    save.mutate(
      DEDUCTION_KINDS.map((kind) => rows[kind]).filter(
        (d) => d.amount.trim() !== "",
      ),
      { onSuccess: () => setDraft(null) },
    );
  return (
    <section aria-labelledby="pay-deductions">
      <h3 id="pay-deductions">
        {t("pay.deductions").replace("{year}", String(year))}
      </h3>
      <p className="muted">{t("pay.deductionsHint")}</p>
      <table className="dense">
        <tbody>
          {DEDUCTION_KINDS.map((kind) => (
            <tr key={kind}>
              <th scope="row">{t(`pay.d.${kind}` as MessageKey)}</th>
              <td>
                <input
                  aria-label={`${t(`pay.d.${kind}` as MessageKey)} ${t("pay.amount")}`}
                  inputMode="decimal"
                  value={rows[kind].amount}
                  onChange={(e) => set(kind, { amount: e.target.value })}
                />
              </td>
              <td>
                <input
                  aria-label={`${t(`pay.d.${kind}` as MessageKey)} ${t("pay.note")}`}
                  maxLength={200}
                  value={rows[kind].note}
                  onChange={(e) => set(kind, { note: e.target.value })}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <ProblemMessage error={save.error} />
      <div className="actions">
        <span>
          {t("pay.deductionsTotal")} <Money value={query.data.total} />
        </span>
        <button
          type="button"
          disabled={!draft || save.isPending}
          onClick={submit}
        >
          {t("pay.saveDeductions")}
        </button>
      </div>
    </section>
  );
}

const NAMES: Record<string, MessageKey> = {
  SI: "pay.c.SI",
  GHS: "pay.c.GHS",
  COHESION: "pay.c.COHESION",
  REDUNDANCY: "pay.c.REDUNDANCY",
  HRDF: "pay.c.HRDF",
  HOLIDAY: "pay.c.HOLIDAY",
  PF: "pay.c.PF",
};

export function MonthView({ pay }: { pay: MonthPay }) {
  const { t, locale } = useI18n();
  const codes = [...new Set(pay.lines.map((l) => l.code))];
  const line = (code: string, payer: string) =>
    pay.lines.find((l) => l.code === code && l.payer === payer);
  const rows: [MessageKey, string][] = [
    ["pay.salary", pay.salary],
    ["pay.overtimeAmount", pay.overtime],
    ["pay.bonusAmount", pay.bonus],
    ["pay.thirteenthAmount", pay.thirteenth],
  ];
  return (
    <>
      <div className="table-scroll">
        <table className="dense" aria-label={t("pay.breakdown")}>
          <thead>
            <tr>
              <th scope="col">{t("pay.item")}</th>
              <th scope="col" className="amount">
                {t("pay.base")}
              </th>
              <th scope="col" className="amount">
                {t("pay.rate")}
              </th>
              <th scope="col" className="amount">
                {t("pay.employee")}
              </th>
              <th scope="col" className="amount">
                {t("pay.employer")}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows
              .filter(([, v]) => v !== "0.00")
              .map(([label, v]) => (
                <tr key={label}>
                  <td>{t(label)}</td>
                  <td />
                  <td />
                  <td className="amount">
                    <Money value={v} />
                  </td>
                  <td />
                </tr>
              ))}
            <tr className="subtotal-row">
              <th scope="row">{t("pay.gross")}</th>
              <td />
              <td />
              <td className="amount">
                <Money value={pay.gross} />
              </td>
              <td />
            </tr>
            {pay.benefits !== "0.00" ? (
              <tr>
                <td>{t("pay.benefits")}</td>
                <td />
                <td />
                <td className="amount">
                  <Money value={pay.benefits} />
                </td>
                <td />
              </tr>
            ) : null}
            {codes.map((code) => {
              const ee = line(code, "EMPLOYEE");
              const er = line(code, "EMPLOYER");
              const any = ee ?? er;
              return (
                <tr key={code}>
                  <td>{t(NAMES[code] ?? "pay.item")}</td>
                  <td className="amount">
                    {any ? <Money value={any.base} /> : null}
                  </td>
                  <td className="amount">
                    {[ee, er]
                      .flatMap((l) => (l ? [percent(l.rate, locale)] : []))
                      .join(" / ")}
                  </td>
                  <td className="amount">
                    {ee ? <Money value={ee.amount} /> : ""}
                  </td>
                  <td className="amount">
                    {er ? <Money value={er.amount} /> : ""}
                  </td>
                </tr>
              );
            })}
            <tr className="subtotal-row">
              <th scope="row">{t("pay.contributions")}</th>
              <td />
              <td />
              <td className="amount">
                <Money value={pay.employee_contributions} />
              </td>
              <td className="amount">
                <Money value={pay.employer_contributions} />
              </td>
            </tr>
            <tr>
              <td>{t("pay.paye")}</td>
              <td className="amount">
                <Money value={pay.taxable} />
              </td>
              <td />
              <td className="amount">
                <Money value={pay.paye} />
              </td>
              <td />
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">{t("pay.net")}</th>
              <td />
              <td />
              <td className="amount" data-testid="pay-net">
                <Money value={pay.net} />
              </td>
              <td />
            </tr>
            <tr>
              <th scope="row">{t("pay.cost")}</th>
              <td />
              <td />
              <td />
              <td className="amount" data-testid="pay-cost">
                <Money value={pay.cost} />
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="muted">
        {t("pay.payeHow")
          .replace(
            "{income}",
            formatAmount(pay.annual_taxable_estimate, locale),
          )
          .replace("{tax}", formatAmount(pay.annual_tax_estimate, locale))}{" "}
        {pay.annual_deductions !== "0.00"
          ? `${t("pay.deductionsUsed").replace(
              "{amount}",
              formatAmount(pay.annual_deductions, locale),
            )} `
          : null}
        {pay.assumed_months.length > 0
          ? t("pay.assumption").replace(
              "{months}",
              pay.assumed_months
                .map((n) => String(n).padStart(2, "0"))
                .join(", "),
            )
          : t("pay.fromRuns")}
        {pay.days !== null
          ? ` ${t("pay.partMonthSalary")
              .replace("{days}", String(pay.days))
              .replace("{of}", String(pay.month_days))}`
          : null}
      </p>
      <details>
        <summary>
          {t("pay.rulesUsed").replace("{id}", pay.rules.id)} ·{" "}
          {pay.rules.review_note}
        </summary>
        <p className="muted">{pay.rules.verification_note}</p>
        <ul>
          {pay.rules.sources.map((s) => (
            <li key={s.url || s.title}>
              {s.publisher}:{" "}
              {s.url ? (
                <a href={s.url} target="_blank" rel="noreferrer">
                  {s.title}
                </a>
              ) : (
                s.title
              )}
              {s.note ? ` (${s.note})` : ""}
            </li>
          ))}
        </ul>
      </details>
    </>
  );
}
