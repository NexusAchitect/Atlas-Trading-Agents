import { Session, SessionRow } from "./types";

export function record(value: unknown): Record<string, unknown> {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return {};
}

export function text(value: unknown, fallback = ""): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return fallback;
}

export function flag(value: unknown): boolean {
  return value === true;
}

export function amount(value: unknown): string | number {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string") return value;
  return 0;
}

export function textList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

export function when(value: unknown, locale: string): string {
  if (typeof value !== "string" && typeof value !== "number") return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString(locale);
}

export function readSession(value: unknown): Session | null {
  const row = record(value);
  if (typeof row.email !== "string" || typeof row.csrf_token !== "string") return null;
  if (typeof row.verified !== "boolean" || typeof row.mfa_enabled !== "boolean") return null;
  return {
    email: row.email,
    verified: row.verified,
    mfa_enabled: row.mfa_enabled,
    csrf_token: row.csrf_token,
  };
}

export function readSessions(value: unknown): SessionRow[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    const row = record(item);
    if (typeof row.id !== "string") return [];
    if (typeof row.created_at !== "string" || typeof row.expires_at !== "string") return [];
    return [{ id: row.id, created_at: row.created_at, expires_at: row.expires_at }];
  });
}

export function recoveryCodes(value: unknown): string[] {
  return textList(record(value).recovery_codes);
}

export function experimentEvidence(value: unknown): string {
  const row = record(value);
  const nested = record(row.result);
  const source = Object.keys(nested).length ? { ...row, ...nested } : row;
  const parts: string[] = [];
  const equity = text(source.equity);
  if (equity) parts.push(`patrimônio ${equity}`);
  const drawdown = text(source.drawdown);
  if (drawdown) parts.push(`rebaixamento ${drawdown}`);
  const reasons = textList(source.reasons);
  if (reasons.length) parts.push(`motivos ${reasons.join(", ")}`);
  const status = text(source.status);
  if (status) parts.push(`estado ${status}`);
  const attempts = text(source.attempts);
  if (attempts) parts.push(`tentativas ${attempts}`);
  if (parts.length) return `Evidência do experimento: ${parts.join("; ")}.`;
  if (!Object.keys(row).length) return "";
  const raw = JSON.stringify(value);
  if (!raw || raw === "{}") return "";
  return `Evidência do experimento: ${raw.slice(0, 500)}.`;
}

export function paperEvidence(value: unknown): string {
  const row = record(value);
  const met = row.window_met;
  if (typeof met !== "boolean") return "";
  const filled = text(row.filled_trades);
  if (!filled) return "";
  const trades =
    filled === "1" ? "1 operação preenchida" : `${filled} operações preenchidas`;
  const window = met
    ? "a janela de 30 dias foi cumprida"
    : "a janela de 30 dias não foi cumprida";
  return `Paper: ${trades}; ${window}.`;
}
