"use client";

import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { apiMessage, noticeFrom, openSession } from "../lib/session";
import { Approval, Strategy } from "../lib/types";
import { experimentEvidence, paperEvidence } from "../lib/values";

export function useApproval() {
  const [rows, setRows] = useState<Strategy[]>([]);
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [evidence, setEvidence] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    openSession()
      .then(() => api<Strategy[]>("/catalog"))
      .then(setRows)
      .catch((error: unknown) => {
        setNote(
          noticeFrom(error, "Entre na simulação para revisar uma estratégia."),
        );
      });
  }, []);

  async function approve(strategyId: string) {
    setBusy(true);
    setNote("");
    setStatus("");
    setEvidence("");
    try {
      await openSession();
      const result = await api<Approval>("/approvals", "POST", {
        strategy_id: strategyId,
        confirm: "APPROVE_LIVE",
      });
      setStatus(result.status);
      setEvidence(
        [experimentEvidence(result.experiment), paperEvidence(result.paper)]
          .filter(Boolean)
          .join(" "),
      );
    } catch (error) {
      setNote(apiMessage(error, "Não foi possível registrar a aprovação."));
    } finally {
      setBusy(false);
    }
  }

  return { rows, note, status, evidence, busy, approve };
}
