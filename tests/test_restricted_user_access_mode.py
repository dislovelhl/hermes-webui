import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
BOOT_JS = (ROOT / "static" / "boot.js").read_text(encoding="utf-8")
MESSAGES_JS = (ROOT / "static" / "messages.js").read_text(encoding="utf-8")
PANELS_JS = (ROOT / "static" / "panels.js").read_text(encoding="utf-8")
STYLE_CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
UI_JS = (ROOT / "static" / "ui.js").read_text(encoding="utf-8")
WORKSPACE_JS = (ROOT / "static" / "workspace.js").read_text(encoding="utf-8")


class TestRestrictedUserAccessMode(unittest.TestCase):
    def _patched_restricted_env(self, **overrides):
        import api.routes as routes

        values = {name: "" for name in routes._RESTRICTED_USER_ENV_VARS}
        values.update(overrides)
        return mock.patch.dict(os.environ, values, clear=False)

    def test_env_flag_enables_restricted_user_access(self):
        import api.routes as routes

        with self._patched_restricted_env():
            self.assertFalse(routes._restricted_user_access_enabled())

        with self._patched_restricted_env(HERMES_WEBUI_RESTRICT_USER_ACCESS="1"):
            self.assertTrue(routes._restricted_user_access_enabled())

        with self._patched_restricted_env(HERMES_WEBUI_PUBLIC_MODE="true"):
            self.assertTrue(routes._restricted_user_access_enabled())

    def test_restricted_post_path_classification_blocks_configuration_and_modification(self):
        import api.routes as routes

        blocked = [
            "/api/settings",
            "/api/dashboard/config",
            "/api/approval/respond",
            "/api/file/save",
            "/api/skills/save",
            "/api/workspaces/add",
            "/api/profile/create",
            "/api/crons/update",
            "/api/session/rename",
            "/api/session/pin",
            "/api/terminal/start",
            "/api/kanban/cards/move",
        ]
        allowed = [
            "/api/session/new",
            "/api/chat/start",
            "/api/chat",
            "/api/upload",
            "/api/upload/extract",
            "/api/auth/login",
            "/api/clarify/respond",
        ]

        for path in blocked:
            self.assertTrue(routes._restricted_user_post_path(path), path)
        for path in allowed:
            self.assertFalse(routes._restricted_user_post_path(path), path)

    def test_restricted_post_guard_allows_upload_handlers(self):
        import api.routes as routes

        handler = SimpleNamespace(headers={})

        with self._patched_restricted_env(HERMES_WEBUI_RESTRICT_USER_ACCESS="1"):
            with mock.patch.object(routes, "bad", return_value=True) as bad_response:
                self.assertTrue(routes.handle_post(handler, urlparse("/api/settings")))
                bad_response.assert_called_once()
                self.assertEqual(bad_response.call_args.kwargs.get("status"), 403)

            with (
                mock.patch.object(routes, "bad", return_value=True) as bad_response,
                mock.patch.object(routes, "handle_upload", return_value=True) as handle_upload,
                mock.patch.object(routes, "handle_upload_extract", return_value=True) as handle_upload_extract,
            ):
                self.assertTrue(routes.handle_post(handler, urlparse("/api/upload")))
                self.assertTrue(routes.handle_post(handler, urlparse("/api/upload/extract")))
                bad_response.assert_not_called()
                handle_upload.assert_called_once_with(handler)
                handle_upload_extract.assert_called_once_with(handler)

    def test_settings_payload_and_boot_wire_restricted_access(self):
        self.assertIn('settings["restricted_user_access"] = restricted_user_access', (ROOT / "api" / "routes.py").read_text(encoding="utf-8"))
        self.assertIn('settings["configuration_access"] = not restricted_user_access', (ROOT / "api" / "routes.py").read_text(encoding="utf-8"))
        self.assertIn("applyRestrictedUserAccess(!!s.restricted_user_access)", BOOT_JS)
        self.assertIn("!isRestrictedUserAccess()", BOOT_JS)

    def test_frontend_hides_user_configuration_and_modification_controls(self):
        self.assertIn("function applyRestrictedUserAccess(restricted)", UI_JS)
        self.assertIn("document.documentElement.dataset.userAccess=enabled?'restricted':'operator';", UI_JS)
        self.assertIn("RESTRICTED_USER_PANELS", PANELS_JS)
        self.assertIn("isRestrictedUserAccess() && RESTRICTED_USER_PANELS.has(nextPanel)", PANELS_JS)
        self.assertIn("#mainSettings", STYLE_CSS)
        self.assertIn("#composerWorkspaceGroup", STYLE_CSS)
        self.assertIn("#composerToolsetsWrap", STYLE_CSS)
        self.assertIn("#updateBanner", STYLE_CSS)
        self.assertIn(".rightpanel", STYLE_CSS)
        self.assertIn(".session-select-toggle", STYLE_CSS)
        self.assertNotIn('html[data-user-access="restricted"] #btnAttach', STYLE_CSS)
        self.assertNotIn('html[data-user-access="restricted"] #fileInput', STYLE_CSS)
        self.assertIn("#approvalCard", STYLE_CSS)
        self.assertIn("#btnSaveSkillDetail", STYLE_CSS)
        self.assertIn("#btnEditFile", STYLE_CSS)
        self.assertIn("const restrictedUser=typeof isRestrictedUserAccess==='function'&&isRestrictedUserAccess();", (ROOT / "static" / "sessions.js").read_text(encoding="utf-8"))
        self.assertIn("File edits are disabled for users", WORKSPACE_JS)

    def test_active_stream_auto_attach_contract_exists(self):
        self.assertIn("function ensureActiveSessionStreamAttached(options={})", MESSAGES_JS)
        self.assertIn("function _liveStreamIsOpen(sessionId, streamId)", MESSAGES_JS)
        self.assertIn("setInterval(()=>", MESSAGES_JS)
        self.assertIn("visibilitychange", MESSAGES_JS)
        self.assertIn("ensureActiveSessionStreamAttached({reason:'refresh'})", UI_JS)


if __name__ == "__main__":
    unittest.main()