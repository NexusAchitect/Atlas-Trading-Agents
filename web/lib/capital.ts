import { ApiError } from "./api";
import { decimal, percent } from "./operation";
import { CapitalView, PaperReconciliation, StepProposal } from "./types";

const listFormat = new Intl.ListFormat("pt-BR", {
  style: "long",
  type: "conjunction",
});

/** Known lock and refusal codes. An unknown code stays as the API sent it. */
const codeLabels: Record<string, string> = {
  LIVE_DISABLED: "capital real desligado",
  KILL_SWITCH: "pausa de emergência ligada",
  STRATEGY_NOT_READY: "estratégia ainda não é candidata",
  PAPER_TRADES: "faltam trades de paper",
  SLIPPAGE: "slippage de paper fora da tolerância",
  PAPER_WINDOW: "faltam dias de paper",
  HUMAN_APPROVAL: "sem aprovação humana em vigor",
  STRATEGY_NOT_LIVE: "estratégia fora do capital real",
  NO_BASELINE: "sem backtest próprio da estratégia",
  STEP_NOT_OPEN: "degrau ainda não aberto",
  ALERTS_OFF: "Telegram não configurado",
  WITHDRAW_ENABLED: "chave com permissão além de negociar",
  RECONCILIATION: "livro real divergente da corretora",
  AGENT_NOT_LIVE: "agente fora do capital real",
  AGENT_NOT_MONITORING: "agente não está monitorando",
  STEP_CAP: "acima do teto do degrau",
  STEP_EXPOSURE: "acima do que ainda cabe no degrau",
  FEE_IN_BASE: "taxa cobrada no ativo comprado",
  ALREADY_LIVE: "estratégia já opera capital real",
  LIVE_SLOT_TAKEN: "outra estratégia já ocupa o capital real",
  LIVE_BOOK_NOT_FLAT: "ainda há posição real aberta",
  TOP_STEP: "já está no último degrau",
  STEP_TRADES: "faltam trades reais no degrau",
  STEP_DAYS: "faltam dias no degrau",
  STEP_RESULT: "resultado do degrau não autoriza a subida",
  STEP_CHANGED: "o degrau mudou desde a proposta",
  EXIT_SELL_ONLY: "saída protetora só pode vender",
  FLATTEN_SELL_ONLY: "zeragem só pode vender",
  NO_POSITION: "sem posição suficiente para vender",
  NO_BROKER: "sem credencial para este modo",
  BROKER_MODE: "credencial do modo errado",
  VENUE_UNSUPPORTED: "corretora ainda não envia ordens",
  NOT_PRODUCTION: "conexão LIVE fora da Binance de produção",
  NOT_TESTNET: "conexão PAPER fora da testnet",
  LIVE_SPOT_ONLY: "capital real só opera à vista",
  PAPER_SPOT_ONLY: "paper só opera à vista",
  QUOTE_CURRENCY: "moeda de cotação diferente da do livro",
  EXCHANGE_FILTER: "fora do filtro da corretora",
  INSUFFICIENT_FUNDS: "saldo insuficiente na corretora",
  BROKER_AUTH: "a corretora recusou a chave",
  BROKER_REJECTED: "a corretora recusou a ordem",
  QUEUE_TIMEOUT: "expirou na fila antes de sair",
  SEND_UNCONFIRMED: "envio sem confirmação da corretora",
  NOT_AT_BROKER: "a corretora não encontrou a ordem",
  RETREAT: "cancelada pelo recuo para paper",
  STALE_MARKET_DATA: "cotação velha",
};

const purposeLabels: Record<string, string> = {
  STRATEGY: "Estratégia",
  FLATTEN: "Zeragem",
  EXIT: "Stop, alvo ou tempo",
};

const money = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "USD",
});

export function codeLabel(code: string) {
  return codeLabels[code] ?? code;
}

/** A list of codes as a sentence, or a dash when there is none. */
export function codeList(codes: string[] | null | undefined): string {
  if (!codes?.length) return "—";
  return listFormat.format(codes.map(codeLabel));
}

export function purposeLabel(purpose: string | null | undefined) {
  return (purpose && purposeLabels[purpose]) || purpose || "—";
}

/** USD from a decimal sent as text. An unreadable value stays as sent. */
export function usd(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const amount = Number(value);
  return Number.isFinite(amount) ? money.format(amount) : value;
}

export function ladderCurrent(view: Pick<CapitalView, "started_at" | "step">) {
  return view.started_at !== null ? view.step : null;
}

export function proposalSummary(proposal: StepProposal): string {
  const evidence = proposal.evidence;
  return [
    `De ${usd(evidence.from_cap)} para ${usd(evidence.to_cap)}.`,
    `${evidence.closed_trades} trades fechados (mínimo ${evidence.min_trades}) em ${evidence.days} dias (mínimo ${evidence.min_days}).`,
    `Resultado ${usd(evidence.pnl)}, aberto ${usd(evidence.unrealized)}, drawdown ${percent(evidence.drawdown)} (limite ${percent(evidence.max_drawdown)}).`,
  ].join(" ");
}

/**
 * A refusal whose detail is a comma-separated list of known codes becomes those
 * labels. Any other detail is shown as the API sent it.
 */
export function explainRefusal(detail: string): string {
  const parts = detail
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length && parts.every((part) => codeLabels[part])) {
    return listFormat.format(parts.map(codeLabel));
  }
  return detail;
}

export function capitalLoadError(error: unknown): string {
  if (error instanceof ApiError && error.status === 404) {
    return "Não há conta para mostrar o capital real.";
  }
  if (error instanceof ApiError && error.status === 401) {
    return "Entre na simulação para revisar o capital real.";
  }
  if (error instanceof ApiError) {
    return `Não foi possível carregar o capital real (HTTP ${error.status}): ${error.message}`;
  }
  return "Não foi possível falar com a API; veja se ela está no ar.";
}

export function decisionError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return "Não foi possível falar com a API. A decisão pode não ter sido registrada; recarregue antes de tentar de novo.";
  }
  if (error.status === 409 && error.message === "Proposal is not pending") {
    return "Essa proposta já não está pendente. A tela foi atualizada.";
  }
  if (error.status === 404) return "Proposta não encontrada. A tela foi atualizada.";
  if (error.status === 409) return explainRefusal(error.message);
  return `Não foi possível registrar a decisão (HTTP ${error.status}): ${error.message}`;
}

export function flattenError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return "Não foi possível falar com a API. O pedido pode ter sido registrado; confira as ordens antes de tentar de novo.";
  }
  if (error.status === 409 && error.message === "Live trading is disabled") {
    return "O capital real está desligado. Esta tela não liga a flag.";
  }
  if (error.status === 409 && error.message === "Live credentials are required") {
    return "Salve uma credencial LIVE antes de zerar as posições.";
  }
  if (error.status === 502) {
    return "A corretora não respondeu. Nada foi enfileirado; tente de novo.";
  }
  if (error.status === 422) {
    return "A confirmação não confere. Digite CLOSE_LIVE_POSITIONS.";
  }
  return `Não foi possível zerar (HTTP ${error.status}): ${error.message}`;
}

/** Wording for the real book. The paper screen keeps its own text. */
export function liveReconciliationSummary(view: PaperReconciliation): string {
  if (view.status === "ok") return "O livro real bate com a corretora.";
  if (view.status === "diverged") {
    const found = view.reasons.length
      ? ` Motivos: ${listFormat.format(view.reasons.map(codeLabel))}.`
      : "";
    return `O livro real não bate com a corretora.${found} Os agentes em capital real foram suspensos e novas ordens não saem.`;
  }
  if (view.reasons.includes("BROKER_UNREACHABLE")) {
    return "A corretora não respondeu na última tentativa. Essa tentativa não suspendeu nenhum agente; o worker tenta de novo.";
  }
  return "O livro real ainda não foi ancorado. A primeira conferência acontece no worker, com a flag ligada e a credencial LIVE salva.";
}

export { decimal };
