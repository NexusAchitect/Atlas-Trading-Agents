"use client";

import { codeList } from "../lib/capital";
import { strategyStatusLabel } from "../lib/operation";
import { StrategyGate } from "../lib/types";

export function StrategyGates({ rows }: { rows: StrategyGate[] }) {
  return (
    <section aria-labelledby="gates-title">
      <h2 id="gates-title">Travas por estratégia</h2>
      <p className="quiet">
        Aprovação é o que impediria autorizar o capital mínimo agora. Envio é o
        que impediria uma ordem real de sair agora.
      </p>
      {!rows.length && <p className="quiet">Nenhuma estratégia.</p>}
      {rows.length > 0 && (
        <div className="table-wrap">
          <table className="ledger" aria-labelledby="gates-title">
            <thead>
              <tr>
                <th scope="col">Estratégia</th>
                <th scope="col">Estado</th>
                <th scope="col">Agentes em capital real</th>
                <th scope="col">Aprovação</th>
                <th scope="col">Envio</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.strategy_id}>
                  <td>{row.name}</td>
                  <td>{strategyStatusLabel(row.status)}</td>
                  <td>{row.live_agents}</td>
                  <td>{codeList(row.approval_blockers)}</td>
                  <td>{codeList(row.send_blockers)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
