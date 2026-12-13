"use client";

import { useState } from "react";
import { PaperOrder } from "../hooks/use-operation";
import { sideLabel } from "../lib/operation";

/**
 * Cancel button with an inline confirmation. The question comes before the
 * buttons so a double click never lands on the confirmation, and the focus
 * goes to the choice that keeps the order.
 */
export function OrderCancel({
  order,
  busy,
  cancelling,
  onCancel,
}: {
  order: PaperOrder;
  busy: boolean;
  cancelling: boolean;
  onCancel: (order: PaperOrder) => void;
}) {
  const [step, setStep] = useState<"idle" | "asking" | "kept">("idle");
  const name = `ordem de ${sideLabel(order.side).toLowerCase()} de ${order.symbol}`;

  if (step === "asking") {
    return (
      <span role="group" aria-label={`Confirmar o cancelamento da ${name}`}>
        Cancelar esta ordem?{" "}
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setStep("idle");
            onCancel(order);
          }}
        >
          Confirmar cancelamento
        </button>{" "}
        <button type="button" autoFocus onClick={() => setStep("kept")}>
          Manter ordem
        </button>
      </span>
    );
  }

  return (
    <button
      type="button"
      // Back from "Manter ordem": the focus returns to where it started.
      autoFocus={step === "kept"}
      disabled={busy}
      aria-busy={cancelling}
      aria-label={`${cancelling ? "Cancelando" : "Cancelar"} ${name}`}
      onClick={() => setStep("asking")}
    >
      {cancelling ? "Cancelando…" : "Cancelar"}
    </button>
  );
}
