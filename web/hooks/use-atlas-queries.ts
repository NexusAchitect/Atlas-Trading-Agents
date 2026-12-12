"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, setCSRF } from "../lib/api";
import {
  Agent,
  Audit,
  Broker,
  Dashboard,
  Profile,
  Strategy,
} from "../lib/types";
import { readSession, readSessions } from "../lib/values";

export type Page =
  | "overview"
  | "agents"
  | "strategies"
  | "orders"
  | "profile"
  | "brokers"
  | "risk"
  | "security"
  | "audit";

export function useAtlasQueries(page: Page) {
  const qc = useQueryClient();
  const session = useQuery({
    queryKey: ["session"],
    queryFn: async () => {
      const s = readSession(await api("/auth/session"));
      if (!s) throw new Error("Sessão incompleta");
      setCSRF(s.csrf_token);
      return s;
    },
  });
  const logged = !!session.data;
  const dashboard = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<Dashboard>("/dashboard"),
    enabled: logged,
    refetchInterval: 3000,
  });
  const agents = useQuery({
    queryKey: ["agents"],
    queryFn: () => api<Agent[]>("/agents"),
    enabled: logged,
    refetchInterval: 5000,
  });
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => api<Strategy[]>("/catalog"),
    enabled: logged,
  });
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: () => api<Profile | null>("/profile"),
    enabled: logged,
  });
  const brokers = useQuery({
    queryKey: ["brokers"],
    queryFn: () => api<Broker[]>("/brokers"),
    enabled: logged && page === "brokers",
  });
  const audits = useQuery({
    queryKey: ["audit"],
    queryFn: () => api<Audit>("/audit"),
    enabled: logged && page === "audit",
  });
  const sessions = useQuery({
    queryKey: ["sessions"],
    queryFn: async () => readSessions(await api("/auth/sessions")),
    enabled: logged && page === "security",
  });
  return { qc, session, logged, dashboard, agents, catalog, profile, brokers, audits, sessions };
}
