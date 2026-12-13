"use client";

import { useState } from "react";
import { proposalSummary } from "../lib/capital";
import { StepProposal } from "../lib/types";

const APPROVE = "APPROVE_STEP";
const REJECT = "REJECT_STEP";

export function StepProposalForm({
  proposal,
  busy,
  note,
  onDecide,
}: {
  proposal: StepProposal | null;
  busy: boolean;
  note: string;
  onDecide: (
    proposalId: string,
    confirm: "APPROVE_STEP" | "REJECT_STEP",
  ) => void;
}) {
  const [typed, setTyped] = useState("");

  function submit(confirm: typeof APPROVE | typeof REJECT) {
    if (!proposal || typed !== confirm) return;
    setTyped("");
    onDecide(proposal.id, confirm);
  }

  return (
    <section aria-labelledby="proposal-title">
      <h2 id="proposal-title">Proposta de subida</h2>
      {note && <p role="status">{note}</p>}
      {!proposal && (
        <p className="quiet">Nenhuma proposta de subida pendente.</p>
      )}
      {proposal && (
        <>
          <p>{proposalSummary(proposal)}</p>
          <p className="quiet">
            O teto só muda se você digitar {APPROVE}. Digitar {REJECT} recusa e
            o teto fica onde está.
          </p>
          <form className="entry" onSubmit={(event) => event.preventDefault()}>
            <label>
              Confirmação
              <input
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
                autoComplete="off"
                spellCheck={false}
                aria-describedby="proposal-title"
              />
            </label>
            <div className="actions">
              <button
                type="button"
                disabled={busy || typed !== APPROVE}
                onClick={() => submit(APPROVE)}
              >
                Confirmar subida
              </button>
              <button
                type="button"
                disabled={busy || typed !== REJECT}
                onClick={() => submit(REJECT)}
              >
                Recusar proposta
              </button>
            </div>
          </form>
        </>
      )}
    </section>
  );
}
