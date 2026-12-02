// "Tell me" (#276): Alt+Q opens a search of pages and actions; Enter opens the one chosen.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { Layout } from "./components/Layout";
import { matchItems } from "./components/TellMe";
import { I18nProvider } from "./i18n/I18n";

function Where() {
  const { pathname, search } = useLocation();
  return <p data-testid="where">{pathname + search}</p>;
}

function renderAt(path: string) {
  const body = (url: string) =>
    url.endsWith("/w/demo")
      ? { slug: "demo", name: "Demo", kind: "BUSINESS" }
      : url.endsWith("/me")
        ? { email: "me@example.test" }
        : [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        new Response(JSON.stringify(body(url)), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    ),
  );
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nProvider locale="en">
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route element={<Layout />}>
              <Route path="/w/:slug/e/:entityId/*" element={<Where />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </I18nProvider>
    </QueryClientProvider>,
  );
}

describe("Tell me (#276)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("matches every word typed, in any order", () => {
    const items = [
      { label: "Purchases journal", hint: "Action", to: "a" },
      { label: "Trial balance", hint: "Reports", to: "b" },
      { label: "VAT return", hint: "Reports", to: "c" },
    ];
    expect(matchItems(items, "").map((i) => i.to)).toEqual(["a", "b", "c"]);
    expect(matchItems(items, "rep vat").map((i) => i.to)).toEqual(["c"]);
    expect(matchItems(items, "JOURNAL purch").map((i) => i.to)).toEqual(["a"]);
    expect(matchItems(items, "nothing")).toEqual([]);
  });

  it("opens with Alt+Q, finds a page by typing and opens it with Enter", async () => {
    const { container } = renderAt("/w/demo/e/ent/entries");
    await screen.findByTestId("where");
    fireEvent.keyDown(document, { key: "œ", code: "KeyQ", altKey: true });
    const box = screen.getByRole("combobox", {
      name: "Tell me what you want to do",
    });
    expect(box).toHaveFocus();
    fireEvent.change(box, { target: { value: "ledger" } });
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toContain(
      "General ledger (detailed ledger)Action",
    );

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    fireEvent.keyDown(box, { key: "Enter" });
    expect(screen.getByTestId("where")).toHaveTextContent(
      "/w/demo/e/ent/statements?tab=GL",
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Search/ }));
    const again = screen.getByRole("combobox", {
      name: "Tell me what you want to do",
    });
    fireEvent.change(again, { target: { value: "purchases" } });
    fireEvent.keyDown(again, { key: "Enter" });
    expect(screen.getByTestId("where")).toHaveTextContent(
      "/w/demo/e/ent/journal?tab=PJ",
    );
    fireEvent.click(screen.getByRole("button", { name: /Search/ }));
    fireEvent.keyDown(
      screen.getByRole("combobox", { name: "Tell me what you want to do" }),
      { key: "Escape" },
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Search/ })).toHaveFocus();
  });
});
