"use client";

import * as Tabs from "@radix-ui/react-tabs";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { Copy } from "../lib/i18n";
import { Session, SessionRow } from "../lib/types";
import { recoveryCodes } from "../lib/values";
import { Button, Card, Field } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

export function RecoveryCodes({
  c,
  codes,
  onHide,
}: {
  c: Copy;
  codes: string[];
  onHide: () => void;
}) {
  return (
    <Card title={c.mfaOn}>
      <div className="card-body narrow">
        <p className="muted">{c.recoveryOnce}</p>
        <ul className="stack">
          {codes.map((code) => (
            <li key={code} className="code">
              {code}
            </li>
          ))}
        </ul>
        <Button onClick={onHide}>{c.recoveryHide}</Button>
      </div>
    </Card>
  );
}

export function SecuritySection({
  c,
  session,
  sessions,
  busy,
  run,
  codes,
  onCodes,
}: {
  c: Copy;
  session: Session;
  sessions: SessionRow[];
  busy: boolean;
  run: Run;
  codes: string[] | null;
  onCodes: (codes: string[] | null) => void;
}) {
  const qc = useQueryClient();
  const [secret, setSecret] = useState("");
  function hideCodes() {
    onCodes(null);
    qc.clear();
  }
  if (codes) return <RecoveryCodes c={c} codes={codes} onHide={hideCodes} />;
  return (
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
        <Card title={session.mfa_enabled ? c.mfaOn : c.mfaOff}>
          <div className="card-body narrow">
            <p className="muted">{c.mfaInfo}</p>
            {!session.mfa_enabled && !secret && (
              <form
                className="form section"
                onSubmit={(e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  void run(async () => {
                    const r = await api<{ secret: string }>(
                      "/auth/mfa/setup",
                      "POST",
                      { password: data.get("password") },
                    );
                    setSecret(r.secret);
                  });
                }}
              >
                <Field name="password" type="password" label={c.password} />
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
                    void run(async () => {
                      const confirmed = await api("/auth/mfa/confirm", "POST", {
                        otp: data.get("otp"),
                      });
                      const next = recoveryCodes(confirmed);
                      setSecret("");
                      if (next.length) {
                        onCodes(next);
                        return false;
                      }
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
          {sessions.map((s) => (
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
                  onClick={() => run(() => api(`/auth/sessions/${s.id}`, "DELETE"))}
                >
                  {c.revoke}
                </Button>
              </div>
            </Card>
          ))}
        </div>
      </Tabs.Content>
    </Tabs.Root>
  );
}
