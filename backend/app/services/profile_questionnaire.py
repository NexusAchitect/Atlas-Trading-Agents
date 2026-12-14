"""Educational investor questionnaire.

The score and the caps stay here. Nothing in this module changes eligibility,
capital steps, or execution mode.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

CHOICE = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}
QUESTIONS = tuple(str(number) for number in range(1, 16))
PROFILES = ("Conservador", "Moderado", "Balanceado", "Arrojado", "Agressivo")
Fit = Literal["compativel", "analise", "incompativel"]

PROFILE_TEXT = {
    "Conservador": "Baixa tolerância ao risco, prioriza segurança, liquidez e preservação.",
    "Moderado": "Aceita pequenas oscilações para melhorar a rentabilidade.",
    "Balanceado": "Equilíbrio entre crescimento, segurança e risco.",
    "Arrojado": "Aceita oscilações relevantes e busca valorização no longo prazo.",
    "Agressivo": (
        "Elevada tolerância ao risco e busca retornos expressivos, "
        "sujeito à validação da capacidade financeira."
    ),
}

_BANDS = (
    (15, 26, "Conservador"),
    (27, 38, "Moderado"),
    (39, 50, "Balanceado"),
    (51, 62, "Arrojado"),
    (63, 75, "Agressivo"),
)


@dataclass(frozen=True)
class _Lock:
    question: str
    choice: str
    cap: str
    code: str
    message: str


@dataclass(frozen=True)
class _Contradiction:
    code: str
    message: str
    left: tuple[str, str]
    right: tuple[str, str]


LOCKS = (
    _Lock(
        "3",
        "A",
        "Conservador",
        "liquidez_imediata",
        "Você indicou que precisa de acesso imediato a todo o dinheiro. "
        "O perfil fica limitado a Conservador.",
    ),
    _Lock(
        "5",
        "A",
        "Conservador",
        "dividas_em_atraso",
        "Você indicou dificuldades financeiras e dívidas em atraso. "
        "O perfil fica limitado a Conservador.",
    ),
    _Lock(
        "4",
        "A",
        "Conservador",
        "sem_reserva",
        "Você indicou que não possui reserva financeira. O perfil fica limitado a Conservador.",
    ),
    _Lock(
        "2",
        "A",
        "Conservador",
        "prazo_curto",
        "Você indicou um prazo de até 6 meses. O limite Conservador vale para esses recursos.",
    ),
    _Lock(
        "8",
        "A",
        "Moderado",
        "conhecimento_nenhum",
        "Você indicou que não tem conhecimento sobre o mercado financeiro. "
        "O perfil fica limitado a Moderado.",
    ),
    _Lock(
        "11",
        "A",
        "Conservador",
        "sem_tolerancia_a_perdas",
        "Você indicou que não aceita nenhuma perda. O perfil fica limitado a Conservador.",
    ),
    _Lock(
        "13",
        "A",
        "Conservador",
        "sem_capacidade_de_perda",
        "Você indicou que não poderia perder definitivamente nenhum percentual do patrimônio. "
        "O perfil fica limitado a Conservador.",
    ),
)

CONTRADICTIONS = (
    _Contradiction(
        "conhecimento_sem_experiencia",
        "As respostas se contradizem: conhecimento avançado sobre derivativos e nenhuma "
        "experiência de investimento. Vale revisar antes de usar este resultado.",
        ("8", "E"),
        ("7", "A"),
    ),
    _Contradiction(
        "conhecimento_sem_investimento",
        "As respostas se contradizem: conhecimento avançado sobre derivativos e nenhum "
        "investimento além da poupança. Vale revisar antes de usar este resultado.",
        ("8", "E"),
        ("9", "A"),
    ),
    _Contradiction(
        "tolerancia_versus_cenario",
        "As respostas se contradizem: nenhuma tolerância a perdas e escolha do cenário "
        "com perda de 50%. Vale revisar antes de usar este resultado.",
        ("11", "A"),
        ("12", "E"),
    ),
    _Contradiction(
        "tolerancia_versus_estrategia",
        "As respostas se contradizem: nenhuma tolerância a perdas e estratégia de elevada "
        "exposição ao risco. Vale revisar antes de usar este resultado.",
        ("11", "A"),
        ("15", "E"),
    ),
    _Contradiction(
        "prazo_versus_liquidez",
        "As respostas se contradizem: prazo de até 6 meses e previsão de não usar os recursos "
        "nos próximos cinco anos. Vale revisar antes de usar este resultado.",
        ("2", "A"),
        ("3", "E"),
    ),
)

_COMPATIBLE: tuple[Fit, ...] = ("compativel",) * 5
INSTRUMENTS: tuple[tuple[str, tuple[Fit, ...]], ...] = (
    ("Tesouro Selic", _COMPATIBLE),
    ("CDB de baixo risco", _COMPATIBLE),
    ("LCI e LCA de baixo risco", _COMPATIBLE),
    ("Tesouro IPCA+", ("analise", "compativel", "compativel", "compativel", "compativel")),
    ("Fundos multimercado", ("incompativel", "analise", "analise", "compativel", "compativel")),
    ("Fundos imobiliários", ("incompativel", "analise", "compativel", "compativel", "compativel")),
    ("ETFs de ações", ("incompativel", "analise", "compativel", "compativel", "compativel")),
    ("Ações", ("incompativel", "analise", "compativel", "compativel", "compativel")),
    ("Criptoativos", ("incompativel", "incompativel", "analise", "analise", "analise")),
    (
        "Derivativos especulativos",
        ("incompativel", "incompativel", "incompativel", "analise", "analise"),
    ),
    (
        "Operações alavancadas",
        ("incompativel", "incompativel", "incompativel", "incompativel", "analise"),
    ),
)


@dataclass(frozen=True)
class Fired:
    code: str
    message: str


@dataclass(frozen=True)
class Illustration:
    instrument: str
    fit: Fit


@dataclass(frozen=True)
class Outcome:
    classified: bool
    score: int | None
    raw_profile: str | None
    final_profile: str | None
    locks: tuple[Fired, ...]
    contradictions: tuple[Fired, ...]
    illustrative: tuple[Illustration, ...]


def band(score: int) -> str | None:
    if score < 15 or score > 75:
        return None
    for low, high, name in _BANDS:
        if low <= score <= high:
            return name
    return None


def column(profile: str) -> tuple[Illustration, ...]:
    index = PROFILES.index(profile)
    return tuple(Illustration(name, fits[index]) for name, fits in INSTRUMENTS)


def _blank(score: int | None = None) -> Outcome:
    return Outcome(False, score, None, None, (), (), ())


def _complete(answers: Mapping[str, str] | None) -> bool:
    if answers is None or set(answers) != set(QUESTIONS):
        return False
    return all(answers[key] in CHOICE for key in QUESTIONS)


def classify(score: int, answers: Mapping[str, str]) -> Outcome:
    """Classify a finished score. Values outside 15–75 do not classify."""
    raw = band(score)
    if raw is None:
        return _blank(score)
    locks = tuple(
        Fired(rule.code, rule.message)
        for rule in LOCKS
        if answers.get(rule.question) == rule.choice
    )
    caps = [PROFILES.index(rule.cap) for rule in LOCKS if answers.get(rule.question) == rule.choice]
    final_index = PROFILES.index(raw) if not caps else min(PROFILES.index(raw), min(caps))
    final = PROFILES[final_index]
    contradictions = tuple(
        Fired(rule.code, rule.message)
        for rule in CONTRADICTIONS
        if answers.get(rule.left[0]) == rule.left[1] and answers.get(rule.right[0]) == rule.right[1]
    )
    return Outcome(True, score, raw, final, locks, contradictions, column(final))


def evaluate(answers: Mapping[str, str] | None) -> Outcome:
    if not _complete(answers) or answers is None:
        return _blank()
    score = sum(CHOICE[answers[key]] for key in QUESTIONS)
    return classify(score, answers)
