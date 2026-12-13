"use client";

import { useResearch } from "../hooks/use-research";
import { outcomeText } from "../lib/research";
import { DuskFrame } from "./dusk-frame";
import { ExperimentForm } from "./experiment-form";
import { ExperimentTable } from "./experiment-table";

export function ResearchLab() {
  const { rows, ready, note, outcome, busy, proposing, queued, run, propose } =
    useResearch();

  return (
    <DuskFrame
      title="Laboratório"
      lede="Cada hipótese fica registrada com o estado devolvido pelo ciclo. Uma reprovada só volta com mudança declarada."
    >
      {note && <p role="alert">{note}</p>}
      <div role="status">
        {proposing && (
          <p>
            Ciclo em andamento: o modelo propõe, o auditor revisa e o backtest
            decide. Pode levar até cerca de um minuto.
          </p>
        )}
        {!busy && outcome && <p>{outcomeText(outcome)}</p>}
      </div>
      <ExperimentForm
        busy={busy}
        proposing={proposing}
        onRun={run}
        onPropose={propose}
      />
      {queued > 0 && (
        <p className="quiet">
          {queued === 1
            ? "1 experimento na fila."
            : `${queued} experimentos na fila.`}{" "}
          A lista se atualiza sozinha enquanto houver fila.
        </p>
      )}
      {ready && !rows.length && (
        <p className="quiet">Nenhum experimento registrado.</p>
      )}
      <ExperimentTable rows={rows} />
    </DuskFrame>
  );
}
