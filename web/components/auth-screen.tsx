"use client";
import { FormEvent, useState } from "react";
import { Check } from "lucide-react";
import { api, ApiError, setCSRF } from "../lib/api";
import { Copy } from "../lib/i18n";
import { Brand, Button, Field } from "./ui";

export function Auth({ c, onLogin }: { c: Copy; onLogin: () => void }) {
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
