// The frame of the app: a top bar with the company and language, and one menu that sits at the
// top on a laptop and at the bottom, within reach of the thumb, on a phone.
import { NavLink, Outlet, useNavigate, useParams } from "react-router";
import { csrfToken } from "../../src/api/client";
import { useWorkspaces } from "../../src/api/hooks";
import { useI18n } from "../../src/i18n/I18n";
import type { Locale } from "../../src/i18n/messages";
import { type TextKey, useText } from "./text";

const LINKS: [string, TextKey, string][] = [
  ["home", "home", "M4 11l8-7 8 7v9h-5v-6H9v6H4z"],
  ["invoices", "invoices", "M6 3h9l4 4v14H6zM9 10h7M9 14h7M9 18h4"],
  ["payments", "payments", "M3 7h18v11H3zM3 11h18M7 15h3"],
  [
    "payroll",
    "payroll",
    "M9 11a3 3 0 100-6 3 3 0 000 6zM3 20c0-4 2-6 6-6s6 2 6 6M16 11a3 3 0 100-6M18 14c2 1 3 3 3 6",
  ],
  ["more", "more", "M4 6h16M4 12h16M4 18h16"],
];

export function Shell() {
  const text = useText();
  const { t, locale, setLocale } = useI18n();
  const { slug, entityId } = useParams();
  const navigate = useNavigate();
  const companies = useWorkspaces();
  const base = slug && entityId ? `/w/${slug}/e/${entityId}` : null;
  return (
    <div className={base ? "ip-shell with-menu" : "ip-shell"}>
      <a className="skip-link" href="#main">
        {text("skip")}
      </a>
      <header className="ip-top">
        <NavLink to={base ? `${base}/home` : "/"} className="ip-brand">
          {text("appName")}
        </NavLink>
        {slug ? (
          <select
            className="ip-company"
            aria-label={text("switchCompany")}
            value={slug}
            onChange={(e) =>
              void navigate(e.target.value ? `/w/${e.target.value}` : "/")
            }
          >
            {(companies.data ?? []).map((w) => (
              <option key={w.slug} value={w.slug}>
                {w.name}
              </option>
            ))}
            <option value="">{text("addCompany")}…</option>
          </select>
        ) : null}
        <select
          className="ip-lang"
          aria-label={t("app.language")}
          value={locale}
          onChange={(e) => setLocale(e.target.value as Locale)}
        >
          <option value="en">EN</option>
          <option value="el">ΕΛ</option>
        </select>
        <form method="post" action="/auth/logout">
          <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken()} />
          <button type="submit" className="link-button">
            {t("app.signOut")}
          </button>
        </form>
      </header>
      {base ? (
        <nav className="ip-menu" aria-label={text("mainMenu")}>
          {LINKS.map(([to, label, icon]) => (
            <NavLink key={to} to={`${base}/${to}`}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d={icon} />
              </svg>
              <span>{text(label)}</span>
            </NavLink>
          ))}
        </nav>
      ) : null}
      <main id="main">
        <Outlet />
      </main>
    </div>
  );
}
