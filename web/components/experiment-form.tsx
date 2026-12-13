"use client";

import { FormEvent, MouseEvent } from "react";
import { RunInput } from "../hooks/use-research";
import { DEFAULT_SYMBOL } from "../lib/research";

function symbolOf(data: FormData) {
  return String(data.get("symbol") || "").trim() || DEFAULT_SYMBOL;
}

export function ExperimentForm({
  busy,
  proposing,
  onRun,
  onPropose,
}: {
  busy: boolean;
  proposing: boolean;
  onRun: (input: RunInput) => void;
  onPropose: (symbol: string) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    onRun({
      hypothesis: String(data.get("hypothesis") || "").trim(),
      symbol: symbolOf(data),
      changeNote: String(data.get("change_note") || "").trim(),
    });
  }

  function propose(event: MouseEvent<HTMLButtonElement>) {
    const form = event.currentTarget.form;
    if (form) onPropose(symbolOf(new FormData(form)));
  }

  return (
    <form className="entry" onSubmit={submit}>
      <label>
        Hipótese
        <textarea name="hypothesis" required maxLength={2000} />
      </label>
      <label>
        Símbolo no contexto
        <input
          name="symbol"
          defaultValue={DEFAULT_SYMBOL}
          aria-label="Símbolo"
        />
      </label>
      <label>
        Nota de mudança
        <input name="change_note" maxLength={500} />
      </label>
      <div className="actions">
        <button type="submit" disabled={busy}>
          Registrar experimento
        </button>
        <button
          type="button"
          disabled={busy}
          aria-busy={proposing}
          aria-describedby="propose-hint"
          onClick={propose}
        >
          Gerar hipótese
        </button>
      </div>
      <p className="quiet" id="propose-hint">
        Gerar hipótese usa só o símbolo: o modelo propõe a hipótese e o código,
        o auditor revisa e o backtest decide.
      </p>
    </form>
  );
}
