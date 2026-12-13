"use client";

import { usd } from "../lib/capital";
import { Agent, CapitalView } from "../lib/types";

const modeLabels: Record<string, string> = {
  SIMULATION: "Simulação",
  PAPER: "Paper",
  LIVE: "Capital real",
};

export function AgentModes({
  agents,
  capital,
  loading,
}: {
  agents: Agent[];
  capital: CapitalView | null;
  loading: boolean;
}) {
  const onStep = capital?.started_at != null;
  return (
    <section aria-labelledby="agent-modes-title" aria-busy={loading}>
      <h2 id="agent-modes-title">Modo e degrau</h2>
      <p className="quiet">
        O degrau é da conta, não de cada agente.
        {onStep && capital
          ? ` Aberto no degrau ${capital.step}, teto ${usd(capital.cap)}.`
          : " Nenhum degrau aberto."}
      </p>
      {loading && <p className="quiet">Carregando…</p>}
      {!loading && !agents.length && <p className="quiet">Nenhum agente.</p>}
      {agents.length > 0 && (
        <div className="table-wrap">
          <table className="ledger" aria-labelledby="agent-modes-title">
            <thead>
              <tr>
                <th scope="col">Agente</th>
                <th scope="col">Instrumento</th>
                <th scope="col">Modo</th>
                <th scope="col">Degrau da conta</th>
              </tr>
            </thead>
            <tbody>
              {agents.map((agent) => (
                <tr key={agent.id}>
                  <td>{agent.name || agent.id}</td>
                  <td>{agent.symbol || "—"}</td>
                  <td>{modeLabels[agent.mode || ""] || agent.mode || "—"}</td>
                  <td>
                    {agent.mode === "LIVE" && onStep && capital
                      ? `${capital.step} · ${usd(capital.cap)}`
                      : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
