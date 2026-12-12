"use client";

import { Copy } from "../lib/i18n";
import { Strategy } from "../lib/types";
import { Button, Card } from "./ui";

export function StrategiesSection({
  c,
  catalog,
  verified,
  onCreate,
}: {
  c: Copy;
  catalog: Strategy[];
  verified: boolean;
  onCreate: () => void;
}) {
  return (
    <div className="stack">
      {catalog.map((s) => (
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
            <Button primary disabled={!verified} onClick={onCreate}>
              {c.newAgent}
            </Button>
          </div>
        </Card>
      ))}
    </div>
  );
}
