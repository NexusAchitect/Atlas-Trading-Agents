"use client";

import { api } from "../lib/api";
import { Copy, Lang } from "../lib/i18n";
import { Agent, Dashboard } from "../lib/types";
import { amount, flag, text } from "../lib/values";
import { OrderTable } from "./order-table";
import { Button, Card, Field, money } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

export function OrdersSection({
  c,
  lang,
  dashboard,
  agents,
  selected,
  orderKey,
  busy,
  run,
  onBack,
  onRotate,
}: {
  c: Copy;
  lang: Lang;
  dashboard?: Dashboard;
  agents: Agent[];
  selected: string;
  orderKey: string;
  busy: boolean;
  run: Run;
  onBack: () => void;
  onRotate: () => void;
}) {
  const orders = dashboard?.orders ?? [];
  const positions = dashboard?.positions ?? [];
  return (
    <div className="stack">
      {selected && (
        <Card
          title={c.submit}
          action={<Button onClick={onBack}>{c.back}</Button>}
        >
          <form
            className="form card-body narrow"
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              void run(async () => {
                const result = await api<{
                  accepted?: boolean;
                  reasons?: string[];
                }>("/orders", "POST", {
                  agent_id: selected,
                  quantity: data.get("quantity"),
                  idempotency_key: orderKey,
                });
                if (result.accepted === false)
                  throw new Error(result.reasons?.join(", "));
                onRotate();
              }, c.queued);
            }}
          >
            <p>
              {agents.find((a) => a.id === selected)?.name} · SYNTH-ETF · BUY ·
              USD 100
            </p>
            <Field
              name="quantity"
              label={c.quantity}
              type="number"
              value="1"
              min={0.00000001}
              step="0.00000001"
            />
            <Button
              primary
              type="submit"
              disabled={busy || flag(dashboard?.account.killed)}
            >
              {c.submit}
            </Button>
          </form>
        </Card>
      )}
      <Card title={c.orders}>
        <OrderTable orders={orders} c={c} lang={lang} />
      </Card>
      <Card title={c.positions}>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{c.instrument}</th>
                <th>{c.quantity}</th>
                <th>{c.value}</th>
              </tr>
            </thead>
            <tbody>
              {positions.map((p, index) => (
                <tr key={text(p.id) || index}>
                  <td>
                    {text(p.symbol)}
                    <small>{agents.find((a) => a.id === text(p.agent_id))?.name}</small>
                  </td>
                  <td>{text(p.quantity)}</td>
                  <td>{money(amount(p.cost))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!positions.length && <p className="empty">{c.noPositions}</p>}
        </div>
      </Card>
    </div>
  );
}
