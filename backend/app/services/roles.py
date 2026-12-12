from app.services.llm import complete
from app.services.memory import relevant

GENERATOR = (
    "Write one falsifiable trading hypothesis and Python on_bar code. "
    "The function receives only past bars and the current position. It must return a list of intents "
    "and include an exit."
)
AUDITOR = (
    "Audit this strategy for future leakage, overfitting and lock violations. "
    "Reply with the defects you find."
)


def propose(db, tenant: str, context: dict, transport) -> str:
    lessons = relevant(db, tenant, context)
    memory = "\n".join(item.summary for item in lessons[:12])
    return complete(db, tenant, GENERATOR, f"{context}\n{memory}", transport)


def audit_code(db, tenant: str, code: str, transport) -> str:
    return complete(db, tenant, AUDITOR, code, transport)
