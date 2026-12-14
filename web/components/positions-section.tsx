"use client";

import { RealizedPosition } from "../hooks/use-operation";
import { money } from "./ui";

export function PositionsSection({
  rows,
  ready,
  failed,
}: {
  rows: RealizedPosition[];
  ready: boolean;
  failed: boolean;
}) {
  const realized = rows.reduce(
    (sum, row) => sum + Number(row.realized || 0),
    0,
  );
  return (
    <section aria-labelledby="positions-title">
      <h2 id="positions-title">Posições</h2>
      {ready && !failed ? <p>Resultado realizado {money(realized)}</p> : null}
      <div className="table-wrap">
        <table aria-labelledby="positions-title">
          <thead>
            <tr>
              <th scope="col">Instrumento</th>
              <th scope="col">Quantidade</th>
              <th scope="col">Custo</th>
              <th scope="col">Realizado</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.symbol}</td>
                <td>{row.quantity}</td>
                <td>{money(row.cost)}</td>
                <td>{money(row.realized || 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {ready && !rows.length && !failed ? (
        <p className="quiet">Nenhuma posição registrada.</p>
      ) : null}
    </section>
  );
}
