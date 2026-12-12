"use client";

import { FormEvent } from "react";
import { DuskFrame } from "../../components/dusk-frame";
import { useApproval } from "../../hooks/use-approval";

export default function ApprovalPage() {
  const { rows, note, status, evidence, busy, approve } = useApproval();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const strategyId = String(new FormData(event.currentTarget).get("strategy_id") || "");
    void approve(strategyId);
  }

  return (
    <DuskFrame
      title="Aprovação"
      lede="A confirmação humana é uma das travas. O detalhe devolvido pela API é a evidência do que ainda falta. A flag de capital real não muda nesta tela."
    >
      {note && <p role="alert">{note}</p>}
      {status && (
        <p role="status">
          Estado registrado: {status}.{evidence ? ` ${evidence}` : ""} A
          confirmação não liga a execução com capital real.
        </p>
      )}
      <table>
        <thead>
          <tr>
            <th>Estratégia</th>
            <th>Estado</th>
            <th>Identificador</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.name}</td>
              <td>{row.status}</td>
              <td>{row.id}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="entry" onSubmit={submit}>
        {rows.length ? (
          <label>
            Estratégia
            <select name="strategy_id" defaultValue={rows[0].id} required>
              {rows.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.name} · {row.status}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <label>
            Identificador da estratégia
            <input name="strategy_id" required />
          </label>
        )}
        <button type="submit" disabled={busy}>
          Aprovar para capital mínimo
        </button>
      </form>
    </DuskFrame>
  );
}
