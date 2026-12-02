// A collapsible section of a card or document page (#279): its title, and when it is closed the
// key values it holds, so a long page reads at a glance. Built on <details>, so it opens and closes
// with a click, Enter or Space and is announced as expandable.
import type { ReactNode } from "react";

export function FastTab({
  title,
  summary,
  open = true,
  children,
}: {
  title: string;
  /** What the section holds, shown beside the title (e.g. customer · date · payment). */
  summary?: ReactNode;
  open?: boolean;
  children: ReactNode;
}) {
  return (
    <details className="fasttab" open={open}>
      <summary>
        <span className="fasttab-title">{title}</span>
        {summary ? <span className="fasttab-summary">{summary}</span> : null}
      </summary>
      <div className="fasttab-body">{children}</div>
    </details>
  );
}
