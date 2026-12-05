// Posted journals (#289): one row per batch sent, opened to its entries with the accounts
// debited and credited, who prepared and approved each, and the edits made.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router";
import { I18nProvider } from "./i18n/I18n";
import type { JournalEntry } from "./api/types";
import { JournalPage } from "./pages/Journal";
import { statusText } from "./components/PostedJournals";

function respond(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

const row = {
  key: "b-1",
  no: 7,
  created_at: "2026-03-10T09:15:00Z",
  user: "Maria",
  journal: "GJ",
  journal_name: "General journal",
  entries: 4,
  posted: 3,
  waiting: 1,
  sent_back: 0,
  source_code: "GENJNL",
  first_entry: "GJ-1",
  last_entry: "GJ-3",
  first_entry_id: "e1",
  last_entry_id: "e3",
  total: "1470.00",
};

const line = (no: number, code: string, debit: string, credit: string) => ({
  line_no: no,
  account_id: `a-${code}`,
  account_code: code,
  debit,
  credit,
  memo: "",
  dimensions: [],
  counterparty_id: null,
  counterparty_code: null,
  reference: "",
  external_document_no: no === 1 ? "MGC-1" : "",
  due_date: null,
  vat_code_id: null,
  vat_code: null,
});

const rent = {
  id: "e1",
  status: "POSTED",
  entry_type: "STANDARD",
  journal: "GJ",
  entry_no: 1,
  ref: "GJ-1",
  accounting_date: "2026-03-10",
  description: "J-1 · Rent",
  source: "MANUAL",
  reversed_by_entry_id: "e3",
  prepared_by_name: "Maria",
  approved_by_name: "Nikos",
  approved_at: "2026-03-10T10:00:00Z",
  edit_of_id: null,
  lines: [line(1, "6100", "500.00", "0.00"), line(2, "1300", "0.00", "500.00")],
  edits: [
    {
      reversal_id: "e3",
      corrected_id: "e4",
      status: "SUBMITTED",
      made_at: "2026-03-12T08:00:00Z",
      made_by_name: "Maria",
      approved_by_name: "",
      approved_at: null,
      reversal_ref: "",
      corrected_ref: "",
    },
  ],
} as unknown as JournalEntry;

const fee = {
  ...rent,
  id: "e2",
  entry_no: 2,
  ref: "GJ-2",
  description: "J-2 · Fee",
  reversed_by_entry_id: null,
  edits: [],
} as unknown as JournalEntry;

function show(path: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (url.includes("/posted-journals/b-1"))
        return Promise.resolve(respond({ ...row, items: [rent, fee] }));
      if (url.includes("/posted-journals"))
        return Promise.resolve(respond([row]));
      if (url.includes("/journals"))
        return Promise.resolve(
          respond([
            { code: "GJ", name: "General journal", standard: true, lines: 0 },
          ]),
        );
      if (url.includes("/accounts"))
        return Promise.resolve(
          respond([
            { id: "a-6100", code: "6100", name: "Rent" },
            { id: "a-1300", code: "1300", name: "Bank" },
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
              path="/w/:slug/e/:entityId/journal"
              element={<JournalPage />}
            />
          </Routes>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>,
  );
}

describe("Posted journals (#289)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("says how many are posted and waiting", () => {
    const t = (k: string) =>
      ({
        "pjn.posted": "{n} posted",
        "pjn.waiting": "{n} waiting",
        "pjn.sentBack": "{n} sent back",
      })[k] ?? k;
    expect(statusText({ posted: 48, waiting: 2, sent_back: 0 }, t)).toBe(
      "48 posted, 2 waiting",
    );
    expect(statusText({ posted: 0, waiting: 0, sent_back: 2 }, t)).toBe(
      "2 sent back",
    );
  });

  it("lists what was sent and opens a row to its entries", async () => {
    const { container } = show("/w/ws/e/e1/journal?tab=posted");
    expect(
      await screen.findByRole("tab", {
        name: "Posted journals",
        selected: true,
      }),
    ).toBeInTheDocument();
    const list = await screen.findByRole("button", { name: "7" });
    const tr = list.closest("tr") as HTMLElement;
    expect(within(tr).getByText("Maria")).toBeInTheDocument();
    expect(within(tr).getByText("GENJNL")).toBeInTheDocument();
    expect(within(tr).getByRole("link", { name: "GJ-3" })).toHaveAttribute(
      "href",
      "/w/ws/e/e1/entries/e3",
    );
    expect(within(tr).getByText("GJ · General journal")).toBeInTheDocument();
    expect(within(tr).getByText("3 posted, 1 waiting")).toBeInTheDocument();
    expect(within(tr).getByText("1,470.00")).toBeInTheDocument();

    fireEvent.click(list);
    expect(
      await screen.findByRole("heading", { name: "Posted journal 7" }),
    ).toBeInTheDocument();
    // The ledgers of this posting only (#292).
    const ledgers = screen.getByRole("navigation", {
      name: "Ledgers of this posting",
    });
    expect(
      within(ledgers).getByRole("link", { name: "Bank account ledger" }),
    ).toHaveAttribute("href", "/w/ws/e/e1/ledgers?kind=bank&posting=b-1&no=7");
    expect(within(ledgers).getAllByRole("link")).toHaveLength(6);
    const first = screen.getByRole("article", { name: "GJ-1" });
    expect(await within(first).findByText(/6100 · Rent/)).toBeInTheDocument();
    expect(within(first).getByText("MGC-1")).toBeInTheDocument();
    expect(within(first).getByText(/Edited on 2026-03-12/)).toBeInTheDocument();
    expect(within(first).getByText(/Approved by: Nikos/)).toBeInTheDocument();
    expect(
      within(first).getByText(/Edit approved by: not yet approved/),
    ).toBeInTheDocument();
    // An entry already edited cannot be edited again; the other one can.
    expect(within(first).queryByRole("link", { name: "Edit" })).toBeNull();
    const second = screen.getByRole("article", { name: "GJ-2" });
    expect(within(second).getByRole("link", { name: "Edit" })).toHaveAttribute(
      "href",
      "/w/ws/e/e1/entries/e2?edit=1",
    );

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
