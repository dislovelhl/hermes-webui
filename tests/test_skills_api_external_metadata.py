import tempfile
import unittest
from pathlib import Path
from unittest import mock


class TestSkillsApiExternalMetadata(unittest.TestCase):
    def test_external_skill_metadata_is_preserved_in_skills_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            local_skills = tmp_path / "local-skills"
            local_skills.mkdir()

            external_parent = tmp_path / "bundles"
            external_parent.mkdir()
            external_skills = external_parent / "ca-legal-agent-skills"
            skill_dir = external_skills / "ca-demo-skill"
            skill_dir.mkdir(parents=True)

            (external_parent / "manifest.json").write_text(
                '{"bundle": "ca_legal_agent_skills"}', encoding="utf-8"
            )
            (skill_dir / "SKILL.md").write_text(
                "---\n"
                "name: ca-demo-skill\n"
                "description: Demo external skill\n"
                "metadata:\n"
                "  title: Privacy Review Demo\n"
                "  practice_area: Regulatory / Privacy / Cybersecurity\n"
                "  jurisdiction: Canada\n"
                "  confidence: Low-Medium\n"
                "---\n\n"
                "# Demo\n",
                encoding="utf-8",
            )

            import api.routes as routes

            with mock.patch.object(
                routes,
                "_active_skill_search_dirs",
                lambda _skills_dir: [local_skills, external_skills],
            ):
                data = routes._skills_list_from_dir(local_skills)

            self.assertEqual(data["count"], 1)
            self.assertEqual(data["categories"], ["Regulatory / Privacy / Cybersecurity"])

            skill = data["skills"][0]
            self.assertEqual(skill["name"], "ca-demo-skill")
            self.assertEqual(skill["title"], "Privacy Review Demo")
            self.assertEqual(skill["category"], "Regulatory / Privacy / Cybersecurity")
            self.assertEqual(skill["source"], "external")
            self.assertEqual(skill["source_label"], "Canadian Legal Skills")
            self.assertIs(skill["external"], True)
            self.assertEqual(skill["practice_area"], "Regulatory / Privacy / Cybersecurity")
            self.assertEqual(skill["jurisdiction"], "Canada")
            self.assertEqual(skill["confidence"], "Low-Medium")


if __name__ == "__main__":
    unittest.main()