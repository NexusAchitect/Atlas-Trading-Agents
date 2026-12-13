import re

from pydantic import BaseModel

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def parse[Schema: BaseModel](text: str, schema: type[Schema]) -> Schema:
    """Validate an LLM reply as JSON, bare or inside one code fence. Raises ValueError."""
    fenced = _FENCE.search(text)
    payload = fenced.group(1) if fenced else text
    return schema.model_validate_json(payload.strip())
