"use client";

import { Copy, Lang } from "../lib/i18n";
import { text, when } from "../lib/values";
import { money } from "./ui";

export function OrderTable({
  orders,
  c,
  lang,
}: {
  orders: { [key: string]: unknown }[];
  c: Copy;
  lang: Lang;
}) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>{c.instrument}</th>
            <th>{c.quantity}</th>
            <th>{c.value}</th>
            <th>{c.state}</th>
            <th>{c.date}</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((o, index) => {
            const id = text(o.id);
            const quantity = text(o.quantity);
            const price = text(o.price);
            return (
            <tr key={id || index}>
              <td>
                {text(o.symbol)}
                <small>{id.slice(0, 8)} · BUY</small>
              </td>
              <td>{quantity}</td>
              <td>{money(Number(quantity) * Number(price))}</td>
              <td>
                <span className="tag">{text(o.state)}</span>
              </td>
              <td>{when(o.created_at, lang === "pt" ? "pt-BR" : "en-US")}</td>
            </tr>
            );
          })}
        </tbody>
      </table>
      {!orders.length && <p className="empty">{c.noOrders}</p>}
    </div>
  );
}
