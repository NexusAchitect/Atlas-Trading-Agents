"use client";

import { ShieldCheck, ShieldOff } from "lucide-react";
import { api } from "../lib/api";
import { Copy } from "../lib/i18n";
import { Dashboard } from "../lib/types";
import { amount, flag } from "../lib/values";
import { Button, Card, money } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

export function RiskCard({
  dashboard,
  c,
  busy,
  run,
}: {
  dashboard: Dashboard;
  c: Copy;
  busy: boolean;
  run: Run;
}) {
  return (
    <Card title={c.riskHealth} action={<ShieldCheck size={18} />}>
      <div className="card-body">
        <span className={`badge ${flag(dashboard.account.killed) ? "" : "green"}`}>
          {flag(dashboard.account.killed) ? c.stopped : c.simulation}
        </span>
        <dl>
          <div>
            <dt>{c.exposure}</dt>
            <dd>{money(dashboard.exposure || 0)}</dd>
          </div>
          <div>
            <dt>{c.maxExposure}</dt>
            <dd>{money(amount(dashboard.account.max_exposure))}</dd>
          </div>
          <div>
            <dt>{c.maxOrder}</dt>
            <dd>{money(amount(dashboard.account.max_order))}</dd>
          </div>
        </dl>
        <div className="bar">
          <span
            style={{
              width: `${Math.min(100, (Number(dashboard.exposure || 0) / Number(amount(dashboard.account.max_exposure) || 1)) * 100)}%`,
            }}
          />
        </div>
        <p className="muted" style={{ margin: "24px 0", lineHeight: 1.8 }}>
          {c.stopText}
        </p>
        <Button
          danger
          disabled={busy || flag(dashboard.account.killed)}
          onClick={() => {
            if (window.confirm(c.killConfirm))
              void run(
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
