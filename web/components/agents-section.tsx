"use client";

import { api } from "../lib/api";
import { Copy } from "../lib/i18n";
import { Agent, Strategy } from "../lib/types";
import { AgentTable } from "./agent-table";
import { Button, Card, Field } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

export function AgentsSection({
  c,
  agents,
  catalog,
  create,
  busy,
  killed,
  run,
  onClose,
  onSimulate,
}: {
  c: Copy;
  agents: Agent[];
  catalog: Strategy[];
  create: boolean;
  busy: boolean;
  killed?: boolean;
  run: Run;
  onClose: () => void;
  onSimulate: (id: string) => void;
}) {
  if (!create) {
    return (
      <Card>
        <AgentTable
          rows={agents}
          c={c}
          busy={busy}
          killed={killed}
          run={run}
          onSimulate={onSimulate}
        />
      </Card>
    );
  }
  return (
    <Card
      title={c.newAgent}
      action={<Button onClick={onClose}>{c.back}</Button>}
    >
      <form
        className="form card-body narrow"
        onSubmit={(e) => {
          e.preventDefault();
          const data = Object.fromEntries(new FormData(e.currentTarget));
          void run(async () => {
            await api("/agents", "POST", {
              ...data,
              mode: "SIMULATION",
              symbol: "SYNTH-ETF",
            });
            onClose();
          });
        }}
      >
        <Field name="name" label={c.name} />
        <label>
          {c.strategy}
          <select name="strategy_id" required>
            {catalog
              .filter((s) => s.status === "SIMULATION_ONLY")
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
  );
}
