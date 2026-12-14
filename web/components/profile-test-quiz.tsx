"use client";

import { useState } from "react";
import {
  Choice,
  QUESTION_COUNT,
  QUESTIONS,
  answeredCount,
  completedAnswers,
} from "../lib/profile-test";
import { ProfileTestQuestion } from "./profile-test-question";
import { Button, Card } from "./ui";

export function ProfileTestQuiz({
  note,
  submitting,
  onSubmit,
  onDismiss,
}: {
  note: string;
  submitting: boolean;
  onSubmit: (answers: Record<string, Choice>) => Promise<void>;
  onDismiss: () => void;
}) {
  const [answers, setAnswers] = useState<Partial<Record<string, Choice>>>({});
  const [index, setIndex] = useState(0);
  const question = QUESTIONS[index];
  const selected = question ? answers[question.id] : undefined;
  const answered = answeredCount(answers);
  const last = index === QUESTIONS.length - 1;
  const progress = `${(answered / QUESTION_COUNT) * 100}%`;

  function restart() {
    onDismiss();
    setAnswers({});
    setIndex(0);
  }

  function finish() {
    const complete = completedAnswers(answers);
    if (!complete || submitting) return;
    void onSubmit(complete);
  }

  if (!question) return null;

  return (
    <Card>
      <div className="card-body">
        <p className="muted" aria-live="polite">
          {answered} de {QUESTION_COUNT} respondidas
        </p>
        <div className="bar profile-progress" aria-hidden="true">
          <span style={{ width: progress }} />
        </div>
        <ProfileTestQuestion
          question={question}
          value={selected}
          onSelect={(choice) =>
            setAnswers((current) => ({ ...current, [question.id]: choice }))
          }
        />
        {note ? (
          <p role="alert" className="error">
            {note}
          </p>
        ) : null}
        <div className="profile-test-actions">
          <Button onClick={restart} disabled={submitting}>
            Reiniciar
          </Button>
          {index > 0 ? (
            <Button
              onClick={() => setIndex((current) => Math.max(current - 1, 0))}
              disabled={submitting}
            >
              Anterior
            </Button>
          ) : null}
          {last ? (
            <Button
              primary
              onClick={finish}
              disabled={answered < QUESTION_COUNT || submitting}
            >
              Concluir
            </Button>
          ) : (
            <Button
              primary
              onClick={() =>
                setIndex((current) => Math.min(current + 1, QUESTIONS.length - 1))
              }
              disabled={!selected || submitting}
            >
              Próxima
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}
