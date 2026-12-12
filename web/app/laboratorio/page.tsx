"use client";

import { FormEvent } from "react";
import { DuskFrame } from "../../components/dusk-frame";
import { useResearch } from "../../hooks/use-research";

export default function LabPage() {
  const { rows, note, status, reasons, busy, run } = useResearch();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void run({
      hypothesis: String(data.get("hypothesis") || "").trim(),
      symbol: String(data.get("symbol") || "BTC/USDT").trim(),
      changeNote: String(data.get("change_note") || "").trim(),
    });
  }

  return (
    <DuskFrame
      title="Laboratório"
      lede="Cada hipótese fica registrada com o estado devolvido pelo ciclo. Uma reprovada só volta com mudança declarada."
    >
      {note && <p role="alert">{note}</p>}
      {status && (
        <p role="status">
          Estado devolvido: {status}
          {reasons ? `. Motivos: ${reasons}` : "."}
        </p>
      )}
      <form className="entry" onSubmit={submit}>
        <label>
          Hipótese
          <textarea name="hypothesis" required maxLength={2000} />
        </label>
        <label>
          Símbolo no contexto
          <input name="symbol" defaultValue="BTC/USDT" aria-label="Símbolo" />
        </label>
        <label>
          Nota de mudança
          <input name="change_note" maxLength={500} />
        </label>
        <button type="submit" disabled={busy}>
          Registrar experimento
        </button>
      </form>
      <table>
        <thead>
          <tr>
            <th>Hipótese</th>
            <th>Estado</th>
            <th>Hash</th>
            <th>Quando</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.hypothesis}</td>
              <td>{row.status}</td>
              <td>{row.code_hash?.slice(0, 12)}</td>
              <td>{new Date(row.created_at).toLocaleString("pt-BR")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </DuskFrame>
  );
}
