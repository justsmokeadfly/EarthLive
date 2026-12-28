"""Unit tests for the ui.i18n Translator."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from string import Formatter

from domain.enums import Language, UpdateOutcome
from ui.i18n import Translator


class TestTranslator:
    """Tests for string lookup, language switching, and fallback behavior."""

    def test_every_outcome_has_localized_detail(self) -> None:
        for outcome in UpdateOutcome:
            key = f"detail.{outcome.value}"
            en = Translator(Language.EN).get(key)
            ru = Translator(Language.RU).get(key)
            assert en != ru and key not in (en, ru)

    def test_returns_russian_string_for_ru(self) -> None:
        tr = Translator(Language.RU)
        assert tr.get("button.update_now") == "Обновить сейчас"

    def test_returns_english_string_for_en(self) -> None:
        tr = Translator(Language.EN)
        assert tr.get("button.update_now") == "Update now"

    def test_set_language_switches_active_language(self) -> None:
        tr = Translator(Language.EN)
        assert tr.language == Language.EN
        tr.set_language(Language.RU)
        assert tr.language == Language.RU
        assert tr.get("button.settings") == "Настройки"

    def test_format_args_are_substituted(self) -> None:
        tr = Translator(Language.EN)
        result = tr.get("settings.invalid_value", error="bad number")
        assert "bad number" in result

    def test_unknown_key_falls_back_to_key_itself(self) -> None:
        tr = Translator(Language.RU)
        assert tr.get("this_key_does_not_exist") == "this_key_does_not_exist"

    def test_outcome_label_translates_enum_value(self) -> None:
        tr = Translator(Language.RU)
        assert tr.outcome_label("success") == "Успешно обновлено"
        tr.set_language(Language.EN)
        assert tr.outcome_label("success") == "Success"

    def test_every_key_present_in_both_languages(self) -> None:
        from ui.i18n import _STRINGS  # noqa: PLC0415 - internal test access

        en_keys = set(_STRINGS[Language.EN].keys())
        ru_keys = set(_STRINGS[Language.RU].keys())
        assert en_keys == ru_keys, (
            f"Key mismatch between languages. "
            f"Only in EN: {en_keys - ru_keys}. Only in RU: {ru_keys - en_keys}."
        )

    def test_placeholders_match_and_english_has_no_cyrillic(self) -> None:
        from ui.i18n import _STRINGS

        def fields(text: str) -> set[str]:
            return {name for _, name, _, _ in Formatter().parse(text) if name}

        for key, english in _STRINGS[Language.EN].items():
            russian = _STRINGS[Language.RU][key]
            assert english.strip() and russian.strip()
            assert fields(english) == fields(russian), key
            assert not re.search("[а-яА-ЯёЁ]", english), key

    def test_stamp_uses_current_language_and_converts_to_utc(self) -> None:
        when = datetime(2026, 12, 26, 2, 30, tzinfo=timezone(timedelta(hours=3)))
        tr = Translator(Language.RU)
        assert tr.image_stamp(when) == "25.12.2026   23:30 UTC"
        tr.set_language(Language.EN)
        assert tr.image_stamp(when) == "2026-12-25   23:30 UTC"
