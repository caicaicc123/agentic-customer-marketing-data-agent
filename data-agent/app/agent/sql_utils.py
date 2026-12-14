import re


def clean_sql_output(text: str) -> str:
    """Remove model Markdown and surrounding explanations from a SQL response."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    match = re.search(r"\b(select|with)\b", cleaned, flags=re.IGNORECASE)
    if match:
        cleaned = cleaned[match.start():]

    semicolon = cleaned.find(";")
    if semicolon >= 0:
        cleaned = cleaned[:semicolon + 1]
    return cleaned.strip()
