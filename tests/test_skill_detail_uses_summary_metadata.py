from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent.parent
PANELS_JS = (ROOT / "static" / "panels.js").read_text(encoding="utf-8")
STYLE_CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")


class TestSkillDetailUsesSummaryMetadata(unittest.TestCase):
    def test_skill_summary_lookup_helper_exists(self):
        self.assertIn(
            "function _skillSummaryByName(name)",
            PANELS_JS,
            "skills detail flow must be able to resolve sidebar summary metadata by skill name",
        )

    def test_detail_heading_prefers_friendly_title(self):
        self.assertIn(
            "const skillLabel = summary.title || skillName;",
            PANELS_JS,
            "skill detail heading must prefer the friendly title when external metadata provides one",
        )

    def test_open_skill_carries_summary_metadata_into_detail_state(self):
        self.assertIn(
            "_currentSkillDetail = { ...summary, name, content: data.content || '', linked_files: data.linked_files || {} };",
            PANELS_JS,
            "openSkill must retain summary metadata for later detail renders",
        )
        self.assertIn(
            "_renderSkillDetail(_currentSkillDetail, data.content || '', data.linked_files || {});",
            PANELS_JS,
            "detail rendering must use the enriched skill detail state",
        )

    def test_detail_meta_tags_include_practice_area_and_category(self):
        self.assertIn(
            "const practiceArea = String(summary.practice_area || '').trim();",
            PANELS_JS,
            "skill detail metadata must read practice_area from the sidebar summary state",
        )
        self.assertIn(
            "const metaGroups = [];",
            PANELS_JS,
            "skill detail metadata must render grouped metadata blocks instead of one flat pill row",
        )
        self.assertIn(
            "pushMetaGroup('Source', [",
            PANELS_JS,
            "skill detail metadata must render a dedicated source group",
        )
        self.assertIn(
            "pushMetaGroup('Jurisdiction', [",
            PANELS_JS,
            "skill detail metadata must render a dedicated jurisdiction group",
        )
        self.assertIn(
            "pushMetaGroup('Practice Area', [",
            PANELS_JS,
            "skill detail metadata must render a dedicated practice-area group",
        )
        self.assertIn(
            "categoryTag && categoryTag !== practiceArea",
            PANELS_JS,
            "skill detail metadata must show category when it differs from practice_area",
        )

    def test_detail_meta_groups_have_dedicated_styles(self):
        self.assertIn(
            ".skill-meta-grid",
            STYLE_CSS,
            "skill detail metadata must use a grouped grid, not a flat title-row pill strip",
        )
        self.assertIn(
            ".skill-meta-group",
            STYLE_CSS,
            "skill detail metadata must style each metadata field as its own group",
        )
        self.assertIn(
            ".skill-meta-label",
            STYLE_CSS,
            "skill detail metadata groups must display field labels",
        )


if __name__ == "__main__":
    unittest.main()