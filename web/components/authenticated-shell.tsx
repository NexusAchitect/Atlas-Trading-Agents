"use client";

import { ReactNode, useEffect, useState } from "react";
import { Page, useAtlasQueries } from "../hooks/use-atlas-queries";
import { api, ApiError, setCSRF } from "../lib/api";
import { copy, Lang } from "../lib/i18n";
import { flag } from "../lib/values";
import { DeskRoute } from "../lib/workspace-page";
import { Auth } from "./auth-screen";
import { ThemeControls } from "./theme-controls";
import { Button } from "./ui";
import { WorkspaceFrame } from "./workspace-frame";

function openPage(next: Page) {
  window.location.assign(`/?page=${next}`);
}

export function AuthenticatedShell({
  page,
  route,
  title,
  lede,
  children,
}: {
  page: Page;
  route?: DeskRoute;
  title: string;
  lede: string;
  children: ReactNode;
}) {
  const [lang, setLang] = useState<Lang>("pt");
  const [light, setLight] = useState(false);
  const [error, setError] = useState("");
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

  const theme = (
    <ThemeControls
      lang={lang}
      light={light}
      onLang={() => setLang(lang === "pt" ? "en" : "pt")}
      onLight={() => setLight(!light)}
    />
  );
  const current = session.data;

  async function logout() {
    setBusy(true);
    setError("");
    try {
      await api("/auth/logout", "POST");
      setCSRF("");
      qc.clear();
      await qc.invalidateQueries();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (session.isPending && !current)
    return <div className="empty">{c.loading}</div>;
  if (!current) {
    return (
      <div className={light ? "light" : ""}>
        <div className="auth-controls">{theme}</div>
        {session.error instanceof ApiError && session.error.status !== 401 ? (
          <div className="error">
            {session.error.message}
            <Button onClick={() => session.refetch()}>{c.refresh}</Button>
          </div>
        ) : null}
        <Auth c={c} onLogin={() => qc.invalidateQueries()} />
      </div>
    );
  }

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
        title={title}
        lede={lede}
        email={current.email}
        verified={current.verified}
        busy={busy}
        killed={flag(dashboard.data?.account.killed)}
        error={error}
        message=""
        failed={failed}
        loading={false}
        theme={theme}
        onNav={openPage}
        onCreate={() => openPage("agents")}
        onLogout={() => void logout()}
        onRefresh={() => qc.invalidateQueries()}
        route={route}
      >
        {children}
      </WorkspaceFrame>
    </div>
  );
}
