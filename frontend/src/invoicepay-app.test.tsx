// The Invoicing & Payroll app (ADR-0092): its texts in both languages, a customer's payment, and
// pay run entries finished with one button.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import axe from "axe-core";
import { createMemoryRouter, RouterProvider } from "react-router";
import { routes } from "../invoicepay/src/App";
import { texts } from "../invoicepay/src/text";
import { I18nProvider } from "./i18n/I18n";

const workspace = {
  id: "w1",
  slug: "cafe",
  name: "Cafe Ltd",
  status: "ACTIVE",
  permissions: [],
};
const balance = {
  invoice_id: "i1",
  number: "INV-2026-0001",
  customer_name: "Aphrodite Hotels Ltd",
  issue_date: "2026-01-10",
  due_date: "2026-02-09",
  gross: "1190.00",
  paid: "500.00",
  open: "690.00",
  pending: "0.00",
};
const entry = {
  id: "e1",
  ref: "",
  status: "DRAFT",
  description: "Payroll 2026-01",
  accounting_date: "2026-01-31",
  total_debit: "2468.00",
  lines: [],
};

function show(path: string) {
  const posts: { url: string; body: unknown }[] = [];
  const answer = (url: string, init?: RequestInit): unknown => {
    if (init?.method === "POST") {
      posts.push({ url, body: JSON.parse(init.body as string) });
      return { entry_id: "e1", status: "POSTED" };
    }
    if (url.includes("/invoice-balances")) return [balance];
    if (url.includes("/bank-accounts"))
      return [{ id: "b1", name: "Main bank", status: "ACTIVE" }];
    if (url.includes("status=DRAFT")) return [entry];
    if (url.endsWith("/workspaces")) return [workspace];
    if (url.endsWith("/entities")) return [{ id: "n1", name: "Cafe Ltd" }];
    if (url.endsWith("/me")) return { email: "a@example.test" };
    return [];
  };
  vi.stubGlobal("fetch", (input: string, init?: RequestInit) =>
    Promise.resolve(
      new Response(JSON.stringify(answer(input, init)), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const { container } = render(
    <QueryClientProvider client={client}>
      <I18nProvider>
        <RouterProvider
          router={createMemoryRouter(routes, { initialEntries: [path] })}
        />
      </I18nProvider>
    </QueryClientProvider>,
  );
  return { container, posts };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Invoicing & Payroll app", () => {
  it("has every text in English and Greek", () => {
    expect(Object.keys(texts.el).sort()).toEqual(Object.keys(texts.en).sort());
    for (const all of Object.values(texts)) {
      expect(Object.values(all).every((text) => text.trim())).toBe(true);
    }
  });

  it("records a customer's part payment, offering what is still owed", async () => {
    const { container, posts } = show("/w/cafe/e/n1/payments");
    fireEvent.click(
      await screen.findByRole("button", { name: texts.en.record }),
    );
    const amount = screen.getByLabelText(texts.en.amount);
    expect(amount).toHaveValue("690.00");
    fireEvent.change(amount, { target: { value: "200,50" } });
    const save = screen.getByRole("button", { name: texts.en.save });
    await waitFor(() => {
      expect(save).toBeEnabled();
    });
    const { violations } = await axe.run(container);
    expect(violations.map((v) => v.id)).toEqual([]);
    fireEvent.click(save);
    await waitFor(() => {
      expect(posts).toHaveLength(1);
    });
    expect(posts[0]?.url).toContain("/invoices/i1/payments");
    expect(posts[0]?.body).toMatchObject({
      amount: "200.50",
      bank_account_id: "b1",
    });
  });

  it("finishes a prepared entry with one button", async () => {
    const { container, posts } = show("/w/cafe/e/n1/approvals");
    const finish = await screen.findByRole("button", {
      name: texts.en.finish,
    });
    const { violations } = await axe.run(container);
    expect(violations.map((v) => v.id)).toEqual([]);
    fireEvent.click(finish);
    await waitFor(() => {
      expect(posts[0]?.url).toContain("/journal-entries/e1/finish");
    });
  });
});
