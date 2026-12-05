// The monthly return figures (#299): for a month's pay run, per employee and in total, what the
// Social Insurance and income tax returns ask for. Shown and exported (PDF, Excel, CSV); nothing
// is submitted anywhere, and the rates are pending a professional's verification.
import { useState } from "react";
import { usePayrollFigures, usePayrollUrls } from "../api/payroll";
import { BookView } from "../components/BookView";
import { Loading, ProblemMessage } from "../components/common";
import { useI18n } from "../i18n/I18n";

export function PayrollFiguresTab() {
  const { t, locale } = useI18n();
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7));
  const day = month ? `${month}-01` : "";
  const figures = usePayrollFigures(day, locale);
  const urls = usePayrollUrls();
  return (
    <section aria-label={t("pay.figures")}>
      <p className="notice" role="note">
        {t("pay.figuresIntro")}
      </p>
      <div className="form inline">
        <label>
          {t("pay.monthOf")}
          <input
            type="month"
            value={month}
            onChange={(e) => setMonth(e.target.value)}
          />
        </label>
        {figures.data ? (
          <span className="actions" aria-label={t("ldg.export")}>
            <a
              className="button primary"
              href={urls.figures(day, locale, "pdf")}
            >
              {t("gl.print")}
            </a>
            <a className="button" href={urls.figures(day, locale, "xlsx")}>
              {t("ldg.excel")}
            </a>
            <a className="button" href={urls.figures(day, locale, "csv")}>
              CSV
            </a>
          </span>
        ) : null}
      </div>
      {figures.isPending && figures.fetchStatus !== "idle" ? <Loading /> : null}
      <ProblemMessage error={figures.error} />
      {figures.data ? (
        <BookView book={figures.data} emptyText={t("ldg.none")} />
      ) : null}
    </section>
  );
}
