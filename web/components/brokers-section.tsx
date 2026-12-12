"use client";

import { Copy } from "../lib/i18n";
import { Broker } from "../lib/types";
import { Card } from "./ui";

export function BrokersSection({ c, brokers }: { c: Copy; brokers: Broker[] }) {
  return (
    <div className="stack">
      <p className="muted">{c.brokerInfo}</p>
      {brokers.map((b) => (
        <Card
          key={b.id}
          title={b.id}
          action={
            <span className={`badge ${b.status === "SIMULATED" ? "green" : ""}`}>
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
  );
}
