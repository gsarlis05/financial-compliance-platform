// A list page's body (#278): a search box, a filter pane on the left (shown or hidden), a dense
// list, and a details pane on the right for the row chosen. Click a row or move with the arrow
// keys to choose it; Enter (or a double click) opens it.
import { type KeyboardEvent, type ReactNode, useRef, useState } from "react";
import { useI18n } from "../i18n/I18n";

export interface Column<T> {
  key: string;
  header: string;
  cell: (row: T) => ReactNode;
  amount?: boolean;
}

interface Props<T> {
  label: string;
  rows: T[];
  rowKey: (row: T) => string;
  columns: Column<T>[];
  /** The text the search box looks in, for one row. */
  searchText: (row: T) => string;
  filters?: ReactNode;
  /** How many filters are set, shown on the Filters button. */
  activeFilters?: number;
  details?: (row: T) => ReactNode;
  onOpen?: (row: T) => void;
  emptyText: string;
}

/** Rows whose text contains every word typed (any order, any case). */
export function searchRows<T>(
  rows: T[],
  text: (row: T) => string,
  query: string,
): T[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) {
    return rows;
  }
  return rows.filter((row) => {
    const hay = text(row).toLowerCase();
    return words.every((w) => hay.includes(w));
  });
}

export function ListView<T>({
  label,
  rows,
  rowKey,
  columns,
  searchText,
  filters,
  activeFilters = 0,
  details,
  onOpen,
  emptyText,
}: Props<T>) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [showFilters, setShowFilters] = useState(true);
  const [chosenKey, setChosenKey] = useState<string | null>(null);
  const body = useRef<HTMLTableSectionElement>(null);
  const shown = searchRows(rows, searchText, query);
  const chosen = shown.find((r) => rowKey(r) === chosenKey) ?? shown[0];

  function move(index: number) {
    const at = Math.max(0, Math.min(index, shown.length - 1));
    const next = shown[at];
    if (next) {
      setChosenKey(rowKey(next));
      body.current?.rows.item(at)?.focus();
    }
  }
  function onKey(event: KeyboardEvent<HTMLTableRowElement>, index: number) {
    if (event.target !== event.currentTarget) {
      return; // a link or button inside the row handles its own keys
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      move(index + 1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      move(index - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      move(0);
    } else if (event.key === "End") {
      event.preventDefault();
      move(shown.length - 1);
    } else if (event.key === "Enter" && onOpen) {
      event.preventDefault();
      onOpen(shown[index] as T);
    }
  }

  return (
    <div className="list-view">
      <div className="list-toolbar">
        <input
          type="search"
          aria-label={t("lv.search")}
          placeholder={t("lv.search")}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {filters ? (
          <button
            type="button"
            aria-expanded={showFilters}
            aria-controls="list-filters"
            onClick={() => setShowFilters(!showFilters)}
          >
            {t("lv.filters")}
            {activeFilters ? ` (${activeFilters})` : ""}
          </button>
        ) : null}
        <span className="muted" aria-live="polite">
          {t("lv.count")
            .replace("{shown}", String(shown.length))
            .replace("{total}", String(rows.length))}
        </span>
      </div>
      <div className="list-body">
        {filters && showFilters ? (
          <aside
            id="list-filters"
            className="filter-pane"
            aria-label={t("lv.filters")}
          >
            {filters}
          </aside>
        ) : null}
        <div className="list-grid table-scroll">
          {shown.length ? (
            <table aria-label={label}>
              <thead>
                <tr>
                  {columns.map((c) => (
                    <th
                      key={c.key}
                      scope="col"
                      className={c.amount ? "amount" : undefined}
                    >
                      {c.header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody ref={body}>
                {shown.map((row, index) => {
                  const key = rowKey(row);
                  const selected =
                    chosen !== undefined && rowKey(chosen) === key;
                  return (
                    <tr
                      key={key}
                      tabIndex={selected ? 0 : -1}
                      className={selected ? "selected" : undefined}
                      aria-current={selected ? "true" : undefined}
                      onClick={() => setChosenKey(key)}
                      onDoubleClick={() => onOpen?.(row)}
                      onKeyDown={(e) => onKey(e, index)}
                    >
                      {columns.map((c) => (
                        <td
                          key={c.key}
                          className={c.amount ? "amount" : undefined}
                        >
                          {c.cell(row)}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <p className="muted">{rows.length ? t("lv.noMatch") : emptyText}</p>
          )}
        </div>
        {details && chosen ? (
          <aside className="details-pane" aria-label={t("lv.details")}>
            {details(chosen)}
          </aside>
        ) : null}
      </div>
    </div>
  );
}

/** A label and value pair in a details pane. */
export function Fact({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="fact">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
