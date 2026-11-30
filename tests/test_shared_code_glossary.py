from __future__ import annotations

from pathlib import Path

from app_support import glossary

ROOT = Path(__file__).resolve().parents[1]
GLOSSARY = ROOT / "glossary.json"


def test_every_row_of_the_shared_code_s_glossary_names_its_thing_and_stands_in_one_of_the_known_states():
    glossary.assert_rows_are_whole(GLOSSARY)


def test_a_word_the_shared_code_s_glossary_retired_is_gone_from_the_shared_code():
    glossary.assert_retired_words_gone(GLOSSARY, glossary.source_lines((ROOT / "app_support",)))
