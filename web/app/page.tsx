"use client";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import * as Tabs from "@radix-ui/react-tabs";
import {
  Activity,
  ArrowUpRight,
  Bot,
  Check,
  Globe2,
  Landmark,
  Layers3,
  LayoutDashboard,
  LogOut,
  Moon,
  Plus,
  ShieldCheck,
  ShieldOff,
  Sun,
  Wallet,
} from "lucide-react";
import {
  ButtonHTMLAttributes,
  FormEvent,
  ReactNode,
  useEffect,
  useState,
} from "react";
import { api, ApiError, setCSRF } from "../lib/api";
import { copy, Copy, Lang } from "../lib/i18n";
import {
  Agent,
  Audit,
  Broker,
  Dashboard,
  Profile,
  Session,
  SessionRow,
  Strategy,
} from "../lib/types";

type Page =
  | "overview"
  | "agents"
  | "strategies"
  | "orders"
  | "profile"
  | "brokers"
  | "risk"
  | "security"
  | "audit";
const money = (n: string | number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    Number(n),
  );
function Button({
  children,
  primary,
  danger,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  primary?: boolean;
  danger?: boolean;
}) {
  return (
    <button
      type="button"
      {...props}
      className={`button ${primary ? "primary" : ""} ${danger ? "danger" : ""}`}
    >
      {children}
    </button>
  );
}
function Field({
  label,
  name,
  type = "text",
  value,
  required = true,
  min,
  max,
  step,
}: {
  label: string;
  name: string;
  type?: string;
  value?: string | number;
  required?: boolean;
  min?: number;
  max?: number;
  step?: string;
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        type={type}
        defaultValue={value}
        required={required}
        min={min}
        max={max}
        step={step}
        autoComplete={
          type === "password"
            ? "current-password"
            : name === "email"
              ? "email"
              : "off"
        }
      />
    </label>
  );
}
function Brand() {
  return (
    <div className="brand">
      <span>
        <Activity size={22} />
      </span>
      ATLAS <small>TRADING</small>
    </div>
  );
}
function Card({
  title,
  children,
  action,
}: {
  title?: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="card">
      {title && (
        <div className="card-head">
          <h2>{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}
function Auth({ c, onLogin }: { c: Copy; onLogin: () => void }) {
  const [mode, setMode] = useState<
    "login" | "register" | "verify" | "forgot" | "reset"
  >("login");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    const data = Object.fromEntries(new FormData(e.currentTarget));
    try {
      if (mode === "login") {
        const r = await api<{ csrf_token: string }>("/auth/login", "POST", {
          email: data.email,
          password: data.password,
          ...(data.otp ? { otp: data.otp } : {}),
        });
        setCSRF(r.csrf_token);
        onLogin();
      }
      if (mode === "register") {
        await api("/auth/register", "POST", data);
        setMode("verify");
        setMessage(c.registered);
      }
      if (mode === "verify") {
        await api("/auth/verify", "POST", data);
        setMode("login");
        setMessage(c.verifiedMail);
      }
      if (mode === "forgot") {
        await api("/auth/forgot", "POST", data);
        setMode("reset");
        setMessage(c.recovery);
      }
      if (mode === "reset") {
        await api("/auth/reset", "POST", data);
        setMode("login");
        setMessage(c.saved);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <section className="intro">
        <Brand />
        <div>
          <span className="badge">{c.simulation}</span>
          <h1>{c.intro}</h1>
          <p>{c.description}</p>
          <div className="features">
            {[c.riskHealth, c.audit, c.readonly].map((t) => (
              <p key={t}>
                <Check size={17} />
                {t}
              </p>
            ))}
          </div>
        </div>
        <small>{c.reconstruction}</small>
      </section>
      <section className="auth-main">
        <div className="auth-box">
          <small>{c.research}</small>
          <h2>{c[mode]}</h2>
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
          <form key={mode} className="form" onSubmit={submit}>
            {mode === "register" && <Field name="name" label={c.name} />}
            {["login", "register", "forgot"].includes(mode) && (
              <Field name="email" label={c.email} type="email" />
            )}
            {["login", "register", "reset"].includes(mode) && (
              <Field
                name="password"
                label={`${c.password}${mode === "login" ? "" : " · min. 12"}`}
                type="password"
              />
            )}
            {["verify", "reset"].includes(mode) && (
              <Field name="token" label={c.token} />
            )}
            {mode === "login" && (
              <Field name="otp" label={c.otp} required={false} />
            )}
            <Button type="submit" primary disabled={busy}>
              {busy ? c.loading : c[mode]}
            </Button>
          </form>
          <div className="auth-links">
            {(["login", "register", "verify", "forgot"] as const)
              .filter((k) => k !== mode)
              .map((k) => (
                <button
                  key={k}
                  onClick={() => {
                    setMode(k);
                    setError("");
                    setMessage("");
                  }}
                >
                  {c[k]}
                </button>
              ))}
          </div>
          <p className="muted" style={{ marginTop: 26, lineHeight: 1.8 }}>
            {c.localMail}
          </p>
        </div>
      </section>
    </div>
  );
}
function Workspace() {
  const [lang, setLang] = useState<Lang>("pt");
  const [light, setLight] = useState(false);
  const [page, setPage] = useState<Page>("overview");
  const [create, setCreate] = useState(false);
  const [selected, setSelected] = useState("");
  const [orderKey, setOrderKey] = useState("");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const c = copy[lang];
  const qc = useQueryClient();
  const session = useQuery({
    queryKey: ["session"],
    queryFn: async () => {
      const s = await api<Session>("/auth/session");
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
    queryFn: () => api<SessionRow[]>("/auth/sessions"),
    enabled: logged && page === "security",
  });
  useEffect(() => {
    document.documentElement.lang = lang === "pt" ? "pt-BR" : "en";
  }, [lang]);
  async function action(fn: () => Promise<unknown>, success = c.saved) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await fn();
      setMessage(success);
      await qc.invalidateQueries();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function nav(p: Page) {
    setPage(p);
    setCreate(false);
    setSelected("");
    setError("");
    setMessage("");
  }
  const theme = (
    <div className="top-controls">
      <button
        aria-label="Idioma / Language"
        onClick={() => setLang(lang === "pt" ? "en" : "pt")}
      >
        <Globe2 size={16} />
        {lang.toUpperCase()}
      </button>
      <button aria-label="Tema / Theme" onClick={() => setLight(!light)}>
        {light ? <Moon size={18} /> : <Sun size={18} />}
      </button>
    </div>
  );
  if (session.isPending) return <div className="empty">{c.loading}</div>;
  if (!logged)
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
  function agentTable(rows: Agent[]) {
    return (
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{c.name}</th>
              <th>{c.state}</th>
              <th>{c.capital}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.id}>
                <td>
                  <div className="agent-name">
                    <span>
                      <Bot size={18} />
                    </span>
                    <div>
                      <strong>{a.name}</strong>
                      <small>{a.symbol} · v1.0.0</small>
                    </div>
                  </div>
                </td>
                <td>
                  <span
                    className={`tag ${a.state === "MONITORING" ? "green" : ""}`}
                  >
                    {a.state}
                  </span>
                </td>
                <td>{money(a.capital)}</td>
                <td>
                  <div className="row-actions">
                    {["CONFIGURED", "PAUSED"].includes(a.state) && (
                      <Button
                        disabled={busy}
                        onClick={() =>
                          action(() =>
                            api(`/agents/${a.id}/state`, "POST", {
                              state: "READY",
                            }),
                          )
                        }
                      >
                        {c.ready}
                      </Button>
                    )}
                    {a.state === "READY" && (
                      <Button
                        disabled={busy || d?.account.killed}
                        onClick={() =>
                          action(() =>
                            api(`/agents/${a.id}/state`, "POST", {
                              state: "MONITORING",
                            }),
                          )
                        }
                      >
                        {c.start}
                      </Button>
                    )}
                    {["MONITORING", "SUSPENDED"].includes(a.state) && (
                      <Button
                        disabled={busy}
                        onClick={() =>
                          action(() =>
                            api(`/agents/${a.id}/state`, "POST", {
                              state: "PAUSED",
                            }),
                          )
                        }
                      >
                        {c.pause}
                      </Button>
                    )}
                    {a.state === "MONITORING" && (
                      <Button
                        onClick={() => {
                          setPage("orders");
                          setSelected(a.id);
                          setOrderKey(crypto.randomUUID());
                        }}
                      >
                        {c.simulate}
                      </Button>
                    )}
                    {["CONFIGURED", "READY", "PAUSED"].includes(a.state) && (
                      <Button
                        disabled={busy}
                        onClick={() =>
                          action(() =>
                            api(`/agents/${a.id}/state`, "POST", {
                              state: "ARCHIVED",
                            }),
                          )
                        }
                      >
                        {c.archive}
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="empty">{c.noAgents}</p>}
      </div>
    );
  }
  function orderTable() {
    return (
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{c.instrument}</th>
              <th>{c.quantity}</th>
              <th>{c.value}</th>
              <th>{c.state}</th>
              <th>{c.date}</th>
            </tr>
          </thead>
          <tbody>
            {d?.orders.map((o) => (
              <tr key={o.id}>
                <td>
                  {o.symbol}
                  <small>{o.id.slice(0, 8)} · BUY</small>
                </td>
                <td>{o.quantity}</td>
                <td>{money(Number(o.quantity) * Number(o.price))}</td>
                <td>
                  <span className="tag">{o.state}</span>
                </td>
                <td>
                  {new Date(o.created_at).toLocaleString(
                    lang === "pt" ? "pt-BR" : "en-US",
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!d?.orders.length && <p className="empty">{c.noOrders}</p>}
      </div>
    );
  }
  function riskCard() {
    return (
      <Card title={c.riskHealth} action={<ShieldCheck size={18} />}>
        <div className="card-body">
          <span className={`badge ${d?.account.killed ? "" : "green"}`}>
            {d?.account.killed ? c.stopped : c.simulation}
          </span>
          <dl>
            <div>
              <dt>{c.exposure}</dt>
              <dd>{money(d?.exposure || 0)}</dd>
            </div>
            <div>
              <dt>{c.maxExposure}</dt>
              <dd>{money(d?.account.max_exposure || 0)}</dd>
            </div>
            <div>
              <dt>{c.maxOrder}</dt>
              <dd>{money(d?.account.max_order || 0)}</dd>
            </div>
          </dl>
          <div className="bar">
            <span
              style={{
                width: `${Math.min(100, (Number(d?.exposure || 0) / Number(d?.account.max_exposure || 1)) * 100)}%`,
              }}
            />
          </div>
          <p className="muted" style={{ margin: "24px 0", lineHeight: 1.8 }}>
            {c.stopText}
          </p>
          <Button
            danger
            disabled={busy || d?.account.killed}
            onClick={() => {
              if (window.confirm(c.killConfirm))
                void action(
                  () =>
                    api("/risk/kill", "POST", {
                      confirm: "SUSPEND_NEW_ORDERS",
                      cancel_pending: true,
                    }),
                  c.stopped,
                );
            }}
          >
            <ShieldOff size={15} />
            {c.stop}
          </Button>
        </div>
      </Card>
    );
  }
  return (
    <div className={light ? "light" : ""}>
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
                onClick={() => nav(key)}
              >
                <Icon size={17} />
                {c[key]}
              </button>
            ))}
          </nav>
          <div className="sidebar-foot">
            <p>{c.readonly}</p>
            <Button
              disabled={busy}
              onClick={() =>
                action(async () => {
                  await api("/auth/logout", "POST");
                  setCSRF("");
                  qc.clear();
                }, "")
              }
            >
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
              <span className="tag user-email">{session.data.email}</span>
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
                  disabled={busy || !session.data.verified || d?.account.killed}
                  onClick={() => {
                    setCreate(true);
                    setPage("agents");
                  }}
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
            {!session.data.verified && (
              <div className="notice">{c.unverified}</div>
            )}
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
                <Button onClick={() => qc.invalidateQueries()}>
                  {c.refresh}
                </Button>
              </div>
            )}
            {dashboard.isPending && <div className="empty">{c.loading}</div>}
            {page === "overview" && d && (
              <>
                <div className="metrics">
                  {[
                    [c.equity, money(d.equity)],
                    [c.cash, money(d.account.cash)],
                    [c.exposure, money(d.exposure)],
                    [
                      c.active,
                      String(
                        list.filter((a) => a.state === "MONITORING").length,
                      ),
                    ],
                  ].map(([label, value]) => (
                    <Card key={label}>
                      <div className="metric">
                        <small>{label}</small>
                        <strong>{value}</strong>
                        <small>{c.synthetic}</small>
                      </div>
                    </Card>
                  ))}
                </div>
                <div className="grid">
                  <div className="stack">
                    <Card title={c.allocation}>
                      <div className="card-body">
                        <div className="bar allocation">
                          <span
                            style={{
                              width: `${(Number(d.account.cash) / Number(d.equity)) * 100}%`,
                            }}
                          />
                        </div>
                        <dl>
                          <div>
                            <dt>{c.cash}</dt>
                            <dd>{money(d.account.cash)}</dd>
                          </div>
                          <div>
                            <dt>{c.exposure}</dt>
                            <dd>{money(d.exposure)}</dd>
                          </div>
                        </dl>
                        <p className="muted">{c.emptyChart}</p>
                      </div>
                    </Card>
                    <Card
                      title={c.agents}
                      action={
                        <button
                          className="plain"
                          aria-label={c.agents}
                          onClick={() => nav("agents")}
                        >
                          <ArrowUpRight size={18} />
                        </button>
                      }
                    >
                      {agentTable(list.slice(0, 4))}
                    </Card>
                  </div>
                  <div className="stack">
                    {riskCard()}
                    <Card title={c.learn}>
                      <p className="card-body muted">{c.learnText}</p>
                    </Card>
                  </div>
                </div>
                <div className="section">
                  <Card title={c.orders} action={<small>3s polling</small>}>
                    {orderTable()}
                  </Card>
                </div>
              </>
            )}
            {page === "agents" &&
              (create ? (
                <Card
                  title={c.newAgent}
                  action={
                    <Button onClick={() => setCreate(false)}>{c.back}</Button>
                  }
                >
                  <form
                    className="form card-body narrow"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const data = Object.fromEntries(
                        new FormData(e.currentTarget),
                      );
                      void action(async () => {
                        await api("/agents", "POST", {
                          ...data,
                          mode: "SIMULATION",
                          symbol: "SYNTH-ETF",
                        });
                        setCreate(false);
                      });
                    }}
                  >
                    <Field name="name" label={c.name} />
                    <label>
                      {c.strategy}
                      <select name="strategy_id" required>
                        {catalog.data
                          ?.filter((s) => s.status === "SIMULATION_ONLY")
                          .map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.name} · {s.version}
                            </option>
                          ))}
                      </select>
                    </label>
                    <Field
                      name="capital"
                      type="number"
                      label={c.capital}
                      value="5000"
                      min={1}
                      max={100000}
                      step="0.01"
                    />
                    <p className="muted">SYNTH-ETF · USD · {c.simulation}</p>
                    <Button type="submit" primary disabled={busy}>
                      {c.newAgent}
                    </Button>
                  </form>
                </Card>
              ) : (
                <Card>{agentTable(list)}</Card>
              ))}
            {page === "profile" && (
              <div className="stack narrow">
                {profile.data && (
                  <Card
                    title={
                      profile.data.result.eligible ? c.eligible : c.ineligible
                    }
                  >
                    <div className="card-body score-grid">
                      {[
                        [c.toleranceLabel, profile.data.result.tolerance_score],
                        [c.capacity, profile.data.result.capacity_score],
                        [c.effective, profile.data.result.effective_score],
                        [c.region, profile.data.result.region],
                      ].map(([label, value]) => (
                        <div key={label}>
                          <small>{label}</small>
                          <strong>{value}</strong>
                        </div>
                      ))}
                    </div>
                  </Card>
                )}
                <Card>
                  <div className="card-body">
                    <p className="muted">
                      {c.profileHint}
                      <br />
                      {c.scoreHint}
                    </p>
                    <form
                      className="form"
                      style={{ marginTop: 20 }}
                      key={profile.data?.answers.country || "new"}
                      onSubmit={(e) => {
                        e.preventDefault();
                        const data: Record<string, unknown> =
                          Object.fromEntries(new FormData(e.currentTarget));
                        for (const k of [
                          "experience",
                          "knowledge",
                          "tolerance",
                          "loss_capacity",
                          "horizon",
                          "liquidity_need",
                          "leverage_experience",
                          "derivatives_knowledge",
                        ])
                          data[k] = Number(data[k]);
                        void action(() => api("/profile", "PUT", data));
                      }}
                    >
                      <div className="form-grid">
                        <label>
                          {c.country}
                          <select
                            name="country"
                            defaultValue={profile.data?.answers.country || "BR"}
                          >
                            {["BR", "US", "DE", "FR", "PT", "GB"].map((v) => (
                              <option key={v}>{v}</option>
                            ))}
                          </select>
                        </label>
                        <Field
                          name="capital"
                          label={c.profileCapital}
                          type="number"
                          value={profile.data?.answers.capital || "10000"}
                          min={1}
                          step="0.01"
                        />
                        <label>
                          {c.objective}
                          <select
                            name="objective"
                            defaultValue={
                              profile.data?.answers.objective || "growth"
                            }
                          >
                            <option value="growth">
                              {lang === "pt" ? "Crescimento" : "Growth"}
                            </option>
                            <option value="income">
                              {lang === "pt" ? "Renda" : "Income"}
                            </option>
                            <option value="preservation">
                              {lang === "pt" ? "Preservação" : "Preservation"}
                            </option>
                          </select>
                        </label>
                        <label>
                          {c.preference}
                          <select
                            name="preference"
                            defaultValue={
                              profile.data?.answers.preference || "trend"
                            }
                          >
                            {["trend", "swing", "position"].map((v) => (
                              <option key={v}>{v}</option>
                            ))}
                          </select>
                        </label>
                        {(
                          [
                            "experience",
                            "knowledge",
                            "tolerance",
                            "loss_capacity",
                            "horizon",
                            "liquidity_need",
                            "leverage_experience",
                            "derivatives_knowledge",
                          ] as const
                        ).map((k) => (
                          <label key={k}>
                            {c[k]}
                            <select
                              name={k}
                              defaultValue={profile.data?.answers[k] ?? 0}
                            >
                              {[0, 1, 2, 3, 4].map((n) => (
                                <option key={n} value={n}>
                                  {n}
                                </option>
                              ))}
                            </select>
                          </label>
                        ))}
                      </div>
                      <Button
                        type="submit"
                        primary
                        disabled={busy || !session.data.verified}
                      >
                        {c.save}
                      </Button>
                    </form>
                  </div>
                </Card>
              </div>
            )}
            {page === "strategies" && (
              <div className="stack">
                {catalog.data?.map((s) => (
                  <Card
                    key={s.id}
                    title={s.name}
                    action={<span className="badge">SIMULATION_ONLY</span>}
                  >
                    <div className="card-body">
                      <p>{c.catalogInfo}</p>
                      <div className="tags">
                        <span className="tag">v{s.version}</span>
                        <span className="tag">SYNTH-ETF</span>
                        <span className="tag">BUY / HOLD</span>
                      </div>
                      <small>{c.hash} · SHA-256</small>
                      <p className="code">{s.code_hash}</p>
                      <Button
                        primary
                        disabled={!session.data.verified}
                        onClick={() => {
                          setCreate(true);
                          setPage("agents");
                        }}
                      >
                        {c.newAgent}
                      </Button>
                    </div>
                  </Card>
                ))}
              </div>
            )}
            {page === "orders" && (
              <div className="stack">
                {selected && (
                  <Card
                    title={c.submit}
                    action={
                      <Button onClick={() => setSelected("")}>{c.back}</Button>
                    }
                  >
                    <form
                      className="form card-body narrow"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const data = new FormData(e.currentTarget);
                        void action(async () => {
                          const result = await api<{
                            accepted?: boolean;
                            reasons?: string[];
                          }>("/orders", "POST", {
                            agent_id: selected,
                            quantity: data.get("quantity"),
                            idempotency_key: orderKey,
                          });
                          if (result.accepted === false)
                            throw new Error(result.reasons?.join(", "));
                          setOrderKey(crypto.randomUUID());
                        }, c.queued);
                      }}
                    >
                      <p>
                        {list.find((a) => a.id === selected)?.name} · SYNTH-ETF
                        · BUY · USD 100
                      </p>
                      <Field
                        name="quantity"
                        label={c.quantity}
                        type="number"
                        value="1"
                        min={0.00000001}
                        step="0.00000001"
                      />
                      <Button
                        primary
                        type="submit"
                        disabled={busy || d?.account.killed}
                      >
                        {c.submit}
                      </Button>
                    </form>
                  </Card>
                )}
                <Card title={c.orders}>{orderTable()}</Card>
                <Card title={c.positions}>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>{c.instrument}</th>
                          <th>{c.quantity}</th>
                          <th>{c.value}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d?.positions.map((p) => (
                          <tr key={p.id}>
                            <td>
                              {p.symbol}
                              <small>
                                {list.find((a) => a.id === p.agent_id)?.name}
                              </small>
                            </td>
                            <td>{p.quantity}</td>
                            <td>{money(p.cost)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {!d?.positions.length && (
                      <p className="empty">{c.noPositions}</p>
                    )}
                  </div>
                </Card>
              </div>
            )}
            {page === "risk" && d && (
              <div className="grid">
                <Card title={c.risk}>
                  <form
                    className="form card-body"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void action(() =>
                        api(
                          "/risk/policy",
                          "PUT",
                          Object.fromEntries(new FormData(e.currentTarget)),
                        ),
                      );
                    }}
                  >
                    <Field
                      name="max_order"
                      type="number"
                      label={`${c.maxOrder} (USD)`}
                      value={d.account.max_order}
                      min={1}
                      max={100000}
                      step="0.01"
                    />
                    <Field
                      name="max_exposure"
                      type="number"
                      label={`${c.maxExposure} (USD)`}
                      value={d.account.max_exposure}
                      min={1}
                      max={100000}
                      step="0.01"
                    />
                    <Button primary type="submit" disabled={busy}>
                      {c.save}
                    </Button>
                  </form>
                </Card>
                {riskCard()}
              </div>
            )}
            {page === "brokers" && (
              <div className="stack">
                <p className="muted">{c.brokerInfo}</p>
                {brokers.data?.map((b) => (
                  <Card
                    key={b.id}
                    title={b.id}
                    action={
                      <span
                        className={`badge ${b.status === "SIMULATED" ? "green" : ""}`}
                      >
                        {b.status}
                      </span>
                    }
                  >
                    <p className="card-body muted">
                      {b.capabilities.join(" · ") || "EXTERNAL_DEPENDENCY"}
                    </p>
                  </Card>
                ))}
              </div>
            )}
            {page === "security" && (
              <Tabs.Root defaultValue="mfa">
                <Tabs.List className="tabs" aria-label={c.security}>
                  <Tabs.Trigger className="tab" value="mfa">
                    MFA
                  </Tabs.Trigger>
                  <Tabs.Trigger className="tab" value="sessions">
                    {c.sessions}
                  </Tabs.Trigger>
                </Tabs.List>
                <Tabs.Content value="mfa">
                  <Card title={session.data.mfa_enabled ? c.mfaOn : c.mfaOff}>
                    <div className="card-body narrow">
                      <p className="muted">{c.mfaInfo}</p>
                      {!session.data.mfa_enabled && !secret && (
                        <form
                          className="form section"
                          onSubmit={(e) => {
                            e.preventDefault();
                            const data = new FormData(e.currentTarget);
                            void action(async () => {
                              const r = await api<{ secret: string }>(
                                "/auth/mfa/setup",
                                "POST",
                                { password: data.get("password") },
                              );
                              setSecret(r.secret);
                            });
                          }}
                        >
                          <Field
                            name="password"
                            type="password"
                            label={c.password}
                          />
                          <Button primary type="submit" disabled={busy}>
                            {c.setupMfa}
                          </Button>
                        </form>
                      )}
                      {secret && (
                        <>
                          <p className="code">{secret}</p>
                          <form
                            className="form"
                            onSubmit={(e) => {
                              e.preventDefault();
                              const data = new FormData(e.currentTarget);
                              void action(async () => {
                                await api("/auth/mfa/confirm", "POST", {
                                  otp: data.get("otp"),
                                });
                                setSecret("");
                                qc.clear();
                              });
                            }}
                          >
                            <Field name="otp" label={c.otp} />
                            <Button primary type="submit" disabled={busy}>
                              {c.confirmMfa}
                            </Button>
                          </form>
                        </>
                      )}
                    </div>
                  </Card>
                </Tabs.Content>
                <Tabs.Content value="sessions">
                  <div className="stack">
                    {sessions.data?.map((s) => (
                      <Card key={s.id}>
                        <div className="card-body session-row">
                          <div>
                            <small>{s.id.slice(0, 12)}…</small>
                            <p>
                              {new Date(s.created_at).toLocaleString()} →{" "}
                              {new Date(s.expires_at).toLocaleString()}
                            </p>
                          </div>
                          <Button
                            disabled={busy}
                            onClick={() =>
                              action(() =>
                                api(`/auth/sessions/${s.id}`, "DELETE"),
                              )
                            }
                          >
                            {c.revoke}
                          </Button>
                        </div>
                      </Card>
                    ))}
                  </div>
                </Tabs.Content>
              </Tabs.Root>
            )}
            {page === "audit" && audits.data && (
              <div className="stack">
                <p className={audits.data.verified ? "success" : "error"}>
                  {audits.data.verified ? c.auditOk : c.auditFail}
                </p>
                <Card>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>{c.state}</th>
                          <th>{c.date}</th>
                          <th>SHA-256</th>
                        </tr>
                      </thead>
                      <tbody>
                        {[...audits.data.events].reverse().map((e) => (
                          <tr key={e.id}>
                            <td>{e.sequence}</td>
                            <td>
                              {e.kind}
                              <details>
                                <summary>JSON</summary>
                                <pre className="code">
                                  {JSON.stringify(e.payload, null, 2)}
                                </pre>
                              </details>
                            </td>
                            <td>{new Date(e.created_at).toLocaleString()}</td>
                            <td>
                              <small>{e.event_hash.slice(0, 24)}…</small>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
              </div>
            )}
            <footer>
              <span>ATLAS / {c.reconstruction}</span>
              <span>{c.readonly}</span>
            </footer>
          </div>
        </main>
      </div>
    </div>
  );
}
export default function Home() {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <Workspace />
    </QueryClientProvider>
  );
}
