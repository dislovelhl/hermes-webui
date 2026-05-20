from pathlib import Path


def test_external_skill_uses_practice_area_as_category(tmp_path, monkeypatch):
    local_skills = tmp_path / "local-skills"
    local_skills.mkdir()

    external_skills = tmp_path / "external-bundle"
    skill_dir = external_skills / "ca-demo-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: ca-demo-skill\n"
        "description: Demo external skill\n"
        "metadata:\n"
        "  title: Privacy Review Demo\n"
        "  practice_area: Regulatory / Privacy / Cybersecurity\n"
        "  jurisdiction: Canada\n"
        "---\n\n"
        "# Demo\n",
        encoding="utf-8",
    )

    import api.routes as routes

    monkeypatch.setattr(
        routes,
        "_active_skill_search_dirs",
        lambda _skills_dir: [local_skills, external_skills],
    )

    data = routes._skills_list_from_dir(local_skills)

    assert data["count"] == 1
    assert data["skills"][0]["name"] == "ca-demo-skill"
    assert data["skills"][0]["title"] == "Privacy Review Demo"
    assert data["skills"][0]["category"] == "Regulatory / Privacy / Cybersecurity"
    assert data["skills"][0]["source"] == "external"
    assert data["skills"][0]["source_label"] == "External Bundle"
    assert data["skills"][0]["external"] is True
    assert data["skills"][0]["jurisdiction"] == "Canada"
    assert data["categories"] == ["Regulatory / Privacy / Cybersecurity"]