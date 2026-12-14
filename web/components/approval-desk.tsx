"use client";

import { FormEvent } from "react";
import { useApproval } from "../hooks/use-approval";
import { useCapital } from "../hooks/use-capital";
import { CapitalLadder } from "./capital-ladder";
import { DeskScreen } from "./desk-screen";
import { StepProposalForm } from "./step-proposal";
import { StrategyGates } from "./strategy-gates";

const title = "Aprovação";
const lede =
  "A confirmação humana é uma das travas. A flag de capital real não muda nesta tela.";

export function ApprovalDesk() {
  return (
    <DeskScreen route="/aprovacao" title={title} lede={lede}>
      <ApprovalBoard />
    </DeskScreen>
  );
}

function ApprovalBoard() {
  const approval = useApproval();
  const capital = useCapital();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const strategyId = String(
      new FormData(event.currentTarget).get("strategy_id") || "",
    );
    void approval.approve(strategyId);
  }

  return (
    <>
      {approval.note ? <p role="alert">{approval.note}</p> : null}
      {capital.note ? <p role="alert">{capital.note}</p> : null}
      {approval.status && (
        <p role="status">
          Estado registrado: {approval.status}.
          {approval.evidence ? ` ${approval.evidence}` : ""} A confirmação não
          liga a execução com capital real.
        </p>
      )}
      {capital.view && (
        <>
          <CapitalLadder view={capital.view} />
          <StrategyGates rows={capital.view.strategies} />
          <StepProposalForm
            proposal={capital.view.proposal}
            busy={capital.busy}
            note={capital.decisionNote}
            onDecide={(id, confirm) => void capital.decide(id, confirm)}
          />
        </>
      )}
      <section aria-labelledby="approve-live-title">
        <h2 id="approve-live-title">Capital mínimo</h2>
        <form className="entry" onSubmit={submit}>
          {approval.rows.length ? (
            <label>
              Estratégia
              <select
                name="strategy_id"
                defaultValue={approval.rows[0].id}
                required
              >
                {approval.rows.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name} · {row.status}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label>
              Identificador da estratégia
              <input name="strategy_id" required />
            </label>
          )}
          <button type="submit" disabled={approval.busy}>
            Aprovar para capital mínimo
          </button>
        </form>
      </section>
    </>
  );
}
