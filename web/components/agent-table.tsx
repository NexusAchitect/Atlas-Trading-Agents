"use client";

import { Bot } from "lucide-react";
import { api } from "../lib/api";
import { Copy } from "../lib/i18n";
import { Agent } from "../lib/types";
import { Button, money } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

export function AgentTable({
  rows,
  c,
  busy,
  killed,
  run,
  onSimulate,
}: {
  rows: Agent[];
  c: Copy;
  busy: boolean;
  killed?: boolean;
  run: Run;
  onSimulate: (id: string) => void;
}) {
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
          {rows.map((a) => {
            const state = a.state ?? "";
            return (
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
                  className={`tag ${state === "MONITORING" ? "green" : ""}`}
                >
                  {state}
                </span>
              </td>
              <td>{money(a.capital ?? 0)}</td>
              <td>
                <div className="row-actions">
                  {["CONFIGURED", "PAUSED"].includes(state) && (
                    <Button
                      disabled={busy}
                      onClick={() =>
                        run(() =>
                          api(`/agents/${a.id}/state`, "POST", {
                            state: "READY",
                          }),
                        )
                      }
                    >
                      {c.ready}
                    </Button>
                  )}
                  {state === "READY" && (
                    <Button
                      disabled={busy || killed}
                      onClick={() =>
                        run(() =>
                          api(`/agents/${a.id}/state`, "POST", {
                            state: "MONITORING",
                          }),
                        )
                      }
                    >
                      {c.start}
                    </Button>
                  )}
                  {["MONITORING", "SUSPENDED"].includes(state) && (
                    <Button
                      disabled={busy}
                      onClick={() =>
                        run(() =>
                          api(`/agents/${a.id}/state`, "POST", {
                            state: "PAUSED",
                          }),
                        )
                      }
                    >
                      {c.pause}
                    </Button>
                  )}
                  {state === "MONITORING" && (
                    <Button onClick={() => onSimulate(a.id)}>{c.simulate}</Button>
                  )}
                  {["CONFIGURED", "READY", "PAUSED"].includes(state) && (
                    <Button
                      disabled={busy}
                      onClick={() =>
                        run(() =>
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
            );
          })}
        </tbody>
      </table>
      {!rows.length && <p className="empty">{c.noAgents}</p>}
    </div>
  );
}
