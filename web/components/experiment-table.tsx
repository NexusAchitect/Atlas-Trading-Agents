"use client";

import { Experiment } from "../hooks/use-research";
import {
  auditorLabel,
  auditorOf,
  originLabel,
  reasonLabel,
  reasonsOf,
  statusLabel,
  strategyOf,
} from "../lib/research";
import { when } from "../lib/values";

function Assessment({ row }: { row: Experiment }) {
  const auditor = auditorOf(row.result);
  const reasons = reasonsOf(row.result);
  if (row.status === "queued") {
    return <span className="quiet">Aguardando o ciclo</span>;
  }
  if (!auditor && !reasons.length) return <>—</>;
  return (
    <>
      {auditor && <p>{auditorLabel(auditor)}</p>}
      {auditor && auditor.defects.length > 0 && (
        <>
          <p className="quiet">Defeitos apontados</p>
          <ul>
            {auditor.defects.map((defect, index) => (
              <li key={`${index}-${defect}`}>{defect}</li>
            ))}
          </ul>
        </>
      )}
      {reasons.length > 0 && (
        <>
          <p className="quiet">Motivos</p>
          <ul>
            {reasons.map((code, index) => (
              <li key={`${index}-${code}`}>{reasonLabel(code)}</li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function ExperimentRow({ row }: { row: Experiment }) {
  const strategyId = strategyOf(row.result);
  return (
    <tr>
      <td>{row.hypothesis}</td>
      <td>{originLabel(row.origin)}</td>
      <td>
        {statusLabel(row.status)}
        {strategyId && (
          <p className="quiet" title={strategyId}>
            Virou estratégia {strategyId.slice(0, 8)}
          </p>
        )}
      </td>
      <td>
        <Assessment row={row} />
      </td>
      <td>{row.code_hash?.slice(0, 12)}</td>
      <td>{when(row.created_at, "pt-BR") || "—"}</td>
    </tr>
  );
}

export function ExperimentTable({ rows }: { rows: Experiment[] }) {
  return (
    <div className="table-wrap">
      <table className="experiments">
        <thead>
          <tr>
            <th>Hipótese</th>
            <th>Origem</th>
            <th>Estado</th>
            <th>Avaliação</th>
            <th>Hash</th>
            <th>Quando</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <ExperimentRow key={row.id} row={row} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
