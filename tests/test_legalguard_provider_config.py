"""Tests for Milestone 1: LegalGuard provider config integration.

Validates that:
1. 'legalguard' exists in _SUPPORTED_PROVIDER_SETUPS with the required fields.
2. The custom_providers YAML parsed by _custom_provider_entries() correctly
   handles a LegalGuard entry.
3. _custom_provider_slug_from_name() produces a non-empty slug for the
   LegalGuard provider name.
"""

import pytest
from api.onboarding import _SUPPORTED_PROVIDER_SETUPS
from api.config import _custom_provider_entries, _custom_provider_slug_from_name


class TestLegalGuardProviderEntry:
    """_SUPPORTED_PROVIDER_SETUPS entry shape."""

    def test_legalguard_present(self):
        assert "legalguard" in _SUPPORTED_PROVIDER_SETUPS

    def test_requires_base_url(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert lg["requires_base_url"] is True

    def test_key_optional(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert lg["key_optional"] is True

    def test_category_self_hosted(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert lg["category"] == "self_hosted"

    def test_default_base_url_port_30000(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert "30000" in lg["default_base_url"]
        assert lg["default_base_url"].startswith("http://")

    def test_label_set(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert lg["label"]

    def test_default_model_set(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert lg["default_model"]  # onboarding wizard uses default_model for UI display

    def test_env_var_set(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert lg.get("env_var")

    def test_models_is_list(self):
        lg = _SUPPORTED_PROVIDER_SETUPS["legalguard"]
        assert isinstance(lg["models"], list)


class TestLegalGuardSlug:
    """_custom_provider_slug_from_name() contract."""

    def test_slug_nonempty_for_legalguard_name(self):
        slug = _custom_provider_slug_from_name("LegalGuard (ACGS local)")
        assert slug, "slug must not be empty"

    def test_slug_starts_with_custom_prefix(self):
        slug = _custom_provider_slug_from_name("LegalGuard (ACGS local)")
        assert slug.startswith("custom:")

    def test_slug_is_lowercase_safe(self):
        slug = _custom_provider_slug_from_name("LegalGuard (ACGS local)")
        # slug must contain only safe chars after the "custom:" prefix
        body = slug.removeprefix("custom:")
        import re
        assert re.fullmatch(r"[a-z0-9._-]+", body), f"unsafe chars in slug: {slug!r}"


class TestLegalGuardConfigYaml:
    """_custom_provider_entries() parses a synthetic config dict correctly."""

    def test_entry_parsed(self):
        config_obj = {
            "custom_providers": [
                {
                    "name": "LegalGuard (ACGS local)",
                    "base_url": "http://127.0.0.1:30000/v1",
                    "model": "ACGS Legalguard",
                }
            ]
        }
        entries = _custom_provider_entries(config_obj)
        assert len(entries) == 1
        assert entries[0]["name"] == "LegalGuard (ACGS local)"
        assert "30000" in entries[0]["base_url"]

    def test_empty_custom_providers_list(self):
        entries = _custom_provider_entries({"custom_providers": []})
        assert entries == []

    def test_missing_custom_providers_key(self):
        entries = _custom_provider_entries({})
        assert entries == []

    def test_malformed_entry_skipped(self):
        config_obj = {
            "custom_providers": [
                "not-a-dict",
                {"name": "LegalGuard (ACGS local)", "base_url": "http://127.0.0.1:30000/v1"},
            ]
        }
        entries = _custom_provider_entries(config_obj)
        # only the dict entry should survive
        assert len(entries) == 1
        assert entries[0]["name"] == "LegalGuard (ACGS local)"

    def test_model_field_not_default_model(self):
        """Config entries must use 'model', not 'default_model' — api/config.py reads entry.get('model')."""
        config_obj = {
            "custom_providers": [
                {
                    "name": "LegalGuard (ACGS local)",
                    "base_url": "http://127.0.0.1:30000/v1",
                    "model": "ACGS Legalguard",
                }
            ]
        }
        entry = _custom_provider_entries(config_obj)[0]
        assert entry.get("model") == "ACGS Legalguard", "must use 'model' key"
        assert "default_model" not in entry, "'default_model' is wrong; api/config.py ignores it"
