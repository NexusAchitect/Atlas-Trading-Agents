"use client";

import { StrategyDrift } from "../lib/types";
import { DriftTable } from "./drift-table";

export function DriftSection({
  rows,
  ready,
  loading,
  title = "Desvio por estratégia",
  headingId = "drift-title",
  lede = "O desvio compara o retorno médio por trade fechado em paper com o do backtest que publicou a própria estratégia. A comparação só vale depois do mínimo de trades fechados; fora da faixa aceita, só essa estratégia é rebaixada.",
  empty = "Nenhuma estratégia em paper.",
}: {
  rows: StrategyDrift[];
  ready: boolean;
  loading: boolean;
  title?: string;
  headingId?: string;
  lede?: string;
  empty?: string;
}) {
  return (
    <section aria-labelledby={headingId} aria-busy={loading}>
      <h2 id={headingId}>{title}</h2>
      <p className="quiet">{lede}</p>
      {loading && <p className="quiet">Carregando…</p>}
      {ready && !rows.length && <p className="quiet">{empty}</p>}
      <DriftTable rows={rows} labelledBy={headingId} />
    </section>
  );
}
