"use client";

import { useCallback, useEffect, useState } from "react";
import { CandleBar } from "../lib/candle-quality";
import { noticeFrom, openSession } from "../lib/session";
import { api } from "../lib/api";

type CandleResponse = {
  price: string;
  quoted_at: string;
  candles: CandleBar[];
};

export function useMarket(initialSymbol = "BTC/USDT") {
  const [symbol, setSymbol] = useState(initialSymbol);
  const [price, setPrice] = useState("");
  const [quotedAt, setQuotedAt] = useState("");
  const [rows, setRows] = useState<CandleBar[]>([]);
  const [note, setNote] = useState("");
  const [ready, setReady] = useState(false);

  const consult = useCallback(async (next: string) => {
    try {
      await openSession();
      const data = await api<CandleResponse>(
        `/market/candles?symbol=${encodeURIComponent(next)}`,
      );
      setSymbol(next);
      setPrice(String(data.price ?? ""));
      setQuotedAt(data.quoted_at || "");
      setRows(data.candles || []);
      setNote("");
    } catch (error) {
      setPrice("");
      setQuotedAt("");
      setRows([]);
      setNote(noticeFrom(error, "Entre na simulação para ver a cobertura."));
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    void consult(initialSymbol);
  }, [consult, initialSymbol]);

  return { symbol, price, quotedAt, rows, note, ready, consult };
}
