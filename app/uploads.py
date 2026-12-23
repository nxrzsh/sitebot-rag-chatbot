def clean_file_name(name: str | None) -> str:
    """The name is shown to visitors in citations, so keep it short, printable and path-free."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(ch for ch in base if ch.isprintable())[:200] or "upload"
