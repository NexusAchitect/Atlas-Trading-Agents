"use client";

import {
  Activity,
  Bot,
  Check,
  Landmark,
  Layers3,
  LayoutDashboard,
  LogOut,
  Plus,
  ShieldCheck,
  ShieldOff,
  Wallet,
} from "lucide-react";
import { ReactNode } from "react";
import { Page } from "../hooks/use-atlas-queries";
import { Copy } from "../lib/i18n";
import { Brand, Button } from "./ui";

const navigation = [
  ["overview", LayoutDashboard],
  ["agents", Bot],
  ["strategies", Layers3],
  ["orders", Activity],
  ["profile", ShieldCheck],
  ["brokers", Landmark],
  ["risk", ShieldOff],
  ["security", Wallet],
  ["audit", Check],
] as const;

export function WorkspaceFrame({
  c,
  page,
  email,
  verified,
  busy,
  killed,
  error,
  message,
  failed,
  loading,
  theme,
  onNav,
  onCreate,
  onLogout,
  onRefresh,
  children,
}: {
  c: Copy;
  page: Page;
  email: string;
  verified: boolean;
  busy: boolean;
  killed?: boolean;
  error: string;
  message: string;
  failed: { message: string } | null;
  loading: boolean;
  theme: ReactNode;
  onNav: (page: Page) => void;
  onCreate: () => void;
  onLogout: () => void;
  onRefresh: () => void;
  children: ReactNode;
}) {
  return (
    <div className="shell">
      <aside>
        <Brand />
        <div className="workspace">
          <small>{c.research}</small>
          <strong>
            Personal <span className="badge">SIM</span>
          </strong>
        </div>
        <nav>
          {navigation.map(([key, Icon]) => (
            <button
              key={key}
              className={page === key ? "active" : ""}
              onClick={() => onNav(key)}
            >
              <Icon size={17} />
              {c[key]}
            </button>
          ))}
          <a href="/mercado">Mercado</a>
          <a href="/laboratorio">Laboratório</a>
          <a href="/memoria">Memória</a>
          <a href="/aprovacao">Aprovação</a>
          <a href="/operacao">Operação</a>
        </nav>
        <div className="sidebar-foot">
          <p>{c.readonly}</p>
          <Button disabled={busy} onClick={onLogout}>
            <LogOut size={15} />
            {c.logout}
          </Button>
        </div>
      </aside>
      <main>
        <header>
          <small>Workspace / {c[page]}</small>
          <div className="header-actions">
            <span className="badge">{c.simulation}</span>
            {theme}
            <span className="tag user-email">{email}</span>
          </div>
        </header>
        <div className="content">
          <div className="heading">
            <div>
              <h1>{page === "overview" ? c.title : c[page]}</h1>
              <p>{c.subtitle}</p>
            </div>
            {["overview", "agents"].includes(page) && (
              <Button
                primary
                disabled={busy || !verified || killed}
                onClick={onCreate}
              >
                <Plus size={15} />
                {c.newAgent}
              </Button>
            )}
          </div>
          <div className="notice">
            <ShieldCheck size={18} />
            {c.notice}
          </div>
          {!verified && <div className="notice">{c.unverified}</div>}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          {message && (
            <p role="status" className="success">
              {message}
            </p>
          )}
          {failed && (
            <div role="alert" className="error">
              {failed.message}
              <Button onClick={onRefresh}>{c.refresh}</Button>
            </div>
          )}
          {loading && <div className="empty">{c.loading}</div>}
          {children}
          <footer>
            <span>ATLAS / {c.reconstruction}</span>
            <span>{c.readonly}</span>
          </footer>
        </div>
      </main>
    </div>
  );
}
