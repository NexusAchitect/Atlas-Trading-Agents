"use client";

import { useResearch } from "../hooks/use-research";
import { outcomeText } from "../lib/research";
import { DeskScreen } from "./desk-screen";
import { ExperimentForm } from "./experiment-form";
import { ExperimentTable } from "./experiment-table";

const title = "Laboratório";
const lede =
  "Cada hipótese fica registrada com o estado devolvido pelo ciclo. Uma reprovada só volta com mudança declarada.";

export function ResearchLab() {
  return (
    <DeskScreen route="/laboratorio" title={title} lede={lede}>
      <ResearchBoard />
    </DeskScreen>
  );
}

function ResearchBoard() {
  const { rows, ready, note, outcome, busy, proposing, queued, run, propose } =
    useResearch();

  return (
    <>
      {note ? <p role="alert">{note}</p> : null}
      <div role="status">
        {proposing ? (
          <p>
            Ciclo em andamento: o modelo propõe, o auditor revisa e o backtest
            decide. Pode levar até cerca de um minuto.
          </p>
        ) : null}
        {!busy && outcome ? <p>{outcomeText(outcome)}</p> : null}
      </div>
      <ExperimentForm
        busy={busy}
        proposing={proposing}
        onRun={run}
        onPropose={propose}
      />
      {queued > 0 ? (
        <p className="quiet">
          {queued === 1
            ? "1 experimento na fila."
            : `${queued} experimentos na fila.`}{" "}
          A lista se atualiza sozinha enquanto houver fila.
        </p>
      ) : null}
      {ready && !rows.length ? (
        <p className="quiet">Nenhum experimento registrado.</p>
      ) : null}
      <ExperimentTable rows={rows} />
    </>
  );
}
