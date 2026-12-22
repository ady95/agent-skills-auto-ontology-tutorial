"""부록의 템플릿이 실제 검사 도구를 통과하는지 확인한다. LLM을 부르지 않는다."""

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from agents.skills_agent import catalog
from auto_ontology import registry
from business_system import db
from evaluation import checks
from ontology import schema

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
SKILL = TEMPLATES / "skill" / "warranty-check"


def run_script(*arguments: str) -> dict:
    done = subprocess.run([sys.executable, str(SKILL / "scripts" / "check_warranty.py"), *arguments],
                          env=dict(os.environ, PYTHONIOENCODING="utf-8"), capture_output=True, text=True,
                          encoding="utf-8")
    return json.loads(done.stdout)


def test_skill_template_follows_the_format():
    skill = catalog.parse_skill(SKILL)
    assert skill["name"] == "warranty-check"


def test_skill_template_script_answers_and_refuses():
    found = run_script("--asset", "A-LT-001")
    assert found["ok"] and found["warranty_until"] == "2028-09-01"
    missing = run_script("--asset", "A-ZZ-999")
    assert not missing["ok"] and missing["error"]["code"] == "NOT_FOUND"


def test_case_template_uses_known_checks():
    cases = yaml.safe_load((TEMPLATES / "cases.yaml").read_text(encoding="utf-8"))["cases"]
    assert {case["category"] for case in cases} <= {"normal", "exception", "boundary"}
    for case in cases:
        assert case["basis"] and set(case["expect"]) <= set(checks.CHECKS)


def test_candidate_template_is_valid():
    assert registry.validate(registry.load(TEMPLATES / "candidates.yaml")) == []


def test_ontology_template_matches_the_database():
    ontology = schema.load(TEMPLATES / "domain.yaml")
    conn = db.connect()
    assert schema.check_sources(ontology, conn) == []
    conn.close()
