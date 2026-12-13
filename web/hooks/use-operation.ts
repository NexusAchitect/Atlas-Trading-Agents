"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { flattenError } from "../lib/capital";
import {
  CancelOutcome,
  cancelError,
  isOpenOrder,
  loadError,
  paperLoadError,
  routeMissing,
} from "../lib/operation";
import { openSession } from "../lib/session";
import {
  Agent,
  CapitalView,
  FlattenResult,
  LiveOperation,
  OrderCancelResult,
  PaperOperation,
  PaperOrder,
} from "../lib/types";

export type { PaperOrder };

export type RealizedPosition = {
  id: string;
  symbol: string;
  quantity: string;
  cost: string;
  realized: string;
};

const OPEN_POLL_MS = 4000;
const operationKey = ["operation"] as const;
const positionsKey = [...operationKey, "positions"] as const;
const ordersKey = [...operationKey, "orders"] as const;
const paperKey = [...operationKey, "paper"] as const;
const liveKey = [...operationKey, "live"] as const;
const liveOrdersKey = [...operationKey, "live-orders"] as const;
const capitalKey = [...operationKey, "capital"] as const;
const agentsKey = [...operationKey, "agents"] as const;

async function loadPositions() {
  return (await api<RealizedPosition[]>("/positions/realized")) ?? [];
}

async function loadOrders() {
  return (await api<PaperOrder[]>("/orders?mode=PAPER")) ?? [];
}

function loadPaper() {
  return api<PaperOperation>("/operation/paper");
}

function loadLive() {
  return api<LiveOperation>("/operation/live");
}

async function loadLiveOrders() {
  return (await api<PaperOrder[]>("/orders?mode=LIVE")) ?? [];
}

function loadCapital() {
  return api<CapitalView>("/capital");
}

async function loadAgents() {
  return (await api<Agent[]>("/agents")) ?? [];
}

export function useOperation() {
  const qc = useQueryClient();
  const [cancelMode, setCancelMode] = useState("");
  const [cancelNote, setCancelNote] = useState("");
  const [outcome, setOutcome] = useState<CancelOutcome | null>(null);
  const [flattenNote, setFlattenNote] = useState("");
  const [flattenResult, setFlattenResult] = useState<FlattenResult | null>(null);

  const session = useQuery({ queryKey: ["session"], queryFn: openSession });
  const signedIn = session.isSuccess;

  const orders = useQuery({
    queryKey: ordersKey,
    queryFn: loadOrders,
    enabled: signedIn,
    // Poll only while an order is open; a failed refetch stops it.
    refetchInterval: (query) =>
      !query.state.error && query.state.data?.some(isOpenOrder)
        ? OPEN_POLL_MS
        : false,
  });
  const liveOrders = useQuery({
    queryKey: liveOrdersKey,
    queryFn: loadLiveOrders,
    enabled: signedIn,
    refetchInterval: (query) =>
      !query.state.error && query.state.data?.some(isOpenOrder)
        ? OPEN_POLL_MS
        : false,
  });
  const orderRows = orders.data ?? [];
  const liveRows = liveOrders.data ?? [];
  const open = orderRows.filter(isOpenOrder).length;
  const liveOpen = liveRows.filter(isOpenOrder).length;
  const watching = (!orders.error && open > 0) || (!liveOrders.error && liveOpen > 0);

  // The paper state and the positions move with the open orders, so they
  // follow the same clock; each one stops on its own failure too.
  const paper = useQuery({
    queryKey: paperKey,
    queryFn: loadPaper,
    enabled: signedIn,
    refetchInterval: (query) =>
      watching && !query.state.error ? OPEN_POLL_MS : false,
  });
  const live = useQuery({
    queryKey: liveKey,
    queryFn: loadLive,
    enabled: signedIn,
    refetchInterval: (query) =>
      watching && !query.state.error ? OPEN_POLL_MS : false,
  });
  const capital = useQuery({
    queryKey: capitalKey,
    queryFn: loadCapital,
    enabled: signedIn,
    refetchInterval: (query) =>
      watching && !query.state.error ? OPEN_POLL_MS : false,
  });
  const agents = useQuery({
    queryKey: agentsKey,
    queryFn: loadAgents,
    enabled: signedIn,
  });
  const positions = useQuery({
    queryKey: positionsKey,
    queryFn: loadPositions,
    enabled: signedIn,
    refetchInterval: (query) =>
      watching && !query.state.error ? OPEN_POLL_MS : false,
  });

  const cancelOrder = useMutation({
    mutationFn: async (order: PaperOrder): Promise<CancelOutcome> => {
      await openSession();
      const result = await api<OrderCancelResult>(
        `/orders/${encodeURIComponent(order.id)}/cancel`,
        "POST",
      );
      return { order, result };
    },
    onMutate: (order) => {
      setCancelMode(order.mode);
      setCancelNote("");
      setOutcome(null);
    },
    onSuccess: setOutcome,
    onError: (error) => {
      setCancelNote(cancelError(error));
    },
    // Whatever the answer, the order may have changed: read everything again.
    onSettled: () => qc.invalidateQueries({ queryKey: operationKey }),
  });

  const flatten = useMutation({
    mutationFn: async () => {
      await openSession();
      return api<FlattenResult>("/risk/flatten", "POST", {
        confirm: "CLOSE_LIVE_POSITIONS",
      });
    },
    onMutate: () => {
      setFlattenNote("");
      setFlattenResult(null);
    },
    onSuccess: setFlattenResult,
    onError: (error) => setFlattenNote(flattenError(error)),
    onSettled: () => qc.invalidateQueries({ queryKey: operationKey }),
  });

  const baseError = session.error ?? positions.error;
  const paperError = [orders.error, paper.error].find(
    (error) => error && !routeMissing(error),
  );

  return {
    signedIn,
    note: baseError
      ? loadError(baseError)
      : paperError
        ? paperLoadError(paperError)
        : "",
    positions: positions.data ?? [],
    positionsReady: positions.data !== undefined,
    positionsFailed: Boolean(baseError),
    paper: paper.data ?? null,
    paperLoading: paper.isLoading,
    paperMissing: routeMissing(paper.error),
    orders: orderRows,
    ordersReady: orders.data !== undefined,
    ordersLoading: orders.isLoading,
    ordersMissing: routeMissing(orders.error),
    open,
    watching,
    busy: cancelOrder.isPending,
    cancellingId: cancelOrder.isPending
      ? (cancelOrder.variables?.id ?? "")
      : "",
    outcome,
    cancelMode,
    cancelNote,
    cancel: (order: PaperOrder) => cancelOrder.mutate(order),
    live: live.data ?? null,
    liveLoading: live.isLoading,
    liveMissing: routeMissing(live.error),
    liveOrders: liveRows,
    liveOrdersReady: liveOrders.data !== undefined,
    liveOrdersLoading: liveOrders.isLoading,
    liveOrdersMissing: routeMissing(liveOrders.error),
    liveOpen,
    capital: capital.data ?? null,
    capitalLoading: capital.isLoading,
    agents: agents.data ?? [],
    agentsLoading: agents.isLoading,
    flattenBusy: flatten.isPending,
    flattenResult,
    flattenNote,
    flatten: () => flatten.mutate(),
  };
}
