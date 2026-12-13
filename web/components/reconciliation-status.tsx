"use client";

import { reconciliationText } from "../lib/operation";
import { PaperReconciliation } from "../lib/types";

export function ReconciliationStatus({
  view,
  loading,
  title = "Reconciliação",
  headingId = "reconciliation-title",
  summary,
}: {
  view: PaperReconciliation | null;
  loading: boolean;
  title?: string;
  headingId?: string;
  /** Replaces the paper wording when this check is about another book. */
  summary?: (view: PaperReconciliation) => string;
}) {
  const text = view ? reconciliationText(view) : null;
  const shown = text && summary && view ? summary(view) : text?.summary;
  return (
    <section aria-labelledby={headingId} aria-busy={loading}>
      <h2 id={headingId}>{title}</h2>
      {loading && <p className="quiet">Carregando…</p>}
      {/* The time stays out of the live region: it changes at every check. */}
      <p role="status">{shown}</p>
      {text?.checked && <p className="quiet">{text.checked}</p>}
    </section>
  );
}
