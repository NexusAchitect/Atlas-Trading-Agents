"use client";

import { ArrowUpRight } from "lucide-react";
import { Copy, Lang } from "../lib/i18n";
import { Agent, Dashboard } from "../lib/types";
import { amount, flag } from "../lib/values";
import { AgentTable } from "./agent-table";
import { OrderTable } from "./order-table";
import { RiskCard } from "./risk-card";
import { Card, money } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

export function OverviewSection({
  c,
  lang,
  dashboard,
  agents,
  busy,
  run,
  onNavigateAgents,
  onSimulate,
}: {
  c: Copy;
  lang: Lang;
  dashboard: Dashboard;
  agents: Agent[];
  busy: boolean;
  run: Run;
  onNavigateAgents: () => void;
  onSimulate: (id: string) => void;
}) {
  return (
    <>
      <div className="metrics">
        {[
          [c.equity, money(dashboard.equity)],
          [c.cash, money(amount(dashboard.account.cash))],
          [c.exposure, money(dashboard.exposure)],
          [
            c.active,
            String(agents.filter((a) => a.state === "MONITORING").length),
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
                    width: `${(Number(amount(dashboard.account.cash)) / Number(dashboard.equity)) * 100}%`,
                  }}
                />
              </div>
              <dl>
                <div>
                  <dt>{c.cash}</dt>
                  <dd>{money(amount(dashboard.account.cash))}</dd>
                </div>
                <div>
                  <dt>{c.exposure}</dt>
                  <dd>{money(dashboard.exposure)}</dd>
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
                onClick={onNavigateAgents}
              >
                <ArrowUpRight size={18} />
              </button>
            }
          >
            <AgentTable
              rows={agents.slice(0, 4)}
              c={c}
              busy={busy}
              killed={flag(dashboard.account.killed)}
              run={run}
              onSimulate={onSimulate}
            />
          </Card>
        </div>
        <div className="stack">
          <RiskCard dashboard={dashboard} c={c} busy={busy} run={run} />
          <Card title={c.learn}>
            <p className="card-body muted">{c.learnText}</p>
          </Card>
        </div>
      </div>
      <div className="section">
        <Card title={c.orders} action={<small>3s polling</small>}>
          <OrderTable orders={dashboard.orders} c={c} lang={lang} />
        </Card>
      </div>
    </>
  );
}
