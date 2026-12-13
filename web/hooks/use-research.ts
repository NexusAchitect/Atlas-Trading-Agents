"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import {
  CycleOutcome,
  DEFAULT_SYMBOL,
  proposalKind,
  proposeError,
  runError,
} from "../lib/research";
import { noticeFrom, openSession } from "../lib/session";
import { Experiment, ProposeInput, ResearchInput } from "../lib/types";

export type { Experiment };

export type RunInput = {
  hypothesis: string;
  symbol: string;
  changeNote: string;
};

const QUEUE_POLL_MS = 4000;
const experimentsKey = ["research", "experiments"] as const;

function loadExperiments() {
  return api<Experiment[]>("/research/experiments");
}

export function useResearch() {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const [outcome, setOutcome] = useState<CycleOutcome | null>(null);

  const session = useQuery({ queryKey: ["session"], queryFn: openSession });
  const experiments = useQuery({
    queryKey: experimentsKey,
    queryFn: loadExperiments,
    enabled: session.isSuccess,
    // Poll only while something waits in the queue; a failed refetch stops it.
    refetchInterval: (query) =>
      !query.state.error &&
      query.state.data?.some((row) => row.status === "queued")
        ? QUEUE_POLL_MS
        : false,
  });

  function begin() {
    setNote("");
    setOutcome(null);
  }

  function refresh() {
    return qc.invalidateQueries({ queryKey: experimentsKey });
  }

  /** Ids on record right before a proposal, to tell a new experiment from a repeat. */
  async function listedIds() {
    const rows = await qc
      .fetchQuery({ queryKey: experimentsKey, queryFn: loadExperiments })
      .catch(() => qc.getQueryData<Experiment[]>(experimentsKey) ?? []);
    return new Set(rows.map((row) => row.id));
  }

  const runCycle = useMutation({
    mutationFn: async (input: RunInput): Promise<CycleOutcome> => {
      await openSession();
      const body: ResearchInput = {
        hypothesis: input.hypothesis,
        context: { symbol: input.symbol || DEFAULT_SYMBOL },
        change_note: input.changeNote,
      };
      const experiment = await api<Experiment>("/research/run", "POST", body);
      return { experiment, kind: "manual" };
    },
    onMutate: begin,
    onSuccess: setOutcome,
    onError: (error) => {
      setNote(runError(error));
    },
    onSettled: refresh,
  });

  const proposeCycle = useMutation({
    mutationFn: async (symbol: string): Promise<CycleOutcome> => {
      await openSession();
      const listed = await listedIds();
      const body: ProposeInput = { context: { symbol } };
      const experiment = await api<Experiment>(
        "/research/propose",
        "POST",
        body,
      );
      return { experiment, kind: proposalKind(experiment, listed) };
    },
    onMutate: begin,
    onSuccess: setOutcome,
    onError: (error, symbol) => {
      setNote(proposeError(error, symbol));
    },
    onSettled: refresh,
  });

  const loadError = session.error ?? experiments.error;
  const rows = experiments.data ?? [];

  return {
    rows,
    ready: experiments.isSuccess,
    note:
      note ||
      (loadError
        ? noticeFrom(loadError, "Entre na simulação para ver os experimentos.")
        : ""),
    outcome,
    busy: runCycle.isPending || proposeCycle.isPending,
    proposing: proposeCycle.isPending,
    queued: rows.filter((row) => row.status === "queued").length,
    run: (input: RunInput) => runCycle.mutate(input),
    propose: (symbol: string) =>
      proposeCycle.mutate(symbol.trim() || DEFAULT_SYMBOL),
  };
}
