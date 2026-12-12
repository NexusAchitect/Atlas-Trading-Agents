"use client";

import { api } from "../lib/api";
import { Copy, Lang } from "../lib/i18n";
import { Profile } from "../lib/types";
import { text } from "../lib/values";
import { Button, Card, Field } from "./ui";

type Run = (fn: () => Promise<unknown>, success?: string) => void;

const SCORES = [
  "experience",
  "knowledge",
  "tolerance",
  "loss_capacity",
  "horizon",
  "liquidity_need",
  "leverage_experience",
  "derivatives_knowledge",
] as const;

export function ProfileSection({
  c,
  lang,
  profile,
  busy,
  verified,
  run,
}: {
  c: Copy;
  lang: Lang;
  profile?: Profile | null;
  busy: boolean;
  verified: boolean;
  run: Run;
}) {
  return (
    <div className="stack narrow">
      {profile && (
        <Card title={profile.result.eligible ? c.eligible : c.ineligible}>
          <div className="card-body score-grid">
            {[
              [c.toleranceLabel, profile.result.tolerance_score],
              [c.capacity, profile.result.capacity_score],
              [c.effective, profile.result.effective_score],
              [c.region, profile.result.region],
            ].map(([label, value]) => (
              <div key={label}>
                <small>{label}</small>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
        </Card>
      )}
      <Card>
        <div className="card-body">
          <p className="muted">
            {c.profileHint}
            <br />
            {c.scoreHint}
          </p>
          <form
            className="form"
            style={{ marginTop: 20 }}
            key={text(profile?.answers.country) || "new"}
            onSubmit={(e) => {
              e.preventDefault();
              const data: Record<string, unknown> = Object.fromEntries(
                new FormData(e.currentTarget),
              );
              for (const k of SCORES) data[k] = Number(data[k]);
              void run(() => api("/profile", "PUT", data));
            }}
          >
            <div className="form-grid">
              <label>
                {c.country}
                <select
                  name="country"
                  defaultValue={text(profile?.answers.country) || "BR"}
                >
                  {["BR", "US", "DE", "FR", "PT", "GB"].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              <Field
                name="capital"
                label={c.profileCapital}
                type="number"
                value={text(profile?.answers.capital) || "10000"}
                min={1}
                step="0.01"
              />
              <label>
                {c.objective}
                <select
                  name="objective"
                  defaultValue={text(profile?.answers.objective) || "growth"}
                >
                  <option value="growth">
                    {lang === "pt" ? "Crescimento" : "Growth"}
                  </option>
                  <option value="income">
                    {lang === "pt" ? "Renda" : "Income"}
                  </option>
                  <option value="preservation">
                    {lang === "pt" ? "Preservação" : "Preservation"}
                  </option>
                </select>
              </label>
              <label>
                {c.preference}
                <select
                  name="preference"
                  defaultValue={text(profile?.answers.preference) || "trend"}
                >
                  {["trend", "swing", "position"].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              {SCORES.map((k) => (
                <label key={k}>
                  {c[k]}
                  <select name={k} defaultValue={text(profile?.answers[k]) || "0"}>
                    {[0, 1, 2, 3, 4].map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
            <Button type="submit" primary disabled={busy || !verified}>
              {c.save}
            </Button>
          </form>
        </div>
      </Card>
    </div>
  );
}
