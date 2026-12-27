# Copyright (C) 2026
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests i18n : résolution de locale, repli FR, parité des clés FR/EN, formats."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from meshfield.i18n import (
    _catalog,
    campaign_label,
    catalog_dict,
    event_kind_label,
    resolve_locale,
    resolve_locales,
    set_active_locales,
    t,
    tactical_error_label,
)
from meshfield.paths import locale_dir


def _load(lang: str) -> dict[str, str]:
    path = locale_dir() / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class ResolveLocaleTests(unittest.TestCase):
    def test_french_variants(self) -> None:
        for raw in ("fr", "fr_FR", "fr-FR", "fr_CA", "fr_FR.UTF-8", "fr_FR@euro", "FR_fr", "French_France"):
            self.assertEqual(resolve_locale(raw), "fr", raw)

    def test_english_variants(self) -> None:
        for raw in ("en", "en_US", "en-GB", "en_US.UTF-8", "EN_us", "English_United States"):
            self.assertEqual(resolve_locale(raw), "en", raw)

    def test_unknown_falls_back_to_french(self) -> None:
        for raw in ("de", "de_DE", "es_ES", "it", "ja_JP", "pt_BR", "ru", "zh_CN", "xx"):
            self.assertEqual(resolve_locale(raw), "fr", raw)

    def test_empty_and_none(self) -> None:
        self.assertEqual(resolve_locale(""), "fr")
        self.assertEqual(resolve_locale(None), "fr")
        self.assertEqual(resolve_locale("   "), "fr")

    def test_preference_list_skips_unsupported_languages(self) -> None:
        self.assertEqual(resolve_locales(("de-DE", "en-GB"), "fr_FR"), "en")
        self.assertEqual(resolve_locales(("de-DE",), "en_US"), "en")
        self.assertEqual(resolve_locales(("de-DE",), None), "fr")

    def test_active_locale_override_uses_first_supported_language(self) -> None:
        import meshfield.i18n as i18n_module

        original = i18n_module._active_locale_override
        try:
            set_active_locales(("de-DE", "en-US"))
            self.assertEqual(i18n_module._active_lang(), "en")
        finally:
            i18n_module._active_locale_override = original


class CatalogParityTests(unittest.TestCase):
    def test_fr_en_exact_key_parity(self) -> None:
        fr = _load("fr")
        en = _load("en")
        fr_keys = set(fr.keys())
        en_keys = set(en.keys())
        self.assertEqual(
            fr_keys - en_keys,
            set(),
            f"Keys in FR but not EN: {sorted(fr_keys - en_keys)}",
        )
        self.assertEqual(
            en_keys - fr_keys,
            set(),
            f"Keys in EN but not FR: {sorted(en_keys - fr_keys)}",
        )

    def test_no_empty_values(self) -> None:
        for lang in ("fr", "en"):
            data = _load(lang)
            for key, value in data.items():
                self.assertIsInstance(value, str, f"{lang}:{key}")
                # node_badge_sync_unknown is intentionally empty in FR
                if key == "node_badge_sync_unknown":
                    continue
                self.assertTrue(value.strip(), f"{lang}:{key} is empty")

    def test_placeholders_preserved(self) -> None:
        """Les placeholders {name} doivent être identiques entre FR et EN."""
        import re

        fr = _load("fr")
        en = _load("en")
        placeholder_re = re.compile(r"\{(\w+)\}")
        for key in fr:
            fr_ph = set(placeholder_re.findall(fr[key]))
            en_ph = set(placeholder_re.findall(en.get(key, "")))
            self.assertEqual(
                fr_ph,
                en_ph,
                f"Placeholder mismatch for {key}: FR={fr_ph} EN={en_ph}",
            )


class TranslationTests(unittest.TestCase):
    def setUp(self) -> None:
        _catalog.cache_clear()

    def tearDown(self) -> None:
        _catalog.cache_clear()

    def test_t_returns_key_for_unknown(self) -> None:
        self.assertEqual(t("nonexistent_key_xyz"), "nonexistent_key_xyz")

    def test_t_format_kwargs(self) -> None:
        # window_title has {version} placeholder
        result = t("window_title", version="1.2.3")
        self.assertIn("1.2.3", result)
        self.assertNotIn("{version}", result)

    def test_t_format_missing_kwarg_returns_raw(self) -> None:
        # If kwargs don't match, the raw text (with placeholder) is returned
        result = t("window_title")
        self.assertIn("{version}", result)

    def test_catalog_dict_merges_fallback(self) -> None:
        catalog = catalog_dict()
        fr = _load("fr")
        # catalog_dict must contain at least all FR keys (fallback)
        for key in fr:
            self.assertIn(key, catalog, f"Missing key in catalog_dict: {key}")

    def test_catalog_caching(self) -> None:
        _catalog.cache_clear()
        c1 = _catalog("fr")
        c2 = _catalog("fr")
        self.assertIs(c1, c2)  # Same object = cached
        c3 = _catalog("en")
        self.assertIsNot(c1, c3)  # Different language = different cache entry

    def test_resolve_then_translate_en(self) -> None:
        """Simule une locale EN : les clés doivent résoudre vers l'anglais."""
        import meshfield.i18n as i18n_module

        original = i18n_module._active_lang
        try:
            i18n_module._active_lang = lambda: "en"
            _catalog.cache_clear()
            # Le nom de l'application est un nom propre, identique en FR et EN.
            self.assertEqual(t("app_name"), "MeshField")
            self.assertEqual(t("action_cancel"), "Cancel")
            self.assertEqual(t("nav_connected"), "CONNECTED")
        finally:
            i18n_module._active_lang = original
            _catalog.cache_clear()

    def test_resolve_then_translate_fr(self) -> None:
        import meshfield.i18n as i18n_module

        original = i18n_module._active_lang
        try:
            i18n_module._active_lang = lambda: "fr"
            _catalog.cache_clear()
            self.assertEqual(t("app_name"), "MeshField")
            self.assertEqual(t("action_cancel"), "Annuler")
        finally:
            i18n_module._active_lang = original
            _catalog.cache_clear()

    def test_en_missing_key_falls_back_to_fr(self) -> None:
        """Si une clé manque dans EN, repli sur FR puis sur la clé elle-même."""
        import meshfield.i18n as i18n_module

        original = i18n_module._active_lang
        original_catalog = i18n_module._catalog
        try:
            i18n_module._active_lang = lambda: "en"
            # Simulate a catalog where EN is missing a key that FR has
            fr_data = dict(original_catalog("fr"))
            en_data = dict(original_catalog("en"))
            # Remove a key from EN only
            test_key = "app_name"
            en_data.pop(test_key, None)

            def fake_catalog(lang: str) -> dict[str, str]:
                return en_data if lang == "en" else fr_data

            i18n_module._catalog = fake_catalog  # type: ignore[assignment]
            # Should fall back to FR value
            self.assertEqual(t(test_key), fr_data[test_key])
        finally:
            i18n_module._active_lang = original
            i18n_module._catalog = original_catalog  # type: ignore[assignment]


class LocalizedHelperTests(unittest.TestCase):
    def setUp(self) -> None:
        import meshfield.i18n as i18n_module

        self._module = i18n_module
        self._original_active = i18n_module._active_lang
        i18n_module._active_lang = lambda: "en"
        _catalog.cache_clear()

    def tearDown(self) -> None:
        self._module._active_lang = self._original_active
        _catalog.cache_clear()

    def test_event_kind_labels_accept_legacy_and_canonical_codes(self) -> None:
        self.assertEqual(event_kind_label("alerte"), "Alert")
        self.assertEqual(event_kind_label("sans accusé"), "No acknowledgement")
        self.assertEqual(event_kind_label("share"), "Share")
        self.assertEqual(event_kind_label("custom"), "custom")

    def test_campaign_label_recognizes_legacy_and_localized_defaults(self) -> None:
        self.assertEqual(campaign_label("Campagne 1"), "Campaign 1")
        self.assertEqual(campaign_label("Campaign 1"), "Campaign 1")
        self.assertEqual(campaign_label("campaign_default"), "Campaign 1")

    def test_legacy_french_delivery_statuses_remain_recognized(self) -> None:
        from meshfield.radio import (
            DELIVERY_OK,
            DELIVERY_PENDING,
            DELIVERY_RELAYED,
            DELIVERY_SENT,
            _delivery_base_status,
        )

        self.assertEqual(_delivery_base_status("en attente"), DELIVERY_PENDING)
        self.assertEqual(_delivery_base_status("envoyé"), DELIVERY_SENT)
        self.assertEqual(_delivery_base_status("relayé"), DELIVERY_RELAYED)
        self.assertEqual(_delivery_base_status("reçu"), DELIVERY_OK)

    def test_rally_mesh_note_stays_canonical_in_english_ui(self) -> None:
        import tempfile

        from PySide6.QtWidgets import QApplication
        from meshfield.main import MainWindow

        app = QApplication.instance()
        self.assertIsNotNone(app)
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(Path(folder))
            try:
                node = {
                    "id": "!a",
                    "short_name": "A",
                    "is_local": True,
                    "latitude": 48.0,
                    "longitude": 2.0,
                }
                window._nodes = [node]
                window._select_node_row = lambda _node_id: None
                window._selected_node = lambda: node
                window._mission_refresh_banner = lambda: None
                calls = []

                def fake_publish(*args, **kwargs) -> bool:
                    calls.append((args, kwargs))
                    return True

                window._publish_tactical = fake_publish
                window._node_hub_action("rally", "!a")
                window._mission_rally()
                notes = [args[4] for args, _kwargs in calls]
                self.assertEqual(notes, ["Rassemblement", "Rassemblement"])
            finally:
                window.close()
                app.processEvents()

    def test_tactical_error_label_uses_key_and_format_kwargs(self) -> None:
        from meshfield.tactical import TacticalError

        error = TacticalError("zone trop grande", "zone_too_large", max=12)
        self.assertEqual(
            tactical_error_label(error),
            "Zone too large (12 vertices maximum).",
        )
        self.assertEqual(tactical_error_label(TacticalError("message libre")), "message libre")

    def test_public_codec_errors_carry_canonical_keys(self) -> None:
        from meshfield.tactical import (
            TacticalError,
            encode_ack,
            encode_campaign,
            encode_node_status,
            encode_object,
        )

        cases = (
            ("icon_range", lambda: encode_object("waypoint", 1, 300, [[48.0, 2.0]], uuid_value="0000000000000001")),
            ("geometry_incomplete", lambda: encode_object("polygon", 1, 0, [(48.0, 2.0)], uuid_value="0000000000000001")),
            ("too_many_points", lambda: encode_object("route", 1, 0, [[48.0, 2.0]] * 27, uuid_value="0000000000000001")),
            ("uuid_unreadable", lambda: encode_object("waypoint", 1, 0, [[48.0, 2.0]], uuid_value="pas-un-uuid")),
            ("campaign_id", lambda: encode_campaign("invalide", "Campagne")),
            ("telemetry_empty", lambda: encode_node_status()),
            ("unknown_type", lambda: encode_ack("bogus", 1, 0)),
        )
        for key, call in cases:
            with self.subTest(key=key):
                with self.assertRaises(TacticalError) as raised:
                    call()
                self.assertEqual(raised.exception.key, key)
                self.assertTrue(str(raised.exception))


class WebViewInjectionTests(unittest.TestCase):
    def test_map_html_has_i18n_placeholder(self) -> None:
        from meshfield.paths import assets_dir

        html = (assets_dir() / "map.html").read_text(encoding="utf-8")
        self.assertIn("__I18N_CATALOG__", html)
        self.assertIn("window.t = function", html)
        self.assertIn("window.applyI18n", html)

    def test_map_html_has_data_i18n_attributes(self) -> None:
        from meshfield.paths import assets_dir

        html = (assets_dir() / "map.html").read_text(encoding="utf-8")
        self.assertIn("data-i18n=", html)

    def test_map_page_js_uses_t_function(self) -> None:
        from meshfield.paths import assets_dir

        js = (assets_dir() / "maplibre" / "map_page.js").read_text(encoding="utf-8")
        self.assertIn("t(", js)

    def test_tile_server_injects_catalog(self) -> None:
        """map_html() doit remplacer __I18N_CATALOG__ par le JSON du catalogue."""
        import json as _json

        from meshfield.tiles import LocalTileServer, TileStore
        from meshfield.paths import assets_dir
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = TileStore(Path(tmp) / "test.mbtiles", provider="ign-plan")
            server = LocalTileServer(store, assets_dir(), b"")
            try:
                html = server.map_html()
                self.assertNotIn("__I18N_CATALOG__", html)
                self.assertNotIn("__TILE_ORIGIN__", html)
                # The catalog JSON should be embedded
                self.assertIn("window.__I18N__ = {", html)
                # Verify it's valid JSON by extracting it
                import re

                m = re.search(r"window\.__I18N__ = (\{.*?\});", html, re.DOTALL)
                self.assertIsNotNone(m)
                catalog = _json.loads(m.group(1))
                self.assertIn("app_name", catalog)
            finally:
                server.close()


if __name__ == "__main__":
    unittest.main()
