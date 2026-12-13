import { ApiError } from "./api";
import { noticeFrom } from "./session";
import {
  OrderCancelResult,
  PaperOrder,
  PaperOrderState,
  PaperReconciliation,
  StrategyDrift,
} from "./types";
import { when } from "./values";

/** A cancelled order and what `POST /orders/{id}/cancel` answered for it. */
export type CancelOutcome = {
  order: PaperOrder;
  result: OrderCancelResult;
};

const OPEN_STATES: ReadonlySet<string> = new Set<PaperOrderState>([
  "QUEUED",
  "SUBMITTED",
  "PARTIAL",
]);

const orderStateLabels: Record<PaperOrderState, string> = {
  QUEUED: "Na fila",
  SUBMITTED: "Enviada",
  PARTIAL: "Parcial",
  FILLED: "Preenchida",
  REJECTED: "Rejeitada",
  EXPIRED: "Expirada",
  CANCELLED: "Cancelada",
};

const sideLabels: Record<string, string> = {
  BUY: "Compra",
  SELL: "Venda",
};

const strategyStatusLabels: Record<string, string> = {
  robust: "Robusta",
  paper: "Em paper",
  candidate: "Candidata",
  demoted: "Rebaixada",
  live_min: "Capital mínimo",
};

const divergenceLabels: Record<string, string> = {
  BALANCE: "saldo",
  ORDERS: "ordens abertas",
  POSITIONS: "posições",
};

const BROKER_UNREACHABLE = "BROKER_UNREACHABLE";
const DEMOTED = "demoted";

const SIGNED_OUT = "Entre na simulação para ver a operação.";
const API_UNREACHABLE =
  "Não foi possível falar com a API; veja se ela está no ar.";
const NO_AUTO_REFRESH =
  "Depois de uma falha a tela não se atualiza sozinha; recarregue a página para tentar de novo.";

const percentFormat = new Intl.NumberFormat("pt-BR", {
  style: "percent",
  minimumFractionDigits: 2,
  maximumFractionDigits: 3,
  signDisplay: "exceptZero",
});

const listFormat = new Intl.ListFormat("pt-BR", {
  style: "long",
  type: "conjunction",
});

export function isOpenOrder(order: Pick<PaperOrder, "state">) {
  return OPEN_STATES.has(order.state);
}

/** Unknown codes stay as sent. */
export function orderStateLabel(state: string | null | undefined) {
  const known: Record<string, string> = orderStateLabels;
  return (state && known[state]) || state || "—";
}

export function sideLabel(side: string | null | undefined) {
  return (side && sideLabels[side]) || side || "—";
}

export function strategyStatusLabel(status: string | null | undefined) {
  return (status && strategyStatusLabels[status]) || status || "—";
}

/**
 * Decimal sent as text, without the padding zeros. Works on the text itself,
 * so no digit is lost to floating point.
 */
export function decimal(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (/^-?0(\.0+)?E[+-]?\d+$/i.test(value)) return "0";
  if (!/^-?\d+\.\d+$/.test(value)) return value;
  const trimmed = value.replace(/0+$/, "").replace(/\.$/, "");
  return trimmed === "-0" ? "0" : trimmed;
}

/** Fraction sent as text (0.01 = 1%) as a signed percentage. */
export function percent(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const fraction = Number(value);
  return Number.isFinite(fraction) ? percentFormat.format(fraction) : value;
}

export function bandLabel(row: Pick<StrategyDrift, "low" | "high">): string {
  if (row.low === null || row.high === null) return "—";
  return `${percent(row.low)} a ${percent(row.high)}`;
}

/** "3 de 10" until the minimum is reached, then just the count. */
export function tradesLabel(
  row: Pick<StrategyDrift, "closed_trades" | "min_trades">,
): string {
  return row.closed_trades < row.min_trades
    ? `${row.closed_trades} de ${row.min_trades}`
    : String(row.closed_trades);
}

export type DriftVerdict = {
  text: string;
  /** Only when the API reported the drift. */
  drifted: boolean;
};

/**
 * Where the strategy stands against its own backtest. The API measures the
 * drift on every read; the worker demotes the strategy on its next pass, so
 * for a moment a drifted strategy still has its earlier status.
 */
export function driftVerdict(row: StrategyDrift): DriftVerdict {
  if (row.drifted) {
    return {
      text:
        row.status === DEMOTED
          ? "Fora da faixa — estratégia rebaixada. Os agentes em paper dela foram suspensos e as ordens abertas deles são canceladas."
          : "Fora da faixa — o worker rebaixa a estratégia na próxima passada: suspende os agentes em paper dela e cancela as ordens abertas deles.",
      drifted: true,
    };
  }
  if (row.baseline === null || row.low === null || row.high === null) {
    return {
      text: "Sem linha de base: o experimento de origem não tem dado comparável",
      drifted: false,
    };
  }
  if (row.closed_trades < row.min_trades) {
    return { text: "Aguardando trades", drifted: false };
  }
  if (row.realized === null) {
    return { text: "Sem retorno em paper para comparar", drifted: false };
  }
  return { text: "Dentro da faixa", drifted: false };
}

export type ReconciliationText = {
  /** What the last check found and what to do about it. */
  summary: string;
  /** When the last check, or the last attempt, ran; empty when it never did. */
  checked: string;
};

export function reconciliationText(
  view: PaperReconciliation,
): ReconciliationText {
  const at = when(view.checked_at, "pt-BR");
  const checked = at ? `Última conferência: ${at}.` : "";
  if (view.status === "ok") {
    return { summary: "O livro local bate com a corretora.", checked };
  }
  if (view.status === "diverged") {
    const what = view.reasons.map((code) => divergenceLabels[code] ?? code);
    const found = what.length ? ` Divergiu: ${listFormat.format(what)}.` : "";
    return {
      summary: `O livro local não bate com a corretora.${found} Os agentes em paper foram suspensos. Confira a conta na testnet antes de reativá-los.`,
      checked,
    };
  }
  if (view.reasons.includes(BROKER_UNREACHABLE)) {
    // The API stamps `checked_at` on a failed attempt too.
    return {
      summary:
        "A corretora não respondeu na última tentativa de conferência. Essa tentativa não suspendeu nenhum agente; o worker tenta de novo.",
      checked: at ? `Última tentativa: ${at}.` : "",
    };
  }
  return {
    summary:
      "Ainda não conferido. O worker confere quando há credenciais PAPER salvas e pelo menos um agente em paper; a primeira conferência espera não haver ordem aberta na corretora.",
    checked: "",
  };
}

/**
 * True when the API predates the route: the screen shows what it has. Neither
 * `GET /orders` nor `GET /operation/paper` answers 404 for any other reason.
 */
export function routeMissing(error: unknown): boolean {
  return (
    error instanceof ApiError && (error.status === 404 || error.status === 405)
  );
}

/** What an older API leaves out of the screen; empty when nothing is missing. */
export function paperMissingText(state: boolean, orders: boolean): string {
  const what = [
    ...(state ? ["a reconciliação", "o desvio por estratégia"] : []),
    ...(orders ? ["as ordens em paper"] : []),
  ];
  if (!what.length) return "";
  return `A API em uso não tem os dados de paper desta tela: ${listFormat.format(what)}. Atualize o backend para vê-los. As posições continuam abaixo.`;
}

/** Message for a failed load of the positions or of the session. */
export function loadError(error: unknown): string {
  return noticeFrom(error, SIGNED_OUT);
}

/** Message for a failed load, or a failed refresh, of the paper data. */
export function paperLoadError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return `${API_UNREACHABLE} ${NO_AUTO_REFRESH}`;
  }
  if (error.status === 401) return SIGNED_OUT;
  return `Não foi possível carregar os dados de paper (HTTP ${error.status}): ${error.message}. ${NO_AUTO_REFRESH}`;
}

function orderName(order: PaperOrder): string {
  return `Ordem de ${sideLabel(order.side).toLowerCase()} de ${order.symbol}`;
}

/** What happened to the order, from the state the cancel call gave back. */
export function cancelText({ order, result }: CancelOutcome): string {
  const name = orderName(order);
  if (result.state === "CANCELLED") {
    const filled =
      Number(result.filled_quantity) > 0
        ? ` A parte já preenchida (${decimal(result.filled_quantity)}) continua valendo.`
        : "";
    return `${name} cancelada.${filled}`;
  }
  if (result.state === "FILLED") {
    return `${name}: já tinha sido preenchida quando o cancelamento chegou à corretora. Nada foi cancelado.`;
  }
  // The broker may also report the order as expired or rejected on its side.
  return `${name}: a corretora já tinha encerrado a ordem (${orderStateLabel(result.state).toLowerCase()}). Nada foi cancelado.`;
}

/** Message for a failed `POST /orders/{id}/cancel`: what happened and what to do. */
export function cancelError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return `${API_UNREACHABLE} O pedido pode ter chegado mesmo assim: confira a lista antes de tentar de novo.`;
  }
  const detail = error.message;
  if (error.status === 401) return "Entre na simulação para cancelar a ordem.";
  if (error.status === 409 && detail === "Order is not open") {
    return "A ordem já não estava aberta. A lista foi atualizada.";
  }
  // One detail for three causes: the broker failed, it did not confirm the
  // cancellation, or there are no PAPER credentials to reach it with.
  if (error.status === 502 && detail === "Broker request failed") {
    return "A corretora não respondeu ou não confirmou o cancelamento. A ordem continua aberta; tente de novo. A API responde do mesmo jeito quando não há credenciais PAPER salvas: nesse caso, salve as credenciais antes de tentar.";
  }
  if (error.status === 404 && detail === "Order not found") {
    return "Ordem não encontrada. A lista foi atualizada.";
  }
  if (error.status === 403 && detail === "Verify your email first") {
    return "Verifique o e-mail da conta para poder cancelar ordens.";
  }
  // Other 404s come from the route itself (account or agent not found).
  if (
    error.status === 405 ||
    (error.status === 404 && detail === "Not Found")
  ) {
    return "A API em uso não tem o cancelamento de ordens. Atualize o backend.";
  }
  if (error.status >= 500) {
    return `A API falhou ou não respondeu a tempo (HTTP ${error.status}). O cancelamento pode ter chegado à corretora: confira a lista antes de tentar de novo.`;
  }
  return `Não foi possível cancelar a ordem (HTTP ${error.status}): ${detail}`;
}
