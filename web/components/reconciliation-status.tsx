"use client";

import { reconciliationText } from "../lib/operation";
import { PaperReconciliation } from "../lib/types";

export function ReconciliationStatus({
  view,
  loading,
}: {
  view: PaperReconciliation | null;
  loading: boolean;
}) {
  const text = view ? reconciliationText(view) : null;
  return (
    <section aria-labelledby="reconciliation-title" aria-busy={loading}>
      <h2 id="reconciliation-title">Reconciliação</h2>
      {loading && <p className="quiet">Carregando…</p>}
      {/* The time stays out of the live region: it changes at every check. */}
      <p role="status">{text?.summary}</p>
      {text?.checked && <p className="quiet">{text.checked}</p>}
    </section>
  );
}
