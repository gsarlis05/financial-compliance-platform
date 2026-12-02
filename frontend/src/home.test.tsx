// Home page (#277): tiles count the work waiting and open the lists they count; the ageing bars
// show who owes whom by age.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes } from "react-router";
import { I18nProvider } from "./i18n/I18n";
import type { Ageing, Bucket } from "./api/types";
import { HomePage, overdue } from "./pages/Home";

const ageing = (totals: Record<Bucket, string>): Ageing => ({
  as_of: "2026-12-01",
  side: "RECEIVABLE",
  rows: [],
  totals,
  unapplied: "0.00",
  total: "0.00",
  control_balance: "0.00",
  reconciles: true,
});
const owed = ageing({
  current: "1000.00",
  "1_30": "250.00",
  "31_60": "0.00",
  "61_90": "100.00",
  over_90: "50.50",
});

function respond(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Home page (#277)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("adds up what is overdue", () => {
    expect(overdue(owed)?.toFixed(2)).toBe("400.50");
    expect(overdue(undefined)).toBeNull();
  });

  it("shows the headline, the tiles and the ageing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("status=SUBMITTED"))
          return Promise.resolve(respond([{ id: "e1" }, { id: "e2" }]));
        if (url.includes("status=APPROVED"))
          return Promise.resolve(respond([]));
        if (url.includes("/journals"))
          return Promise.resolve(
            respond([
              { code: "PJ", name: "Purchases", standard: true, lines: 3 },
              { code: "BJ", name: "Bank", standard: true, lines: 1 },
            ]),
          );
        if (url.includes("/invoices"))
          return Promise.resolve(
            respond([{ status: "DRAFT" }, { status: "ISSUED" }]),
          );
        if (url.includes("side=PAYABLE"))
          return Promise.resolve(
            respond(
              ageing({
                current: "80.00",
                "1_30": "0.00",
                "31_60": "0.00",
                "61_90": "0.00",
                over_90: "0.00",
              }),
            ),
          );
        if (url.includes("/reports/ageing"))
          return Promise.resolve(respond(owed));
        if (url.includes("/lines?status=UNMATCHED"))
          return Promise.resolve(respond([{ id: "l1" }]));
        if (url.includes("/bank-accounts"))
          return Promise.resolve(respond([{ id: "b1" }, { id: "b2" }]));
        if (url.endsWith("/me"))
          return Promise.resolve(respond({ display_name: "Maria" }));
        return Promise.resolve(respond([]));
      }),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="en">
          <MemoryRouter initialEntries={["/w/ws/e/e1/home"]}>
            <Routes>
              <Route path="/w/:slug/e/:entityId/home" element={<HomePage />} />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    expect(
      await screen.findByText("2 entries are waiting for approval."),
    ).toBeInTheDocument();
    expect(screen.getByText(/, Maria$/)).toBeInTheDocument();
    const value = (key: string) =>
      screen.getByTestId(`tile-${key}`).querySelector(".tile-value")
        ?.textContent;
    await waitFor(() => expect(value("bank")).toBe("2"));
    expect(value("approvals")).toBe("2");
    expect(value("post")).toBe("0");
    expect(value("journal")).toBe("4");
    expect(value("invoices")).toBe("1");
    expect(value("receivables")).toBe("400.50");
    expect(value("payables")).toBe("0.00");
    expect(screen.getByTestId("tile-approvals")).toHaveAttribute(
      "href",
      "/w/ws/e/e1/approvals",
    );
    expect(screen.getByTestId("tile-approvals")).toHaveClass("attention");
    expect(screen.getByTestId("tile-post")).not.toHaveClass("attention");
    const chart = screen.getByRole("region", {
      name: "What customers owe, by age",
    });
    expect(within(chart).getByText("Over 90 days")).toBeInTheDocument();
    expect(within(chart).getByText("50.50")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "General ledger" }),
    ).toHaveAttribute("href", "/w/ws/e/e1/statements?tab=GL");

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
