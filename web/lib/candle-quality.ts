export type CandleBar = {
  timeframe: string;
  open_time: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume?: string | number;
  complete: boolean;
};

const FRAME_SECONDS: Record<string, number> = {
  "15m": 900,
  "1h": 3600,
  "4h": 14400,
  "1d": 86400,
};

function issuesFor(candles: CandleBar[]) {
  const reasons: string[] = [];
  const ordered = [...candles].sort(
    (a, b) => new Date(a.open_time).getTime() - new Date(b.open_time).getTime(),
  );
  const seen = new Set<string>();
  ordered.forEach((candle, index) => {
    const key = `${candle.timeframe}\0${candle.open_time}`;
    if (seen.has(key)) reasons.push("duplicata");
    seen.add(key);
    if (!candle.complete) reasons.push("barra incompleta");
    const high = Number(candle.high);
    const low = Number(candle.low);
    const open = Number(candle.open);
    const close = Number(candle.close);
    if (
      [high, low, open, close].every(Number.isFinite) &&
      (high < Math.max(open, close) || low > Math.min(open, close) || low > high)
    ) {
      reasons.push("faixa incoerente");
    }
    if (index > 0 && ordered[index - 1].timeframe === candle.timeframe) {
      const gap =
        (new Date(candle.open_time).getTime() -
          new Date(ordered[index - 1].open_time).getTime()) /
        1000;
      const step = FRAME_SECONDS[candle.timeframe];
      if (step && gap > step) reasons.push("lacuna");
    }
  });
  return [...new Set(reasons)];
}

export function qualityNote(
  symbol: string,
  candles: CandleBar[],
  quotedAt: string,
) {
  if (!candles.length) {
    return `Cobertura de ${symbol}: nenhum candle completo. Qualidade: sem barras fechadas para avaliar. O laboratório precisa de pelo menos 12.`;
  }
  const issues = issuesFor(candles);
  const coverage = `Cobertura de ${symbol}: ${
    candles.length === 1
      ? "1 candle completo"
      : `${candles.length} candles completos`
  }.`;
  const quality = issues.length
    ? `Qualidade: ${issues.join(", ")}.`
    : "Qualidade: sem duplicata, faixa incoerente ou lacuna maior que o timeframe.";
  const minimum =
    candles.length < 12
      ? " Ainda faltam barras para um ciclo de pesquisa (mínimo 12)."
      : "";
  const when = quotedAt
    ? ` Última cotação em ${new Date(quotedAt).toLocaleString("pt-BR")}.`
    : "";
  return `${coverage} ${quality}${minimum}${when}`;
}
