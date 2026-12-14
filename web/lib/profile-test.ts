import type { QuestionnaireResult } from "./types";

export type { QuestionnaireResult };

export type Choice = "A" | "B" | "C" | "D" | "E";

export type Fit = QuestionnaireResult["illustrative"][number]["fit"];

export type ProfileQuestion = {
  id: string;
  block: string;
  label: string;
  prompt: string;
  options: readonly (readonly [Choice, string])[];
};

export const FIT_LABEL: Record<Fit, string> = {
  compativel: "compatível",
  analise: "sujeito a análise adicional",
  incompativel: "geralmente incompatível",
};

const objectives = "Objetivos financeiros";
const finances = "Situação financeira";
const knowledge = "Conhecimento e experiência";
const risk = "Tolerância e comportamento diante do risco";

export const QUESTIONS: readonly ProfileQuestion[] = [
  {
    id: "1",
    block: objectives,
    label: "Objetivo financeiro",
    prompt: "Qual é o seu principal objetivo ao investir?",
    options: [
      ["A", "Preservar meu patrimônio, evitando perdas."],
      ["B", "Obter rendimentos superiores à poupança, com baixo risco."],
      ["C", "Aumentar meu patrimônio de forma equilibrada."],
      ["D", "Buscar retornos elevados, aceitando oscilações."],
      ["E", "Maximizar meus ganhos, mesmo assumindo riscos elevados."],
    ],
  },
  {
    id: "2",
    block: objectives,
    label: "Prazo do investimento",
    prompt: "Por quanto tempo pretende manter seu dinheiro investido?",
    options: [
      ["A", "Até 6 meses."],
      ["B", "De 6 meses a 1 ano."],
      ["C", "De 1 a 3 anos."],
      ["D", "De 3 a 5 anos."],
      ["E", "Acima de 5 anos."],
    ],
  },
  {
    id: "3",
    block: objectives,
    label: "Necessidade de liquidez",
    prompt: "Qual é a sua necessidade de resgatar os recursos investidos?",
    options: [
      ["A", "Preciso ter acesso imediato a todo o dinheiro."],
      ["B", "Posso manter uma pequena parte investida por períodos maiores."],
      ["C", "Posso manter aproximadamente metade dos recursos investidos no longo prazo."],
      ["D", "Raramente preciso resgatar meus investimentos."],
      ["E", "Não tenho previsão de utilizar esses recursos nos próximos cinco anos."],
    ],
  },
  {
    id: "4",
    block: finances,
    label: "Reserva de emergência",
    prompt: "Você possui uma reserva financeira de emergência?",
    options: [
      ["A", "Não possuo reserva financeira."],
      ["B", "Possuo uma reserva equivalente a menos de 3 meses de despesas."],
      ["C", "Possuo uma reserva equivalente a 3 a 6 meses de despesas."],
      ["D", "Possuo uma reserva superior a 6 e de até 12 meses de despesas."],
      ["E", "Possuo uma reserva superior a 12 meses de despesas."],
    ],
  },
  {
    id: "5",
    block: finances,
    label: "Situação financeira",
    prompt: "Como você classifica sua situação financeira atual?",
    options: [
      ["A", "Possuo dificuldades financeiras e dívidas em atraso."],
      ["B", "Minha renda é suficiente apenas para pagar minhas despesas."],
      ["C", "Consigo economizar parte da minha renda regularmente."],
      ["D", "Possuo estabilidade financeira e capacidade de investimento recorrente."],
      ["E", "Possuo estabilidade financeira, patrimônio acumulado e ampla capacidade de investimento."],
    ],
  },
  {
    id: "6",
    block: finances,
    label: "Capacidade de investimento",
    prompt:
      "Qual percentual da sua renda mensal consegue destinar aos investimentos sem comprometer suas despesas?",
    options: [
      ["A", "Até 5%."],
      ["B", "Acima de 5% até 10%."],
      ["C", "Acima de 10% até 20%."],
      ["D", "Acima de 20% até 30%."],
      ["E", "Acima de 30%."],
    ],
  },
  {
    id: "7",
    block: knowledge,
    label: "Experiência",
    prompt: "Há quanto tempo você realiza investimentos?",
    options: [
      ["A", "Nunca investi."],
      ["B", "Menos de 1 ano."],
      ["C", "De 1 a 3 anos."],
      ["D", "Acima de 3 até 5 anos."],
      ["E", "Mais de 5 anos."],
    ],
  },
  {
    id: "8",
    block: knowledge,
    label: "Conhecimento financeiro",
    prompt: "Qual é o seu nível de conhecimento sobre o mercado financeiro?",
    options: [
      ["A", "Nenhum conhecimento."],
      ["B", "Conhecimento básico sobre poupança e renda fixa."],
      ["C", "Conhecimento intermediário sobre renda fixa, fundos e ações."],
      ["D", "Conhecimento avançado sobre ações, ETFs, fundos imobiliários e investimentos internacionais."],
      ["E", "Conhecimento avançado sobre derivativos, alavancagem e estratégias complexas, incluindo seus riscos."],
    ],
  },
  {
    id: "9",
    block: knowledge,
    label: "Investimentos realizados",
    prompt: "Quais investimentos você já realizou?",
    options: [
      ["A", "Nenhum investimento ou apenas poupança."],
      ["B", "CDB, Tesouro Direto, LCI ou LCA."],
      ["C", "Fundos de investimento, fundos imobiliários ou ETFs."],
      ["D", "Ações, investimentos internacionais ou criptoativos."],
      ["E", "Derivativos, opções, contratos futuros ou operações estruturadas complexas."],
    ],
  },
  {
    id: "10",
    block: risk,
    label: "Reação diante de perdas",
    prompt:
      "Caso um investimento de R$ 10.000 apresentasse uma desvalorização de 20% em um mês, qual seria sua reação?",
    options: [
      ["A", "Resgataria todo o investimento imediatamente."],
      ["B", "Resgataria a maior parte para evitar novas perdas."],
      ["C", "Aguardaria e avaliaria a situação antes de tomar uma decisão."],
      ["D", "Manteria o investimento se seus fundamentos permanecessem adequados."],
      ["E", "Consideraria investir mais, após reavaliar os riscos e fundamentos."],
    ],
  },
  {
    id: "11",
    block: risk,
    label: "Tolerância a perdas",
    prompt: "Qual perda financeira você estaria disposto a aceitar em sua carteira de investimentos?",
    options: [
      ["A", "Nenhuma perda."],
      ["B", "Até 5%."],
      ["C", "Acima de 5% até 15%."],
      ["D", "Acima de 15% até 30%."],
      ["E", "Acima de 30%, desde que exista potencial de recuperação e retorno."],
    ],
  },
  {
    id: "12",
    block: risk,
    label: "Cenário de investimento",
    prompt:
      "Qual cenário hipotético de investimento você escolheria? Os cenários possuem o mesmo prazo e os resultados não são garantidos.",
    options: [
      ["A", "perda 0%, ganho 6%."],
      ["B", "perda 5%, ganho 10%."],
      ["C", "perda 10%, ganho 18%."],
      ["D", "perda 25%, ganho 35%."],
      ["E", "perda 50%, ganho 70%."],
    ],
  },
  {
    id: "13",
    block: risk,
    label: "Capacidade de absorver perdas",
    prompt:
      "Qual percentual do seu patrimônio financeiro poderia perder definitivamente sem comprometer seu padrão de vida?",
    options: [
      ["A", "Nenhum percentual."],
      ["B", "Até 5%."],
      ["C", "Acima de 5% até 15%."],
      ["D", "Acima de 15% até 30%."],
      ["E", "Acima de 30%."],
    ],
  },
  {
    id: "14",
    block: risk,
    label: "Acompanhamento de investimentos",
    prompt: "Como você acompanha seus investimentos?",
    options: [
      ["A", "Não acompanho ou dependo totalmente de terceiros."],
      ["B", "Consulto eventualmente os rendimentos."],
      ["C", "Acompanho mensalmente e analiso os resultados."],
      ["D", "Acompanho frequentemente e avalio indicadores financeiros."],
      ["E", "Realizo análises de mercado, avalio riscos e reviso minhas estratégias regularmente."],
    ],
  },
  {
    id: "15",
    block: risk,
    label: "Estratégia de investimento",
    prompt: "Qual estratégia de investimento melhor representa suas preferências?",
    options: [
      ["A", "Priorizar a segurança do capital."],
      ["B", "Priorizar investimentos de baixo risco com pequena exposição a ativos voláteis."],
      ["C", "Diversificar entre investimentos de baixo, médio e alto risco."],
      ["D", "Manter uma parcela relevante em ativos de maior risco."],
      ["E", "Assumir elevada exposição ao risco em busca de valorização expressiva."],
    ],
  },
];

export const QUESTION_COUNT = QUESTIONS.length;

export function answeredCount(answers: Partial<Record<string, Choice>>) {
  return QUESTIONS.filter((question) => answers[question.id]).length;
}

export function completedAnswers(
  answers: Partial<Record<string, Choice>>,
): Record<string, Choice> | null {
  const next: Record<string, Choice> = {};
  for (const question of QUESTIONS) {
    const choice = answers[question.id];
    if (!choice) return null;
    next[question.id] = choice;
  }
  return next;
}

export function fitLabel(fit: string) {
  if (fit === "compativel" || fit === "analise" || fit === "incompativel") {
    return FIT_LABEL[fit];
  }
  return fit;
}
