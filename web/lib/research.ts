import { ApiError } from "./api";
import { apiMessage } from "./session";
import { AuditorVerdict, Experiment } from "./types";
import { record, text, textList } from "./values";

export const DEFAULT_SYMBOL = "BTC/USDT";

/** What a finished cycle gave back, and how the screen should describe it. */
export type CycleOutcome = {
  experiment: Experiment;
  kind: "manual" | "generated" | "repeated";
};

const statusLabels: Record<string, string> = {
  queued: "Na fila",
  robust: "Robusto",
  rejected: "Reprovado",
};

const originLabels: Record<string, string> = {
  generator: "Gerador",
  human: "Manual",
};

const reasonLabels: Record<string, string> = {
  AUDIT: "Reprovado pelo auditor",
  AUDIT_INVALID: "Resposta do auditor fora do formato; reprovado por segurança",
  AUDIT_UNAVAILABLE:
    "O auditor não respondeu (falha no provedor do modelo); reprovado por segurança",
  ATTEMPT_PENALTY: "Tentativas demais com a mesma hipótese",
  REPEATED_HYPOTHESIS: "Hipótese repetida sem nota de mudança",
  EXIT_REQUIRED: "A estratégia não tem saída: falta venda ou stop",
  MIN_TRADES: "Operações insuficientes no teste",
  PROFIT_FACTOR: "Fator de lucro abaixo do mínimo",
  DRAWDOWN: "Rebaixamento acima do limite",
  DOUBLED_COST: "Sem lucro com os custos dobrados",
  LOOKAHEAD: "Falha na checagem de uso de dados futuros",
  ISOLATION_UNAVAILABLE:
    "Isolamento de código (bubblewrap) indisponível no servidor; o código não foi executado",
  SANDBOX_ERROR: "O código falhou ao rodar no sandbox",
  GENERATOR_INVALID:
    "O gerador devolveu uma proposta fora do formato; nada foi executado",
  GENERATOR_ERROR:
    "A chamada ao modelo falhou durante a geração; nada foi executado",
  WORKER_ERROR:
    "Erro inesperado do worker ao processar o experimento; veja o log do worker",
  NOT_ENOUGH_BARS: "Faltam candles completos para testar o experimento",
};

const SPEND_CAP =
  "O teto diário de gasto com o modelo foi atingido. Tente amanhã ou aumente LLM_DAILY_USD.";
const PROVIDER_FAILED =
  "O provedor do modelo falhou ou está inacessível. Confira LLM_BASE_URL, LLM_MODEL e a chave (LLM_API_KEY) no backend/.env e tente de novo.";
const SANDBOX_UNAVAILABLE =
  "O isolamento de código (bubblewrap) não está disponível no servidor. Por segurança, nenhum código gerado é executado. Instale o pacote bubblewrap na máquina da API; dentro do Docker padrão ele não funciona (veja docs/RISKS.md).";

export function statusLabel(status: string | null | undefined) {
  return (status && statusLabels[status]) || status || "—";
}

export function originLabel(origin: string | null | undefined) {
  return (origin && originLabels[origin]) || origin || "—";
}

/** Unknown codes, such as the summary of a memory lock, stay as sent. */
export function reasonLabel(code: string) {
  return reasonLabels[code] ?? code;
}

export function reasonsOf(result: unknown): string[] {
  return textList(record(result).reasons).filter(Boolean);
}

export function strategyOf(result: unknown): string {
  return text(record(result).strategy_id);
}

/** Null unless the stored verdict has the structured shape; older rows hold free text. */
export function auditorOf(result: unknown): AuditorVerdict | null {
  const auditor = record(record(result).auditor);
  if (auditor.verdict !== "approve" && auditor.verdict !== "reject")
    return null;
  return { verdict: auditor.verdict, defects: textList(auditor.defects) };
}

export function auditorLabel(auditor: AuditorVerdict) {
  return auditor.verdict === "approve" ? "Auditor aprovou" : "Auditor reprovou";
}

/**
 * `POST /research/propose` answers 201 with the stored experiment when the
 * generated hypothesis is already registered, and has no flag for it. A new
 * one always has the generator origin and an id the list has not shown yet.
 */
export function proposalKind(
  experiment: Experiment,
  listed: ReadonlySet<string>,
): CycleOutcome["kind"] {
  return experiment.origin === "human" || listed.has(experiment.id)
    ? "repeated"
    : "generated";
}

export function outcomeText({ experiment, kind }: CycleOutcome): string {
  const state = statusLabel(experiment.status);
  const quoted = experiment.hypothesis ? `: “${experiment.hypothesis}”` : "";
  const head =
    kind === "repeated"
      ? `A hipótese gerada repetiu uma já registrada${quoted}. Nenhum experimento novo foi criado. Estado do experimento existente: ${state}`
      : kind === "generated"
        ? `Hipótese gerada${quoted}. Estado devolvido: ${state}`
        : `Estado devolvido: ${state}`;
  const reasons = reasonsOf(experiment.result).map(reasonLabel);
  return reasons.length
    ? `${head}. Motivos: ${reasons.join("; ")}.`
    : `${head}.`;
}

/** Model failures that `/research/run` and `/research/propose` report alike. */
function modelError(error: ApiError): string {
  if (error.status === 429) return SPEND_CAP;
  if (error.status === 502 && error.message === "LLM request failed")
    return PROVIDER_FAILED;
  return "";
}

/** Message for a failed `POST /research/run`. */
export function runError(error: unknown): string {
  return (
    (error instanceof ApiError && modelError(error)) ||
    apiMessage(error, "Não foi possível registrar o experimento.")
  );
}

/** Message for a failed `POST /research/propose`: what happened and what to do. */
export function proposeError(error: unknown, symbol: string): string {
  if (!(error instanceof ApiError)) {
    return "Não foi possível falar com a API. Confira se ela está no ar e tente de novo.";
  }
  const detail = error.message;
  const model = modelError(error);
  if (model) return model;
  if (error.status === 401)
    return "Entre na simulação para gerar uma hipótese.";
  if (error.status === 409) {
    return "O modelo não está configurado. Defina LLM_API_KEY no backend/.env e reinicie a API.";
  }
  if (error.status === 422 && detail === "Not enough complete candles") {
    return `Faltam candles completos para ${symbol}. Ingira dados desse símbolo e confira a cobertura na tela Mercado.`;
  }
  if (
    error.status === 422 &&
    detail === "Generator returned an invalid proposal"
  ) {
    return "O modelo devolveu uma proposta fora do formato. Tente de novo.";
  }
  if (error.status === 503 && detail === "Strategy sandbox is unavailable") {
    return SANDBOX_UNAVAILABLE;
  }
  if (error.status >= 500) {
    return `A API falhou ou não respondeu a tempo (HTTP ${error.status}). O ciclo pode ter terminado no servidor: confira a lista antes de tentar de novo.`;
  }
  return `Não foi possível gerar a hipótese (HTTP ${error.status}): ${detail}`;
}
