// Sales invoices (#267): line figures as you type (Decimal, half up), a draft saved and approved,
// an issued invoice with its PDF and credit note, and the company details.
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
import { lineFigures } from "./api/invoices";
import { I18nProvider } from "./i18n/I18n";
import { InvoicesPage } from "./pages/Invoices";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const code = (
  id: string,
  c: string,
  rate: string | null,
  treatment = "STANDARD",
) => ({
  id,
  code: c,
  name: `${c} rate`,
  name_el: "",
  treatment,
  category: "DOMESTIC",
  rate,
  valid_from: null,
  valid_to: null,
  verified: false,
  verification_note: "",
  review_status: "OWNER_CHECKED",
});
const account = (
  id: string,
  c: string,
  name: string,
  type: string,
  extra = {},
) => ({
  id,
  code: c,
  name,
  name_el: "",
  type,
  normal_side: "DEBIT",
  parent_id: null,
  is_postable: true,
  status: "ACTIVE",
  currency: "",
  control_type: "",
  vat_role: "",
  ...extra,
});
const accounts = [
  account("bank", "1300", "Bank", "ASSET"),
  account("ar", "1200", "Receivables", "ASSET", { control_type: "RECEIVABLE" }),
  account("sales", "4000", "Sales revenue", "INCOME"),
  account("svc", "4100", "Services revenue", "INCOME"),
  account("rent", "6100", "Rent", "EXPENSE"),
];
const parties = [
  {
    id: "c1",
    code: "C01",
    name: "Seafront Bay Hotel",
    kind: "CUSTOMER",
    status: "ACTIVE",
  },
  {
    id: "s1",
    code: "S01",
    name: "Coffee Traders",
    kind: "SUPPLIER",
    status: "ACTIVE",
  },
];

describe("Invoice figures", () => {
  it("works out net and VAT per line, half up", () => {
    const f = lineFigures("12", "18.50", "0.19");
    expect(f?.net.toFixed(2)).toBe("222.00");
    expect(f?.vat.toFixed(2)).toBe("42.18");
    expect(lineFigures("3", "3,33", "0.05")?.vat.toFixed(2)).toBe("0.50");
    expect(lineFigures("1", "10", null)?.vat.toFixed(2)).toBe("0.00");
    expect(lineFigures("x", "10", "0.19")).toBeNull();
  });
});

describe("Invoices page", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("prepares an invoice with live totals and approves it", async () => {
    const calls: { method: string; url: string; body: unknown }[] = [];
    let stored: Record<string, unknown> | null = null;
    document.cookie = "__Host-fcp_csrftoken=test";
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init: RequestInit) => {
        const method = init.method ?? "GET";
        if (method !== "GET") {
          const body: unknown =
            typeof init.body === "string" ? JSON.parse(init.body) : null;
          calls.push({ method, url, body });
          const base = {
            id: "i1",
            number: "",
            due_date: null,
            customer_name: "Seafront Bay Hotel",
            net: "222.00",
            vat: "42.18",
            gross: "264.18",
            entry_id: null,
            prepared_by: "Owner",
            approved_by: "",
            self_approved: false,
            rejection_reason: "",
            credit_note_number: "",
            credit_reason: "",
            credit_entry_id: null,
          };
          if (url.endsWith("/approve")) {
            stored = {
              ...stored,
              ...base,
              status: "ISSUED",
              number: "INV-2026-0001",
              entry_id: "e1",
              self_approved: true,
              due_date: "2026-04-09",
            };
          } else {
            stored = {
              ...(body as object),
              ...base,
              status: "DRAFT",
              lines: (body as { lines: object[] }).lines.map((l) => ({
                ...l,
                net: "222.00",
                vat: "42.18",
              })),
            };
          }
          return Promise.resolve(
            respond(stored, url.endsWith("/invoices") ? 201 : 200),
          );
        }
        if (url.includes("/invoices"))
          return Promise.resolve(respond(stored ? [stored] : []));
        if (url.includes("/vat-codes"))
          return Promise.resolve(
            respond([
              code("CY:S19:open", "S19", "0.1900"),
              code("CY:RCEU19:open", "RCEU19", "0.1900", "REVERSE_CHARGE"),
            ]),
          );
        if (url.includes("/accounts"))
          return Promise.resolve(respond(accounts));
        if (url.includes("/counterparties"))
          return Promise.resolve(respond(parties));
        if (url.includes("/vat-favourites"))
          return Promise.resolve(respond({ vat_code_ids: [] }));
        if (url.includes("/vat-usage"))
          return Promise.resolve(respond({ codes: [], accounts: [] }));
        return Promise.resolve(respond([]));
      }),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="en">
          <MemoryRouter initialEntries={["/w/ws/e/e1/invoices"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/invoices"
                element={<InvoicesPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("No invoices yet.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "New invoice" }));
    const customer = await screen.findByRole("combobox", { name: "Customer" });
    await waitFor(() => {
      fireEvent.focus(customer);
      expect(
        within(screen.getByRole("listbox"))
          .getAllByRole("option")
          .map((o) => o.textContent),
      ).toEqual(["C01 · Seafront Bay Hotel"]);
    });
    fireEvent.change(customer, { target: { value: "C01" } });
    fireEvent.blur(customer);
    fireEvent.change(screen.getByLabelText("Description 1"), {
      target: { value: "Roasted coffee 1 kg" },
    });
    fireEvent.change(screen.getByLabelText("Quantity 1"), {
      target: { value: "12" },
    });
    fireEvent.change(screen.getByLabelText("Unit price 1"), {
      target: { value: "18.50" },
    });
    await waitFor(() =>
      expect(screen.getByTestId("vat-1")).toHaveTextContent("42.18"),
    );
    expect(screen.getByTestId("net-1")).toHaveTextContent("222.00");
    expect(screen.getByTestId("inv-gross")).toHaveTextContent("264.18");
    const income = screen.getByRole("combobox", { name: "Income account 1" });
    expect(income).toHaveValue("4000 · Sales revenue");
    fireEvent.focus(income);
    expect(
      within(screen.getByRole("listbox"))
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["4000 · Sales revenue", "4100 · Services revenue"]);
    fireEvent.blur(income);

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Approve and issue" }));
    await screen.findByRole("heading", {
      name: "INV-2026-0001 · Seafront Bay Hotel",
    });
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      "POST /api/w/ws/entities/e1/invoices",
      "POST /api/w/ws/entities/e1/invoices/i1/approve",
    ]);
    expect(calls[0]?.body).toMatchObject({
      customer_id: "c1",
      payment: "CREDIT",
      cash_account_id: null,
      lines: [
        {
          description: "Roasted coffee 1 kg",
          quantity: "12",
          unit_price: "18.50",
          vat_code_id: "CY:S19:open",
          revenue_account_id: "sales",
        },
      ],
    });
    expect(screen.getByRole("link", { name: "Download PDF" })).toHaveAttribute(
      "href",
      "/api/w/ws/entities/e1/invoices/i1/pdf?lang=en",
    );
    expect(
      screen.getByRole("link", { name: "open the entry" }),
    ).toHaveAttribute("href", "/w/ws/e/e1/entries/e1");
    expect(
      screen.getByRole("form", { name: "Issue a credit note" }),
    ).toBeInTheDocument();
  });
});
