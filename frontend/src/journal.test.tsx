// The general journal (#263): one line is one entry; the amount or the net is typed and the
// other figures follow from the VAT code (Decimal, half up); accounts are chosen by typing; the
// lines are kept and then sent for approval together.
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
import { split } from "./api/journal";
import { I18nProvider } from "./i18n/I18n";
import {
  cleanAmount,
  isBlank,
  isComplete,
  JournalPage,
  linesToKeep,
  nextDocument,
} from "./pages/Journal";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const s19 = {
  id: "CY:S19:open",
  code: "S19",
  name: "Standard rate",
  name_el: "",
  treatment: "STANDARD",
  category: "DOMESTIC",
  rate: "0.1900",
  valid_from: null,
  valid_to: null,
  verified: false,
  verification_note: "",
  review_status: "OWNER_CHECKED",
};
const reverse = {
  ...s19,
  id: "CY:RCEU19:open",
  code: "RCEU19",
  treatment: "REVERSE_CHARGE",
};
const account = (id: string, code: string, name: string, extra = {}) => ({
  id,
  code,
  name,
  name_el: "",
  type: "EXPENSE",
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
  account("fees", "6200", "Professional fees"),
  account("bank", "1300", "Bank - current account", { type: "ASSET" }),
  account("ar", "1200", "Trade receivables", { control_type: "RECEIVABLE" }),
  account("vin", "1220", "VAT receivable", { vat_role: "INPUT" }),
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
    name: "Green Coffee Traders",
    kind: "SUPPLIER",
    status: "ACTIVE",
  },
];

describe("General journal figures", () => {
  it("works out net and VAT from the amount, or VAT and amount from the net", () => {
    expect(split("119", "AMOUNT", "0.19")).toEqual({
      amount: "119.00",
      net: "100.00",
      vat: "19.00",
    });
    expect(split("100", "NET", "0.19")).toEqual({
      amount: "119.00",
      net: "100.00",
      vat: "19.00",
    });
    expect(split("10", "AMOUNT", "0.19")).toEqual({
      amount: "10.00",
      net: "8.40",
      vat: "1.60",
    });
    expect(split("-119", "AMOUNT", "0.19")).toEqual({
      amount: "-119.00",
      net: "-100.00",
      vat: "-19.00",
    });
    expect(split("50", "AMOUNT", null)).toEqual({
      amount: "50.00",
      net: "50.00",
      vat: "0.00",
    });
    expect(split("abc", "AMOUNT", "0.19")).toBeNull();
  });

  it("reads amounts as people type them and counts document numbers up", () => {
    expect(cleanAmount(" 1 234,50 ")).toBe("1234.50");
    expect(cleanAmount("1,234.50")).toBe("1234.50");
    expect(cleanAmount("-12,5")).toBe("-12.5");
    expect(nextDocument("J261201-09")).toBe("J261201-10");
    expect(nextDocument("INV-0099")).toBe("INV-0100");
    expect(nextDocument("ABC")).toBe("ABC");
  });
});

describe("The next line (#285)", () => {
  const line = {
    accounting_date: "2026-12-01",
    document_no: "J-01",
    description: "",
    account_kind: "ACCOUNT" as const,
    account_ref: "a",
    balancing_kind: "ACCOUNT" as const,
    balancing_ref: "b",
    vat_code_id: "",
    typed: "AMOUNT" as const,
    value: "119",
    external_document_no: "",
  };
  const empty = {
    ...line,
    account_kind: "" as const,
    account_ref: null,
    balancing_kind: "" as const,
    balancing_ref: null,
    value: null,
  };
  it("knows a complete line, an empty one, and leaves empty lines at the end out", () => {
    expect(isComplete(line)).toBe(true);
    expect(isComplete({ ...line, value: "0" })).toBe(false);
    expect(isComplete({ ...line, value: "12,5" })).toBe(true);
    expect(isComplete({ ...line, balancing_ref: null })).toBe(false);
    expect(isBlank(empty)).toBe(true);
    expect(isBlank({ ...empty, description: "Rent" })).toBe(false);
    expect(linesToKeep([line, empty, empty])).toEqual([line]);
    expect(linesToKeep([empty, line])).toEqual([empty, line]);
  });
});

describe("General journal", () => {
  it("shows the figures as you type and sends the lines for approval", async () => {
    const calls: { method: string; url: string; body: unknown }[] = [];
    let kept: unknown[] = [];
    document.cookie = "__Host-fcp_csrftoken=test";
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init: RequestInit) => {
        const method = init.method ?? "GET";
        if (method !== "GET") {
          const body: unknown = init.body
            ? JSON.parse(init.body as string)
            : null;
          calls.push({ method, url, body });
          if (url.endsWith("/journals")) {
            return Promise.resolve(
              respond(
                { code: "CASH", name: "Petty cash", standard: false, lines: 0 },
                201,
              ),
            );
          }
          if (url.includes("/journal/send")) {
            return Promise.resolve(
              respond({
                entries: [
                  {
                    id: "e1",
                    accounting_date: "2026-12-01",
                    description: "J-1",
                    amount: "119.00",
                  },
                ],
              }),
            );
          }
          kept = (body as { lines: unknown[] }).lines.map((l, i) => ({
            ...(l as object),
            id: `l${i}`,
            amount: "119.00",
            net: "100.00",
            vat: "19.00",
          }));
          return Promise.resolve(
            respond({
              lines: kept,
              total_amount: "119.00",
              total_net: "100.00",
              total_vat: "19.00",
            }),
          );
        }
        if (url.includes("/journals"))
          return Promise.resolve(
            respond([
              { code: "PJ", name: "Purchases", standard: true, lines: 0 },
              { code: "SJ", name: "Sales", standard: true, lines: 0 },
              { code: "BJ", name: "Bank", standard: true, lines: 0 },
              { code: "GJ", name: "General journal", standard: true, lines: 0 },
            ]),
          );
        if (url.includes("/journal"))
          return Promise.resolve(
            respond({
              lines: [],
              total_amount: "0.00",
              total_net: "0.00",
              total_vat: "0.00",
            }),
          );
        if (url.includes("/vat-codes"))
          return Promise.resolve(respond([s19, reverse]));
        if (url.includes("/bank-accounts"))
          return Promise.resolve(
            respond([
              {
                id: "b1",
                name: "Main account",
                iban: "",
                currency: "EUR",
                ledger_account_id: "bank",
                status: "ACTIVE",
                csv_mapping: null,
                last_reconciled: null,
              },
            ]),
          );
        if (url.includes("/entry-suggestions"))
          return Promise.resolve(
            respond(
              url.includes("field=memo")
                ? [{ value: "Tax advice", uses: 3, last_used: "2026-11-30" }]
                : [],
            ),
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
          <MemoryRouter initialEntries={["/w/ws/e/e1/journal"]}>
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
    const accountBox = await screen.findByRole("combobox", {
      name: "Account no. 1",
    });
    expect(
      screen.getAllByRole("columnheader").map((h) => h.textContent),
    ).toEqual([
      "Posting date",
      "Document no.",
      "External document no.",
      "Account type",
      "Account no.",
      "Description",
      "VAT code",
      "Amount",
      "VAT base amount",
      "VAT amount",
      "Bal. account type",
      "Bal. account no.",
      "Remove",
    ]);

    // The first line's types are chosen by hand; the number list then holds only that type.
    // Control and VAT accounts are not offered (choose the customer or a VAT code instead).
    expect(screen.getByLabelText("Account type 1")).toHaveValue("");
    fireEvent.change(screen.getByLabelText("Account type 1"), {
      target: { value: "ACCOUNT" },
    });
    fireEvent.focus(accountBox);
    await waitFor(() =>
      expect(
        within(screen.getByRole("listbox")).getAllByRole("option"),
      ).toHaveLength(2),
    );
    expect(
      within(screen.getByRole("listbox"))
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["6200 · Professional fees", "1300 · Bank - current account"]);
    fireEvent.change(accountBox, { target: { value: "prof" } });
    expect(
      within(screen.getByRole("listbox"))
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["6200 · Professional fees"]);
    fireEvent.change(accountBox, { target: { value: "6200" } });
    fireEvent.blur(accountBox);
    // The number in the box, the name under it (#291).
    expect(accountBox).toHaveValue("6200");
    expect(screen.getByText("Professional fees")).toHaveClass("picker-name");
    // Bank lists only the bank accounts of the Bank screen; typing the number chooses it.
    fireEvent.change(screen.getByLabelText("Bal. account type 1"), {
      target: { value: "BANK" },
    });
    const balancing = screen.getByRole("combobox", {
      name: "Bal. account no. 1",
    });
    fireEvent.focus(balancing);
    await waitFor(() =>
      expect(
        within(screen.getByRole("listbox"))
          .getAllByRole("option")
          .map((o) => o.textContent),
      ).toEqual(["1300 · Main account"]),
    );
    fireEvent.change(balancing, { target: { value: "1300" } });
    fireEvent.blur(balancing);
    expect(balancing).toHaveValue("1300");
    expect(screen.getByText("Main account")).toHaveClass("picker-name");

    // The description suggests what was written before; a click picks it.
    const description = screen.getByRole("combobox", { name: "Description 1" });
    fireEvent.change(description, { target: { value: "tax" } });
    fireEvent.mouseDown(
      await screen.findByRole("option", { name: /Tax advice/ }),
    );
    expect(description).toHaveValue("Tax advice");
    fireEvent.change(screen.getByLabelText("External document no. 1"), {
      target: { value: "TA-2026-11" },
    });

    // The VAT picker leaves out codes that one line cannot express.
    const vat = screen.getByRole("combobox", { name: "VAT 1" });
    fireEvent.focus(vat);
    expect(
      screen.getAllByRole("option").map((o) => o.textContent),
    ).not.toContain(expect.stringContaining("RCEU19"));
    fireEvent.change(vat, { target: { value: "S19" } });
    fireEvent.blur(vat);

    // Type the amount: net and VAT follow. Then type the net: VAT and amount follow.
    fireEvent.change(screen.getByLabelText("Amount 1"), {
      target: { value: "119" },
    });
    expect(screen.getByLabelText("VAT base amount 1")).toHaveValue("100.00");
    expect(screen.getByTestId("vat-1")).toHaveTextContent("19.00");
    fireEvent.change(screen.getByLabelText("VAT base amount 1"), {
      target: { value: "200" },
    });
    expect(screen.getByLabelText("Amount 1")).toHaveValue("238.00");
    expect(screen.getByTestId("total-vat")).toHaveTextContent("38.00");
    fireEvent.change(screen.getByLabelText("Amount 1"), {
      target: { value: "119" },
    });
    expect(screen.getByText("Unsaved changes.")).toBeInTheDocument();
    // The line is complete, so the next empty one is there already (#285).
    expect(
      screen.getByLabelText<HTMLInputElement>("Document no. 2").value,
    ).toMatch(/-02$/);
    // The new line takes the types of the line above, never the numbers.
    expect(screen.getByLabelText("Account type 2")).toHaveValue("ACCOUNT");
    expect(screen.getByLabelText("Bal. account type 2")).toHaveValue("BANK");
    expect(screen.getByRole("combobox", { name: "Account no. 2" })).toHaveValue(
      "",
    );
    expect(screen.getByText("Totals (1 lines)")).toBeInTheDocument();

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Send for approval" }));
    await screen.findByText("1 entries sent for approval.");
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      "PUT /api/w/ws/entities/e1/journal?journal=PJ",
      "POST /api/w/ws/entities/e1/journal/send?journal=PJ",
    ]);
    expect((calls[0]?.body as { lines: unknown[] }).lines).toHaveLength(1);
    expect((calls[0]?.body as { lines: unknown[] }).lines[0]).toMatchObject({
      account_kind: "ACCOUNT",
      account_ref: "fees",
      balancing_kind: "BANK",
      balancing_ref: "b1",
      description: "Tax advice",
      external_document_no: "TA-2026-11",
      vat_code_id: "CY:S19:open",
      typed: "AMOUNT",
      value: "119",
    });
    expect(
      screen.getByRole("link", { name: "Open approvals" }),
    ).toHaveAttribute("href", "/w/ws/e/e1/approvals");
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: "Account no. 1" }),
      ).toHaveValue(""),
    );
    expect(
      screen.getByRole("link", { name: "See this journal's entries" }),
    ).toHaveAttribute("href", "/w/ws/e/e1/entries?journal=PJ");

    // Another tab has its own lines; typing there marks only that tab as unsaved.
    expect(screen.getByRole("tab", { name: "Purchases" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.click(screen.getByRole("tab", { name: "Bank" }));
    expect(screen.getByRole("tab", { name: "Bank" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    const bankPanel = await screen.findByRole("tabpanel", { name: "Bank" });
    const bankDoc = await within(bankPanel).findByLabelText("Document no. 1");
    fireEvent.change(bankDoc, { target: { value: "B-1" } });
    expect(
      screen.getByRole("tab", { name: /Bank.*unsaved changes/ }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Purchases" }));
    fireEvent.click(screen.getByRole("tab", { name: /Bank/ }));
    expect(
      within(screen.getByRole("tabpanel")).getByLabelText("Document no. 1"),
    ).toHaveValue("B-1");

    // A journal added by hand.
    fireEvent.click(screen.getByRole("button", { name: "+ New journal" }));
    const form = screen.getByRole("form", { name: "New journal" });
    fireEvent.change(within(form).getByLabelText("Code"), {
      target: { value: "cash" },
    });
    fireEvent.change(within(form).getByLabelText("Name"), {
      target: { value: "Petty cash" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add journal" }));
    await waitFor(() =>
      expect(calls.at(-1)).toMatchObject({
        method: "POST",
        url: "/api/w/ws/entities/e1/journals",
        body: { code: "CASH", name: "Petty cash" },
      }),
    );
  });
});
