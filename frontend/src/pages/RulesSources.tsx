// Rules and sources (M9-1, #314; brief 28): every rule version the platform uses for this
// company's jurisdiction, with its content hash, sources and review status; the source library
// with what is missing (never filled in); and this workspace's record of professional
// verifications. Read-only except for that record, which applies to this workspace only.
import { type SyntheticEvent, useState } from "react";
import {
  type RuleCase,
  type RuleRevision,
  type RuleSource,
  type RuleVersion,
  type Verification,
  useRuleRegistry,
} from "../api/rulesRegistry";
import {
  Loading,
  Page,
  ProblemMessage,
  ScrollRegion,
} from "../components/common";
import { dayMonthYear } from "../components/ReviewNote";
import { changeText } from "../components/RevisedSince";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";

const today = () => new Date().toISOString().slice(0, 10);

/** The review status in the viewer's language (the API's note is English, for exports). */
function reviewText(v: RuleVersion, t: (key: MessageKey) => string): string {
  if (v.review_status === "PENDING") {
    return t("rs.reviewPending");
  }
  if (!v.review_on) {
    return v.review_status === "PROFESSIONALLY_VERIFIED"
      ? `${t("rs.verified")}.`
      : v.review_note;
  }
  const on = dayMonthYear(v.review_on);
  if (v.review_status === "OWNER_CHECKED") {
    return t("rs.reviewOwner").replace("{on}", on);
  }
  return t("rs.reviewProfessional")
    .replace("{by}", v.review_by ?? "")
    .replace("{on}", on);
}

function inForce(v: RuleVersion, open: string): string {
  const from = v.effective_from ? dayMonthYear(v.effective_from) : "…";
  const to = v.effective_to ? dayMonthYear(v.effective_to) : open;
  return `${from} – ${to}`;
}

function Versions({ versions }: { versions: RuleVersion[] }) {
  const { t, locale } = useI18n();
  const packs = [...new Set(versions.map((v) => v.pack))];
  return (
    <section className="card stack" aria-labelledby="rs-versions">
      <h2 id="rs-versions">{t("rs.versions")}</h2>
      <p className="muted">{t("rs.versionsHint")}</p>
      {packs.map((pack) => {
        const rows = versions.filter((v) => v.pack === pack);
        const first = rows[0];
        const title = first
          ? locale === "el"
            ? first.pack_title_el
            : first.pack_title
          : pack;
        return (
          <ScrollRegion key={pack} label={`${title} (${pack})`}>
            <table className="dense">
              <caption>
                {title} ({pack})
              </caption>
              <thead>
                <tr>
                  <th scope="col">{t("rs.version")}</th>
                  <th scope="col">{t("rs.inForce")}</th>
                  <th scope="col">{t("rs.status")}</th>
                  <th scope="col">{t("rs.sources")}</th>
                  <th scope="col">{t("rs.cases")}</th>
                  <th scope="col">{t("rs.hash")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((v) => (
                  <tr key={v.version}>
                    <th scope="row">{v.version}</th>
                    <td>{inForce(v, t("rs.open"))}</td>
                    <td>
                      {reviewText(v, t)}
                      {v.verified_here ? ` ${t("rs.here")}` : ""}
                    </td>
                    <td>
                      {v.citations.length > 0 && (
                        <ul className="plain">
                          {v.citations.map((c) => (
                            <li key={c.source}>
                              {c.title}
                              {c.locator ? `, ${c.locator}` : ""}
                            </li>
                          ))}
                        </ul>
                      )}
                      {v.gaps.map((g) => (
                        <div key={g} className="warn">
                          {t(`rs.gap.${g}` as MessageKey)}
                        </div>
                      ))}
                    </td>
                    <td>
                      <CaseCount count={v.cases} />
                    </td>
                    <td>
                      <code title={v.content_hash}>
                        {v.content_hash.slice(0, 12)}
                      </code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        );
      })}
    </section>
  );
}

function CaseCount({ count }: { count: RuleVersion["cases"] }) {
  const { t } = useI18n();
  const parts = [
    count.passed
      ? t("rs.casesPassed").replace("{n}", String(count.passed))
      : "",
    count.known ? t("rs.casesKnown").replace("{n}", String(count.known)) : "",
  ].filter(Boolean);
  return (
    <>
      {parts.join(" · ") || (count.failed ? "" : t("rs.noCases"))}
      {count.failed > 0 && (
        <div className="warn">
          {t("rs.casesFailed").replace("{n}", String(count.failed))}
        </div>
      )}
    </>
  );
}

function show(value: unknown): string {
  return typeof value === "string" ? value : JSON.stringify(value);
}

function Cases({ list }: { list: RuleCase[] }) {
  const { t } = useI18n();
  return (
    <section className="card stack" aria-labelledby="rs-cases">
      <h2 id="rs-cases">{t("rs.casesTitle")}</h2>
      <p className="muted">{t("rs.casesHint")}</p>
      <ScrollRegion label={t("rs.casesTitle")}>
        <table className="dense">
          <caption className="visually-hidden">{t("rs.casesTitle")}</caption>
          <thead>
            <tr>
              <th scope="col">{t("rs.case")}</th>
              <th scope="col">{t("rs.version")}</th>
              <th scope="col">{t("rs.caseTag")}</th>
              <th scope="col">{t("rs.caseResult")}</th>
            </tr>
          </thead>
          <tbody>
            {list.map((c) => (
              <tr key={c.id}>
                <th scope="row">
                  {c.title}
                  <div className="muted">
                    {c.id} · {c.source.title}
                    {c.source.locator ? `, ${c.source.locator}` : ""}
                  </div>
                </th>
                <td>{c.version}</td>
                <td>{t(`rs.tag.${c.tag}` as MessageKey)}</td>
                <td>
                  {t(`rs.outcome.${c.outcome}` as MessageKey)}
                  {c.known_disagreement && (
                    <div className="muted">{c.known_disagreement}</div>
                  )}
                  {c.error && <div className="warn">{c.error}</div>}
                  {Object.entries(c.differences).map(([key, d]) => (
                    <div key={key} className="warn">
                      {t("rs.difference")
                        .replace("{key}", key)
                        .replace("{expected}", show(d.expected))
                        .replace("{got}", show(d.got))}
                    </div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
    </section>
  );
}

function Sources({ sources }: { sources: RuleSource[] }) {
  const { t } = useI18n();
  return (
    <section className="card stack" aria-labelledby="rs-library">
      <h2 id="rs-library">{t("rs.library")}</h2>
      <p className="muted">{t("rs.libraryHint")}</p>
      <ul className="stack">
        {sources.map((s) => (
          <li key={s.id}>
            <strong>{s.title}</strong>
            {s.publisher ? ` · ${s.publisher}` : ""}
            {s.url && (
              <>
                {" · "}
                <a href={s.url} target="_blank" rel="noreferrer noopener">
                  {t("rs.link")}
                </a>
              </>
            )}
            <div className="muted">
              {[
                s.retrieved_on
                  ? t("rs.retrieved").replace(
                      "{date}",
                      dayMonthYear(s.retrieved_on),
                    )
                  : "",
                t("rs.citedBy").replace("{n}", String(s.cited_by.length)),
              ]
                .filter(Boolean)
                .join(" · ")}
            </div>
            {s.gaps.length > 0 && (
              <div className="warn">
                {s.gaps.map((g) => t(`rs.gap.${g}` as MessageKey)).join(" · ")}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function History({ list }: { list: Verification[] }) {
  const { t } = useI18n();
  if (list.length === 0) {
    return <p className="muted">{t("rs.noVerifications")}</p>;
  }
  return (
    <ul className="stack">
      {list.map((r) => (
        <li key={r.id}>
          <strong>
            {t(r.outcome === "VERIFIED" ? "rs.verified" : "rs.withdrawn")}
          </strong>{" "}
          {r.pack}
          {r.versions.length > 0 ? ` (${r.versions.join(", ")})` : ""}:{" "}
          {r.professional}, {r.qualification}, {dayMonthYear(r.verified_on)}
          <div className="muted">
            {r.scope}
            {r.reference ? ` · ${r.reference}` : ""} ·{" "}
            {t("rs.recordedBy").replace("{who}", r.recorded_by)}
          </div>
        </li>
      ))}
    </ul>
  );
}

function VerificationForm({ versions }: { versions: RuleVersion[] }) {
  const { t } = useI18n();
  const { record } = useRuleRegistry();
  const packs = [...new Set(versions.map((v) => v.pack))];
  const [pack, setPack] = useState(packs[0] ?? "");
  const [chosen, setChosen] = useState<string[]>([]);
  const [outcome, setOutcome] = useState<"VERIFIED" | "WITHDRAWN">("VERIFIED");
  const [professional, setProfessional] = useState("");
  const [qualification, setQualification] = useState("");
  const [on, setOn] = useState(today);
  const [scope, setScope] = useState("");
  const [reference, setReference] = useState("");
  const ofPack = versions.filter((v) => v.pack === pack);
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    record.mutate(
      {
        pack,
        versions: outcome === "VERIFIED" ? chosen : [],
        outcome,
        professional,
        qualification,
        verified_on: on,
        scope,
        reference,
      },
      {
        onSuccess: () => {
          setChosen([]);
          setScope("");
          setReference("");
        },
      },
    );
  };
  return (
    <form className="stack" onSubmit={submit} aria-labelledby="rs-record">
      <h3 id="rs-record">{t("rs.record")}</h3>
      <p className="muted">{t("rs.recordHint")}</p>
      <label>
        {t("rs.pack")}
        <select
          value={pack}
          onChange={(e) => {
            setPack(e.target.value);
            setChosen([]);
          }}
        >
          {packs.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
      </label>
      <label>
        {t("rs.outcome")}
        <select
          value={outcome}
          onChange={(e) =>
            setOutcome(e.target.value as "VERIFIED" | "WITHDRAWN")
          }
        >
          <option value="VERIFIED">{t("rs.verified")}</option>
          <option value="WITHDRAWN">{t("rs.withdrawn")}</option>
        </select>
      </label>
      {outcome === "VERIFIED" && (
        <fieldset>
          <legend>{t("rs.versionsVerified")}</legend>
          {ofPack.map((v) => (
            <label key={v.version} className="inline">
              <input
                type="checkbox"
                checked={chosen.includes(v.version)}
                onChange={(e) =>
                  setChosen(
                    e.target.checked
                      ? [...chosen, v.version]
                      : chosen.filter((c) => c !== v.version),
                  )
                }
              />{" "}
              {v.version}
            </label>
          ))}
        </fieldset>
      )}
      <label>
        {t("rs.professional")}
        <input
          required
          maxLength={200}
          value={professional}
          onChange={(e) => setProfessional(e.target.value)}
        />
      </label>
      <label>
        {t("rs.qualification")}
        <input
          required
          maxLength={200}
          value={qualification}
          onChange={(e) => setQualification(e.target.value)}
        />
      </label>
      <label>
        {t("rs.on")}
        <input
          type="date"
          required
          max={today()}
          value={on}
          onChange={(e) => setOn(e.target.value)}
        />
      </label>
      <label>
        {t("rs.scope")}
        <textarea
          required
          maxLength={2000}
          value={scope}
          onChange={(e) => setScope(e.target.value)}
        />
      </label>
      <label>
        {t("rs.reference")}
        <input
          maxLength={500}
          value={reference}
          onChange={(e) => setReference(e.target.value)}
        />
      </label>
      <ProblemMessage error={record.error} />
      {record.isSuccess && <p role="status">{t("rs.recorded")}</p>}
      <div className="actions">
        <button
          type="submit"
          className="primary"
          disabled={
            record.isPending || (outcome === "VERIFIED" && chosen.length === 0)
          }
        >
          {t("rs.recordButton")}
        </button>
      </div>
    </form>
  );
}

function Revisions({ list }: { list: RuleRevision[] }) {
  const { t } = useI18n();
  return (
    <section className="card stack" aria-labelledby="rs-revisions">
      <h2 id="rs-revisions">{t("rv.list")}</h2>
      <p className="muted">{t("rv.listHelp")}</p>
      {list.length === 0 ? (
        <p>{t("rv.none")}</p>
      ) : (
        <ScrollRegion label={t("rv.list")}>
          <table>
            <caption className="visually-hidden">{t("rv.list")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("rv.item")}</th>
                <th scope="col">{t("rv.change")}</th>
              </tr>
            </thead>
            <tbody>
              {list.map((f) => (
                <tr key={`${f.subject_id}-${f.changed_at}-${f.what}`}>
                  <td>{f.label}</td>
                  <td>{changeText(t, f)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
      )}
    </section>
  );
}

export function RulesSourcesPage() {
  const { t } = useI18n();
  const { registry, verifications, cases, revisions } = useRuleRegistry();
  return (
    <Page title={t("rs.title")}>
      <p>{t("rs.intro")}</p>
      {registry.isPending ? (
        <Loading />
      ) : registry.error ? (
        <ProblemMessage error={registry.error} />
      ) : (
        <>
          <Versions versions={registry.data.versions} />
          {cases.error ? (
            <ProblemMessage error={cases.error} />
          ) : (
            cases.data && <Cases list={cases.data} />
          )}
          {revisions.error ? (
            <ProblemMessage error={revisions.error} />
          ) : (
            revisions.data && <Revisions list={revisions.data} />
          )}
          <Sources sources={registry.data.sources} />
          <section className="card stack" aria-labelledby="rs-verifications">
            <h2 id="rs-verifications">{t("rs.verifications")}</h2>
            {verifications.error ? (
              <ProblemMessage error={verifications.error} />
            ) : (
              <History list={verifications.data ?? []} />
            )}
            <VerificationForm versions={registry.data.versions} />
          </section>
        </>
      )}
    </Page>
  );
}
