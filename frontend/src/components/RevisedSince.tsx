// "Rules revised since this was prepared" (M9-5, #318): the corrections and rule versions recorded
// after a finished computation was prepared that cover its period. Nothing is recomputed: the
// person decides whether to prepare an amendment.
import type { RuleRevision } from "../api/rulesRegistry";
import { useI18n } from "../i18n/I18n";
import { dayMonthYear } from "./ReviewNote";

export function changeText(
  t: ReturnType<typeof useI18n>["t"],
  f: RuleRevision,
): string {
  const kind = f.change === "CORRECTION" ? t("rv.correction") : t("rv.version");
  const from = f.effective_from
    ? ` · ${t("rv.from")} ${dayMonthYear(f.effective_from)}`
    : "";
  return `${kind}: ${f.what}${from} · ${t("rv.recorded")} ${dayMonthYear(
    f.changed_at.slice(0, 10),
  )} · ${t("rv.source")}: ${f.source}`;
}

export function RevisedSince({
  flags,
}: {
  flags?: RuleRevision[] | undefined;
}) {
  const { t } = useI18n();
  if (!flags?.length) return null;
  return (
    <div className="notice" role="note">
      <p>
        <strong>{t("rv.title")}</strong> {t("rv.help")}
      </p>
      <ul>
        {flags.map((f) => (
          <li key={`${f.changed_at}-${f.what}`}>{changeText(t, f)}</li>
        ))}
      </ul>
    </div>
  );
}
