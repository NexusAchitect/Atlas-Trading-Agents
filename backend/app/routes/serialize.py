def record(obj, fields: str) -> dict:
    return {field: getattr(obj, field) for field in fields.split()}
