// The tax calendar (M9-6, #319): items fed from computations with the source of their due-date
// rule or the reason the date is not known, paid status, the manual items, and the reminder
// check on opening. Synthetic data, not advice.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router";
import { I18nProvider } from "./i18n/I18n";
import { TaxCalendarPage } from "./pages/TaxCalendar";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const item = (over: Record<string, unknown>) => ({
  key: "VAT_PAYMENT:2026-01-01",
  obligation: "VAT_PAYMENT",
  label: "VAT payment, 01/01/2026 to 31/03/2026",
  period_start: "2026-01-01",
  period_end: "2026-03-31",
  due_date: null,
  basis: "UNKNOWN",
  rule: null,
  unknown_reason: "No readable source yet (Demo).",
  amount: "140.00",
  nature: "COMMITTED",
  subject_type: "vat_report",
  subject_id: "r1",
  subject_label: "VAT return 01/01/2026 to 31/03/2026, version 1",
  status: "OPEN",
  done_on: null,
  payment_ref: "",
  notes: [],
  ...over,
});

const calendar = {
  items: [
    item({
      key: "CIT_INSTALMENT:2026:1",
      obligation: "CIT_INSTALMENT",
      label: "Corporate tax 2026, provisional instalment 1",
      due_date: "2026-07-31",
      basis: "RULE",
      rule: {
        id: "CY:CIT:2026",
        hash: "0".repeat(64),
        sources: [
          {
            publisher: "Demo publisher",
            title: "Demo guide",
            url: "https://example.test/guide",
            locator: "page 3",
          },
        ],
      },
      unknown_reason: "",
      amount: null,
      nature: "EXPECTED",
      status: "PAID",
      done_on: "2026-07-30",
      payment_ref: "Demo receipt",
      notes: ["Publish a projection to see the amount."],
    }),
    item({
      label_el: "Πληρωμή ΦΠΑ, 01/01/2026 έως 31/03/2026",
      unknown_reason_el: "Δεν υπάρχει ακόμη πηγή (Demo).",
      subject_label_el: "Δήλωση ΦΠΑ 01/01/2026 έως 31/03/2026, έκδοση 1",
    }),
  ],
  manual: [
    {
      id: "m1",
      series_id: "s1",
      kind: "CORPORATE_TAX",
      period_label: "2026 instalment 1",
      due_date: "2026-07-31",
      amount: "1000.00",
      nature: "COMMITTED",
      reference: "Demo receipt",
      paid_on: "2026-07-30",
      note: "",
    },
  ],
};

describe("Tax calendar", () => {
  it("shows sourced and unknown due dates and checks the reminders", async () => {
    const posted: string[] = [];
    document.cookie = "__Host-fcp_csrftoken=test";
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init: RequestInit) => {
        if ((init.method ?? "GET") === "POST") {
          posted.push(url);
          return Promise.resolve(respond({ raised: 0 }));
        }
        return Promise.resolve(respond(calendar));
      }),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="en">
          <MemoryRouter initialEntries={["/w/ws/e/e1/tax-calendar"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/tax-calendar"
                element={<TaxCalendarPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    const table = await screen.findByRole("table", {
      name: "Due dates from the computations",
    });
    const rows = within(table).getAllByRole("row");
    const first = rows[1] as HTMLElement;
    expect(rows[1]).toHaveTextContent("31/07/2026");
    expect(rows[1]).toHaveTextContent("Paid 30/07/2026 · Demo receipt");
    expect(rows[1]).toHaveTextContent("Rule CY:CIT:2026");
    expect(
      within(first).getByRole("link", { name: "Demo guide" }),
    ).toHaveAttribute("href", "https://example.test/guide");
    expect(rows[2]).toHaveTextContent("Not known");
    expect(rows[2]).toHaveTextContent("No sourced rule");
    expect(rows[2]).toHaveTextContent("No readable source yet (Demo).");
    expect(screen.getByText(/2026 instalment 1/)).toBeVisible();
    await waitFor(() =>
      expect(posted).toEqual(["/api/w/ws/entities/e1/alerts/check-tax-due"]),
    );
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});

describe("Tax calendar in Greek", () => {
  it("shows the items in Greek and stays axe clean", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) =>
        Promise.resolve(
          respond((init.method ?? "GET") === "POST" ? { raised: 0 } : calendar),
        ),
      ),
    );
    document.cookie = "__Host-fcp_csrftoken=test";
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="el">
          <MemoryRouter initialEntries={["/w/ws/e/e1/tax-calendar"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/tax-calendar"
                element={<TaxCalendarPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Φορολογικό ημερολόγιο",
      }),
    ).toBeVisible();
    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table).not.toHaveTextContent("Not known");
    const vat = within(table).getAllByRole("row")[2] as HTMLElement;
    expect(vat).toHaveTextContent("Πληρωμή ΦΠΑ, 01/01/2026 έως 31/03/2026");
    expect(vat).toHaveTextContent("Δεν υπάρχει ακόμη πηγή (Demo).");
    expect(vat).toHaveTextContent(
      "Δήλωση ΦΠΑ 01/01/2026 έως 31/03/2026, έκδοση 1",
    );
    expect(vat).not.toHaveTextContent("VAT payment");
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
