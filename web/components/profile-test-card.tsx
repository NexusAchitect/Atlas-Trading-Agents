"use client";

import { useProfileTest } from "../hooks/use-profile-test";
import { Card } from "./ui";

export function ProfileTestCard() {
  const test = useProfileTest();
  return (
    <Card title="Teste de perfil">
      <div className="card-body">
        <p className="muted">
          Teste preliminar e educativo. Não altera o degrau de capital nem libera modo de
          operação.
        </p>
        {test.failed ? <p role="alert">{test.note}</p> : null}
        {test.loading ? (
          <p className="muted">Carregando…</p>
        ) : test.result ? (
          <>
            <p>
              Perfil atual: <strong>{test.result.final_profile}</strong>
            </p>
            <p className="muted">{test.result.final_text}</p>
            <p className="muted">
              Pontuação {test.result.score}. Perfil bruto: {test.result.raw_profile}.
            </p>
            <div className="profile-test-actions">
              <a className="button" href="/perfil/teste">
                Ver resultado
              </a>
              <a className="button primary" href="/perfil/teste?refazer=1">
                Refazer teste
              </a>
            </div>
          </>
        ) : (
          <div className="profile-test-actions">
            <a className="button primary" href="/perfil/teste">
              Fazer teste de perfil
            </a>
          </div>
        )}
      </div>
    </Card>
  );
}
