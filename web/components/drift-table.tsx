"use client";

import {
  bandLabel,
  driftVerdict,
  percent,
  strategyStatusLabel,
  tradesLabel,
} from "../lib/operation";
import { StrategyDrift } from "../lib/types";

function DriftRow({ row }: { row: StrategyDrift }) {
  const verdict = driftVerdict(row);
  return (
    <tr>
      <td title={row.strategy_id}>{row.name}</td>
      <td>{strategyStatusLabel(row.status)}</td>
      <td>{tradesLabel(row)}</td>
      <td>{percent(row.baseline)}</td>
      <td>{bandLabel(row)}</td>
      <td>{percent(row.realized)}</td>
      <td>
        {verdict.drifted ? <strong>{verdict.text}</strong> : verdict.text}
      </td>
    </tr>
  );
}

export function DriftTable({
  rows,
  labelledBy,
}: {
  rows: StrategyDrift[];
  labelledBy: string;
}) {
  return (
    <div className="table-wrap">
      <table className="ledger" aria-labelledby={labelledBy}>
        <thead>
          <tr>
            <th scope="col">Estratégia</th>
            <th scope="col">Estado</th>
            <th scope="col">Trades fechados</th>
            <th scope="col">Retorno médio no backtest</th>
            <th scope="col">Faixa aceita</th>
            <th scope="col">Retorno médio em paper</th>
            <th scope="col">Situação</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <DriftRow key={row.strategy_id} row={row} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
