// Pay runs (#298): a month previewed with the entry it prepares, prepared as a draft, and, once
// posted, paid once per kind from a bank account.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router";
import { I18nProvider } from "./i18n/I18n";
import { PayrollPage } from "./pages/Payroll";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const totals = {
  gross: "3000.00",
  employee_contributions: "343.50",
  employer_contributions: "702.00",
  paye: "164.63",
  net: "2491.87",
  cost: "3702.00",
  by_code: [
    { code: "SI", employee: "264.00", employer: "264.00", total: "528.00" },
    { code: "GHS", employee: "79.50", employer: "438.00", total: "517.50" },
    { code: "PF", employee: "150.00", employer: "180.00", total: "330.00" },
  ],
};

const line = {
  employee_id: "e1",
  employee_code: "E01",
  employee_name: "Eleni Demo",
  salary: "3000.00",
  overtime: "0.00",
  bonus: "0.00",
  thirteenth: "0.00",
  gross: "3000.00",
  contributions: [],
  employee_contributions: "343.50",
  employer_contributions: "702.00",
  taxable: "2656.50",
  paye: "164.63",
  net: "2491.87",
  cost: "3702.00",
  assumed_months: [],
  days: null as number | null,
  month_days: 31,
  net_paid: false,
};

const preview = {
  month: "2026-01-01",
  pay_date: "2026-01-31",
  lines: [line],
  totals,
  postings: [
    {
      account_code: "6000",
      account_name: "Salaries and wages",
      debit: "3000.00",
      credit: "0.00",
      memo: "Gross pay 01/2026",
      reference: "",
    },
    {
      account_code: "2140",
      account_name: "Payroll liabilities",
      debit: "0.00",
      credit: "2491.87",
      memo: "Net pay 01/2026",
      reference: "PAYROLL-NET",
    },
  ],
  rules: { id: "CY:PAY:2026", verified: false, review_note: "Pending." },
};

const run = {
  id: "r1",
  month: "2026-01-01",
  pay_date: "2026-01-31",
  rules_id: "CY:PAY:2026",
  rules_verified: false,
  entry_id: "j1",
  entry_status: "POSTED",
  entry_ref: "GJ-7",
  live: true,
  employees: 1,
  totals,
  lines: [line],
  payments: [] as unknown[],
};

let bodies: Record<string, unknown> = {};

function show(runs: unknown[] = [run]) {
  bodies = {};
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const body: unknown = init?.body ? JSON.parse(init.body as string) : null;
      if (url.includes("/payslip-emails") && init?.method === "POST") {
        bodies.email = body;
        return Promise.resolve(respond([]));
      }
      if (url.includes("/payslip-emails"))
        return Promise.resolve(
          respond([
            {
              employee_id: "e1",
              employee_code: "E01",
              employee_name: "Eleni Demo",
              email: "eleni@example.test",
              last: null,
            },
            {
              employee_id: "e2",
              employee_code: "E02",
              employee_name: "Nikos Demo",
              email: "",
              last: null,
            },
          ]),
        );
      if (url.includes("/payroll/runs/preview")) {
        bodies.preview = body;
        return Promise.resolve(respond(preview));
      }
      if (url.includes("/payments")) {
        bodies.payment = body;
        return Promise.resolve(respond(run, 201));
      }
      if (url.includes("/payroll/runs") && init?.method === "POST") {
        bodies.prepare = body;
        return Promise.resolve(respond({ ...run, entry_status: "DRAFT" }, 201));
      }
      if (url.includes("/payroll/runs"))
        return Promise.resolve(respond(bodies.prepare ? [run] : runs));
      if (url.includes("/bank-accounts"))
        return Promise.resolve(
          respond([{ id: "b1", name: "Current account", status: "ACTIVE" }]),
        );
      if (url.includes("/payroll/figures"))
        return Promise.resolve(
          respond({
            entity_name: "Olive Coast",
            title: "Payroll return figures",
            scope: "CY:PAY:2026",
            date_from: "2026-01-01",
            date_to: "2026-01-31",
            columns: [
              { header: "No.", kind: "text" },
              { header: "SI employee", kind: "amount" },
            ],
            sections: [
              {
                title: "Pay run 01/2026",
                note: "Shown, never submitted.",
                blocks: [
                  {
                    heading: "Employees",
                    opening: null,
                    closing: null,
                    rows: [["E01", "264.00"]],
                    totals: { "1": "264.00" },
                  },
                ],
              },
            ],
          }),
        );
      if (url.includes("/payroll/annual"))
        return Promise.resolve(
          respond({
            entity_name: "Olive Coast",
            title: "Payroll annual figures",
            scope: "",
            date_from: "2026-01-01",
            date_to: "2026-12-31",
            columns: [
              { header: "No.", kind: "text" },
              { header: "Months", kind: "text" },
              { header: "Gross", kind: "amount" },
            ],
            sections: [
              {
                title: "Employees, year 2026",
                note: "Totals of the year, never submitted.",
                blocks: [
                  {
                    heading: "Employees",
                    opening: null,
                    closing: null,
                    rows: [["E01", "12", "36000.00"]],
                    totals: { "2": "36000.00" },
                  },
                ],
              },
            ],
          }),
        );
      if (url.includes("/payroll/rules"))
        return Promise.resolve(respond({ verified: true }));
      return Promise.resolve(respond([]));
    }),
  );
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nProvider locale="en">
        <MemoryRouter initialEntries={["/w/ws/e/e1/payroll"]}>
          <Routes>
            <Route
              path="/w/:slug/e/:entityId/payroll"
              element={<PayrollPage />}
            />
          </Routes>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>,
  );
}

describe("Pay runs (#298)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("previews a month with its entry and prepares it", async () => {
    show([]);
    fireEvent.click(await screen.findByRole("tab", { name: "Pay runs" }));
    expect(await screen.findByText("No pay runs yet.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "New pay run" }));
    fireEvent.change(screen.getByLabelText("Month"), {
      target: { value: "2026-01" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByTestId("run-net")).toHaveTextContent("2,491.87");
    expect(bodies.preview).toEqual({ month: "2026-01-01", pay_date: null });
    const entry = screen.getByRole("table", {
      name: "The journal entry it prepares",
    });
    expect(within(entry).getByText("Net pay 01/2026")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Bonus E01"), {
      target: { value: "500" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Prepare the draft entry" }),
    );
    await screen.findByRole("heading", { name: "Pay run 2026-01" });
    expect(bodies.prepare).toEqual({
      month: "2026-01-01",
      pay_date: null,
      lines: [
        {
          employee_id: "e1",
          salary: "3000.00",
          overtime: "0.00",
          bonus: "500",
          thirteenth: "0.00",
        },
      ],
    });
  });

  it("pays a posted run from a bank account", async () => {
    const { container } = show();
    fireEvent.click(await screen.findByRole("tab", { name: "Pay runs" }));
    fireEvent.click(await screen.findByRole("button", { name: "2026-01" }));
    const view = screen.getByRole("region", { name: "Pay run 2026-01" });
    expect(within(view).getByRole("link", { name: "GJ-7" })).toHaveAttribute(
      "href",
      "/w/ws/e/e1/entries/j1",
    );
    expect(
      within(view).getByRole("link", { name: "Payslips (PDF)" }),
    ).toHaveAttribute(
      "href",
      "/api/w/ws/entities/e1/payroll/runs/r1/payslips?lang=en",
    );
    expect(
      within(view).getByRole("link", { name: "Payslip E01" }),
    ).toHaveAttribute(
      "href",
      "/api/w/ws/entities/e1/payroll/runs/r1/payslips?lang=en&employee_id=e1",
    );
    // The provident fund is paid on its own; contributions leave it out (#305).
    expect(
      within(screen.getByRole("group", { name: "Contributions" })).getByText(
        "1,045.50",
      ),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("group", { name: "Provident fund" })).getByText(
        "330.00",
      ),
    ).toBeInTheDocument();
    const net = screen.getByRole("group", { name: "Net pay" });
    await within(net).findByRole("option", { name: "Current account" });
    fireEvent.click(
      within(net).getByRole("button", { name: "Prepare the payment" }),
    );
    await vi.waitFor(() =>
      expect(bodies.payment).toEqual({
        kind: "NET",
        bank_account_id: "b1",
        paid_on: "2026-01-31",
        employee_id: null,
      }),
    );
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });

  it("shows the monthly return figures, never submitted (#299)", async () => {
    show();
    fireEvent.click(
      await screen.findByRole("tab", { name: "Monthly figures" }),
    );
    expect(
      screen.getByText(
        /they are shown and exported only; nothing is submitted/i,
      ),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Month"), {
      target: { value: "2026-01" },
    });
    expect(
      await screen.findByText("Shown, never submitted."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("264.00").length).toBeGreaterThan(0);
    expect(
      screen.getByRole("link", { name: "Print (PDF)" }).getAttribute("href"),
    ).toBe(
      "/api/w/ws/entities/e1/payroll/figures/export?month=2026-01-01&lang=en&format=pdf",
    );
  });

  it("shows the year end figures and the certificates (#303)", async () => {
    show();
    fireEvent.click(await screen.findByRole("tab", { name: "Year end" }));
    expect(
      screen.getByText(/they are not the official forms/i),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Year"), {
      target: { value: "2026" },
    });
    expect(
      await screen.findByText("Totals of the year, never submitted."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("36,000.00").length).toBeGreaterThan(0);
    expect(
      screen.getByRole("link", { name: "Print (PDF)" }).getAttribute("href"),
    ).toBe(
      "/api/w/ws/entities/e1/payroll/annual/export?year=2026&lang=en&format=pdf",
    );
    expect(
      screen
        .getByRole("link", { name: "Certificates (PDF)" })
        .getAttribute("href"),
    ).toBe("/api/w/ws/entities/e1/payroll/certificates?year=2026&lang=en");
    expect(
      screen.getByRole("combobox", { name: "Certificate of" }),
    ).toHaveValue("");
  });

  it("pays one employee's net pay alone and shows part months (#304)", async () => {
    const leaver = {
      ...line,
      employee_id: "e4",
      employee_code: "E04",
      employee_name: "Petros Demo",
      salary: "1000.00",
      net: "885.50",
      days: 10,
      month_days: 31,
    };
    show(
      [
        {
          ...run,
          employees: 2,
          lines: [line, leaver],
          payments: [
            {
              id: "p1",
              kind: "NET",
              bank_account_id: "b1",
              paid_on: "2026-01-10",
              amount: "885.50",
              entry_id: "j9",
              entry_status: "POSTED",
              entry_ref: "GJ-9",
              live: true,
              employee_id: "e4",
              covers: ["e4"],
            },
          ],
        },
      ].map((r) => ({
        ...r,
        lines: r.lines.map((ln) => ({
          ...ln,
          net_paid: ln.employee_id === "e4",
        })),
      })),
    );
    fireEvent.click(await screen.findByRole("tab", { name: "Pay runs" }));
    fireEvent.click(await screen.findByRole("button", { name: "2026-01" }));
    expect(screen.getByText(/10 of 31 days/)).toBeInTheDocument();
    const net = screen.getByRole("group", { name: "Net pay" });
    // Petros's separate payment is listed; the rest is Eleni's, still to pay.
    expect(within(net).getByRole("link", { name: "GJ-9" })).toBeInTheDocument();
    expect(within(net).getByText(/E04 · 885.50/)).toBeInTheDocument();
    // Its SEPA file, to upload to the bank (#306).
    expect(
      within(net).getByRole("link", { name: "SEPA file E04" }),
    ).toHaveAttribute(
      "href",
      "/api/w/ws/entities/e1/payroll/runs/r1/payments/p1/sepa",
    );
    const whose = within(net).getByRole("combobox", { name: "Whose" });
    expect(
      within(whose)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Everyone not yet paid", "E01 · Eleni Demo"]);
    expect(within(net).getByText("2,491.87")).toBeInTheDocument();
    fireEvent.change(whose, { target: { value: "e1" } });
    await within(net).findByRole("option", { name: "Current account" });
    fireEvent.click(
      within(net).getByRole("button", { name: "Prepare the payment" }),
    );
    await vi.waitFor(() =>
      expect(bodies.payment).toEqual({
        kind: "NET",
        bank_account_id: "b1",
        paid_on: "2026-01-31",
        employee_id: "e1",
      }),
    );
  });

  it("e-mails payslips only after the send is confirmed (#306)", async () => {
    const { container } = show();
    fireEvent.click(await screen.findByRole("tab", { name: "Pay runs" }));
    fireEvent.click(await screen.findByRole("button", { name: "2026-01" }));
    const box = await screen.findByRole("region", { name: "E-mail payslips" });
    const eleni = await within(box).findByRole("checkbox", {
      name: "E01 Eleni Demo",
    });
    expect(
      within(box).getByRole("checkbox", { name: "E02 Nikos Demo" }),
    ).toBeDisabled();
    expect(within(box).getByText("no e-mail address")).toBeInTheDocument();
    fireEvent.click(eleni);
    fireEvent.click(
      within(box).getByRole("button", { name: "E-mail 1 payslips…" }),
    );
    const confirm = within(box).getByRole("alertdialog");
    expect(
      within(confirm).getByText("E01 · Eleni Demo: eleni@example.test"),
    ).toBeInTheDocument();
    expect(bodies.email).toBeUndefined(); // nothing sent before confirming
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
    fireEvent.click(within(confirm).getByRole("button", { name: "Send now" }));
    await vi.waitFor(() =>
      expect(bodies.email).toEqual({
        employee_ids: ["e1"],
        lang: "en",
        confirm: true,
      }),
    );
  });
});
