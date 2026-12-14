"use client";

import {
  Activity,
  BadgeCheck,
  BookOpen,
  Bot,
  ChartLine,
  Check,
  FlaskConical,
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
import { DeskRoute } from "../lib/workspace-page";
import { Brand, Button } from "./ui";

type MenuIcon = typeof LayoutDashboard;

type PageEntry = {
  kind: "page";
  page: Page;
  icon: MenuIcon;
};

type RouteEntry = {
  kind: "route";
  href: DeskRoute;
  icon: MenuIcon;
} & ({ copyKey: "orders" } | { label: string });

const menu: Array<PageEntry | RouteEntry> = [
  { kind: "page", page: "overview", icon: LayoutDashboard },
  { kind: "page", page: "agents", icon: Bot },
  { kind: "page", page: "strategies", icon: Layers3 },
  { kind: "route", href: "/operacao", icon: Activity, copyKey: "orders" },
  { kind: "page", page: "profile", icon: ShieldCheck },
  { kind: "page", page: "brokers", icon: Landmark },
  { kind: "page", page: "risk", icon: ShieldOff },
  { kind: "page", page: "security", icon: Wallet },
  { kind: "page", page: "audit", icon: Check },
  { kind: "route", href: "/mercado", icon: ChartLine, label: "Mercado" },
  { kind: "route", href: "/laboratorio", icon: FlaskConical, label: "Laboratório" },
  { kind: "route", href: "/memoria", icon: BookOpen, label: "Memória" },
  { kind: "route", href: "/aprovacao", icon: BadgeCheck, label: "Aprovação" },
];

function menuLabel(item: PageEntry | RouteEntry, c: Copy) {
  if (item.kind === "page") return c[item.page];
  if ("copyKey" in item) return c[item.copyKey];
  return item.label;
}

function menuCurrent(
  item: PageEntry | RouteEntry,
  page: Page,
  route?: DeskRoute,
) {
  if (item.kind === "page") return !route && page === item.page;
  return route === item.href;
}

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
  title,
  lede,
  route,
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
  title?: string;
  lede?: string;
  route?: DeskRoute;
  children: ReactNode;
}) {
  const heading = title ?? (page === "overview" ? c.title : c[page]);
  const description = lede ?? c.subtitle;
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
          {menu.map((item) => {
            const Icon = item.icon;
            const current = menuCurrent(item, page, route);
            const label = menuLabel(item, c);
            const className = current ? "active" : undefined;
            const ariaCurrent = current ? "page" : undefined;
            if (item.kind === "route") {
              return (
                <a
                  key={item.href}
                  href={item.href}
                  className={className}
                  aria-current={ariaCurrent}
                >
                  <Icon size={17} />
                  {label}
                </a>
              );
            }
            return (
              <button
                key={item.page}
                type="button"
                className={className}
                aria-current={ariaCurrent}
                onClick={() => onNav(item.page)}
              >
                <Icon size={17} />
                {label}
              </button>
            );
          })}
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
          <small>Workspace / {title ?? c[page]}</small>
          <div className="header-actions">
            <span className="badge">{c.simulation}</span>
            {theme}
            <span className="tag user-email">{email}</span>
          </div>
        </header>
        <div className="content">
          <div className="heading">
            <div>
              <h1>{heading}</h1>
              <p>{description}</p>
            </div>
            {!route && ["overview", "agents"].includes(page) ? (
              <Button
                primary
                disabled={busy || !verified || killed}
                onClick={onCreate}
              >
                <Plus size={15} />
                {c.newAgent}
              </Button>
            ) : null}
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
