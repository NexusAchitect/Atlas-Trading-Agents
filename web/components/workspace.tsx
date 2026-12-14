"use client";

import { useEffect, useState } from "react";
import { Page, useAtlasQueries } from "../hooks/use-atlas-queries";
import { api, ApiError, setCSRF } from "../lib/api";
import { Session } from "../lib/types";
import { flag } from "../lib/values";
import { copy, Lang } from "../lib/i18n";
import { AgentsSection } from "./agents-section";
import { AuditSection } from "./audit-section";
import { Auth } from "./auth-screen";
import { BrokersSection } from "./brokers-section";
import { OrdersSection } from "./orders-section";
import { OverviewSection } from "./overview-section";
import { ProfileSection } from "./profile-section";
import { RiskSection } from "./risk-section";
import { RecoveryCodes, SecuritySection } from "./security-section";
import { StrategiesSection } from "./strategies-section";
import { ThemeControls } from "./theme-controls";
import { Button } from "./ui";
import { WorkspaceFrame } from "./workspace-frame";

export function Workspace({
  initialPage = "overview",
}: {
  initialPage?: Page;
}) {
  const [lang, setLang] = useState<Lang>("pt");
  const [light, setLight] = useState(false);
  const [page, setPage] = useState<Page>(initialPage);
  const [create, setCreate] = useState(false);
  const [selected, setSelected] = useState("");
  const [orderKey, setOrderKey] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [pinned, setPinned] = useState<Session | null>(null);
  const [busy, setBusy] = useState(false);
  const c = copy[lang];
  const {
    qc,
    session,
    dashboard,
    agents,
    catalog,
    profile,
    brokers,
    audits,
    sessions,
  } = useAtlasQueries(page);
  useEffect(() => {
    document.documentElement.lang = lang === "pt" ? "pt-BR" : "en";
  }, [lang]);
  useEffect(() => {
    if (session.data) setPinned(session.data);
  }, [session.data]);
  const current = session.data ?? (recoveryCodes ? pinned : null);
  async function action(fn: () => Promise<unknown>, success = c.saved) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await fn();
      if (result === false) return;
      setMessage(success);
      await qc.invalidateQueries();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function nav(next: Page) {
    setPage(next);
    setCreate(false);
    setSelected("");
    setError("");
    setMessage("");
  }
  const theme = (
    <ThemeControls
      lang={lang}
      light={light}
      onLang={() => setLang(lang === "pt" ? "en" : "pt")}
      onLight={() => setLight(!light)}
    />
  );
  if (session.isPending && !current) return <div className="empty">{c.loading}</div>;
  if (!current)
    return (
      <div className={light ? "light" : ""}>
        <div className="auth-controls">{theme}</div>
        {session.error instanceof ApiError && session.error.status !== 401 && (
          <div className="error">
            {session.error.message}
            <Button onClick={() => session.refetch()}>{c.refresh}</Button>
          </div>
        )}
        <Auth c={c} onLogin={() => qc.invalidateQueries()} />
      </div>
    );
  const d = dashboard.data;
  const list = agents.data || [];
  const failed =
    dashboard.error ||
    agents.error ||
    catalog.error ||
    profile.error ||
    brokers.error ||
    audits.error ||
    sessions.error;
  return (
    <div className={light ? "light" : ""}>
      <WorkspaceFrame
        c={c}
        page={page}
        email={current.email}
        verified={current.verified}
        busy={busy}
        killed={flag(d?.account.killed)}
        error={error}
        message={message}
        failed={recoveryCodes ? null : failed}
        loading={dashboard.isPending}
        theme={theme}
        onNav={nav}
        onCreate={() => {
          setCreate(true);
          setPage("agents");
        }}
        onLogout={() =>
          action(async () => {
            await api("/auth/logout", "POST");
            setCSRF("");
            qc.clear();
          }, "")
        }
        onRefresh={() => qc.invalidateQueries()}
      >
        {recoveryCodes && page !== "security" && (
          <RecoveryCodes
            c={c}
            codes={recoveryCodes}
            onHide={() => {
              setRecoveryCodes(null);
              qc.clear();
            }}
          />
        )}
        {page === "overview" && d && (
          <OverviewSection
            c={c}
            lang={lang}
            dashboard={d}
            agents={list}
            busy={busy}
            run={action}
            onNavigateAgents={() => nav("agents")}
            onSimulate={(id) => {
              setPage("orders");
              setSelected(id);
              setOrderKey(crypto.randomUUID());
            }}
          />
        )}
        {page === "agents" && (
          <AgentsSection
            c={c}
            agents={list}
            catalog={catalog.data || []}
            create={create}
            busy={busy}
            killed={flag(d?.account.killed)}
            run={action}
            onClose={() => setCreate(false)}
            onSimulate={(id) => {
              setPage("orders");
              setSelected(id);
              setOrderKey(crypto.randomUUID());
            }}
          />
        )}
        {page === "strategies" && (
          <StrategiesSection
            c={c}
            catalog={catalog.data || []}
            verified={current.verified}
            onCreate={() => {
              setCreate(true);
              setPage("agents");
            }}
          />
        )}
        {page === "orders" && (
          <OrdersSection
            c={c}
            lang={lang}
            dashboard={d}
            agents={list}
            selected={selected}
            orderKey={orderKey}
            busy={busy}
            run={action}
            onBack={() => setSelected("")}
            onRotate={() => setOrderKey(crypto.randomUUID())}
          />
        )}
        {page === "profile" && (
          <ProfileSection
            c={c}
            lang={lang}
            profile={profile.data}
            busy={busy}
            verified={current.verified}
            run={action}
          />
        )}
        {page === "brokers" && (
          <BrokersSection c={c} brokers={brokers.data || []} />
        )}
        {page === "risk" && d && (
          <RiskSection c={c} dashboard={d} busy={busy} run={action} />
        )}
        {page === "security" && (
          <SecuritySection
            c={c}
            session={current}
            sessions={sessions.data || []}
            busy={busy}
            run={action}
            codes={recoveryCodes}
            onCodes={setRecoveryCodes}
          />
        )}
        {page === "audit" && audits.data && (
          <AuditSection c={c} audit={audits.data} />
        )}
      </WorkspaceFrame>
    </div>
  );
}
