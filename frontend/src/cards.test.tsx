// Card pages (#279): a customer opens from the list as a card with collapsible sections; a closed
// section shows its key values; changes are saved with PATCH.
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
import { I18nProvider } from "./i18n/I18n";
import { CounterpartiesPage } from "./pages/Counterparties";

const party = {
  id: "c1",
  code: "C01",
  name: "Seafront Bay Hotel",
  kind: "CUSTOMER",
  vat_no: "CY10000000X",
  country: "CY",
  email: "accounts@seafront.example",
  payment_terms_days: 30,
  status: "ACTIVE",
  days_late_override: null,
};

describe("Card pages (#279)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("opens a customer as a card, shows closed sections' values and saves changes", async () => {
    const sent: { method: string; url: string; body: unknown }[] = [];
    document.cookie = "__Host-fcp_csrftoken=test";
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init: RequestInit) => {
        const method = init.method ?? "GET";
        if (method !== "GET") {
          const body: unknown = JSON.parse(init.body as string);
          sent.push({ method, url, body });
          return Promise.resolve(
            new Response(JSON.stringify({ ...party, ...(body as object) }), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        }
        const body = url.includes("/counterparties") ? [party] : [];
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
          <MemoryRouter initialEntries={["/w/ws/e/e1/counterparties"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/counterparties"
                element={<CounterpartiesPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    const details = await screen.findByRole("complementary", {
      name: "Details",
    });
    fireEvent.click(within(details).getByRole("button", { name: "Open" }));
    const card = screen.getByRole("form", { name: "C01 · Seafront Bay Hotel" });

    const invoicing = within(card).getByText("Invoicing").closest("details");
    if (!invoicing) throw new Error("no section");
    expect(invoicing).toHaveAttribute("open");
    fireEvent.click(within(invoicing).getByText("Invoicing"));
    expect(invoicing).not.toHaveAttribute("open");
    expect(
      within(invoicing).getByText(
        "CY10000000X · CY · accounts@seafront.example",
      ),
    ).toBeInTheDocument();

    fireEvent.change(within(card).getByLabelText("Payment terms (days)"), {
      target: { value: "45" },
    });
    fireEvent.change(within(card).getByLabelText("Status"), {
      target: { value: "INACTIVE" },
    });
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    fireEvent.click(within(card).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({
      method: "PATCH",
      url: "/api/w/ws/entities/e1/counterparties/c1",
      body: {
        payment_terms_days: 45,
        status: "INACTIVE",
        name: "Seafront Bay Hotel",
      },
    });
    expect(await within(card).findByText("Saved.")).toBeInTheDocument();
  });
});
