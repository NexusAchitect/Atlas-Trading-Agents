"use client";

import { api } from "../lib/api";
import { Copy } from "../lib/i18n";
import { Dashboard } from "../lib/types";
import { amount } from "../lib/values";
import { RiskCard } from "./risk-card";
import { Button, Card, Field } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

export function RiskSection({
  c,
  dashboard,
  busy,
  run,
}: {
  c: Copy;
  dashboard: Dashboard;
  busy: boolean;
  run: Run;
}) {
  return (
    <div className="grid">
      <Card title={c.risk}>
        <form
          className="form card-body"
          onSubmit={(e) => {
            e.preventDefault();
            void run(() =>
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
            value={amount(dashboard.account.max_order)}
            min={1}
            max={100000}
            step="0.01"
          />
          <Field
            name="max_exposure"
            type="number"
            label={`${c.maxExposure} (USD)`}
            value={amount(dashboard.account.max_exposure)}
            min={1}
            max={100000}
            step="0.01"
          />
          <Button primary type="submit" disabled={busy}>
            {c.save}
          </Button>
        </form>
      </Card>
      <RiskCard dashboard={dashboard} c={c} busy={busy} run={run} />
    </div>
  );
}
