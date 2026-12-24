// Invoicing & Payroll: a separate app for laptops and phones (ADR-0092). Invoices, customers,
// payroll, periods and data are the platform's own screens; the rest is written for this app.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router";
import { ApiError, loginUrl } from "../../src/api/client";
import { useMe } from "../../src/api/hooks";
import { Loading, ProblemMessage } from "../../src/components/common";
import { I18nProvider, useI18n } from "../../src/i18n/I18n";
import { CounterpartiesPage } from "../../src/pages/Counterparties";
import { InvoicesPage } from "../../src/pages/Invoices";
import { PayrollPage } from "../../src/pages/Payroll";
import { PeriodsPage } from "../../src/pages/Periods";
import { WorkspaceDataPage } from "../../src/pages/WorkspaceData";
import { CompaniesPage, CompanyHome } from "./Companies";
import { HomePage } from "./Home";
import { MorePage, ReportsPage, SettingsPage } from "./More";
import { PaymentsPage } from "./Payments";
import { Shell } from "./Shell";
import { useText } from "./text";
import { ApprovalsPage, EntryPage, WaitingList } from "./Waiting";

/** Payroll, with the entries it prepared above it, so a pay run is finished on this page. */
function PayPage() {
  return (
    <>
      <WaitingList panel />
      <PayrollPage />
    </>
  );
}

export const routes = [
  {
    element: <Shell />,
    children: [
      { index: true, element: <CompaniesPage /> },
      { path: "w/:slug", element: <CompanyHome /> },
      {
        path: "w/:slug/e/:entityId",
        children: [
          { path: "home", element: <HomePage /> },
          { path: "invoices", element: <InvoicesPage /> },
          { path: "payments", element: <PaymentsPage /> },
          { path: "customers", element: <CounterpartiesPage /> },
          { path: "payroll", element: <PayPage /> },
          { path: "more", element: <MorePage /> },
          { path: "approvals", element: <ApprovalsPage /> },
          { path: "entries/:entryId", element: <EntryPage /> },
          { path: "reports", element: <ReportsPage /> },
          { path: "settings", element: <SettingsPage /> },
          { path: "years", element: <PeriodsPage /> },
          { path: "data", element: <WorkspaceDataPage /> },
          // The shared customer card links to the platform's receivables page.
          {
            path: "receivables",
            element: <Navigate to="../payments" replace />,
          },
        ],
      },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
];

const router = createBrowserRouter(routes);

function SignedIn() {
  const { t } = useI18n();
  const text = useText();
  const me = useMe();
  if (me.isPending) {
    return <Loading />;
  }
  if (me.error instanceof ApiError && me.error.status === 401) {
    return (
      <main className="signed-out ip-signed-out" id="main">
        <h1>{text("appName")}</h1>
        <p>{text("signedOut")}</p>
        <a className="button primary" href={loginUrl()}>
          {t("app.signIn")}
        </a>
      </main>
    );
  }
  return me.error ? (
    <ProblemMessage error={me.error} />
  ) : (
    <RouterProvider router={router} />
  );
}

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (count, error) =>
        !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={client}>
      <I18nProvider>
        <SignedIn />
      </I18nProvider>
    </QueryClientProvider>
  );
}
