"""Utilitários de texto para busca."""

import unicodedata


def normalize(text: str) -> str:
    """Minúsculas e sem acentos, para busca."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed
                   if not unicodedata.combining(c)).lower().strip()
