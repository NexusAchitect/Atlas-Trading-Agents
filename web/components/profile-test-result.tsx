"use client";

import { QuestionnaireResult, fitLabel } from "../lib/profile-test";
import { Button, Card } from "./ui";

const SUITABILITY_URL =
  "https://www.gov.br/investidor/pt-br/investir/antes-de-investir/respeite-o-seu-perfil-de-investidor/entenda-o-suitability";

export function ProfileTestResult({
  result,
  onRetake,
}: {
  result: QuestionnaireResult;
  onRetake: () => void;
}) {
  const when = new Date(result.completed_at).toLocaleString("pt-BR");
  return (
    <div className="stack">
      <Card>
        <div className="metric">
          <small>Pontuação</small>
          <strong>{result.score}</strong>
        </div>
        <div className="metric">
          <small>Perfil bruto</small>
          <strong>{result.raw_profile}</strong>
          <p className="muted">{result.raw_text}</p>
        </div>
        <div className="metric">
          <small>Perfil final</small>
          <strong>{result.final_profile}</strong>
          <p className="muted">{result.final_text}</p>
          <p className="muted section">Concluído em {when}</p>
        </div>
      </Card>
      <Card title="Travas">
        <div className="card-body">
          {result.locks.length > 0 ? (
            <ul>
              {result.locks.map((lock) => (
                <li key={lock.code}>{lock.message}</li>
              ))}
            </ul>
          ) : (
            <p>Nenhuma trava restringiu o perfil bruto.</p>
          )}
        </div>
      </Card>
      {result.contradictions.length > 0 ? (
        <div role="alert" className="error">
          <h2>Respostas para revisar</h2>
          <ul>
            {result.contradictions.map((item) => (
              <li key={item.code}>{item.message}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <Card title={`Investimentos ilustrativos — ${result.final_profile}`}>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Investimento</th>
                <th>{result.final_profile}</th>
              </tr>
            </thead>
            <tbody>
              {result.illustrative.map((row) => (
                <tr key={row.instrument}>
                  <td>{row.instrument}</td>
                  <td>{fitLabel(row.fit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card-body">
          <p className="muted">
            Legenda: compatível, sujeito a análise adicional, geralmente incompatível.
          </p>
          <p className="section">
            A tabela é ilustrativa, não é recomendação individual nem autorização para operar.
          </p>
          <p className="muted section">
            Metodologia preliminar inspirada nos três pilares da Resolução CVM 30/2021
            (objetivos, situação financeira, conhecimento), não é gabarito oficial da CVM.
          </p>
          <p className="section">
            <a href={SUITABILITY_URL}>Entenda o suitability</a>
          </p>
        </div>
      </Card>
      <div className="profile-test-actions">
        <Button primary onClick={onRetake}>
          Refazer teste
        </Button>
      </div>
    </div>
  );
}
