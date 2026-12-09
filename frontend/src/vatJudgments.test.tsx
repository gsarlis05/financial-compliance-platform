// VAT judgments (M9-4, #317): the list with status, the uncertain notice and supersession,
// approving a proposed judgment and preparing a new one. Synthetic data, not advice.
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
import { VatJudgmentsPage } from "./pages/VatJudgments";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const judgment = (over: Record<string, unknown>) => ({
  id: "j1",
  number: "J-1",
  question: "Where do the exempt purchases go? (Demo)",
  decision: "Box 7 only",
  rationale: "Synthetic rationale.",
  sources: [
    { title: "Synthetic guide", publisher: "", url: "", locator: "para. 1" },
  ],
  evidence: "",
  uncertain: true,
  category: "EXEMPT",
  line_kind: "NET_PURCHASE",
  applies_from: "2026-01-01",
  applies_to: null,
  entries: [],
  outcome: "MAPPED",
  boxes: ["7"],
  supersedes: null,
  superseded_by: "J-2",
  status: "SUPERSEDED",
  created_by_id: "u1",
  created_at: "2026-12-01T10:00:00Z",
  decided_by_id: "u2",
  decided_at: "2026-12-02T10:00:00Z",
  decision_note: "",
  self_approved: false,
  superseded_at: "2026-12-05T10:00:00Z",
  ...over,
});

const list = [
  judgment({
    id: "j2",
    number: "J-2",
    decision: "Box 7, and Box 6 is not affected",
    supersedes: "J-1",
    superseded_by: null,
    status: "PROPOSED",
    uncertain: false,
    decided_by_id: null,
    decided_at: null,
    superseded_at: null,
  }),
  judgment({}),
];

const boxRules = [
  {
    category: "EXEMPT",
    line: "NET_PURCHASE",
    status: "UNSUPPORTED",
    boxes: [],
    reason: "Not mapped",
    corrected_from: null,
  },
  {
    category: "STANDARD",
    line: "NET_SALE",
    status: "MAPPED",
    boxes: ["6"],
    reason: "",
    corrected_from: null,
  },
];

describe("VAT judgments", () => {
  it("lists judgments, approves one and prepares another", async () => {
    const sent: { url: string; body: unknown }[] = [];
    document.cookie = "__Host-fcp_csrftoken=test";
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init: RequestInit) => {
        if ((init.method ?? "GET") === "POST") {
          sent.push({ url, body: JSON.parse(init.body as string) });
          return Promise.resolve(respond(judgment({ number: "J-3" }), 201));
        }
        if (url.includes("/vat-box-rules"))
          return Promise.resolve(respond(boxRules));
        return Promise.resolve(respond(list));
      }),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="en">
          <MemoryRouter initialEntries={["/w/ws/e/e1/vat-judgments"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/vat-judgments"
                element={<VatJudgmentsPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    expect(
      await screen.findByRole("heading", { name: "J-2 · proposed" }),
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "J-1 · superseded" }),
    ).toBeVisible();
    expect(
      screen.getByText(
        "Interpretation uncertain: professional review recommended.",
      ),
    ).toBeVisible();
    expect(
      await screen.findByText(/Categories and lines the rules cannot map:/),
    ).toHaveTextContent("EXEMPT (net purchase)");
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    // Rejecting needs a note; approving does not.
    expect(
      screen.getByRole("button", { name: "Reject or withdraw J-2" }),
    ).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Approve J-2" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toEqual({
      url: "/api/w/ws/entities/e1/vat-judgments/j2/approve",
      body: { note: "" },
    });

    const form = within(
      screen.getByRole("form", { name: "Prepare a judgment" }),
    );
    const fill = (label: string, value: string) =>
      fireEvent.change(form.getByLabelText(label), { target: { value } });
    fill("Question", "Are these exempt sales? (Demo)");
    fill("Decision", "Box 6 only");
    fill("Rationale", "Synthetic.");
    fill("Title", "Synthetic guide");
    fill("Article, paragraph or page", "p. 3");
    fill("Kind of line", "NET_SALE");
    fill("From", "2026-01-01");
    fill("Entry references (optional, separated by commas)", "JE-1, JE-2");
    fill("Boxes (separated by commas)", "6");
    fireEvent.click(form.getByRole("button", { name: "Prepare" }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]).toEqual({
      url: "/api/w/ws/entities/e1/vat-judgments",
      body: {
        question: "Are these exempt sales? (Demo)",
        decision: "Box 6 only",
        rationale: "Synthetic.",
        sources: [
          { title: "Synthetic guide", publisher: "", url: "", locator: "p. 3" },
        ],
        evidence: "",
        uncertain: false,
        category: "EXEMPT",
        line_kind: "NET_SALE",
        applies_from: "2026-01-01",
        applies_to: null,
        entries: ["JE-1", "JE-2"],
        outcome: "MAPPED",
        boxes: ["6"],
        supersedes: null,
      },
    });
    expect(await form.findByRole("status")).toHaveTextContent("J-3 prepared");
  });
});

describe("VAT judgments in Greek", () => {
  it("lists the judgments in Greek and stays axe clean", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          respond(url.includes("/vat-box-rules") ? boxRules : list),
        ),
      ),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="el">
          <MemoryRouter initialEntries={["/w/ws/e/e1/vat-judgments"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/vat-judgments"
                element={<VatJudgmentsPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Κρίσεις ΦΠΑ" }),
    ).toBeVisible();
    expect(
      await screen.findByRole("heading", { name: /^J-2 · / }),
    ).toBeVisible();
    expect(screen.queryByText(/professional review recommended/)).toBeNull();
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
