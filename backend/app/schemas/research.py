import ast
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, field_validator

from app.schemas.common import Contract

Fraction = Annotated[Decimal, Field(gt=0, lt=1, allow_inf_nan=False)]
Defect = Annotated[str, Field(max_length=1000)]


class Proposal(Contract):
    hypothesis: str = Field(max_length=2000)
    code: str = Field(min_length=1, max_length=20000)
    stop_pct: Fraction | None
    target_pct: Fraction | None
    max_hold_bars: int | None = Field(ge=1, le=100000)

    @field_validator("hypothesis")
    @classmethod
    def states_something(cls, value: str) -> str:
        if len(value.strip()) < 10:
            raise ValueError("hypothesis is too short")
        return value.strip()

    @field_validator("code")
    @classmethod
    def defines_on_bar(cls, value: str) -> str:
        try:
            tree = ast.parse(value)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
            raise ValueError("code must be valid Python") from error
        defined = any(
            isinstance(node, ast.FunctionDef) and node.name == "on_bar" for node in tree.body
        )
        if not defined or "def on_bar" not in value:
            raise ValueError("code must define on_bar")
        return value

    def exits(self) -> dict[str, str]:
        rules = {
            "stop_pct": self.stop_pct,
            "target_pct": self.target_pct,
            "max_hold_bars": self.max_hold_bars,
        }
        return {key: str(value) for key, value in rules.items() if value is not None}


class AuditVerdict(Contract):
    verdict: Literal["approve", "reject"]
    defects: list[Defect] = Field(max_length=50)


class ProposeInput(Contract):
    context: dict = Field(default_factory=dict)
