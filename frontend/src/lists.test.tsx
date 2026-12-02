// List pages (#278): search, filters that ask the server, a details pane for the chosen row,
// arrow keys to move and Enter to open.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes, useParams } from "react-router";
import { searchRows } from "./components/ListView";
import { I18nProvider } from "./i18n/I18n";
import { EntriesPage } from "./pages/Entries";

const entry = (id: string, no: number, description: string, debit: string) => ({
  id,
  status: "POSTED",
  entry_type: "STANDARD",
  journal: "PJ",
  entry_no: no,
  posting_seq: no,
  accounting_date: `2026-03-0${no}`,
  document_date: null,
  use_adjustment_period: false,
  description,
  currency: "EUR",
  period_id: null,
  reverses_entry_id: null,
  reversed_by_entry_id: null,
  related_entry_id: null,
  correction_reason: "",
  prepared_by_id: "u1",
  approved_by_id: "u1",
  posted_by_id: "u1",
  rejection_reason: "",
  unlock_request_id: null,
  content_hash: "",
  total_debit: debit,
  total_credit: debit,
  lines: [
    { line_no: 1, account_id: "a", account_code: "6100", debit, credit: "0.00",
      memo: "", dimensions: [], counterparty_id: null, counterparty_code: null,
      reference: "", due_date: null, vat_code_id: null, vat_code: null,
      tax_point: null, vat_recovery_percent: null, vat_blocked: null },
    { line_no: 2, account_id: "b", account_code: "1300", debit: "0.00",
      credit: debit, memo: "", dimensions: [], counterparty_id: null,
      counterparty_code: null, reference: "", due_date: null, vat_code_id: null,
      vat_code: null, tax_point: null, vat_recovery_percent: null,
      vat_blocked: null },
  ],
}); // prettier-ignore

function Opened() {
  const { entryId } = useParams();
  return <p data-testid="opened">{entryId}</p>;
}

describe("List pages (#278)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("searches every word in any order", () => {
    const rows = ["Rent March", "Coffee beans", "Rent April"];
    expect(searchRows(rows, (r) => r, "rent")).toHaveLength(2);
    expect(searchRows(rows, (r) => r, "april RENT")).toEqual(["Rent April"]);
    expect(searchRows(rows, (r) => r, "")).toHaveLength(3);
  });

  it("filters, shows the chosen entry's lines, moves with the arrows and opens with Enter", async () => {
    const asked: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        asked.push(url);
        const body = url.includes("/journals")
          ? [{ code: "PJ", name: "Purchases", standard: true, lines: 0 }]
          : url.includes("/journal-entries")
            ? [
                entry("e1", 1, "Rent March", "1500.00"),
                entry("e2", 2, "Coffee beans", "980.00"),
                entry("e3", 3, "Rent April", "1500.00"),
              ]
            : [];
        return Promise.resolve(
          new Response(JSON.stringify(body), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="en">
          <MemoryRouter initialEntries={["/w/ws/e/e1/entries"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/entries"
                element={<EntriesPage />}
              />
              <Route
                path="/w/:slug/e/:entityId/entries/:entryId"
                element={<Opened />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    const table = await screen.findByRole("table", { name: "Journal entries" });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    const details = screen.getByRole("complementary", { name: "Details" });
    expect(within(details).getByRole("heading")).toHaveTextContent("PJ-1");
    expect(within(details).getByText("6100")).toBeInTheDocument();

    fireEvent.change(
      screen.getByRole("searchbox", { name: "Search the list" }),
      {
        target: { value: "rent" },
      },
    );
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(screen.getByText("2 of 3")).toBeInTheDocument();

    const first = within(table).getAllByRole("row")[1] as HTMLElement;
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowDown" });
    expect(within(details).getByRole("heading")).toHaveTextContent("PJ-3");

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    const filters = screen.getByRole("complementary", { name: "Filters" });
    fireEvent.change(within(filters).getByLabelText("Status"), {
      target: { value: "POSTED" },
    });
    await waitFor(() =>
      expect(asked.at(-1)).toContain("/journal-entries?status=POSTED"),
    );
    expect(
      screen.getByRole("button", { name: "Filters (1)" }),
    ).toBeInTheDocument();

    const reloaded = await screen.findByRole("table", {
      name: "Journal entries",
    });
    const third = within(reloaded)
      .getAllByRole("row")
      .find((r) => r.textContent.includes("PJ-3")) as HTMLElement;
    fireEvent.keyDown(third, { key: "Enter" });
    expect(screen.getByTestId("opened")).toHaveTextContent("e3");
  });
});
