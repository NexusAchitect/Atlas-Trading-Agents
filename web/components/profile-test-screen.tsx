"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReactNode, useState } from "react";
import { useProfileTest } from "../hooks/use-profile-test";
import { Choice } from "../lib/profile-test";
import { AuthenticatedShell } from "./authenticated-shell";
import { ProfileTestQuiz } from "./profile-test-quiz";
import { ProfileTestResult } from "./profile-test-result";

const lede =
  "Questionário preliminar. Uma alternativa por pergunta. O resultado não altera capital nem modo de operação.";

export function ProfileTestScreen({ retake }: { retake: boolean }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <AuthenticatedShell page="profile" title="Teste de perfil" lede={lede}>
        <ProfileTestPanel retake={retake} />
      </AuthenticatedShell>
    </QueryClientProvider>
  );
}

function ProfileTestPanel({ retake }: { retake: boolean }) {
  const test = useProfileTest();
  const [taking, setTaking] = useState(retake);
  const [attempt, setAttempt] = useState(0);
  const showQuiz = test.ready && (taking || test.result === null);

  async function finish(answers: Record<string, Choice>) {
    try {
      await test.submit(answers);
      setTaking(false);
    } catch {
      setTaking(true);
    }
  }

  function retakeQuiz() {
    test.dismiss();
    setAttempt((current) => current + 1);
    setTaking(true);
  }

  let body: ReactNode;
  if (test.loading) {
    body = <p className="muted">Carregando…</p>;
  } else if (test.failed) {
    body = (
      <div role="alert" className="error">
        {test.note}{" "}
        <a className="button" href="/">
          Ir para o acesso
        </a>
      </div>
    );
  } else if (showQuiz) {
    body = (
      <ProfileTestQuiz
        key={attempt}
        note={test.note}
        submitting={test.submitting}
        onSubmit={finish}
        onDismiss={test.dismiss}
      />
    );
  } else if (test.result) {
    body = <ProfileTestResult result={test.result} onRetake={retakeQuiz} />;
  } else {
    body = null;
  }

  return <div className="narrow">{body}</div>;
}
