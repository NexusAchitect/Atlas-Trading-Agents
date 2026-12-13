"use client";

import { PaperOrder } from "../hooks/use-operation";
import { codeList, purposeLabel } from "../lib/capital";
import {
  decimal,
  isOpenOrder,
  orderStateLabel,
  sideLabel,
} from "../lib/operation";
import { when } from "../lib/values";
import { OrderCancel } from "./order-cancel";

type CancelProps = {
  busy: boolean;
  cancellingId: string;
  onCancel: (order: PaperOrder) => void;
};

function PaperOrderRow({
  row,
  busy,
  cancellingId,
  onCancel,
}: { row: PaperOrder } & CancelProps) {
  return (
    <tr>
      <td>{when(row.created_at, "pt-BR") || "—"}</td>
      <td>{row.symbol}</td>
      <td>{sideLabel(row.side)}</td>
      <td>{decimal(row.quantity)}</td>
      <td>{decimal(row.filled_quantity)}</td>
      <td>{decimal(row.price)}</td>
      <td>{decimal(row.fee)}</td>
      <td>{decimal(row.slippage_bps)}</td>
      <td>{orderStateLabel(row.state)}</td>
      <td>{purposeLabel(row.purpose)}</td>
      <td>
        {codeList(row.reasons)}
        {row.reason_detail ? ` (${row.reason_detail})` : ""}
      </td>
      <td>
        {isOpenOrder(row) && (
          <OrderCancel
            order={row}
            busy={busy}
            cancelling={cancellingId === row.id}
            onCancel={onCancel}
          />
        )}
      </td>
    </tr>
  );
}

export function PaperOrderTable({
  rows,
  labelledBy,
  ...cancel
}: { rows: PaperOrder[]; labelledBy: string } & CancelProps) {
  return (
    <div className="table-wrap">
      <table className="ledger" aria-labelledby={labelledBy}>
        <thead>
          <tr>
            <th scope="col">Horário</th>
            <th scope="col">Instrumento</th>
            <th scope="col">Lado</th>
            <th scope="col">Quantidade</th>
            <th scope="col">Preenchido</th>
            <th scope="col">Preço</th>
            <th scope="col">Taxa</th>
            <th scope="col">Slippage (bps)</th>
            <th scope="col">Estado</th>
            <th scope="col">Finalidade</th>
            <th scope="col">Motivo</th>
            <th scope="col">Ação</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <PaperOrderRow key={row.id} row={row} {...cancel} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
