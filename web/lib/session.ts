import { api, ApiError, setCSRF } from "./api";
import { readSession } from "./values";

export async function openSession() {
  const session = readSession(await api("/auth/session"));
  if (!session) throw new Error("Sessão incompleta");
  setCSRF(session.csrf_token);
  return session;
}

export function noticeFrom(error: unknown, signedOut: string) {
  if (error instanceof ApiError && error.status === 401) return signedOut;
  if (error instanceof Error && error.message) return error.message;
  return signedOut;
}

export function apiMessage(error: unknown, fallback: string) {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}
