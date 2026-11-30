from app.schemas import ProfileInput

REGIONS = {"BR": "BR", "US": "US", "DE": "EU", "FR": "EU", "PT": "EU", "GB": "UK"}


def assess(answers: ProfileInput) -> dict:
    tolerance = answers.tolerance * 25
    capacity = min(
        answers.loss_capacity * 25, answers.horizon * 25, (4 - answers.liquidity_need) * 25
    )
    competence = min(answers.experience, answers.knowledge) * 25
    effective = min(tolerance, capacity, competence)
    eligible = effective >= 25 and answers.objective != "preservation"
    return {
        "tolerance_score": tolerance,
        "capacity_score": capacity,
        "effective_score": effective,
        "region": REGIONS[answers.country],
        "policy_version": "suitability-1",
        "eligible": eligible,
        "modalities": ["trend", "swing", "position"] if eligible else [],
        "assets": ["SYNTHETIC_ETF"] if eligible else [],
        "modes": ["SIMULATION"] if eligible else [],
        "reasons": []
        if eligible
        else ["INSUFFICIENT_CAPACITY_OR_KNOWLEDGE_OR_PRESERVATION_OBJECTIVE"],
        "notice": "Internal synthetic-product policy. No live-market authorization is granted.",
    }
