"use client";

import { FormEvent, useState } from "react";
import { DeskScreen } from "../../components/desk-screen";
import { Lesson, LessonDraft, useLessons } from "../../hooks/use-memory";

const empty = {
  kind: "guidance" as const,
  summary: "",
  cause: "",
  rule: "",
  context: "",
  origin: "human",
};

function kindLabel(kind: string | null | undefined) {
  if (kind === "lock") return "trava";
  if (kind === "guidance") return "orientação";
  return kind || "—";
}

function draftFrom(row: Lesson) {
  return {
    kind: row.kind === "lock" ? ("lock" as const) : ("guidance" as const),
    summary: row.summary ?? "",
    cause: row.cause ?? "",
    rule: row.rule ?? "",
    context: row.context ? JSON.stringify(row.context) : "",
    origin: row.origin ?? "human",
  };
}

function readContext(raw: string): Record<string, unknown> | null {
  const text = raw.trim();
  if (!text) return {};
  try {
    const parsed = JSON.parse(text) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
      return null;
    return parsed as Record<string, unknown>;
  } catch {
    return null;
  }
}

const title = "Memória";
const lede =
  "Lições de orientação entram no contexto. Travas são regras que o código verifica. Inativas continuam na lista quando a API as devolve.";

export default function MemoryPage() {
  return (
    <DeskScreen route="/memoria" title={title} lede={lede}>
      <MemoryBoard />
    </DeskScreen>
  );
}

function MemoryBoard() {
  const { rows, note, busy, toggle, create, save, fail } = useLessons();
  const [editing, setEditing] = useState("");
  const [formKey, setFormKey] = useState(0);
  const current = rows.find((row) => row.id === editing);
  const fields = current ? draftFrom(current) : empty;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const kind = data.get("kind") === "lock" ? "lock" : "guidance";
    const context = readContext(String(data.get("context") || ""));
    if (!context) {
      fail("O contexto precisa ser um objeto JSON.");
      return;
    }
    const draft: LessonDraft = {
      kind,
      summary: String(data.get("summary") || "").trim(),
      cause: String(data.get("cause") || "").trim(),
      rule: String(data.get("rule") || "").trim(),
      context,
      origin: String(data.get("origin") || "human").trim() || "human",
    };
    const ok = current ? await save(current, draft) : await create(draft);
    if (ok) {
      setEditing("");
      setFormKey((value) => value + 1);
    }
  }

  return (
    <>
      {note ? (
        <p className="note" role="alert">
          {note}
        </p>
      ) : null}
      <form
        className="entry"
        key={`${editing || "new"}-${formKey}`}
        onSubmit={(event) => void submit(event)}
      >
        <label>
          Tipo
          <select name="kind" defaultValue={fields.kind} required>
            <option value="guidance">orientação</option>
            <option value="lock">trava</option>
          </select>
        </label>
        <label>
          O que aconteceu
          <textarea
            name="summary"
            required
            minLength={2}
            maxLength={500}
            defaultValue={fields.summary}
          />
        </label>
        <label>
          Causa
          <input
            name="cause"
            required
            minLength={2}
            maxLength={500}
            defaultValue={fields.cause}
          />
        </label>
        <label>
          Regra
          <input
            name="rule"
            required
            minLength={1}
            maxLength={500}
            defaultValue={fields.rule}
          />
        </label>
        <label>
          Contexto (objeto JSON)
          <textarea
            name="context"
            defaultValue={fields.context}
            spellCheck={false}
          />
        </label>
        {!current && (
          <label>
            Origem
            <input name="origin" maxLength={16} defaultValue={fields.origin} />
          </label>
        )}
        <div className="actions">
          <button type="submit" disabled={busy}>
            {current ? "Atualizar lição" : "Registrar lição"}
          </button>
          {current && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setEditing("");
                setFormKey((value) => value + 1);
              }}
            >
              Cancelar
            </button>
          )}
        </div>
      </form>
      {!note && !rows.length ? (
        <p className="quiet">Nenhuma lição registrada.</p>
      ) : null}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Tipo</th>
              <th>O que aconteceu</th>
              <th>Causa</th>
              <th>Regra</th>
              <th>Situação</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{kindLabel(row.kind)}</td>
                <td>{row.summary}</td>
                <td>{row.cause}</td>
                <td>{row.rule}</td>
                <td>{row.active ? "ativa" : "inativa"}</td>
                <td>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setEditing(row.id)}
                  >
                    Editar
                  </button>{" "}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void toggle(row)}
                  >
                    {row.active ? "Desativar" : "Reativar"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
