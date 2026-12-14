"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { Choice, QuestionnaireResult } from "../lib/profile-test";
import { noticeFrom, openSession } from "../lib/session";

const questionnaireKey = ["profile", "questionnaire"] as const;

export function useProfileTest() {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const session = useQuery({ queryKey: ["session"], queryFn: openSession });
  const questionnaire = useQuery({
    queryKey: questionnaireKey,
    queryFn: () => api<QuestionnaireResult | null>("/profile/questionnaire"),
    enabled: session.isSuccess,
  });
  const save = useMutation({
    mutationFn: (answers: Record<string, Choice>) =>
      api<QuestionnaireResult>("/profile/questionnaire", "POST", { answers }),
    onSuccess: (data) => {
      setNote("");
      qc.setQueryData(questionnaireKey, data);
    },
    onError: (error) => {
      setNote(noticeFrom(error, "Não foi possível salvar o teste."));
    },
  });
  const loadError = session.error ?? questionnaire.error;
  const failed = session.isError || questionnaire.isError;

  return {
    result: questionnaire.isSuccess ? (questionnaire.data ?? null) : null,
    ready: questionnaire.isSuccess,
    failed,
    loading: session.isPending || questionnaire.isLoading,
    note: note || (failed ? noticeFrom(loadError, "Entre para fazer o teste de perfil.") : ""),
    submit: save.mutateAsync,
    submitting: save.isPending,
    dismiss() {
      setNote("");
    },
  };
}
