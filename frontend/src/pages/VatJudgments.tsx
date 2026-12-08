// VAT judgments (M9-4, #317; brief 28): the box rules never guess, so a VAT line they cannot
// map stays an exception until a person records a judgment on it and someone else approves it
// (self-approved and labelled only in a one-person workspace). An approved judgment never
// changes; a new one supersedes it. Returns prepared afterwards rely on it and list it.
import { type SyntheticEvent, useState } from "react";
import {
  type Judgment,
  type LineKind,
  useJudgmentActions,
  useJudgments,
} from "../api/judgments";
import { useBoxRules } from "../api/taxRules";
import { Loading, Page, ProblemMessage } from "../components/common";
import { dayMonthYear } from "../components/ReviewNote";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";

const LINE_KINDS: LineKind[] = [
  "OUTPUT_VAT",
  "INPUT_VAT",
  "NET_SALE",
  "NET_PURCHASE",
];
const today = () => new Date().toISOString().slice(0, 10);
const words = (text: string) =>
  text
    .split(/[\s,]+/)
    .map((w) => w.trim())
    .filter(Boolean);

function covers(t: (k: MessageKey) => string, j: Judgment): string {
  const to = j.applies_to ? dayMonthYear(j.applies_to) : t("jd.open");
  const what = `${j.category} · ${t(`jd.line.${j.line_kind}` as MessageKey)}`;
  const when = `${dayMonthYear(j.applies_from)} – ${to}`;
  const which = j.entries.length ? ` · ${j.entries.join(", ")}` : "";
  return `${what} · ${when}${which}`;
}

function decides(t: (k: MessageKey) => string, j: Judgment): string {
  return j.outcome === "MAPPED"
    ? t("jd.toBoxes").replace("{boxes}", j.boxes.join(", "))
    : t("jd.excluded");
}

function Decide({ judgment }: { judgment: Judgment }) {
  const { t } = useI18n();
  const { decide } = useJudgmentActions();
  const [note, setNote] = useState("");
  const id = `jd-note-${judgment.id}`;
  const act = (what: "approve" | "reject") =>
    decide.mutate({ id: judgment.id, what, note });
  return (
    <div className="stack">
      <label htmlFor={id}>{t("jd.note")}</label>
      <input
        id={id}
        maxLength={500}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <ProblemMessage error={decide.error} />
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={decide.isPending}
          onClick={() => act("approve")}
        >
          {t("jd.approve")} {judgment.number}
        </button>
        <button
          type="button"
          disabled={decide.isPending || !note.trim()}
          onClick={() => act("reject")}
        >
          {t("jd.reject")} {judgment.number}
        </button>
      </div>
    </div>
  );
}

function List({ list }: { list: Judgment[] }) {
  const { t } = useI18n();
  if (!list.length) return <p>{t("jd.none")}</p>;
  return (
    <ul className="plain-list">
      {list.map((j) => (
        <li key={j.id} className="card stack">
          <h3>
            {j.number} · {t(`jd.status.${j.status}` as MessageKey)}
            {j.self_approved && ` · ${t("jd.selfApproved")}`}
          </h3>
          <p>
            <strong>{j.question}</strong>
          </p>
          <p>
            {t("jd.decision")}: {j.decision} ({decides(t, j)})
          </p>
          {j.uncertain && <p className="notice">{t("jd.uncertain")}</p>}
          <dl className="details-facts">
            <dt>{t("jd.covers")}</dt>
            <dd>{covers(t, j)}</dd>
            <dt>{t("jd.rationale")}</dt>
            <dd>{j.rationale}</dd>
            <dt>{t("jd.sources")}</dt>
            <dd>
              {j.sources.map((s) => (
                <span key={`${s.title}-${s.locator}`}>
                  {s.url ? (
                    <a href={s.url} target="_blank" rel="noreferrer">
                      {s.title}
                    </a>
                  ) : (
                    s.title
                  )}
                  {s.publisher && ` (${s.publisher})`}, {s.locator}
                  <br />
                </span>
              ))}
            </dd>
            {j.evidence && (
              <>
                <dt>{t("jd.evidence")}</dt>
                <dd>{j.evidence}</dd>
              </>
            )}
            {j.supersedes && (
              <>
                <dt>{t("jd.supersedes")}</dt>
                <dd>{j.supersedes}</dd>
              </>
            )}
            {j.superseded_by && (
              <>
                <dt>{t("jd.supersededBy")}</dt>
                <dd>{j.superseded_by}</dd>
              </>
            )}
            {j.decided_at && (
              <>
                <dt>{t("jd.decidedOn")}</dt>
                <dd>
                  {dayMonthYear(j.decided_at.slice(0, 10))}
                  {j.decision_note && ` · ${j.decision_note}`}
                </dd>
              </>
            )}
          </dl>
          {j.status === "PROPOSED" && <Decide judgment={j} />}
        </li>
      ))}
    </ul>
  );
}

function Prepare({ list }: { list: Judgment[] }) {
  const { t } = useI18n();
  const { prepare } = useJudgmentActions();
  const rules = useBoxRules(today());
  const unmapped = (rules.data ?? []).filter((r) => r.status === "UNSUPPORTED");
  const categories = [...new Set((rules.data ?? []).map((r) => r.category))];
  const [form, setForm] = useState({
    question: "",
    decision: "",
    rationale: "",
    title: "",
    publisher: "",
    url: "",
    locator: "",
    evidence: "",
    uncertain: false,
    category: "",
    line_kind: "NET_PURCHASE" as LineKind,
    applies_from: today(),
    applies_to: "",
    entries: "",
    outcome: "MAPPED" as "MAPPED" | "EXCLUDED",
    boxes: "",
    supersedes: "",
  });
  const set = (key: keyof typeof form, value: string | boolean) =>
    setForm({ ...form, [key]: value });
  const approved = list.filter((j) => j.status === "APPROVED");
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    prepare.mutate({
      question: form.question,
      decision: form.decision,
      rationale: form.rationale,
      sources: [
        {
          title: form.title,
          publisher: form.publisher,
          url: form.url,
          locator: form.locator,
        },
      ],
      evidence: form.evidence,
      uncertain: form.uncertain,
      category: form.category || categories[0] || "",
      line_kind: form.line_kind,
      applies_from: form.applies_from,
      applies_to: form.applies_to || null,
      entries: words(form.entries),
      outcome: form.outcome,
      boxes: form.outcome === "MAPPED" ? words(form.boxes) : [],
      supersedes: form.supersedes || null,
    });
  };
  const text = (
    key: "question" | "decision" | "title" | "publisher" | "locator",
    label: MessageKey,
    required = true,
  ) => (
    <label>
      {t(label)}
      <input
        required={required}
        maxLength={key === "publisher" ? 200 : 500}
        value={form[key]}
        onChange={(e) => set(key, e.target.value)}
      />
    </label>
  );
  return (
    <form className="card stack" onSubmit={submit} aria-labelledby="jd-prepare">
      <h2 id="jd-prepare">{t("jd.prepare")}</h2>
      <p className="muted">{t("jd.prepareHint")}</p>
      {unmapped.length > 0 && (
        <p>
          {t("jd.unmapped")}{" "}
          {unmapped
            .map(
              (r) => `${r.category} (${t(`jd.line.${r.line}` as MessageKey)})`,
            )
            .join("; ")}
        </p>
      )}
      {text("question", "jd.question")}
      {text("decision", "jd.decision")}
      <label>
        {t("jd.rationale")}
        <textarea
          required
          maxLength={4000}
          value={form.rationale}
          onChange={(e) => set("rationale", e.target.value)}
        />
      </label>
      <fieldset className="stack">
        <legend>{t("jd.source")}</legend>
        {text("title", "jd.sourceTitle")}
        {text("publisher", "jd.publisher", false)}
        <label>
          {t("jd.url")}
          <input
            type="url"
            maxLength={500}
            value={form.url}
            onChange={(e) => set("url", e.target.value)}
          />
        </label>
        {text("locator", "jd.locator")}
      </fieldset>
      <label>
        {t("jd.evidence")}
        <input
          maxLength={500}
          value={form.evidence}
          onChange={(e) => set("evidence", e.target.value)}
        />
      </label>
      <label className="inline">
        <input
          type="checkbox"
          checked={form.uncertain}
          onChange={(e) => set("uncertain", e.target.checked)}
        />{" "}
        {t("jd.markUncertain")}
      </label>
      <fieldset className="stack">
        <legend>{t("jd.covers")}</legend>
        <label>
          {t("jd.category")}
          <select
            value={form.category || categories[0] || ""}
            onChange={(e) => set("category", e.target.value)}
          >
            {categories.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("jd.lineKind")}
          <select
            value={form.line_kind}
            onChange={(e) => set("line_kind", e.target.value)}
          >
            {LINE_KINDS.map((k) => (
              <option key={k} value={k}>
                {t(`jd.line.${k}` as MessageKey)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("jd.from")}
          <input
            type="date"
            required
            value={form.applies_from}
            onChange={(e) => set("applies_from", e.target.value)}
          />
        </label>
        <label>
          {t("jd.to")}
          <input
            type="date"
            value={form.applies_to}
            onChange={(e) => set("applies_to", e.target.value)}
          />
        </label>
        <label>
          {t("jd.entries")}
          <input
            value={form.entries}
            onChange={(e) => set("entries", e.target.value)}
          />
        </label>
      </fieldset>
      <label>
        {t("jd.outcome")}
        <select
          value={form.outcome}
          onChange={(e) => set("outcome", e.target.value)}
        >
          <option value="MAPPED">{t("jd.outcome.MAPPED")}</option>
          <option value="EXCLUDED">{t("jd.outcome.EXCLUDED")}</option>
        </select>
      </label>
      {form.outcome === "MAPPED" && (
        <label>
          {t("jd.boxes")}
          <input
            required
            value={form.boxes}
            onChange={(e) => set("boxes", e.target.value)}
          />
        </label>
      )}
      {approved.length > 0 && (
        <label>
          {t("jd.supersedes")}
          <select
            value={form.supersedes}
            onChange={(e) => set("supersedes", e.target.value)}
          >
            <option value="">{t("jd.supersedesNone")}</option>
            {approved.map((j) => (
              <option key={j.id} value={j.id}>
                {j.number}: {j.question}
              </option>
            ))}
          </select>
        </label>
      )}
      <ProblemMessage error={prepare.error} />
      {prepare.isSuccess && (
        <p role="status">
          {t("jd.prepared").replace("{number}", prepare.data.number)}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="primary" disabled={prepare.isPending}>
          {t("jd.prepareButton")}
        </button>
      </div>
    </form>
  );
}

export function VatJudgmentsPage() {
  const { t } = useI18n();
  const judgments = useJudgments();
  return (
    <Page title={t("jd.title")}>
      <p>{t("jd.intro")}</p>
      {judgments.isPending ? (
        <Loading />
      ) : judgments.error ? (
        <ProblemMessage error={judgments.error} />
      ) : (
        <>
          <section className="stack" aria-labelledby="jd-list">
            <h2 id="jd-list">{t("jd.list")}</h2>
            <List list={judgments.data} />
          </section>
          <Prepare list={judgments.data} />
        </>
      )}
    </Page>
  );
}
