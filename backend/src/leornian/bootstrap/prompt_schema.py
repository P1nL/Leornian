def trim_schema_titles(schema):
    if isinstance(schema, dict):
        if isinstance(schema.get("title"), str):
            schema.pop("title")
        for value in schema.values():
            trim_schema_titles(value)
    elif isinstance(schema, list):
        for value in schema:
            trim_schema_titles(value)
