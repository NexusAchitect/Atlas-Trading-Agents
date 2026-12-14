"use client";

import { FormEvent } from "react";
import { DeskScreen } from "../../components/desk-screen";
import { useMarket } from "../../hooks/use-market";
import { qualityNote } from "../../lib/candle-quality";

const title = "Cobertura do mercado";
const lede =
  "Candles completos que a estratégia pode ver. O candle em formação fica de fora.";

export default function MarketPage() {
  return (
    <DeskScreen route="/mercado" title={title} lede={lede}>
      <MarketBoard />
    </DeskScreen>
  );
}

function MarketBoard() {
  const { symbol, price, quotedAt, rows, total, note, ready, consult } =
    useMarket();
  const ordered = rows.toSorted(
    (a, b) => new Date(a.open_time).getTime() - new Date(b.open_time).getTime(),
  );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = String(
      new FormData(event.currentTarget).get("symbol") || symbol,
    );
    void consult(next.trim() || symbol);
  }

  return (
    <>
      <form className="row" onSubmit={submit}>
        <label>
          Símbolo
          <input name="symbol" defaultValue={symbol} aria-label="Símbolo" />
        </label>
        <button type="submit">Consultar</button>
      </form>
      {ready && !note ? (
        <p className="note">{qualityNote(symbol, ordered, quotedAt, total)}</p>
      ) : null}
      <p className="quiet">Último fechamento {price || "—"}</p>
      {note ? <p role="alert">{note}</p> : null}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Horário</th>
              <th>Prazo</th>
              <th>Abertura</th>
              <th>Máxima</th>
              <th>Mínima</th>
              <th>Fechamento</th>
              <th>Volume</th>
              <th>Completo</th>
            </tr>
          </thead>
          <tbody>
            {ordered.map((row) => (
              <tr key={`${row.timeframe}-${row.open_time}`}>
                <td>{new Date(row.open_time).toLocaleString("pt-BR")}</td>
                <td>{row.timeframe}</td>
                <td>{row.open}</td>
                <td>{row.high}</td>
                <td>{row.low}</td>
                <td>{row.close}</td>
                <td>{row.volume ?? "—"}</td>
                <td>{row.complete ? "sim" : "não"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
