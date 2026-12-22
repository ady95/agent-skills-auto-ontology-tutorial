"""온톨로지 버전 등록부, 회귀 검사, Skill 재검토 (v5.0). LLM 없이 실행한다."""

import shutil

import pytest
import yaml

from ontology import paths, registry, regression, skill_refs, store


@pytest.fixture(scope="module")
def report():
    return regression.compare("1.0", "1.1", registry.load_proposal("CP-0001")["expected_changes"])


def test_active_files_match_the_registered_release():
    data = registry.load()
    assert registry.drift(data) == []
    assert store.ontology().version == data["active"]


def test_diff_is_fully_declared_by_the_proposal():
    rows = registry.diff("1.0", "1.1")
    assert {row["path"].split(".")[1] for row in rows if "." in row["path"]} == {"assign_asset", "reserve_asset"}
    assert registry.undeclared(registry.load_proposal("CP-0001"), rows) == []


def test_undeclared_change_is_reported():
    proposal = {"changes": [{"path": "action_types.reserve_asset"}]}
    extra = registry.undeclared(proposal, registry.diff("1.0", "1.1"))
    assert any(row["path"].startswith("action_types.assign_asset.parameters.start_date") for row in extra)


def test_regression_changes_are_the_announced_ones(report):
    assert report["unexpected"] == []
    assert len(report["changed"]) == 68
    # 1.0에서 날짜를 주어 통과하던 배정 12건이 결함이 드러나는 자리다.
    passed_before = [item for item in report["changed"] if "date=" in item["id"] and item["before"] == "proceed OK"]
    assert len(passed_before) == 12
    assert all(item["after"] == "block INVALID" for item in passed_before)


def test_regression_catches_an_unannounced_change(report):
    unannounced = regression.compare("1.0", "1.1", ["action/reserve_asset/*"])
    assert len(unannounced["unexpected"]) == 34


def test_deploy_needs_an_approved_proposal(tmp_path, monkeypatch):
    draft = registry.load_proposal("CP-0001") | {"status": "draft", "approved_by": None}
    (tmp_path / "CP-0001.yaml").write_text(yaml.safe_dump(draft, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(registry, "PROPOSALS_DIR", tmp_path)
    with pytest.raises(SystemExit, match="승인되지 않았습니다"):
        registry.deploy("1.1", "CP-0001", "누군가")


def test_skills_reference_the_active_version():
    rows = skill_refs.check()
    assert [row["skill"] for row in rows if row["problems"]] == []
    assert skill_refs.review() == []


def test_review_separates_changed_references_from_version_bumps(tmp_path):
    """Skill 묶음을 1.0 시절로 되돌려 놓고 보면, 다시 볼 Skill은 배정 하나다."""
    bundle = tmp_path / "skills"
    shutil.copytree(skill_refs.DEFAULT_SKILLS_DIR, bundle)
    for skill_file in bundle.glob("*/SKILL.md"):
        skill_file.write_text(skill_file.read_text(encoding="utf-8").replace("@1.1", "@1.0"), encoding="utf-8")
    rows = skill_refs.review(bundle)
    assert [row["skill"] for row in rows if row["changed"]] == ["asset-assignment"]
    assert len(rows) == 9


def test_release_can_be_read_without_touching_active_files(monkeypatch):
    monkeypatch.setenv("ONTOLOGY_RELEASE", "1.0")
    store.ontology.cache_clear()
    try:
        assert store.ontology().version == "1.0"
        assert "reserve_asset" not in store.ontology().action_types
        assert paths.rules_path().parent.name == "1.0"
    finally:
        monkeypatch.delenv("ONTOLOGY_RELEASE")
        store.ontology.cache_clear()
