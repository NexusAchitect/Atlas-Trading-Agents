import pytest
from conftest import PASSWORD, signup
from fastapi.testclient import TestClient

from app.main import app
from app.services.profile_questionnaire import PROFILES, band, classify, evaluate

LETTERS = "ABCDE"
LOCK_FIRST = ["2", "3", "4", "5", "11", "13", "8", "1", "6", "7", "9", "10", "12", "14", "15"]


def answers_for_score(score: int) -> dict[str, str]:
    extra = score - 15
    points = {str(number): 0 for number in range(1, 16)}
    for key in LOCK_FIRST:
        give = min(4, max(extra, 0))
        points[key] = give
        extra -= give
    return {key: LETTERS[points[key]] for key in points}


def balanced() -> dict[str, str]:
    return {str(number): "C" for number in range(1, 16)}


def login(client, email: str) -> None:
    assert (
        client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code
        == 200
    )
    session = client.get("/api/auth/session").json()
    client.headers["X-CSRF-Token"] = session["csrf_token"]


def fits(result) -> dict[str, str]:
    return {item.instrument: item.fit for item in result.illustrative}


def test_scoring_uses_one_to_five():
    result = evaluate(balanced())
    assert result.classified is True
    assert result.score == 45
    assert result.raw_profile == "Balanceado"
    assert result.final_profile == "Balanceado"
    assert result.locks == ()
    table = fits(result)
    assert table["Tesouro Selic"] == "compativel"
    assert table["CDB de baixo risco"] == "compativel"
    assert table["LCI e LCA de baixo risco"] == "compativel"
    assert table["Tesouro IPCA+"] == "compativel"
    assert table["Fundos multimercado"] == "analise"
    assert table["Fundos imobiliários"] == "compativel"
    assert table["ETFs de ações"] == "compativel"
    assert table["Ações"] == "compativel"
    assert table["Criptoativos"] == "analise"
    assert table["Derivativos especulativos"] == "incompativel"
    assert table["Operações alavancadas"] == "incompativel"


def test_illustrative_column_follows_the_final_profile():
    low = evaluate({str(number): "A" for number in range(1, 16)})
    high = evaluate({str(number): "E" for number in range(1, 16)})
    assert low.final_profile == "Conservador"
    assert fits(low)["Tesouro IPCA+"] == "analise"
    assert fits(low)["Fundos imobiliários"] == "incompativel"
    assert fits(low)["Operações alavancadas"] == "incompativel"
    assert high.score == 75
    assert high.final_profile == "Agressivo"
    assert fits(high)["Criptoativos"] == "analise"
    assert fits(high)["Derivativos especulativos"] == "analise"
    assert fits(high)["Operações alavancadas"] == "analise"


@pytest.mark.parametrize(
    "score,name",
    [
        (15, "Conservador"),
        (26, "Conservador"),
        (27, "Moderado"),
        (38, "Moderado"),
        (39, "Balanceado"),
        (50, "Balanceado"),
        (51, "Arrojado"),
        (62, "Arrojado"),
        (63, "Agressivo"),
        (75, "Agressivo"),
    ],
)
def test_each_band(score, name):
    result = evaluate(answers_for_score(score))
    assert result.classified is True
    assert result.score == score
    assert result.raw_profile == name
    assert band(score) == name
    assert result.final_profile is not None
    assert PROFILES.index(result.final_profile) <= PROFILES.index(name)


def test_score_outside_range_does_not_classify():
    answers = {str(number): "A" for number in range(1, 16)}
    low = classify(14, answers)
    high = classify(76, answers)
    assert band(14) is None
    assert band(76) is None
    assert low.classified is False
    assert low.raw_profile is None
    assert low.final_profile is None
    assert low.locks == ()
    assert high.classified is False
    assert high.raw_profile is None
    assert high.illustrative == ()


@pytest.mark.parametrize(
    "question,code,cap,note",
    [
        ("3", "liquidez_imediata", "Conservador", "acesso imediato"),
        ("5", "dividas_em_atraso", "Conservador", "dívidas em atraso"),
        ("4", "sem_reserva", "Conservador", "não possui reserva"),
        ("2", "prazo_curto", "Conservador", "esses recursos"),
        ("8", "conhecimento_nenhum", "Moderado", "Moderado"),
        ("11", "sem_tolerancia_a_perdas", "Conservador", "nenhuma perda"),
        ("13", "sem_capacidade_de_perda", "Conservador", "nenhum percentual"),
    ],
)
def test_each_lock_caps_the_profile(question, code, cap, note):
    answers = balanced()
    answers[question] = "A"
    result = evaluate(answers)
    assert result.raw_profile == "Balanceado"
    assert result.final_profile == cap
    assert [item.code for item in result.locks] == [code]
    assert note in result.locks[0].message


def test_the_stricter_lock_wins():
    answers = balanced()
    answers["3"] = "A"
    answers["8"] = "A"
    result = evaluate(answers)
    assert result.score == 41
    assert result.raw_profile == "Balanceado"
    assert result.final_profile == "Conservador"
    assert {item.code for item in result.locks} == {"liquidez_imediata", "conhecimento_nenhum"}


@pytest.mark.parametrize(
    "overrides,code",
    [
        ({"8": "E", "7": "A"}, "conhecimento_sem_experiencia"),
        ({"8": "E", "9": "A"}, "conhecimento_sem_investimento"),
        ({"11": "A", "12": "E"}, "tolerancia_versus_cenario"),
        ({"11": "A", "15": "E"}, "tolerancia_versus_estrategia"),
        ({"2": "A", "3": "E"}, "prazo_versus_liquidez"),
    ],
)
def test_contradictions_are_signaled(overrides, code):
    answers = balanced()
    answers.update(overrides)
    result = evaluate(answers)
    assert result.classified is True
    assert code in [item.code for item in result.contradictions]


def test_contradiction_does_not_change_the_profile():
    answers = balanced()
    answers["8"] = "E"
    answers["7"] = "A"
    result = evaluate(answers)
    assert result.score == 45
    assert result.locks == ()
    assert result.raw_profile == "Balanceado"
    assert result.final_profile == "Balanceado"
    assert [item.code for item in result.contradictions] == ["conhecimento_sem_experiencia"]


def test_contradiction_does_not_go_beyond_the_lock():
    locked = balanced()
    locked["11"] = "A"
    paired = dict(locked)
    paired["12"] = "E"
    alone = evaluate(locked)
    both = evaluate(paired)
    assert alone.contradictions == ()
    assert [item.code for item in both.contradictions] == ["tolerancia_versus_cenario"]
    assert alone.final_profile == both.final_profile == "Conservador"


def test_incomplete_does_not_classify():
    full = {str(number): "A" for number in range(1, 16)}
    missing = dict(full)
    del missing["15"]
    invalid = dict(full)
    invalid["1"] = "F"
    extra = dict(full)
    extra["16"] = "A"
    for answers in ({}, missing, invalid, extra, None):
        result = evaluate(answers)
        assert result.classified is False
        assert result.score is None
        assert result.raw_profile is None
        assert result.final_profile is None
        assert result.illustrative == ()


def test_route_requires_login(client):
    assert client.get("/api/profile/questionnaire").status_code == 401
    assert (
        client.post("/api/profile/questionnaire", json={"answers": balanced()}).status_code == 401
    )


def test_route_rejects_incomplete_without_saving(client):
    signup(client, "suitability-partial@example.com")
    response = client.post("/api/profile/questionnaire", json={"answers": {"1": "A"}})
    assert response.status_code == 422
    assert client.get("/api/profile/questionnaire").json() is None
    assert client.get("/api/profile").json() is None


def test_route_saves_only_the_authenticated_user(client):
    signup(client, "suitability-a@example.com")
    created = client.post("/api/profile/questionnaire", json={"answers": answers_for_score(45)})
    assert created.status_code == 200, created.text
    assert created.json()["score"] == 45
    assert created.json()["final_profile"] == "Balanceado"
    assert client.get("/api/profile").json() is None
    assert client.get("/api/profile/questionnaire").json()["score"] == 45

    with TestClient(app) as other:
        signup(other, "suitability-b@example.com")
        assert other.get("/api/profile/questionnaire").json() is None
        saved = other.post("/api/profile/questionnaire", json={"answers": answers_for_score(15)})
        assert saved.status_code == 200, saved.text
        assert saved.json()["final_profile"] == "Conservador"
        assert saved.json()["score"] == 15
        assert other.get("/api/profile/questionnaire").json()["score"] == 15

    assert client.get("/api/profile/questionnaire").json()["score"] == 45
    again = client.post("/api/profile/questionnaire", json={"answers": answers_for_score(63)})
    assert again.status_code == 200, again.text
    assert again.json()["raw_profile"] == "Agressivo"
    assert client.get("/api/profile/questionnaire").json()["score"] == 63
    with TestClient(app) as other:
        login(other, "suitability-b@example.com")
        assert other.get("/api/profile/questionnaire").json()["score"] == 15
