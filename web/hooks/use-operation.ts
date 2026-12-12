"use client";

import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { noticeFrom, openSession } from "../lib/session";

export type RealizedPosition = {
  id: string;
  symbol: string;
  quantity: string;
  cost: string;
  realized: string;
};

export function useOperation() {
  const [rows, setRows] = useState<RealizedPosition[]>([]);
  const [note, setNote] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    openSession()
      .then(() => api<RealizedPosition[]>("/positions/realized"))
      .then((data) => setRows(data || []))
      .catch((error: unknown) => {
        setNote(noticeFrom(error, "Entre na simulação para ver a operação."));
      })
      .finally(() => setReady(true));
  }, []);

  return { rows, note, ready };
}
