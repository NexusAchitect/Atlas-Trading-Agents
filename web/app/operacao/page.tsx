"use client";

import { DuskFrame } from "../../components/dusk-frame";
import { money } from "../../components/ui";
import { useOperation } from "../../hooks/use-operation";

export default function OperationPage() {
  const { rows, note, ready } = useOperation();
  const realized = rows.reduce((sum, row) => sum + Number(row.realized || 0), 0);

  return (
    <DuskFrame
      title="Operação"
      lede="Posições persistidas e o resultado realizado. A deriva compara esse resultado com a faixa do backtest."
    >
      {note && <p role="alert">{note}</p>}
      {ready && !note && <p>Resultado realizado {money(realized)}</p>}
      <p className="quiet">
        A faixa parte do resultado do teste e abre metade desse valor para cada
        lado, com pelo menos 1 USD. Fora dela, a estratégia é rebaixada e volta
        para revisão.
      </p>
      <table>
        <thead>
          <tr>
            <th>Instrumento</th>
            <th>Quantidade</th>
            <th>Custo</th>
            <th>Realizado</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.symbol}</td>
              <td>{row.quantity}</td>
              <td>{money(row.cost)}</td>
              <td>{money(row.realized || 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {ready && !rows.length && !note && (
        <p className="quiet">Nenhuma posição registrada.</p>
      )}
    </DuskFrame>
  );
}
