"use client";

import { Copy } from "../lib/i18n";
import { Audit } from "../lib/types";
import { text, when } from "../lib/values";
import { Card } from "./ui";

export function AuditSection({ c, audit }: { c: Copy; audit: Audit }) {
  return (
    <div className="stack">
      <p className={audit.verified ? "success" : "error"}>
        {audit.verified ? c.auditOk : c.auditFail}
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
              {[...audit.events].reverse().map((event, index) => {
                const id = text(event.id) || String(index);
                const hash = text(event.event_hash);
                return (
                <tr key={id}>
                  <td>{text(event.sequence)}</td>
                  <td>
                    {text(event.kind)}
                    <details>
                      <summary>JSON</summary>
                      <pre className="code">{JSON.stringify(event.payload, null, 2)}</pre>
                    </details>
                  </td>
                  <td>{when(event.created_at, "pt-BR")}</td>
                  <td>
                    <small>{hash ? `${hash.slice(0, 24)}…` : ""}</small>
                  </td>
                </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
