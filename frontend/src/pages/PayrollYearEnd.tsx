// The year end (#303): the year's payroll figures per employee and per month (for the employer's
// annual return, TD7) and an annual certificate per employee (the TD63 figures), from the year's
// live pay runs. Shown and exported (PDF, Excel, CSV); nothing is submitted, they are not the
// official forms, and the rates are pending a professional's verification.
import { useState } from "react";
import { useEmployees, usePayrollAnnual, usePayrollUrls } from "../api/payroll";
import { BookView } from "../components/BookView";
import { Loading, ProblemMessage } from "../components/common";
import { useI18n } from "../i18n/I18n";

export function PayrollYearEndTab() {
  const { t, locale } = useI18n();
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [employeeId, setEmployeeId] = useState("");
  const annual = usePayrollAnnual(year, locale);
  const employees = useEmployees();
  const urls = usePayrollUrls();
  return (
    <section aria-label={t("pay.yearEnd")}>
      <p className="notice" role="note">
        {t("pay.yearEndIntro")}
      </p>
      <div className="form inline">
        <label>
          {t("pay.year")}
          <input
            type="number"
            min={2000}
            max={2100}
            value={year}
            onChange={(e) => setYear(e.target.value)}
          />
        </label>
        {annual.data ? (
          <span className="actions" aria-label={t("ldg.export")}>
            <a
              className="button primary"
              href={urls.annual(year, locale, "pdf")}
            >
              {t("gl.print")}
            </a>
            <a className="button" href={urls.annual(year, locale, "xlsx")}>
              {t("ldg.excel")}
            </a>
            <a className="button" href={urls.annual(year, locale, "csv")}>
              CSV
            </a>
          </span>
        ) : null}
      </div>
      {annual.data ? (
        <div className="form inline">
          <label>
            {t("pay.certificateFor")}
            <select
              value={employeeId}
              onChange={(e) => setEmployeeId(e.target.value)}
            >
              <option value="">{t("pay.everyone")}</option>
              {(employees.data ?? []).map((e) => (
                <option key={e.id} value={e.id}>
                  {e.code} · {e.name}
                </option>
              ))}
            </select>
          </label>
          <a
            className="button"
            href={urls.certificates(year, locale, employeeId || undefined)}
          >
            {t("pay.certificates")}
          </a>
        </div>
      ) : null}
      {annual.isPending && annual.fetchStatus !== "idle" ? <Loading /> : null}
      <ProblemMessage error={annual.error} />
      {annual.data ? (
        <BookView book={annual.data} emptyText={t("ldg.none")} />
      ) : null}
    </section>
  );
}
