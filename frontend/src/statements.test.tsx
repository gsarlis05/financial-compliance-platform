import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router";
import { quickPeriod } from "./components/PeriodPicker";
import { I18nProvider } from "./i18n/I18n";
import { StatementsPage } from "./pages/Statements";

const chart = [
  ["a6", "6", "Operating expenses", false],
  ["a6100", "6100", "Rent", true],
  ["a1300", "1300", "Bank", true],
].map(([id, code, name, postable]) => ({
  id,
  code,
  name,
  name_el: "",
  type: "EXPENSE",
  normal_side: "DEBIT",
  parent_id: null,
  is_postable: postable,
  status: "ACTIVE",
  currency: "",
  control_type: "",
  vat_role: "",
}));

describe("Quick periods (#273)", () => {
  it("works out months, quarters and years", () => {
    expect(quickPeriod("thisMonth", "2026-02-14")).toEqual([
      "2026-02-01",
      "2026-02-28",
    ]);
    expect(quickPeriod("lastMonth", "2026-01-14")).toEqual([
      "2025-12-01",
      "2025-12-31",
    ]);
    expect(quickPeriod("thisQuarter", "2026-05-14")).toEqual([
      "2026-04-01",
      "2026-06-30",
    ]);
    expect(quickPeriod("yearToDate", "2026-05-14")).toEqual([
      "2026-01-01",
      "2026-05-14",
    ]);
    expect(quickPeriod("lastYear", "2026-05-14")).toEqual([
      "2025-01-01",
      "2025-12-31",
    ]);
  });
});

const account = (
  code: string,
  name: string,
  current: string,
  comparative: string | null,
) => ({
  account_id: `id-${code}`,
  code,
  name,
  name_el: "",
  current,
  comparative,
});
const row = (
  kind: string,
  code: string,
  name: string,
  current: string | null,
  comparative: string | null,
  accounts: unknown[] = [],
) => ({ kind, code, name, name_el: "", current, comparative, accounts });
const statement = (kind: string, name: string, rows: unknown[]) => ({
  kind,
  name,
  name_el: "",
  rows,
  checks: [],
});
const data = {
  entity_name: "Demo Trading Ltd (Demo)",
  taxonomy: "IFRS_SME_CY@1.0",
  watermark: 98,
  date_from: "2026-01-01",
  date_to: "2026-12-31",
  comparative_from: "2025-01-01",
  comparative_to: "2025-12-31",
  ok: true,
  profit_and_loss: statement("PL", "Profit and loss", [
    row("heading", "REVENUE", "Revenue", null, null),
    row("line", "REV.SALES", "Revenue — sales of goods", "9000.00", "5000.00", [
      account("4000", "Sales of goods", "9000.00", "5000.00"),
    ]),
    row(
      "total",
      "PL.RESULT",
      "Profit (loss) for the period",
      "5550.00",
      "4000.00",
    ),
  ]),
  balance_sheet: statement("BS", "Balance sheet", [
    row("heading", "CURRENT_ASSETS", "Current assets", null, null),
    row(
      "line",
      "BS.CASH",
      "Cash and cash equivalents",
      "19450.00",
      "14000.00",
      [account("1300", "Bank", "19450.00", "14000.00")],
    ),
    row("total", "BS.TOTAL_ASSETS", "Total assets", "19450.00", "14000.00"),
  ]),
  cash_flow: statement("CF", "Cash flow statement", [
    row(
      "line",
      "CF.INV.PPE",
      "Property, plant and equipment",
      "-3000.00",
      "0.00",
      [
        account("1010", "Equipment", "-3000.00", "0.00"),
        {
          ...account(
            "",
            "Less: depreciation and amortisation",
            "-600.00",
            "0.00",
          ),
          account_id: null,
        },
      ],
    ),
  ]),
};
const ledger = {
  account_id: "id-1300",
  code: "1300",
  name: "Bank",
  date_from: "2026-01-01",
  date_to: "2026-12-31",
  opening_balance: "14000.00",
  closing_balance: "19450.00",
  lines: [
    {
      entry_id: "e1",
      entry_ref: "GJ-7",
      accounting_date: "2026-06-30",
      description: "Cash sales",
      memo: "",
      debit: "7000.00",
      credit: "0.00",
      running_balance: "21000.00",
      restated_after_lock: false,
    },
  ],
};

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/problem+json" },
  });
}

function renderPage() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nProvider locale="en">
        <MemoryRouter initialEntries={["/w/demo/e/ent/statements"]}>
          <Routes>
            <Route
              path="/w/:slug/e/:entityId/statements"
              element={<StatementsPage />}
            />
          </Routes>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>,
  );
}

describe("Financial statements page (M2-8)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the statements with comparatives, drill-down to accounts and ledger lines, and exports", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          respond(url.includes("/general-ledger/") ? ledger : data),
        ),
      ),
    );
    const { container } = renderPage();
    const table = await screen.findByRole("table", { name: "Profit and loss" });
    expect(within(table).getByText("Prior year")).toBeInTheDocument();
    expect(within(table).getByText("5,550.00")).toBeInTheDocument();
    expect(screen.getByText(/Checks passed/)).toHaveTextContent("#98");
    expect(screen.getByRole("link", { name: "Export PDF" })).toHaveAttribute(
      "href",
      expect.stringContaining("/statements/export?date_from=") as string,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Balance sheet" }));
    const bs = await screen.findByRole("table", { name: "Balance sheet" });
    fireEvent.click(
      within(bs).getByRole("button", { name: /Cash and cash equivalents/ }),
    );
    fireEvent.click(within(bs).getByRole("button", { name: "1300 · Bank" }));
    const panel = await screen.findByRole("region", {
      name: "Ledger lines: 1300 · Bank",
    });
    expect(
      await within(panel).findByRole("link", { name: "GJ-7" }),
    ).toHaveAttribute("href", "/w/demo/e/ent/entries/e1");

    fireEvent.click(screen.getByRole("tab", { name: "Cash flow" }));
    const cf = await screen.findByRole("table", {
      name: "Cash flow statement",
    });
    expect(within(cf).getByText("-3,000.00")).toBeInTheDocument();
    fireEvent.click(
      within(cf).getByRole("button", { name: /Property, plant and equipment/ }),
    );
    expect(
      within(cf).getByText(/Less: depreciation and amortisation \(computed\)/),
    ).toBeInTheDocument();

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => v.id)).toEqual([]);
  });

  it("shows the general ledger of every account and prints it (#269)", async () => {
    const full = {
      date_from: "2026-01-01",
      date_to: "2026-12-31",
      agrees_with_trial_balance: true,
      total_debit: "1500.00",
      total_credit: "1500.00",
      accounts: [
        {
          account_id: "a1300",
          code: "1300",
          name: "Bank",
          name_el: "",
          opening: "10000.00",
          total_debit: "0.00",
          total_credit: "1500.00",
          closing: "8500.00",
          lines: [
            {
              entry_id: "e2",
              entry_ref: "GJ-2",
              accounting_date: "2026-02-10",
              description: "Rent February",
              reference: "RENT-02",
              debit: "0.00",
              credit: "1500.00",
              balance: "8500.00",
            },
          ],
        },
        {
          account_id: "a3000",
          code: "3000",
          name: "Share capital",
          name_el: "",
          opening: "-10000.00",
          total_debit: "0.00",
          total_credit: "0.00",
          closing: "-10000.00",
          lines: [],
        },
      ],
    };
    const asked: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        asked.push(url);
        if (url.includes("/accounts")) return Promise.resolve(respond(chart));
        return Promise.resolve(
          respond(url.includes("/reports/full-ledger") ? full : data),
        );
      }),
    );
    const { container } = renderPage();
    await screen.findByRole("table", { name: "Profit and loss" });
    fireEvent.click(screen.getByRole("tab", { name: "General ledger" }));
    const gl = await screen.findByRole("table", { name: "General ledger" });
    expect(within(gl).getByText("1300 · Bank")).toBeInTheDocument();
    expect(within(gl).getByText("10,000.00 Dr")).toBeInTheDocument();
    expect(within(gl).getAllByText("8,500.00 Dr")).toHaveLength(2);
    expect(within(gl).getAllByText("10,000.00 Cr")).toHaveLength(2);
    expect(within(gl).getByRole("link", { name: "GJ-2" })).toHaveAttribute(
      "href",
      "/w/demo/e/ent/entries/e2",
    );
    expect(screen.getByTestId("gl-total-debit")).toHaveTextContent("1,500.00");
    expect(
      screen.getByText(/agrees with the trial balance/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Print (PDF)" })).toHaveAttribute(
      "href",
      expect.stringContaining("/reports/full-ledger/export?") as string,
    );

    fireEvent.change(screen.getByLabelText("Accounts from"), {
      target: { value: "6000" },
    });
    fireEvent.change(screen.getByLabelText("to"), {
      target: { value: "6999" },
    });
    await screen.findByRole("table", { name: "General ledger" });
    expect(asked.at(-1)).toContain("code_from=6000&code_to=6999");
    fireEvent.change(screen.getByLabelText("Accounts from"), {
      target: { value: "" },
    });
    fireEvent.change(screen.getByLabelText("to"), { target: { value: "" } });

    // March to May of the year chosen, for one heading and everything under it.
    const year = new Date().getFullYear();
    fireEvent.change(screen.getByLabelText("Year"), {
      target: { value: String(year) },
    });
    fireEvent.change(screen.getByLabelText("From month"), {
      target: { value: "3" },
    });
    fireEvent.change(screen.getByLabelText("To month"), {
      target: { value: "5" },
    });
    expect(screen.getByLabelText("From")).toHaveValue(`${year}-03-01`);
    expect(screen.getByLabelText("To")).toHaveValue(`${year}-05-31`);
    const picker = screen.getByRole("combobox", { name: "Account or heading" });
    await waitFor(() => {
      fireEvent.focus(picker);
      expect(
        screen.getByRole("option", {
          name: "6 · Operating expenses (heading, with every account under it)",
        }),
      ).toBeInTheDocument();
    });
    fireEvent.change(picker, { target: { value: "6" } });
    fireEvent.blur(picker);
    await waitFor(() =>
      expect(asked.at(-1)).toContain(
        `date_from=${year}-03-01&date_to=${year}-05-31&account_id=a6`,
      ),
    );
    expect(screen.getByRole("link", { name: "Print (PDF)" })).toHaveAttribute(
      "href",
      expect.stringContaining("account_id=a6") as string,
    );
    expect(screen.getByRole("link", { name: "Print (PDF)" })).toHaveAttribute(
      "href",
      expect.stringContaining("format=pdf") as string,
    );

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => v.id)).toEqual([]);
  });

  it("explains what blocks the statements and links to the mapping", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          respond(
            {
              type: "urn:fcp:problem:metrics.statements.mapping_incomplete",
              title: "Blocked",
              status: 409,
              detail: "1 account(s) with a balance are not mapped.",
              code: "metrics.statements.mapping_incomplete",
              errors: { "9999": ["unmapped and has a balance on 2026-12-31"] },
            },
            409,
          ),
        ),
      ),
    );
    renderPage();
    const blocked = await screen.findByTestId("statements-blocked");
    expect(blocked).toHaveTextContent("9999");
    expect(
      within(blocked).getByRole("link", { name: "Open statement mapping" }),
    ).toHaveAttribute("href", "/w/demo/e/ent/mapping");
  });
});
