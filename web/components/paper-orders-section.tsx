"use client";

import { PaperOrder } from "../hooks/use-operation";
import { CancelOutcome, cancelText } from "../lib/operation";
import { PaperOrderTable } from "./paper-order-table";

const ORDER_LIMIT = 100;

export function PaperOrdersSection({
  rows,
  ready,
  loading,
  open,
  watching,
  busy,
  cancellingId,
  outcome,
  note,
  onCancel,
  simulated = true,
  title = "Ordens em paper",
  headingId = "paper-orders-title",
  empty = "Nenhuma ordem em paper.",
}: {
  rows: PaperOrder[];
  ready: boolean;
  loading: boolean;
  open: number;
  watching: boolean;
  busy: boolean;
  cancellingId: string;
  outcome: CancelOutcome | null;
  note: string;
  onCancel: (order: PaperOrder) => void;
  simulated?: boolean;
  title?: string;
  headingId?: string;
  empty?: string;
}) {
  return (
    <section aria-labelledby={headingId} aria-busy={loading}>
      <h2 id={headingId}>{title}</h2>
      {!busy && note && <p role="alert">{note}</p>}
      <div role="status">
        {busy && <p>Cancelando a ordem…</p>}
        {!busy && outcome && <p>{cancelText(outcome)}</p>}
      </div>
      {loading && <p className="quiet">Carregando…</p>}
      {open > 0 && (
        <p className="quiet">
          {open === 1 ? "1 ordem aberta." : `${open} ordens abertas.`}{" "}
          {watching
            ? "A lista se atualiza sozinha enquanto houver ordem aberta."
            : "A atualização automática parou."}
        </p>
      )}
      {rows.length >= ORDER_LIMIT && (
        <p className="quiet">
          A lista mostra as {ORDER_LIMIT} ordens mais recentes.
        </p>
      )}
      {ready && !rows.length && <p className="quiet">{empty}</p>}
      {rows.length > 0 && (
        <p className="quiet">
          A taxa está na moeda de cotação. Taxa cobrada em outra moeda (BNB, por
          exemplo) não entra nesse valor.
          {simulated &&
            " Em paper, quando a testnet não cobra, a taxa é simulada pela taker do instrumento."}
        </p>
      )}
      <PaperOrderTable
        rows={rows}
        labelledBy={headingId}
        busy={busy}
        cancellingId={cancellingId}
        onCancel={onCancel}
      />
    </section>
  );
}
