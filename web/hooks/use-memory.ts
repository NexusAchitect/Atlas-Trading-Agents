"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { apiMessage, noticeFrom, openSession } from "../lib/session";
import { Lesson, LessonInput, LessonUpdate } from "../lib/types";

export type { Lesson };

export type LessonDraft = {
  kind: LessonInput["kind"];
  summary: string;
  cause: string;
  rule: string;
  context: Record<string, unknown>;
  origin: string;
};

export function useLessons() {
  const [rows, setRows] = useState<Lesson[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    await openSession();
    setRows(await api<Lesson[]>("/memory/lessons"));
  }, []);

  useEffect(() => {
    load().catch((error: unknown) => {
      setNote(noticeFrom(error, "Entre na simulação para ver a memória."));
    });
  }, [load]);

  function fail(message: string) {
    setNote(message);
  }

  async function toggle(lesson: Lesson) {
    setBusy(true);
    setNote("");
    try {
      await openSession();
      const body: LessonUpdate = { active: !lesson.active };
      await api(`/memory/lessons/${lesson.id}`, "PUT", body);
      await load();
    } catch (error) {
      setNote(apiMessage(error, "Não foi possível atualizar a lição."));
    } finally {
      setBusy(false);
    }
  }

  async function create(draft: LessonDraft) {
    setBusy(true);
    setNote("");
    try {
      await openSession();
      const body: LessonInput = {
        kind: draft.kind,
        summary: draft.summary,
        cause: draft.cause,
        rule: draft.rule,
        context: draft.context,
        origin: draft.origin,
      };
      await api("/memory/lessons", "POST", body);
      await load();
      return true;
    } catch (error) {
      setNote(apiMessage(error, "Não foi possível registrar a lição."));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function save(lesson: Lesson, draft: Omit<LessonDraft, "origin">) {
    setBusy(true);
    setNote("");
    try {
      await openSession();
      const body: LessonUpdate = {
        kind: draft.kind,
        summary: draft.summary,
        cause: draft.cause,
        rule: draft.rule,
        context: draft.context,
      };
      await api(`/memory/lessons/${lesson.id}`, "PUT", body);
      await load();
      return true;
    } catch (error) {
      setNote(apiMessage(error, "Não foi possível atualizar a lição."));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return { rows, note, busy, toggle, create, save, fail };
}
