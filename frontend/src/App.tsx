import { HomePage } from "./pages/Home";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider } from "react-router";
import { ApiError, loginUrl } from "./api/client";
import { useMe } from "./api/hooks";
import { Loading, ProblemMessage } from "./components/common";
import { Layout } from "./components/Layout";
import { I18nProvider, useI18n } from "./i18n/I18n";
import { AccountsPage } from "./pages/Accounts";
import { BankPage } from "./pages/Bank";
import { BudgetsPage } from "./pages/Budgets";
import { AlertsPage } from "./pages/Alerts";
import { CustomKpisPage } from "./pages/CustomKpis";
import { DashboardPage } from "./pages/Dashboard";
import {
  PersonalOverviewPage,
  PersonalTransactionsPage,
} from "./pages/Personal";
import { PersonalPlanPage } from "./pages/PersonalPlan";
import { PortfolioPage } from "./pages/Portfolio";
import { EngagementsPage } from "./pages/Engagements";
import { VatPage } from "./pages/Vat";
import { TaxCalendarPage } from "./pages/TaxCalendar";
import { VatJudgmentsPage } from "./pages/VatJudgments";
import { WorkspaceDataPage } from "./pages/WorkspaceData";
import { FixedAssetsPage } from "./pages/FixedAssets";
import { AssumptionsPage } from "./pages/Assumptions";
import { GoalsPage } from "./pages/Goals";
import { KpisPage } from "./pages/Kpis";
import { CashForecastPage } from "./pages/CashForecast";
import { CommitmentsPage } from "./pages/Commitments";
import { CounterpartiesPage } from "./pages/Counterparties";
import { DimensionsPage } from "./pages/Dimensions";
import { MappingPage } from "./pages/Mapping";
import { ReceivablesPage } from "./pages/Receivables";
import {
  ApprovalsPage,
  EntriesPage,
  EntryDetailPage,
  NewEntryPage,
} from "./pages/Entries";
import { InvoicesPage } from "./pages/Invoices";
import { JournalPage } from "./pages/Journal";
import { LedgerSettingsPage } from "./pages/LedgerSettings";
import { FxDifferencesPage } from "./pages/FxDifferences";
import { ImportPage } from "./pages/Import";
import { RulesSourcesPage } from "./pages/RulesSources";
import { TaxRulesPage } from "./pages/TaxRules";
import { PeriodsPage } from "./pages/Periods";
import { ReportPacksPage } from "./pages/ReportPacks";
import { StatementsPage } from "./pages/Statements";
import { PayrollPage } from "./pages/Payroll";
import { LedgersPage } from "./pages/Ledgers";
import { IntegrityPage, TrialBalancePage } from "./pages/Reports";
import { WorkspaceHome, WorkspacesPage } from "./pages/Workspaces";
import { OutlookPage } from "./pages/Outlook";
import { ProjectionsPage } from "./pages/Projections";
import { ScenariosPage } from "./pages/Scenarios";
import { SensitivityPage } from "./pages/Sensitivity";
import { WorkingCapitalPage } from "./pages/WorkingCapital";

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { index: true, element: <WorkspacesPage /> },
      { path: "w/:slug", element: <WorkspaceHome /> },
      { path: "w/:slug/engagements", element: <EngagementsPage /> },
      { path: "w/:slug/data", element: <WorkspaceDataPage /> },
      { path: "w/:slug/e/:entityId/data", element: <WorkspaceDataPage /> },
      { path: "w/:slug/e/:entityId/home", element: <HomePage /> },
      { path: "w/:slug/e/:entityId/entries", element: <EntriesPage /> },
      { path: "w/:slug/e/:entityId/entries/new", element: <NewEntryPage /> },
      { path: "w/:slug/e/:entityId/journal", element: <JournalPage /> },
      { path: "w/:slug/e/:entityId/invoices", element: <InvoicesPage /> },
      {
        path: "w/:slug/e/:entityId/entries/:entryId",
        element: <EntryDetailPage />,
      },
      { path: "w/:slug/e/:entityId/approvals", element: <ApprovalsPage /> },
      { path: "w/:slug/e/:entityId/bank", element: <BankPage /> },
      {
        path: "w/:slug/e/:entityId/fixed-assets",
        element: <FixedAssetsPage />,
      },
      { path: "w/:slug/e/:entityId/assumptions", element: <AssumptionsPage /> },
      { path: "w/:slug/e/:entityId/projections", element: <ProjectionsPage /> },
      { path: "w/:slug/e/:entityId/outlook", element: <OutlookPage /> },
      { path: "w/:slug/e/:entityId/scenarios", element: <ScenariosPage /> },
      { path: "w/:slug/e/:entityId/sensitivity", element: <SensitivityPage /> },
      {
        path: "w/:slug/e/:entityId/working-capital",
        element: <WorkingCapitalPage />,
      },
      { path: "w/:slug/e/:entityId/commitments", element: <CommitmentsPage /> },
      {
        path: "w/:slug/e/:entityId/custom-kpis",
        element: <CustomKpisPage />,
      },
      {
        path: "w/:slug/e/:entityId/kpis",
        element: <KpisPage />,
      },
      {
        path: "w/:slug/e/:entityId/goals",
        element: <GoalsPage />,
      },
      {
        path: "w/:slug/e/:entityId/alerts",
        element: <AlertsPage />,
      },
      {
        path: "w/:slug/e/:entityId/dashboard",
        element: <DashboardPage />,
      },
      {
        path: "w/:slug/e/:entityId/portfolio",
        element: <PortfolioPage />,
      },
      {
        path: "w/:slug/e/:entityId/personal",
        element: <PersonalOverviewPage />,
      },
      {
        path: "w/:slug/e/:entityId/personal/transactions",
        element: <PersonalTransactionsPage />,
      },
      {
        path: "w/:slug/e/:entityId/personal/plan",
        element: <PersonalPlanPage />,
      },
      {
        path: "w/:slug/e/:entityId/budgets",
        element: <BudgetsPage />,
      },
      {
        path: "w/:slug/e/:entityId/cash-forecast",
        element: <CashForecastPage />,
      },
      { path: "w/:slug/e/:entityId/accounts", element: <AccountsPage /> },
      { path: "w/:slug/e/:entityId/dimensions", element: <DimensionsPage /> },
      { path: "w/:slug/e/:entityId/mapping", element: <MappingPage /> },
      {
        path: "w/:slug/e/:entityId/counterparties",
        element: <CounterpartiesPage />,
      },
      { path: "w/:slug/e/:entityId/receivables", element: <ReceivablesPage /> },
      { path: "w/:slug/e/:entityId/periods", element: <PeriodsPage /> },
      {
        path: "w/:slug/e/:entityId/ledger-settings",
        element: <LedgerSettingsPage />,
      },
      {
        path: "w/:slug/e/:entityId/fx-differences",
        element: <FxDifferencesPage />,
      },
      { path: "w/:slug/e/:entityId/import", element: <ImportPage /> },
      { path: "w/:slug/e/:entityId/tax-rules", element: <TaxRulesPage /> },
      { path: "w/:slug/e/:entityId/rules", element: <RulesSourcesPage /> },
      {
        path: "w/:slug/e/:entityId/trial-balance",
        element: <TrialBalancePage />,
      },
      { path: "w/:slug/e/:entityId/statements", element: <StatementsPage /> },
      { path: "w/:slug/e/:entityId/payroll", element: <PayrollPage /> },
      { path: "w/:slug/e/:entityId/ledgers", element: <LedgersPage /> },
      {
        path: "w/:slug/e/:entityId/report-packs",
        element: <ReportPacksPage />,
      },
      { path: "w/:slug/e/:entityId/vat", element: <VatPage /> },
      {
        path: "w/:slug/e/:entityId/vat-judgments",
        element: <VatJudgmentsPage />,
      },
      {
        path: "w/:slug/e/:entityId/tax-calendar",
        element: <TaxCalendarPage />,
      },
      { path: "w/:slug/e/:entityId/integrity", element: <IntegrityPage /> },
      { path: "w/:slug/e/:entityId/engagements", element: <EngagementsPage /> },
    ],
  },
]);

/** Everything requires a signed-in user. The session cookie is HttpOnly, so we ask /api/me. */
function AuthGate() {
  const { t } = useI18n();
  const me = useMe();
  if (me.isPending) {
    return <Loading />;
  }
  if (me.error instanceof ApiError && me.error.status === 401) {
    return (
      <main className="signed-out" id="main">
        <h1>{t("app.signedOutTitle")}</h1>
        <p>{t("app.signedOutBody")}</p>
        <a className="button primary" href={loginUrl()}>
          {t("app.signIn")}
        </a>
      </main>
    );
  }
  if (me.error) {
    return <ProblemMessage error={me.error} />;
  }
  return <RouterProvider router={router} />;
}

const queryClient = new QueryClient({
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
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <AuthGate />
      </I18nProvider>
    </QueryClientProvider>
  );
}
