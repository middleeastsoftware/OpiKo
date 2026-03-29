"""Tests for the settings category registry and type validation."""

from __future__ import annotations

import pytest

from opiko.shared.config import OpiKoSettings
from opiko.shared.db.pg_models import SettingCategory
from opiko.shared.settings_registry import (
    CAREFUL_WARNINGS,
    OVERRIDABLE_SETTINGS,
    SETTINGS_CATEGORIES,
    get_category,
    validate_setting_value,
)


class TestSettingsCategories:
    def test_total_overridable_count(self) -> None:
        assert len(OVERRIDABLE_SETTINGS) == 72

    def test_safe_count(self) -> None:
        safe = [k for k, v in SETTINGS_CATEGORIES.items() if v == SettingCategory.safe]
        assert len(safe) == 39

    def test_careful_count(self) -> None:
        careful = [
            k for k, v in SETTINGS_CATEGORIES.items() if v == SettingCategory.careful
        ]
        assert len(careful) == 23

    def test_protected_count(self) -> None:
        protected = [
            k for k, v in SETTINGS_CATEGORIES.items() if v == SettingCategory.protected
        ]
        assert len(protected) == 10

    def test_all_keys_are_valid_settings_fields(self) -> None:
        fields = set(OpiKoSettings.model_fields)
        for key in OVERRIDABLE_SETTINGS:
            assert key in fields, f"{key!r} is not a valid OpiKoSettings field"

    def test_overridable_frozenset_matches_dict(self) -> None:
        assert frozenset(SETTINGS_CATEGORIES) == OVERRIDABLE_SETTINGS


class TestCarefulWarnings:
    def test_all_careful_settings_have_warnings(self) -> None:
        careful_keys = {
            k for k, v in SETTINGS_CATEGORIES.items() if v == SettingCategory.careful
        }
        assert careful_keys == set(CAREFUL_WARNINGS)

    def test_warnings_are_non_empty_strings(self) -> None:
        for key, warning in CAREFUL_WARNINGS.items():
            assert isinstance(warning, str) and len(warning) > 0, key


class TestGetCategory:
    def test_safe_setting(self) -> None:
        assert get_category("retrieve_top_k") == SettingCategory.safe

    def test_careful_setting(self) -> None:
        assert get_category("evaluate_judge_model") == SettingCategory.careful

    def test_protected_setting(self) -> None:
        assert get_category("embedding_model") == SettingCategory.protected

    def test_non_overridable_raises(self) -> None:
        with pytest.raises(KeyError, match="not overridable"):
            get_category("pg_host")

    def test_unknown_key_raises(self) -> None:
        with pytest.raises(KeyError, match="not overridable"):
            get_category("totally_fake_setting")


class TestValidateSettingValue:
    def test_int_coercion(self) -> None:
        result = validate_setting_value("retrieve_top_k", "10")
        assert result == 10

    def test_float_coercion(self) -> None:
        result = validate_setting_value("retrieve_score_threshold", "0.5")
        assert result == 0.5

    def test_bool_coercion(self) -> None:
        result = validate_setting_value("evaluate_auto_retry", True)
        assert result is True

    def test_string_passthrough(self) -> None:
        result = validate_setting_value("embedding_model", "text-embedding-3-large")
        assert result == "text-embedding-3-large"

    def test_optional_string_accepts_none(self) -> None:
        result = validate_setting_value("retrieve_collection", None)
        assert result is None

    def test_dict_for_metric_weights(self) -> None:
        weights = {"faithfulness": 0.3, "answer_relevancy": 0.7}
        result = validate_setting_value("evaluate_metric_weights", weights)
        assert result == weights

    def test_invalid_type_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid value"):
            validate_setting_value("retrieve_top_k", "not_a_number")

    def test_unknown_key_raises_key_error(self) -> None:
        with pytest.raises(KeyError, match="Unknown setting"):
            validate_setting_value("nonexistent_setting", 42)
