"use client";

import { StrategyDrift } from "../lib/types";
import { DriftTable } from "./drift-table";

export function DriftSection({
  rows,
  ready,
  loading,
}: {
  rows: StrategyDrift[];
  ready: boolean;
  loading: boolean;
}) {
  return (
    <section aria-labelledby="drift-title" aria-busy={loading}>
      <h2 id="drift-title">Desvio por estratégia</h2>
      <p className="quiet">
        O desvio compara o retorno médio por trade fechado em paper com o do
        backtest que publicou a própria estratégia. A comparação só vale depois
        do mínimo de trades fechados; fora da faixa aceita, só essa estratégia é
        rebaixada.
      </p>
      {loading && <p className="quiet">Carregando…</p>}
      {ready && !rows.length && (
        <p className="quiet">Nenhuma estratégia em paper.</p>
      )}
      <DriftTable rows={rows} labelledBy="drift-title" />
    </section>
  );
}
