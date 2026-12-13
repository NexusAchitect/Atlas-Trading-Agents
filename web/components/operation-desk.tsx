"use client";

import { useOperation } from "../hooks/use-operation";
import { paperMissingText } from "../lib/operation";
import { DriftSection } from "./drift-section";
import { DuskFrame } from "./dusk-frame";
import { PaperOrdersSection } from "./paper-orders-section";
import { PositionsSection } from "./positions-section";
import { ReconciliationStatus } from "./reconciliation-status";

export function OperationDesk() {
  const operation = useOperation();
  const { signedIn, paper, paperMissing, ordersMissing } = operation;
  const missing = paperMissingText(paperMissing, ordersMissing);

  return (
    <DuskFrame
      title="Operação"
      lede="Ordens em paper, a conferência com a corretora e o desvio de cada estratégia contra o próprio backtest."
    >
      {operation.note && (
        <p className="note" role="alert">
          {operation.note}
        </p>
      )}
      {missing && (
        <p className="note" role="status">
          {missing}
        </p>
      )}
      {signedIn && !paperMissing && (
        <>
          <ReconciliationStatus
            view={paper?.reconciliation ?? null}
            loading={operation.paperLoading}
          />
          <DriftSection
            rows={paper?.strategies ?? []}
            ready={paper !== null}
            loading={operation.paperLoading}
          />
        </>
      )}
      {signedIn && !ordersMissing && (
        <PaperOrdersSection
          rows={operation.orders}
          ready={operation.ordersReady}
          loading={operation.ordersLoading}
          open={operation.open}
          watching={operation.watching}
          busy={operation.busy}
          cancellingId={operation.cancellingId}
          outcome={operation.outcome}
          note={operation.cancelNote}
          onCancel={operation.cancel}
        />
      )}
      <PositionsSection
        rows={operation.positions}
        ready={operation.positionsReady}
        failed={operation.positionsFailed}
      />
    </DuskFrame>
  );
}
