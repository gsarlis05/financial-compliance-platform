// The ledgers (#292): each ledger for a period or for one posting, viewed with its opening
// balance, lines, totals and closing balance, and printed or exported with the same scope.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router";
import { I18nProvider } from "./i18n/I18n";
import { LedgersPage } from "./pages/Ledgers";

function respond(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

const book = {
  entity_name: "Olive Coast",
  title: "Customer ledger",
  scope: "C01 Kafe Nero",
  date_from: "2026-03-01",
  date_to: "2026-03-31",
  columns: [
    { header: "Date", kind: "date" },
    { header: "Entry", kind: "text" },
    { header: "Description", kind: "text" },
    { header: "Debit", kind: "amount" },
    { header: "Credit", kind: "amount" },
    { header: "Balance", kind: "balance" },
  ],
  sections: [
    {
      title: "Customer ledger",
      note: "",
      blocks: [
        {
          heading: "C01 Kafe Nero",
          opening: "300.00",
          closing: "100.00",
          rows: [["2026-03-10", "BJ-4", "Paid", null, "200.00", "100.00"]],
          totals: { "3": "0.00", "4": "200.00" },
        },
      ],
    },
  ],
};

let urls: string[] = [];

function show(path: string) {
  urls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      urls.push(url);
      if (url.includes("/ledgers/") || url.includes("/payroll/ledger"))
        return Promise.resolve(respond(book));
      if (url.includes("/payroll/employees"))
        return Promise.resolve(
          respond([{ id: "m1", code: "E01", name: "Eleni Demo" }]),
        );
      if (url.includes("/counterparties"))
        return Promise.resolve(
          respond([
            { id: "c1", code: "C01", name: "Kafe Nero", kind: "CUSTOMER" },
            { id: "v1", code: "V01", name: "Beans Ltd", kind: "SUPPLIER" },
          ]),
        );
      return Promise.resolve(respond([]));
    }),
  );
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nProvider locale="en">
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route
              path="/w/:slug/e/:entityId/ledgers"
              element={<LedgersPage />}
            />
          </Routes>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>,
  );
}

describe("Ledgers (#292)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows a ledger for a period, with its balances and print links", async () => {
    const { container } = show("/w/ws/e/e1/ledgers?kind=customer");
    expect(
      screen.getByRole("tab", { name: "Customer ledger", selected: true }),
    ).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Customer ledger" });
    expect(within(table).getByText("C01 Kafe Nero")).toBeInTheDocument();
    expect(within(table).getByText("Opening balance")).toBeInTheDocument();
    expect(within(table).getByText("300.00 Dr")).toBeInTheDocument();
    expect(within(table).getByText("10/03/2026")).toBeInTheDocument();
    expect(within(table).getByText("Totals")).toBeInTheDocument();
    expect(within(table).getAllByText("200.00")).toHaveLength(2);
    expect(within(table).getAllByText("100.00 Dr")).toHaveLength(2);

    // Only customers are offered; choosing one narrows the ledger and its print.
    const pick = screen.getByLabelText("Show");
    expect(within(pick).queryByText(/Beans Ltd/)).toBeNull();
    fireEvent.change(pick, { target: { value: "c1" } });
    const print = screen.getByRole("link", { name: "Print (PDF)" });
    expect(print.getAttribute("href")).toMatch(
      /\/ledgers\/customer\/export\?date_from=\d{4}-01-01&date_to=.*&subject_id=c1&lang=en&format=pdf$/,
    );
    expect(screen.getByRole("link", { name: "Excel" })).toHaveAttribute(
      "href",
      expect.stringContaining("format=xlsx"),
    );

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });

  it("shows one posting only, until a period is asked for", async () => {
    show("/w/ws/e/e1/ledgers?kind=bank&posting=b-1&no=7");
    expect(
      await screen.findByText("Only the entries of posted journal 7."),
    ).toBeInTheDocument();
    await screen.findByRole("table", { name: "Customer ledger" });
    expect(urls.some((u) => u.includes("/ledgers/bank?posting=b-1"))).toBe(
      true,
    );
    expect(
      screen.getByRole("link", { name: "Print (PDF)" }).getAttribute("href"),
    ).toContain("posting=b-1");
    fireEvent.click(
      screen.getByRole("button", { name: "Show a period instead" }),
    );
    expect(
      screen.queryByText("Only the entries of posted journal 7."),
    ).toBeNull();
    expect(
      screen.getByRole("tab", { name: "Bank account ledger", selected: true }),
    ).toBeInTheDocument();
  });

  it("shows the employee ledger from payroll, by period only (#299)", async () => {
    show("/w/ws/e/e1/ledgers?kind=bank&posting=b-1&no=7");
    await screen.findByRole("table", { name: "Customer ledger" });
    expect(screen.queryByRole("tab", { name: "Employee ledger" })).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "Show a period instead" }),
    );
    fireEvent.click(screen.getByRole("tab", { name: "Employee ledger" }));
    await screen.findByRole("table", { name: "Customer ledger" });
    expect(urls.some((u) => u.includes("/payroll/ledger?date_from="))).toBe(
      true,
    );
    const pick = screen.getByLabelText("Show");
    await within(pick).findByText("E01 · Eleni Demo");
    fireEvent.change(pick, { target: { value: "m1" } });
    expect(
      screen.getByRole("link", { name: "Print (PDF)" }).getAttribute("href"),
    ).toMatch(
      /\/payroll\/ledger\/export\?date_from=.*&subject_id=m1&lang=en&format=pdf$/,
    );
  });
});
