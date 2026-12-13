"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { capitalLoadError, decisionError } from "../lib/capital";
import { openSession } from "../lib/session";
import { CapitalView, StepDecision } from "../lib/types";

export function useCapital() {
  const [view, setView] = useState<CapitalView | null>(null);
  const [note, setNote] = useState("");
  const [decisionNote, setDecisionNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    await openSession();
    setView(await api<CapitalView>("/capital"));
  }, []);

  useEffect(() => {
    load().catch((error: unknown) => setNote(capitalLoadError(error)));
  }, [load]);

  async function decide(
    proposalId: string,
    confirm: "APPROVE_STEP" | "REJECT_STEP",
  ) {
    setBusy(true);
    setDecisionNote("");
    try {
      await openSession();
      const result = await api<StepDecision>(
        `/approvals/${encodeURIComponent(proposalId)}/decision`,
        "POST",
        { confirm },
      );
      setDecisionNote(
        confirm === "APPROVE_STEP"
          ? `Degrau ${result.step} confirmado. Teto ${result.cap}. Estado da estratégia: ${result.strategy_status}.`
          : "Proposta recusada. O teto não mudou.",
      );
      await load();
    } catch (error) {
      setDecisionNote(decisionError(error));
    } finally {
      setBusy(false);
    }
  }

  return { view, note, decisionNote, busy, decide };
}
