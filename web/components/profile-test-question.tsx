"use client";

import { Choice, ProfileQuestion } from "../lib/profile-test";

export function ProfileTestQuestion({
  question,
  value,
  onSelect,
}: {
  question: ProfileQuestion;
  value?: Choice;
  onSelect: (choice: Choice) => void;
}) {
  return (
    <div role="radiogroup" aria-labelledby={`question-${question.id}`}>
      <p className="muted">
        {question.block} · {question.id}. {question.label}
      </p>
      <h2 className="section" id={`question-${question.id}`}>
        {question.prompt}
      </h2>
      <div className="choices">
        {question.options.map(([code, label]) => (
          <label key={code}>
            <input
              type="radio"
              name={`question-${question.id}`}
              value={code}
              checked={value === code}
              onChange={() => onSelect(code)}
            />
            <span>
              {code}) {label}
            </span>
          </label>
        ))}
      </div>
    </div>
  );
}
