// An account picker you can type in (#263), like the VAT code picker: type a code ("61") or part
// of a name ("rent") and choose from the list with the arrow keys and Enter, or click. The list
// can hold ledger accounts, customers and suppliers, each in its own group. A whole code that
// matches one choice only is chosen at once.
import { useState } from "react";
import { useI18n } from "../i18n/I18n";
import { type ComboGroup, Combobox } from "./Combobox";

/** How many choices a group shows before the person types more. */
const SHOWN = 40;

export interface AccountChoice {
  /** What is chosen, e.g. an account id, or "CUSTOMER:<id>" in the journal. */
  key: string;
  code: string;
  name: string;
  group: string;
}

interface Props {
  label: string;
  choices: AccountChoice[];
  /** Group order and labels; a choice's ``group`` is one of the keys. */
  groups: { key: string; label: string }[];
  value: string;
  onChange: (key: string) => void;
  required?: boolean | undefined;
  className?: string | undefined;
  /** Show only the number in the box and the name under it, in small text. */
  compact?: boolean;
}

export function AccountPicker({
  label,
  choices,
  groups,
  value,
  onChange,
  required,
  className,
  compact = false,
}: Props) {
  const { t } = useI18n();
  const chosen = choices.find((c) => c.key === value);
  const labelOf = (c: AccountChoice) => `${c.code} · ${c.name}`;
  const [typed, setTyped] = useState<string | null>(null);
  // Compact (#291, the journal line): the box holds the number, the name is shown under it.
  const shown = (c: AccountChoice) => (compact ? c.code : labelOf(c));
  const text = typed ?? (chosen ? shown(chosen) : "");
  const search = (typed ?? "").trim().toLowerCase();
  // A code matches from its start ("61" finds 6100 and 6110); a name anywhere.
  const matches = (c: AccountChoice) =>
    !search ||
    c.key.toLowerCase() === search ||
    c.code.toLowerCase().startsWith(search) ||
    c.name.toLowerCase().includes(search) ||
    labelOf(c).toLowerCase().startsWith(search);
  const listed: ComboGroup[] = groups.map((g) => ({
    label: g.label,
    options: choices
      .filter((c) => c.group === g.key && matches(c))
      .slice(0, SHOWN)
      .map((c) => ({ value: c.key, label: labelOf(c) })),
  }));

  function onText(next: string) {
    setTyped(next);
    const exact = next.trim().toLowerCase();
    if (!exact) {
      onChange("");
      return;
    }
    // A whole code, or the choice's own key, chooses it when only one matches.
    const found = choices.filter(
      (c) => c.code.toLowerCase() === exact || c.key.toLowerCase() === exact,
    );
    if (found.length === 1 && found[0]) {
      onChange(found[0].key);
    }
  }

  const box = (
    <Combobox
      label={label}
      text={text}
      groups={listed}
      required={required}
      className={className}
      placeholder={t("acp.search")}
      emptyText={t("acp.none")}
      onText={onText}
      onChoose={(o) => {
        setTyped(null);
        onChange(o.value);
      }}
      onLeave={() => {
        // A whole code typed before the list had loaded is still chosen on leaving the box.
        if (typed !== null) {
          onText(typed);
        }
        setTyped(null);
      }}
    />
  );
  return compact ? (
    <div className="picker-stack">
      {box}
      {chosen ? (
        <small className="picker-name" title={chosen.name}>
          {chosen.name}
        </small>
      ) : null}
    </div>
  ) : (
    box
  );
}
