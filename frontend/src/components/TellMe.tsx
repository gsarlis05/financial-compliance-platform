// "Tell me" (#276): a search box (Alt+Q, or the button in the top bar) that finds any page or
// common action by typing a few letters of its name, in the language of the app. Arrow keys move
// through the results, Enter opens one, Escape closes the box.
import {
  type KeyboardEvent as ReactKeyboardEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { useNavigate } from "react-router";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";
import { useNavGroups } from "./navigation";

export interface TellMeItem {
  label: string;
  hint: string;
  to: string;
}

/** Items whose label or hint contain every word typed (any order, any case). */
export function matchItems(items: TellMeItem[], query: string): TellMeItem[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) {
    return items;
  }
  return items.filter((item) => {
    const text = `${item.label} ${item.hint}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
}

const ACTIONS: [string, MessageKey][] = [
  ["home", "tm.home"],
  ["journal?tab=GJ", "tm.newEntry"],
  ["entries/new", "tm.splitEntry"],
  ["journal?tab=posted", "tm.postedJournals"],
  ["journal?tab=PJ", "tm.purchasesJournal"],
  ["journal?tab=SJ", "tm.salesJournal"],
  ["journal?tab=BJ", "tm.bankJournal"],
  ["invoices", "tm.newInvoice"],
  ["statements?tab=GL", "tm.generalLedger"],
  ["ledgers?kind=customer", "ldg.customer"],
  ["ledgers?kind=vendor", "ldg.vendor"],
  ["ledgers?kind=bank", "ldg.bank"],
  ["ledgers?kind=vat", "ldg.vat"],
  ["ledgers?kind=fixed-asset", "ldg.asset"],
];

function useItems(base: string): TellMeItem[] {
  const { t } = useI18n();
  const groups = useNavGroups(base);
  const pages = groups.flatMap((group) =>
    group.links.map(([to, key]) => ({
      label: t(key),
      hint: t(group.label),
      to,
    })),
  );
  const actions = ACTIONS.map(([path, key]) => ({
    label: t(key),
    hint: t("tm.action"),
    to: `${base}/${path}`,
  }));
  return [...actions, ...pages];
}

function SearchIcon() {
  return (
    <svg
      aria-hidden="true"
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
    >
      <circle cx="6.75" cy="6.75" r="4.75" />
      <path d="M10.3 10.3 14 14" strokeLinecap="round" />
    </svg>
  );
}

export function TellMe({ base }: { base: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      // The physical Q key, so it also works where Alt+Q types a character (macOS).
      if (event.altKey && event.code === "KeyQ") {
        event.preventDefault();
        setOpen(true);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return (
    <>
      <button
        ref={button}
        type="button"
        className="tell-me-button"
        aria-keyshortcuts="Alt+Q"
        onClick={() => setOpen(true)}
      >
        <SearchIcon />
        <span>{t("tm.button")}</span>
        <kbd>Alt+Q</kbd>
      </button>
      {open ? (
        <TellMeDialog
          base={base}
          onClose={() => {
            setOpen(false);
            button.current?.focus();
          }}
        />
      ) : null}
    </>
  );
}

function TellMeDialog({
  base,
  onClose,
}: {
  base: string;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const items = useItems(base);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const found = matchItems(items, query).slice(0, 12);
  const current = Math.min(active, Math.max(found.length - 1, 0));

  function go(item: TellMeItem | undefined) {
    if (item) {
      onClose();
      void navigate(item.to);
    }
  }
  function onKey(event: ReactKeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive(Math.min(current + 1, found.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive(Math.max(current - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      go(found[current]);
    } else if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    } else if (event.key === "Tab") {
      event.preventDefault(); // the box keeps the focus until it is closed
    }
  }

  return (
    <div
      className="tell-me-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="tell-me"
        role="dialog"
        aria-modal="true"
        aria-label={t("tm.title")}
      >
        <div className="tell-me-input">
          <SearchIcon />
          <input
            // The box opens because the person asked for it, so the focus goes there.
            autoFocus
            role="combobox"
            aria-label={t("tm.title")}
            aria-expanded="true"
            aria-controls="tell-me-results"
            aria-autocomplete="list"
            aria-activedescendant={
              found.length ? `tell-me-${current}` : undefined
            }
            placeholder={t("tm.placeholder")}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
            onKeyDown={onKey}
          />
        </div>
        <ul id="tell-me-results" role="listbox" aria-label={t("tm.results")}>
          {found.map((item, i) => (
            <li
              key={`${item.to}-${item.label}`}
              id={`tell-me-${i}`}
              role="option"
              aria-selected={i === current}
              className={i === current ? "active" : ""}
              onMouseDown={(e) => {
                e.preventDefault();
                go(item);
              }}
              onMouseEnter={() => setActive(i)}
            >
              <span>{item.label}</span>
              <span className="muted">{item.hint}</span>
            </li>
          ))}
          {found.length ? null : (
            <li role="option" aria-selected="false" aria-disabled="true">
              {t("tm.none")}
            </li>
          )}
        </ul>
      </div>
    </div>
  );
}
