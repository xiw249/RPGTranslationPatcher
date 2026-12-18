"""Opt-in dictionary preparation interfaces. No provider runs on import."""
from .pipeline import TextExtractor, TranslationProvider, build_dictionary, save_dictionary

__all__ = ["TextExtractor", "TranslationProvider", "build_dictionary", "save_dictionary"]
