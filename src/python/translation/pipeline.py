"""Extension contracts for preparing flat translation dictionaries.

A local extractor owns file access. A provider receives only the requested
texts and language codes. The shipped UI does not invoke this module.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Mapping, Protocol


class TextExtractor(Protocol):
    """Read visible strings without changing the source game."""

    def extract(self, game: Path) -> Iterable[str]: ...


class TranslationProvider(Protocol):
    """Map source strings to translations, retaining markup and line breaks."""

    def translate(self, texts: tuple[str, ...], *, source: str, target: str) -> Mapping[str, str]: ...


def build_dictionary(game: Path, extractor: TextExtractor, provider: TranslationProvider,
                     *, source: str, target: str) -> dict[str, str]:
    """Call an explicitly supplied provider, preserving order and exact source text."""
    if not source.strip() or not target.strip():
        raise ValueError("Both language codes are required")
    unique: dict[str, None] = {}
    for text in extractor.extract(game):
        if not isinstance(text, str):
            raise TypeError("Expected a string from the extractor")
        if text.strip():
            unique[text] = None
    if not unique:
        return {}
    result = provider.translate(tuple(unique), source=source, target=target)
    if not isinstance(result, Mapping) or set(result) != set(unique):
        raise ValueError("Provider must return exactly the requested source keys")
    if any(not isinstance(v, str) or not v.strip() for v in result.values()):
        raise ValueError("Provider returned an empty or invalid translation")
    return {key: result[key] for key in unique}


def save_dictionary(entries: Mapping[str, str], destination: Path) -> None:
    """Write one UTF-8 JSON file. A pre-existing path is never overwritten."""
    if destination.suffix.lower() != ".json" or not entries:
        raise ValueError("A non-empty dictionary and .json filename are required")
    if any(not isinstance(s, str) or not s.strip() for pair in entries.items() for s in pair):
        raise ValueError("Expected non-empty text pairs")
    payload = (json.dumps(dict(entries), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with destination.open("xb") as output:
        output.write(payload)
