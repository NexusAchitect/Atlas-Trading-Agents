"use client";

import { codeList, ladderCurrent, usd } from "../lib/capital";
import { percent } from "../lib/operation";
import { CapitalView } from "../lib/types";

export function CapitalLadder({ view }: { view: CapitalView }) {
  const current = ladderCurrent(view);
  const progress = view.progress;
  return (
    <section aria-labelledby="ladder-title">
      <h2 id="ladder-title">Escada de capital</h2>
      <p className="quiet">
        {view.live_enabled
          ? "A flag de capital real está ligada. Esta tela não a desliga."
          : "A flag de capital real está desligada. Esta tela não a liga."}
        {view.killed ? " A pausa de emergência está ligada." : ""}
      </p>
      <ol className="ladder">
        {view.ladder.map((amount, index) => (
          <li
            key={amount}
            className={index === current ? "current" : undefined}
            aria-current={index === current ? "step" : undefined}
          >
            {usd(amount)}
            {index === current ? " — degrau atual" : ""}
          </li>
        ))}
      </ol>
      {current === null ? (
        <p>Nenhum degrau aberto. O primeiro teto é {usd(view.ladder[0])}.</p>
      ) : (
        <p>
          Teto {usd(view.cap)}, ainda cabe {usd(view.room)}. Capital do degrau{" "}
          {usd(view.live_cash)}. Resultado {usd(progress.pnl)}, drawdown{" "}
          {percent(progress.drawdown)}. Trades {progress.closed_trades} de{" "}
          {progress.min_trades}, dias {progress.days} de {progress.min_days}.
        </p>
      )}
      {progress.missing.length > 0 && (
        <p className="quiet">
          Para uma proposta de subida, falta: {codeList(progress.missing)}.
        </p>
      )}
    </section>
  );
}
