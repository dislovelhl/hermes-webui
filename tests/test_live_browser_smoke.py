import json
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests._pytest_port import TEST_STATE_DIR


TARGET_SKILL = "ca-privacy-review-pipeda-law25"
TARGET_TITLE = "Privacy & Data-Protection Review (PIPEDA / Quebec Law 25)"
TARGET_PRACTICE_AREA = "Regulatory / Privacy / Cybersecurity"
TARGET_JURISDICTION = (
    "Canada; PIPEDA, Quebec Law 25, Alberta PIPA, BC PIPA, "
    "Ontario PHIPA where applicable"
)


def _json_request(method, url, payload=None, timeout=10):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw.decode("utf-8")) if raw else {}


def _free_loopback_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_until(fn, timeout=10, interval=0.2, message="condition was not met"):
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            result = fn()
            if result:
                return result
        except Exception as exc:  # noqa: BLE001 - smoke diagnostics keep the last failure
            last_error = exc
        time.sleep(interval)
    if last_error:
        raise AssertionError(f"{message}: {last_error}") from last_error
    raise AssertionError(message)


def _write_legalguard_skill_bundle(tmp_path):
    external_parent = tmp_path / "bundles"
    external_skills = external_parent / "ca-legal-agent-skills"
    skill_dir = external_skills / TARGET_SKILL
    skill_dir.mkdir(parents=True)
    (external_parent / "manifest.json").write_text(
        '{"bundle": "ca_legal_agent_skills"}', encoding="utf-8"
    )
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {TARGET_SKILL}\n"
        "description: Reviews privacy policies and data maps against Canadian privacy statutes.\n"
        "metadata:\n"
        f"  title: {TARGET_TITLE}\n"
        f"  practice_area: {TARGET_PRACTICE_AREA}\n"
        f"  jurisdiction: {TARGET_JURISDICTION}\n"
        "  confidence: Low-Medium\n"
        "---\n\n"
        f"# {TARGET_TITLE}\n\n"
        "Use for PIPEDA, Law 25, PIPA, PHIPA, data transfer, breach, or consent compliance.\n",
        encoding="utf-8",
    )
    return external_skills


@contextmanager
def _temporary_external_skills_config(external_skills):
    config_path = TEST_STATE_DIR / "config.yaml"
    original = config_path.read_text(encoding="utf-8") if config_path.exists() else None
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        "skills:\n"
        "  external_dirs:\n"
        f"    - {external_skills}\n",
        encoding="utf-8",
    )
    try:
        yield
    finally:
        if original is None:
            try:
                config_path.unlink()
            except FileNotFoundError:
                pass
        else:
            config_path.write_text(original, encoding="utf-8")


def _wait_for_skill_api(base_url):
    def _find_skill():
        payload = _json_request("GET", f"{base_url}/api/skills")
        for skill in payload.get("skills", []):
            if skill.get("name") == TARGET_SKILL:
                return skill
        return None

    return _wait_until(_find_skill, timeout=10, message="LegalGuard skill did not appear in /api/skills")


@contextmanager
def _webdriver_session(chromedriver, chromium, tmp_path):
    port = _free_loopback_port()
    proc = subprocess.Popen(
        [chromedriver, f"--port={port}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    driver_url = f"http://127.0.0.1:{port}"
    session_id = None
    try:
        _wait_until(
            lambda: _json_request("GET", f"{driver_url}/status").get("value", {}).get("ready"),
            timeout=10,
            message="ChromeDriver did not become ready",
        )
        capabilities = {
            "capabilities": {
                "alwaysMatch": {
                    "browserName": "chrome",
                    "goog:chromeOptions": {
                        "binary": chromium,
                        "args": [
                            "--headless=new",
                            "--no-sandbox",
                            "--disable-gpu",
                            "--disable-dev-shm-usage",
                            "--disable-extensions",
                            "--window-size=1280,900",
                            f"--user-data-dir={tmp_path / 'chrome-profile'}",
                        ],
                    },
                }
            }
        }
        try:
            session = _json_request("POST", f"{driver_url}/session", capabilities)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code == 500 and "session not created" in detail:
                pytest.skip(f"ChromeDriver could not start Chromium in this environment: {detail}")
            raise
        session_id = session["value"]["sessionId"]
        yield driver_url, session_id
    finally:
        if session_id:
            try:
                _json_request("DELETE", f"{driver_url}/session/{session_id}", timeout=5)
            except Exception:
                pass
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _execute(driver_url, session_id, script):
    payload = {"script": script, "args": []}
    response = _json_request("POST", f"{driver_url}/session/{session_id}/execute/sync", payload)
    return response.get("value")


def test_legalguard_skill_detail_metadata_groups_render_in_live_browser(base_url, tmp_path):
    chromedriver = shutil.which("chromedriver")
    chromium = shutil.which("chromium-browser") or shutil.which("chromium")
    if not chromedriver or not chromium:
        pytest.skip("ChromeDriver and Chromium are required for live browser smoke")

    external_skills = _write_legalguard_skill_bundle(tmp_path)

    with _temporary_external_skills_config(external_skills):
        api_skill = _wait_for_skill_api(base_url)
        assert api_skill["source_label"] == "Canadian Legal Skills"
        assert api_skill["jurisdiction"] == TARGET_JURISDICTION
        assert api_skill["practice_area"] == TARGET_PRACTICE_AREA
        assert api_skill["category"] == TARGET_PRACTICE_AREA

        with _webdriver_session(chromedriver, chromium, tmp_path) as (driver_url, session_id):
            _json_request("POST", f"{driver_url}/session/{session_id}/url", {"url": base_url + "/"})
            _wait_until(
                lambda: _execute(driver_url, session_id, "return document.readyState !== 'loading';"),
                timeout=10,
                message="WebUI page did not finish loading",
            )
            _execute(
                driver_url,
                session_id,
                """
                const approvalSkip = document.querySelector('#approvalSkipAll');
                if (approvalSkip instanceof HTMLElement) approvalSkip.click();
                if (typeof skipOnboarding === 'function') {
                  try { skipOnboarding(); } catch (err) {}
                }
                if (typeof switchPanel !== 'function') return 'missing switchPanel';
                switchPanel('skills', { fromRailClick: true });
                return 'ok';
                """,
            )
            _wait_until(
                lambda: _execute(
                    driver_url,
                    session_id,
                    f"return (document.querySelector('#skillsList')?.textContent || '').includes('{TARGET_SKILL}');",
                ),
                timeout=10,
                message="Skills panel did not render the LegalGuard skill",
            )
            _execute(
                driver_url,
                session_id,
                f"if (typeof openSkill === 'function') openSkill('{TARGET_SKILL}', null); return true;",
            )
            _wait_until(
                lambda: _execute(
                    driver_url,
                    session_id,
                    "return (document.querySelector('#skillDetailTitle')?.textContent || '').includes('Privacy & Data-Protection Review');",
                ),
                timeout=10,
                message="Skill detail title did not render",
            )
            detail = _execute(
                driver_url,
                session_id,
                """
                return {
                  title: document.querySelector('#skillDetailTitle')?.textContent?.trim() || '',
                  heading: document.querySelector('#skillDetailBody h1')?.textContent?.trim() || '',
                  groups: Array.from(document.querySelectorAll('#skillDetailBody .skill-meta-group')).map(group => ({
                    label: group.querySelector('.skill-meta-label')?.textContent?.trim() || '',
                    values: Array.from(group.querySelectorAll('.skill-meta-pill-text')).map(el => el.textContent.trim()),
                  })),
                  categoryText: document.querySelector('#skillsList')?.textContent || '',
                };
                """,
            )

    groups = {group["label"]: group["values"] for group in detail["groups"]}
    assert detail["title"] == TARGET_TITLE
    assert detail["heading"] == TARGET_TITLE
    assert "Regulatory / Privacy / Cybersecurity" in detail["categoryText"]
    assert groups["Source"] == ["Canadian Legal Skills"]
    assert groups["Jurisdiction"] == [TARGET_JURISDICTION]
    assert groups["Practice Area"] == [TARGET_PRACTICE_AREA]
    assert groups["Skill ID"] == [TARGET_SKILL]