// Payroll (#297): the employees, a month's pay with each contribution, PAYE and net, and the
// notice that the rates are pending a professional's verification.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router";
import { I18nProvider } from "./i18n/I18n";
import { PayrollPage, percent } from "./pages/Payroll";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const rules = {
  id: "CY:PAY:2026",
  effective_from: "2026-01-01",
  effective_to: null,
  monthly_ceiling: "5742.00",
  annual_ceiling: "68904.00",
  ghs_annual_cap: "180000.00",
  contributions: [],
  bands: [],
  verified: false,
  review_status: "PENDING",
  review_note: "Pending verification.",
  verification_note: "From professional summaries.",
  sources: [
    {
      publisher: "KPMG Cyprus",
      title: "Ceiling 2026",
      url: "https://example.test/k",
      note: "",
    },
  ],
};

const eleni = {
  id: "e1",
  code: "E01",
  name: "Eleni Demo",
  started_on: "2025-06-01",
  left_on: null,
  monthly_salary: "3000.00",
  social_insurance_no: "",
  tax_id: "",
  thirteenth_salary: false,
  holiday_fund_exempt: false,
  provident_employee_rate: "0.05",
  provident_employer_rate: "0.06",
  benefits_in_kind: "500.00",
  iban: "CY17002001280000001200527600",
  email: "eleni@example.test",
};

const l = (
  code: string,
  payer: string,
  base: string,
  rate: string,
  amount: string,
) => ({
  code,
  payer,
  base,
  rate,
  amount,
});

const month = {
  employee_id: "e1",
  month: "2026-01-01",
  salary: "3000.00",
  overtime: "0.00",
  bonus: "0.00",
  thirteenth: "0.00",
  gross: "3000.00",
  lines: [
    l("SI", "EMPLOYEE", "3000.00", "0.088", "264.00"),
    l("SI", "EMPLOYER", "3000.00", "0.088", "264.00"),
    l("GHS", "EMPLOYEE", "3000.00", "0.0265", "79.50"),
    l("GHS", "EMPLOYER", "3000.00", "0.029", "87.00"),
    l("COHESION", "EMPLOYER", "3000.00", "0.02", "60.00"),
  ],
  employee_contributions: "343.50",
  employer_contributions: "411.00",
  taxable: "2656.50",
  annual_taxable_estimate: "31878.00",
  annual_tax_estimate: "1975.60",
  paye: "164.63",
  net: "2491.87",
  cost: "3411.00",
  rules,
  assumption: "",
  assumed_months: [],
  days: null,
  month_days: 31,
  benefits: "500.00",
  annual_deductions: "2000.00",
};

let posted: unknown = null;
let declared: unknown = null;

function show() {
  posted = null;
  declared = null;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/month?")) return Promise.resolve(respond(month));
      if (url.includes("/deductions") && init?.method === "PUT") {
        declared = JSON.parse(init.body as string);
        return Promise.resolve(
          respond({ year: 2026, items: [], total: "1000.00" }),
        );
      }
      if (url.includes("/deductions"))
        return Promise.resolve(
          respond({
            year: 2026,
            items: [{ kind: "RENT", amount: "2000.00", note: "" }],
            total: "2000.00",
          }),
        );
      if (url.includes("/payroll/employees") && init?.method === "POST") {
        posted = JSON.parse(init.body as string);
        return Promise.resolve(
          respond({ ...eleni, id: "e2", code: "E02" }, 201),
        );
      }
      if (url.includes("/payroll/employees"))
        return Promise.resolve(
          respond(
            posted ? [eleni, { ...eleni, id: "e2", code: "E02" }] : [eleni],
          ),
        );
      if (url.includes("/payroll/rules"))
        return Promise.resolve(respond(rules));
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

describe("Payroll (#297)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("writes rates as percentages", () => {
    expect(percent("0.088", "en")).toBe("8.8%");
    expect(percent("0.0265", "en")).toBe("2.65%");
  });

  it("lists employees and shows a month's pay with the pending notice", async () => {
    const { container } = show();
    expect(
      await screen.findByText(/pending verification by a professional/),
    ).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "E01" }));
    const table = await screen.findByRole("table", { name: "Pay breakdown" });
    const si = within(table)
      .getByText("Social insurance")
      .closest("tr") as HTMLElement;
    expect(within(si).getByText("8.8% / 8.8%")).toBeInTheDocument();
    expect(within(si).getAllByText("264.00")).toHaveLength(2);
    const paye = within(table)
      .getByText("Income tax (PAYE)")
      .closest("tr") as HTMLElement;
    expect(within(paye).getByText("164.63")).toBeInTheDocument();
    expect(screen.getByTestId("pay-net")).toHaveTextContent("2,491.87");
    expect(screen.getByTestId("pay-cost")).toHaveTextContent("3,411.00");
    expect(
      screen.getByText(/estimated at 31,878.00 and its tax at 1,975.60/),
    ).toBeInTheDocument();
    // Benefits in kind are shown, taxed but not paid; the year's deductions are used.
    expect(
      within(table).getByText("Benefits in kind (taxed, not paid in cash)"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Personal deductions of 2,000.00 come off/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ceiling 2026" })).toHaveAttribute(
      "href",
      "https://example.test/k",
    );
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });

  it("adds an employee", async () => {
    show();
    fireEvent.click(
      await screen.findByRole("button", { name: "Add employee" }),
    );
    const form = screen.getByRole("region", { name: "Add employee" });
    fireEvent.change(within(form).getByLabelText("No."), {
      target: { value: "E02" },
    });
    fireEvent.change(within(form).getByLabelText("Name"), {
      target: { value: "Nikos Demo" },
    });
    fireEvent.change(within(form).getByLabelText("Monthly salary"), {
      target: { value: "2500.00" },
    });
    fireEvent.click(within(form).getByLabelText("Paid a 13th salary"));
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    await screen.findByRole("heading", { name: /E02/ });
    expect(posted).toMatchObject({
      code: "E02",
      name: "Nikos Demo",
      monthly_salary: "2500.00",
      thirteenth_salary: true,
      left_on: null,
    });
  });

  it("declares the year's personal deductions (#305)", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "E01" }));
    const box = await screen.findByRole("region", {
      name: /Personal deductions 20/,
    });
    const rent = await within(box).findByLabelText("Rent Amount");
    expect(rent).toHaveValue("2000.00");
    fireEvent.change(within(box).getByLabelText("Children Amount"), {
      target: { value: "1000.00" },
    });
    fireEvent.change(rent, { target: { value: "" } });
    fireEvent.click(
      within(box).getByRole("button", { name: "Save deductions" }),
    );
    await vi.waitFor(() =>
      expect(declared).toEqual({
        items: [{ kind: "CHILDREN", amount: "1000.00", note: "" }],
      }),
    );
  });

  it("keeps the provident fund rates and benefits in kind", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "E01" }));
    fireEvent.click(await screen.findByRole("button", { name: "Correct" }));
    const form = screen.getByRole("region", { name: "Correct" });
    expect(
      within(form).getByLabelText("Provident fund, employee rate"),
    ).toHaveValue("0.05");
    expect(within(form).getByLabelText("Benefits in kind a month")).toHaveValue(
      "500.00",
    );
  });
});
