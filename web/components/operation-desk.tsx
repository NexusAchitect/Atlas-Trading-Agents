"use client";

import { useOperation } from "../hooks/use-operation";
import { liveReconciliationSummary } from "../lib/capital";
import { paperMissingText } from "../lib/operation";
import { AgentModes } from "./agent-modes";
import { DeskScreen } from "./desk-screen";
import { DriftSection } from "./drift-section";
import { FlattenPositions } from "./flatten-positions";
import { PaperOrdersSection } from "./paper-orders-section";
import { PositionsSection } from "./positions-section";
import { ReconciliationStatus } from "./reconciliation-status";

const LIVE_DRIFT =
  "O desvio compara o retorno médio por trade fechado no livro real com o backtest da própria estratégia. Fora da faixa, essa estratégia recua para paper.";

const title = "Operação";
const lede =
  "Ordens em paper e no capital real, a conferência com a corretora e o desvio de cada estratégia contra o próprio backtest.";

export function OperationDesk() {
  return (
    <DeskScreen route="/operacao" title={title} lede={lede}>
      <OperationBoard />
    </DeskScreen>
  );
}

function OperationBoard() {
  const operation = useOperation();
  const { signedIn, paper, paperMissing, ordersMissing } = operation;
  const missing = paperMissingText(paperMissing, ordersMissing);
  const cancellingMode = operation.cancelMode;

  return (
    <>
      {operation.note ? (
        <p className="note" role="alert">
          {operation.note}
        </p>
      ) : null}
      {missing && (
        <p className="note" role="status">
          {missing}
        </p>
      )}
      {signedIn && (
        <AgentModes
          agents={operation.agents}
          capital={operation.capital}
          loading={operation.agentsLoading || operation.capitalLoading}
        />
      )}
      {signedIn && !paperMissing && (
        <>
          <ReconciliationStatus
            view={paper?.reconciliation ?? null}
            loading={operation.paperLoading}
            title="Reconciliação do paper"
          />
          <DriftSection
            rows={paper?.strategies ?? []}
            ready={paper !== null}
            loading={operation.paperLoading}
            title="Desvio do paper"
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
          busy={operation.busy && cancellingMode === "PAPER"}
          cancellingId={operation.cancellingId}
          outcome={
            operation.outcome?.order.mode === "PAPER" ? operation.outcome : null
          }
          note={cancellingMode === "PAPER" ? operation.cancelNote : ""}
          onCancel={operation.cancel}
        />
      )}
      {signedIn && !operation.liveMissing && (
        <>
          <ReconciliationStatus
            view={operation.live?.reconciliation ?? null}
            loading={operation.liveLoading}
            title="Reconciliação do capital real"
            headingId="live-reconciliation-title"
            summary={liveReconciliationSummary}
          />
          <DriftSection
            rows={operation.live?.strategies ?? []}
            ready={operation.live !== null}
            loading={operation.liveLoading}
            title="Desvio do capital real"
            headingId="live-drift-title"
            lede={LIVE_DRIFT}
            empty="Nenhuma estratégia no capital real."
          />
        </>
      )}
      {signedIn && !operation.liveOrdersMissing && (
        <PaperOrdersSection
          rows={operation.liveOrders}
          ready={operation.liveOrdersReady}
          loading={operation.liveOrdersLoading}
          open={operation.liveOpen}
          watching={operation.watching}
          busy={operation.busy && cancellingMode === "LIVE"}
          cancellingId={operation.cancellingId}
          outcome={
            operation.outcome?.order.mode === "LIVE" ? operation.outcome : null
          }
          note={cancellingMode === "LIVE" ? operation.cancelNote : ""}
          onCancel={operation.cancel}
          title="Ordens no capital real"
          headingId="live-orders-title"
          empty="Nenhuma ordem no capital real."
          simulated={false}
        />
      )}
      {signedIn && operation.capital && (
        <FlattenPositions
          liveEnabled={operation.capital.live_enabled}
          positions={operation.capital.positions}
          busy={operation.flattenBusy}
          result={operation.flattenResult}
          note={operation.flattenNote}
          onFlatten={operation.flatten}
        />
      )}
      <PositionsSection
        rows={operation.positions}
        ready={operation.positionsReady}
        failed={operation.positionsFailed}
      />
    </>
  );
}
