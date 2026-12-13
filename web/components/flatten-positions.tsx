"use client";

import { FormEvent, useState } from "react";
import { usd } from "../lib/capital";
import { decimal } from "../lib/operation";
import { FlattenResult, LivePosition } from "../lib/types";

const PHRASE = "CLOSE_LIVE_POSITIONS";

export function FlattenPositions({
  liveEnabled,
  positions,
  busy,
  result,
  note,
  onFlatten,
}: {
  liveEnabled: boolean;
  positions: LivePosition[];
  busy: boolean;
  result: FlattenResult | null;
  note: string;
  onFlatten: () => void;
}) {
  const [typed, setTyped] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (typed !== PHRASE) return;
    setTyped("");
    onFlatten();
  }

  return (
    <section aria-labelledby="flatten-title">
      <h2 id="flatten-title">Zerar posições reais</h2>
      <p className="quiet">
        Enfileira uma venda a mercado por posição real. Não exige a pausa
        antes, e não liga a flag. Digite {PHRASE} para confirmar.
      </p>
      {!liveEnabled && (
        <p>O capital real está desligado. Esta tela não liga a flag.</p>
      )}
      {positions.length > 0 && (
        <ul>
          {positions.map((position) => (
            <li key={position.id}>
              {position.symbol}: {decimal(position.quantity)} a custo{" "}
              {usd(position.cost)}
            </li>
          ))}
        </ul>
      )}
      {liveEnabled && !positions.length && (
        <p className="quiet">Nenhuma posição real aberta.</p>
      )}
      {note && <p role="alert">{note}</p>}
      {result && (
        <p role="status">
          {result.orders.length
            ? `${result.orders.length} venda(s) enfileirada(s).`
            : "Nenhuma venda enfileirada."}
          {result.skipped.length
            ? ` Sem saldo vendável: ${result.skipped.join(", ")}.`
            : ""}
        </p>
      )}
      <form className="entry" onSubmit={submit}>
        <label>
          Confirmação
          <input
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            autoComplete="off"
            spellCheck={false}
            disabled={!liveEnabled}
          />
        </label>
        <button type="submit" disabled={!liveEnabled || busy || typed !== PHRASE}>
          Zerar posições reais
        </button>
      </form>
    </section>
  );
}
