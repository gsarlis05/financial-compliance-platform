// Rules and sources (M9-1, #314): the registry with its gaps, the source library and recording a
// professional's verification for this workspace. Synthetic data.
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
import { RulesSourcesPage } from "./pages/RulesSources";

function respond(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const HASH = "a".repeat(64);
const version = (over: Record<string, unknown>) => ({
  pack: "CY.PAYROLL",
  pack_title: "Payroll contributions and PAYE",
  pack_title_el: "Εισφορές μισθοδοσίας και ΠΑΥΕ",
  version: "CY:PAY:2026",
  effective_from: "2026-01-01",
  effective_to: null,
  content_hash: HASH,
  review_status: "OWNER_CHECKED",
  review_note:
    "Checked by the owner on 01/12/2026 (not a professional verification).",
  review_on: "2026-12-01",
  review_by: "Owner",
  verified_here: false,
  citations: [
    {
      source: "SRC-1",
      title: "Synthetic contribution table (Demo)",
      locator: "",
      note: "",
    },
  ],
  gaps: ["NO_LOCATOR"],
  cases: { passed: 6, failed: 0, known: 0 },
  ...over,
});

const registry = {
  versions: [
    version({}),
    version({
      pack: "CY.VAT_CODES",
      pack_title: "VAT codes",
      version: "CY:S19:open",
      effective_from: null,
      citations: [],
      gaps: ["NO_SOURCE"],
      cases: { passed: 0, failed: 1, known: 0 },
    }),
  ],
  sources: [
    {
      id: "SRC-1",
      publisher: "Demo Publisher",
      title: "Synthetic contribution table (Demo)",
      language: "",
      url: "https://example.test/table",
      retrieved_on: null,
      document_sha256: "",
      note: "",
      cited_by: ["CY.PAYROLL/CY:PAY:2026"],
      gaps: ["NO_RETRIEVAL_DATE"],
    },
  ],
};

describe("Rules and sources", () => {
  it("shows versions and gaps, and records a verification", async () => {
    const sent: { url: string; body: unknown }[] = [];
    document.cookie = "__Host-fcp_csrftoken=test";
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init: RequestInit) => {
        if ((init.method ?? "GET") === "POST") {
          sent.push({ url, body: JSON.parse(init.body as string) });
          return Promise.resolve(respond({}, 201));
        }
        if (url.endsWith("/rules/verifications"))
          return Promise.resolve(respond([]));
        if (url.endsWith("/rules/revisions"))
          return Promise.resolve(
            respond([
              {
                subject: "VAT_RETURN",
                subject_id: "r1",
                label: "VAT return 01/01/2026 to 31/03/2026, version 1",
                period_start: "2026-01-01",
                period_end: "2026-03-31",
                prepared_at: "2026-04-10T10:00:00Z",
                change: "CORRECTION",
                what: "VAT code S19: rate 0.2000",
                effective_from: "2026-03-01",
                source: "Demo notice",
                changed_at: "2026-05-02T10:00:00Z",
              },
            ]),
          );
        if (url.endsWith("/rules/cases"))
          return Promise.resolve(
            respond([
              {
                id: "CY-VATCODE-S19",
                pack: "CY.VAT_CODES",
                version: "CY:S19:open",
                tag: "CURATOR",
                title: "The standard rate (Demo)",
                source: { title: "Synthetic list", url: "", locator: "" },
                inputs: { code: "S19" },
                expected: { rate: "0.19" },
                outcome: "FAILED",
                differences: { rate: { expected: "0.19", got: "0.2" } },
                error: "",
                known_disagreement: "",
              },
            ]),
          );
        return Promise.resolve(respond(registry));
      }),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="en">
          <MemoryRouter initialEntries={["/w/ws/e/e1/rules"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/rules"
                element={<RulesSourcesPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    const payroll = await screen.findByRole("table", {
      name: "Payroll contributions and PAYE (CY.PAYROLL)",
    });
    expect(payroll).toHaveTextContent("01/01/2026 – until replaced");
    expect(payroll).toHaveTextContent("aaaaaaaaaaaa");
    expect(payroll).toHaveTextContent(
      "A source without article, section or page",
    );
    expect(
      screen.getByRole("table", { name: "VAT codes (CY.VAT_CODES)" }),
    ).toHaveTextContent("No source recorded");
    expect(screen.getByText("Not yet recorded as retrieved")).toBeVisible();
    expect(payroll).toHaveTextContent("6 passed");
    expect(
      screen.getByRole("table", { name: "VAT codes (CY.VAT_CODES)" }),
    ).toHaveTextContent("1 failing");
    const revised = await screen.findByRole("table", {
      name: "Rules revised since",
    });
    expect(revised).toHaveTextContent(
      "VAT return 01/01/2026 to 31/03/2026, version 1",
    );
    expect(revised).toHaveTextContent(
      "Correction: VAT code S19: rate 0.2000 · from 01/03/2026 · recorded 02/05/2026 · source: Demo notice",
    );
    const cases = await screen.findByRole("table", { name: "Test cases" });
    expect(cases).toHaveTextContent("The standard rate (Demo)");
    expect(cases).toHaveTextContent("Worked by hand");
    expect(cases).toHaveTextContent("rate: expected 0.19, got 0.2");
    expect(
      await screen.findByText(/No professional has verified/),
    ).toBeVisible();
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    const form = within(
      screen.getByRole("form", {
        name: "Record a professional's verification",
      }),
    );
    const button = form.getByRole("button", { name: "Record" });
    expect(button).toBeDisabled(); // no version chosen yet
    fireEvent.change(form.getByLabelText("Rules"), {
      target: { value: "CY.PAYROLL" },
    });
    fireEvent.click(form.getByLabelText("CY:PAY:2026"));
    fireEvent.change(form.getByLabelText("Professional's name"), {
      target: { value: "Demo Adviser" },
    });
    fireEvent.change(form.getByLabelText("Qualification or register number"), {
      target: { value: "Synthetic 0000" },
    });
    fireEvent.change(form.getByLabelText("Date of the verification"), {
      target: { value: "2026-12-01" },
    });
    fireEvent.change(form.getByLabelText("What was verified"), {
      target: { value: "Rates and bands for 2026" },
    });
    fireEvent.click(button);
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toEqual({
      url: "/api/w/ws/entities/e1/rules/verifications",
      body: {
        pack: "CY.PAYROLL",
        versions: ["CY:PAY:2026"],
        outcome: "VERIFIED",
        professional: "Demo Adviser",
        qualification: "Synthetic 0000",
        verified_on: "2026-12-01",
        scope: "Rates and bands for 2026",
        reference: "",
      },
    });
  });
});

describe("Rules and sources in Greek", () => {
  it("words the review status in Greek and stays axe clean", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          respond(
            /\/rules\/(verifications|revisions|cases)$/.test(url)
              ? []
              : registry,
          ),
        ),
      ),
    );
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <I18nProvider locale="el">
          <MemoryRouter initialEntries={["/w/ws/e/e1/rules"]}>
            <Routes>
              <Route
                path="/w/:slug/e/:entityId/rules"
                element={<RulesSourcesPage />}
              />
            </Routes>
          </MemoryRouter>
        </I18nProvider>
      </QueryClientProvider>,
    );
    const payroll = await screen.findByRole("table", {
      name: "Εισφορές μισθοδοσίας και ΠΑΥΕ (CY.PAYROLL)",
    });
    expect(payroll).toHaveTextContent(
      "Ελέγχθηκε από τον ιδιοκτήτη στις 01/12/2026 (όχι επαγγελματική επαλήθευση).",
    );
    expect(payroll).not.toHaveTextContent("Checked by the owner");
    expect(
      screen.getByRole("region", {
        name: "Πίνακας: Εισφορές μισθοδοσίας και ΠΑΥΕ (CY.PAYROLL)",
      }),
    ).toHaveAttribute("tabindex", "0");
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
