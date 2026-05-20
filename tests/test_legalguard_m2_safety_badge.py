"""
LegalGuard Matter Workspace — normalized card and cockpit logic tests.

These tests validate the Python-side equivalents of the JS helper functions
added to static/ui.js:
  _legalGuardParseSafety()    → parse_legalguard_safety()
  _legalGuardNormalizeResult() → shared LegalGuard result object
  _legalGuardStructuredCardHtml() → premium chat card

We also verify that the JS source file contains the expected function
declarations added in M2.
"""
import json
import re
import pathlib

UI_JS = pathlib.Path(__file__).parent.parent / "static" / "ui.js"
STYLE_CSS = pathlib.Path(__file__).parent.parent / "static" / "style.css"

# ---------------------------------------------------------------------------
# Python equivalents of the JS helper functions (for unit-testing logic)
# ---------------------------------------------------------------------------

def parse_legalguard_safety(raw_text: str):
    """Mirror of JS _legalGuardParseSafety(rawText)."""
    t = (raw_text or "").strip()
    fence = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", t, re.IGNORECASE)
    if fence:
        t = fence.group(1).strip()
    if not t.startswith("{"):
        return None
    try:
        d = json.loads(t)
    except json.JSONDecodeError:
        return None
    if (
        "can_send_externally" not in d
        and "review_state" not in d
        and "lawyer_review_required" not in d
        and "risk" not in d
        and "risk_level" not in d
        and "legal_topic" not in d
        and "matter_title" not in d
    ):
        return None
    return d


def badge_classes(data: dict) -> list[str]:
    """Return the list of CSS badge classes that would be emitted."""
    classes = []
    if data.get("can_send_externally") is True:
        classes.append("badge-safe")
    elif data.get("can_send_externally") is False:
        classes.append("badge-internal")
    if data.get("review_state") == "requires_lawyer_review" or data.get("lawyer_review_required") is True:
        classes.append("badge-review")
    return classes


# ---------------------------------------------------------------------------
# Tests: parse_legalguard_safety
# ---------------------------------------------------------------------------

class TestParseLegalGuardSafety:
    def test_returns_none_for_empty_string(self):
        assert parse_legalguard_safety("") is None

    def test_returns_none_for_plain_text(self):
        assert parse_legalguard_safety("Hello, this is a legal response.") is None

    def test_returns_none_for_json_without_safety_fields(self):
        raw = json.dumps({"foo": "bar", "num": 42})
        assert parse_legalguard_safety(raw) is None

    def test_detects_can_send_externally_false(self):
        raw = json.dumps({
            "can_send_externally": False,
            "review_state": "requires_lawyer_review",
        })
        data = parse_legalguard_safety(raw)
        assert data is not None
        assert data["can_send_externally"] is False

    def test_detects_can_send_externally_true(self):
        raw = json.dumps({"can_send_externally": True})
        data = parse_legalguard_safety(raw)
        assert data is not None
        assert data["can_send_externally"] is True

    def test_detects_review_state_only(self):
        raw = json.dumps({"review_state": "requires_lawyer_review", "purpose": "test"})
        data = parse_legalguard_safety(raw)
        assert data is not None

    def test_detects_lawyer_review_required_only(self):
        raw = json.dumps({"lawyer_review_required": True})
        data = parse_legalguard_safety(raw)
        assert data is not None

    def test_detects_fenced_json_legalguard_output(self):
        raw = "```json\n" + json.dumps({
            "matter_title": "Lease indemnity review",
            "risk_level": "amber",
            "legal_topic": "commercial lease",
        }) + "\n```"
        data = parse_legalguard_safety(raw)
        assert data is not None
        assert data["matter_title"] == "Lease indemnity review"

    def test_detects_legal_topic_without_legacy_safety_fields(self):
        raw = json.dumps({"legal_topic": "employment severance", "risk_level": "red"})
        data = parse_legalguard_safety(raw)
        assert data is not None
        assert data["risk_level"] == "red"

    def test_ignores_invalid_json(self):
        assert parse_legalguard_safety("{not: valid json}") is None

    def test_ignores_non_object_json(self):
        assert parse_legalguard_safety("[1, 2, 3]") is None

    def test_full_legalguard_response(self):
        raw = json.dumps({
            "tool_call": {
                "name": "search_case_law",
                "arguments": {"jurisdiction": "Ontario", "query": "wrongful dismissal"}
            },
            "purpose": "Search Ontario wrongful dismissal precedents",
            "can_send_externally": False,
            "review_state": "requires_lawyer_review",
            "lawyer_review_required": True,
            "missing_information": ["employee tenure", "termination circumstances"],
            "boundary": "employment law",
            "source_ids": ["CA-ON-001", "CA-ON-002"],
        })
        data = parse_legalguard_safety(raw)
        assert data is not None
        assert data["tool_call"]["name"] == "search_case_law"
        assert data["tool_call"]["arguments"]["jurisdiction"] == "Ontario"
        assert data["can_send_externally"] is False
        assert data["review_state"] == "requires_lawyer_review"


# ---------------------------------------------------------------------------
# Tests: badge class selection
# ---------------------------------------------------------------------------

class TestBadgeClasses:
    def test_can_send_externally_false_gives_internal(self):
        data = {"can_send_externally": False}
        assert "badge-internal" in badge_classes(data)

    def test_can_send_externally_true_gives_safe(self):
        data = {"can_send_externally": True}
        assert "badge-safe" in badge_classes(data)

    def test_review_state_gives_review_badge(self):
        data = {"review_state": "requires_lawyer_review"}
        assert "badge-review" in badge_classes(data)

    def test_lawyer_review_required_true_gives_review_badge(self):
        data = {"lawyer_review_required": True}
        assert "badge-review" in badge_classes(data)

    def test_internal_plus_review(self):
        data = {"can_send_externally": False, "review_state": "requires_lawyer_review"}
        classes = badge_classes(data)
        assert "badge-internal" in classes
        assert "badge-review" in classes

    def test_no_safety_fields_gives_no_badges(self):
        data = {"foo": "bar"}
        assert badge_classes(data) == []

    def test_safe_and_no_review(self):
        data = {"can_send_externally": True, "review_state": "approved"}
        classes = badge_classes(data)
        assert "badge-safe" in classes
        assert "badge-review" not in classes


# ---------------------------------------------------------------------------
# Tests: JS source contains M2 function declarations
# ---------------------------------------------------------------------------

class TestUiJsM2Functions:
    def _src(self):
        return UI_JS.read_text(encoding="utf-8")

    def test_parse_safety_function_exists(self):
        assert "function _legalGuardParseSafety(" in self._src()

    def test_badge_html_function_exists(self):
        assert "function _legalGuardSafetyBadgeHtml(" in self._src()

    def test_structured_card_function_exists(self):
        assert "function _legalGuardStructuredCardHtml(" in self._src()

    def test_inject_badges_function_exists(self):
        assert "function _injectLegalGuardSafetyBadges(" in self._src()

    def test_inject_badges_called_from_post_process(self):
        src = self._src()
        # Must be called inside postProcessRenderedMessages
        pp_match = re.search(
            r"function postProcessRenderedMessages\(.*?\{(.*?)\n\}",
            src, re.DOTALL
        )
        assert pp_match, "postProcessRenderedMessages not found"
        body = pp_match.group(1)
        assert "_injectLegalGuardSafetyBadges" in body

    def test_risk_badge_classes_in_source(self):
        src = self._src()
        assert "risk-green" in src
        assert "risk-amber" in src
        assert "risk-red" in src

    def test_can_send_externally_logic_in_source(self):
        src = self._src()
        assert "can_send_externally" in src

    def test_review_state_logic_in_source(self):
        src = self._src()
        assert "requires_lawyer_review" in src

    def test_normalized_result_function_exists(self):
        assert "function _legalGuardNormalizeResult(" in self._src()

    def test_unmatched_segments_are_not_marked_processed_before_parse(self):
        src = self._src()
        assert "if (!data) return;\n    seg.dataset.lgProcessed = '1';" in src

    def test_fenced_json_supported(self):
        src = self._src()
        assert "t.match(/^```(?:json)?\\s*([\\s\\S]*?)\\s*```$/i)" in src

    def test_open_workspace_action_exists(self):
        src = self._src()
        assert "function openLegalGuardMatterWorkspace(" in src
        assert "Open Matter Workspace" in src

    def test_workspace_renderer_contains_required_sections(self):
        src = self._src()
        for label in ["Facts", "Issues", "Applicable Law", "Case Support", "Risks", "Open Questions", "Next Steps"]:
            assert label in src
        for label in ["Matter context", "Documents", "Sources", "Evidence items", "Matter timeline"]:
            assert label in src
        for label in ["Lawyer approval gate", "Evidence receipt", "Replay / export"]:
            assert label in src


# ---------------------------------------------------------------------------
# Tests: CSS contains M2 classes
# ---------------------------------------------------------------------------

class TestStyleCssMatterWorkspaceClasses:
    def _src(self):
        return STYLE_CSS.read_text(encoding="utf-8")

    def test_lg_matter_card_class(self):
        assert ".lg-matter-card" in self._src()

    def test_risk_badge_classes(self):
        src = self._src()
        assert ".lg-risk-badge.risk-green" in src
        assert ".lg-risk-badge.risk-amber" in src
        assert ".lg-risk-badge.risk-red" in src

    def test_workspace_shell_and_panes(self):
        src = self._src()
        assert ".lg-workspace-shell" in src
        assert ".lg-left-pane" in src
        assert ".lg-center-pane" in src
        assert ".lg-right-pane" in src

    def test_governance_card_class(self):
        assert ".lg-governance-card" in self._src()

    def test_left_pane_context_and_placeholder_classes(self):
        src = self._src()
        assert ".lg-matter-context" in src
        assert ".lg-placeholder-card" in src


class TestMatterWorkspaceViewWiring:
    def test_index_contains_legalguard_main_view(self):
        src = (UI_JS.parent / "index.html").read_text(encoding="utf-8")
        assert 'id="mainLegalguard"' in src
        assert 'id="legalGuardMatterTitle"' in src
        assert 'id="legalGuardMatterBody"' in src

    def test_panel_switcher_knows_legalguard_view(self):
        src = (UI_JS.parent / "panels.js").read_text(encoding="utf-8")
        assert "'legalguard'" in src
        assert "showing-" in src

    def test_css_switching_knows_legalguard_view(self):
        src = STYLE_CSS.read_text(encoding="utf-8")
        assert "#mainLegalguard{display:none" in src
        assert "showing-legalguard > #mainLegalguard" in src


def test_real_js_normalized_card_opens_workspace(tmp_path):
    """Execute the actual LegalGuard JS block for card -> workspace behavior."""
    import subprocess
    src = UI_JS.read_text(encoding="utf-8")
    start = src.index("// ============================================================\n// LegalGuard Matter Workspace")
    end = src.index("\nfunction postProcessRenderedMessages(container)", start)
    block = src[start:end]
    script = tmp_path / "legalguard_runtime_check.js"
    script.write_text(
        """
const elements = new Map();
function makeEl(id) {
  return { id, textContent: '', innerHTML: '', dataset: {}, style: {}, classList: { add(){}, remove(){}, toggle(){} } };
}
global.document = {
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, makeEl(id));
    return elements.get(id);
  }
};
function $(id) { return document.getElementById(id); }
let switchedPanel = null;
function switchPanel(name) { switchedPanel = name; }
""" + block + """
const raw = {
  matter_title: 'Demand Letter Review',
  legal_topic: 'Contract termination',
  risk_level: 'red',
  review_state: 'requires_lawyer_review',
  key_findings: ['Termination clause is ambiguous', 'External send requires counsel review'],
  source_ids: ['contract-1', 'email-2'],
  escalation_reason: 'Potential waiver issue',
  facts: ['Client received notice'],
  issues: ['Can the contract be terminated for convenience?'],
  applicable_law: ['Ontario contract law'],
  case_support: ['Source-backed precedent pending'],
  risks: ['Waiver and notice defects'],
  open_questions: ['Was notice delivered?'],
  next_steps: ['Attach source documents']
};
const result = _legalGuardNormalizeResult(raw);
const card = _legalGuardStructuredCardHtml(result);
_legalGuardMatters.set(result.id, result);
openLegalGuardMatterWorkspace(result.id);
const out = {
  title: result.title,
  risk: result.risk,
  cardHasAction: card.includes('Open Matter Workspace'),
  cardHasFinding: card.includes('Termination clause is ambiguous'),
  switchedPanel,
  workspaceTitle: document.getElementById('legalGuardMatterTitle').textContent,
  workspaceHasThreePanes: document.getElementById('legalGuardMatterBody').innerHTML.includes('lg-left-pane') && document.getElementById('legalGuardMatterBody').innerHTML.includes('lg-center-pane') && document.getElementById('legalGuardMatterBody').innerHTML.includes('lg-right-pane'),
  workspaceHasGovernance: document.getElementById('legalGuardMatterBody').innerHTML.includes('Lawyer approval gate') && document.getElementById('legalGuardMatterBody').innerHTML.includes('Replay / export')
};
console.log(JSON.stringify(out));
""",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout)
    assert out == {
        "title": "Demand Letter Review",
        "risk": "Red",
        "cardHasAction": True,
        "cardHasFinding": True,
        "switchedPanel": "legalguard",
        "workspaceTitle": "Demand Letter Review",
        "workspaceHasThreePanes": True,
        "workspaceHasGovernance": True,
    }
