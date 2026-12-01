// The period of a report (#273): a year and a range of months (March to May), quick choices
// (this month, last month, this quarter, year to date, last year), or exact dates.
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";

interface Props {
  dateFrom: string;
  dateTo: string;
  onChange: (dateFrom: string, dateTo: string) => void;
}

const pad = (n: number) => String(n).padStart(2, "0");
const lastDay = (year: number, month: number) =>
  new Date(Date.UTC(year, month, 0)).getUTCDate();
const first = (year: number, month: number) => `${year}-${pad(month)}-01`;
const last = (year: number, month: number) =>
  `${year}-${pad(month)}-${pad(lastDay(year, month))}`;

function localToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** The quick choices, as of a day (yyyy-mm-dd). */
export function quickPeriod(
  kind: "thisMonth" | "lastMonth" | "thisQuarter" | "yearToDate" | "lastYear",
  day: string,
): [string, string] {
  const year = Number(day.slice(0, 4));
  const month = Number(day.slice(5, 7));
  switch (kind) {
    case "thisMonth":
      return [first(year, month), last(year, month)];
    case "lastMonth":
      return month === 1
        ? [first(year - 1, 12), last(year - 1, 12)]
        : [first(year, month - 1), last(year, month - 1)];
    case "thisQuarter": {
      const start = month - ((month - 1) % 3);
      return [first(year, start), last(year, start + 2)];
    }
    case "yearToDate":
      return [first(year, 1), day];
    case "lastYear":
      return [first(year - 1, 1), last(year - 1, 12)];
  }
}

const QUICK = [
  ["thisMonth", "period.thisMonth"],
  ["lastMonth", "period.lastMonth"],
  ["thisQuarter", "period.thisQuarter"],
  ["yearToDate", "period.yearToDate"],
  ["lastYear", "period.lastYear"],
] as const satisfies readonly (readonly [string, MessageKey])[];

export function PeriodPicker({ dateFrom, dateTo, onChange }: Props) {
  const { t, locale } = useI18n();
  const now = localToday();
  const thisYear = Number(now.slice(0, 4));
  const year = Number(dateFrom.slice(0, 4)) || thisYear;
  // The months shown are the ones the dates are whole months of; otherwise "exact dates".
  const fromMonth =
    dateFrom.slice(8) === "01" ? Number(dateFrom.slice(5, 7)) : 0;
  const toYear = Number(dateTo.slice(0, 4));
  const toMonthNo = Number(dateTo.slice(5, 7));
  const toMonth =
    toYear === year &&
    toMonthNo >= 1 &&
    Number(dateTo.slice(8)) === lastDay(toYear, toMonthNo)
      ? toMonthNo
      : 0;
  const monthName = new Intl.DateTimeFormat(locale === "el" ? "el" : "en", {
    month: "long",
    timeZone: "UTC",
  });
  const months = Array.from({ length: 12 }, (_, i) => ({
    value: i + 1,
    label: monthName.format(new Date(Date.UTC(2026, i, 1))),
  }));
  const years = Array.from({ length: 8 }, (_, i) => thisYear + 1 - i);
  if (!years.includes(year)) years.push(year);

  function chooseYear(next: number) {
    onChange(first(next, fromMonth || 1), last(next, toMonth || 12));
  }
  function chooseFrom(month: number) {
    const to = toMonth >= month ? toMonth : month;
    onChange(first(year, month), last(year, to));
  }
  function chooseTo(month: number) {
    const from = fromMonth && fromMonth <= month ? fromMonth : month;
    onChange(first(year, from), last(year, month));
  }

  return (
    <fieldset className="period-picker">
      <legend>{t("period.legend")}</legend>
      <div className="form inline">
        <label>
          {t("period.year")}
          <select
            value={year}
            onChange={(e) => chooseYear(Number(e.target.value))}
          >
            {years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("period.fromMonth")}
          <select
            value={fromMonth}
            onChange={(e) => chooseFrom(Number(e.target.value))}
          >
            {fromMonth ? null : <option value={0}>{t("period.exact")}</option>}
            {months.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("period.toMonth")}
          <select
            value={toMonth}
            onChange={(e) => chooseTo(Number(e.target.value))}
          >
            {toMonth ? null : <option value={0}>{t("period.exact")}</option>}
            {months.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("st.from")}
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => onChange(e.target.value, dateTo)}
          />
        </label>
        <label>
          {t("st.to")}
          <input
            type="date"
            value={dateTo}
            onChange={(e) => onChange(dateFrom, e.target.value)}
          />
        </label>
      </div>
      <div className="actions" role="group" aria-label={t("period.quick")}>
        {QUICK.map(([kind, key]) => (
          <button
            key={kind}
            type="button"
            className="link"
            onClick={() => onChange(...quickPeriod(kind, now))}
          >
            {t(key)}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
