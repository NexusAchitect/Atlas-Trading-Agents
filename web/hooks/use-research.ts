"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { apiMessage, noticeFrom, openSession } from "../lib/session";

export type Experiment = {
  id: string;
  hypothesis: string;
  status: string;
  code_hash: string;
  result?: { reasons?: string[] };
  created_at: string;
};

export function useResearch() {
  const [rows, setRows] = useState<Experiment[]>([]);
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [reasons, setReasons] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    await openSession();
    setRows(await api<Experiment[]>("/research/experiments"));
  }, []);

  useEffect(() => {
    load().catch((error: unknown) => {
      setNote(noticeFrom(error, "Entre na simulação para ver os experimentos."));
    });
  }, [load]);

  async function run(input: {
    hypothesis: string;
    symbol: string;
    changeNote: string;
  }) {
    setBusy(true);
    setNote("");
    setStatus("");
    setReasons("");
    try {
      await openSession();
      const result = await api<{
        id: string;
        status: string;
        result?: { reasons?: unknown[] };
      }>("/research/run", "POST", {
        hypothesis: input.hypothesis,
        context: { symbol: input.symbol || "BTC/USDT" },
        change_note: input.changeNote,
      });
      setStatus(result.status);
      const listed = result.result?.reasons?.map(String).filter(Boolean) ?? [];
      setReasons(listed.join(", "));
      await load();
    } catch (error) {
      setNote(apiMessage(error, "Não foi possível registrar o experimento."));
    } finally {
      setBusy(false);
    }
  }

  return { rows, note, status, reasons, busy, run };
}
