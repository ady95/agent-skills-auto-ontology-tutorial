"""Skill 디렉터리를 읽어 목록을 만들고, 지침과 스크립트를 필요할 때 불러온다.

Agent Skills 명세의 단계적 공개(progressive disclosure)를 따른다.
  1단계  시작할 때는 모든 Skill의 name과 description만 읽는다.
  2단계  Skill을 쓰기로 하면 SKILL.md 본문을 읽는다.
  3단계  스크립트는 실행할 때만 사용한다.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
SKILLS_DIR = PROJECT_DIR / "skills" / "business"
NAME_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def parse_skill(skill_dir: Path) -> dict:
    """SKILL.md를 frontmatter(메타데이터)와 본문으로 나눈다."""
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    _, frontmatter, body = text.split("---", 2)
    meta = yaml.safe_load(frontmatter)
    name, description = meta.get("name", ""), meta.get("description", "")
    if not (NAME_PATTERN.match(name) and len(name) <= 64):
        raise ValueError(f"name 형식이 올바르지 않습니다: {name!r}")
    if name != skill_dir.name:
        raise ValueError(f"name이 디렉터리 이름과 다릅니다: {name!r} != {skill_dir.name!r}")
    if not 1 <= len(description) <= 1024:
        raise ValueError(f"description은 1~1024자여야 합니다: {name}")
    return {"name": name, "description": description, "meta": meta, "body": body.strip(),
            "dir": skill_dir}


def skills_dir() -> Path:
    """Skill 디렉터리. 환경 변수 SKILLS_DIR로 다른 묶음을 가리킬 수 있다. (v3.0, 회귀 테스트용)"""
    return Path(os.getenv("SKILLS_DIR", str(SKILLS_DIR)))


def discover() -> dict[str, dict]:
    skills = {}
    for skill_file in sorted(skills_dir().glob("*/SKILL.md")):
        skill = parse_skill(skill_file.parent)
        skills[skill["name"]] = skill
    return skills


def catalog_text(skills: dict[str, dict]) -> str:
    """1단계: 시스템 프롬프트에 넣을 Skill 목록."""
    return "\n".join(f"- {skill['name']}: {skill['description']}" for skill in skills.values())


def load_skill(skills: dict[str, dict], name: str) -> str:
    """2단계: SKILL.md 본문과 스크립트 목록."""
    skill = skills.get(name)
    if skill is None:
        return f"그런 Skill이 없습니다: {name}. 사용할 수 있는 Skill: {', '.join(skills)}"
    scripts = sorted(path.name for path in (skill["dir"] / "scripts").glob("*.py"))
    return f"{skill['body']}\n\n## 스크립트 목록\n\n" + "\n".join(f"- scripts/{s}" for s in scripts)


def run_script_traced(skills: dict[str, dict], name: str, script: str, arguments: list[str],
                      actor_id: str) -> dict:
    """3단계: Skill의 스크립트를 실행한다. 표준 출력과 함께 실행한 SQL과 소요 시간을 돌려준다."""
    skill = skills.get(name)
    if skill is None:
        return {"stdout": f'{{"ok": false, "error": {{"code": "UNKNOWN_SKILL", "message": "{name}"}}}}',
                "sql": [], "duration_ms": 0}
    path = skill["dir"] / "scripts" / Path(script).name
    if not path.is_file():
        return {"stdout": f'{{"ok": false, "error": {{"code": "UNKNOWN_SCRIPT", "message": "{script}"}}}}',
                "sql": [], "duration_ms": 0}

    with tempfile.TemporaryDirectory() as folder:
        sql_log = Path(folder) / "sql.jsonl"
        # 실행자는 모델이 넘긴 인자가 아니라 환경 변수로 전달한다.
        env = dict(os.environ, BUSINESS_ACTOR_ID=actor_id, PYTHONIOENCODING="utf-8",
                   BUSINESS_SQL_LOG=str(sql_log))
        started = time.perf_counter()
        done = subprocess.run([sys.executable, str(path), *[str(a) for a in arguments]],
                              cwd=PROJECT_DIR, env=env, capture_output=True, text=True, encoding="utf-8")
        duration_ms = int((time.perf_counter() - started) * 1000)
        sql = []
        if sql_log.exists():
            sql = [json.loads(line) for line in sql_log.read_text(encoding="utf-8").splitlines() if line]

    if done.returncode != 0:
        message = (done.stderr.strip().splitlines() or ["스크립트 실행 실패"])[-1]
        stdout = json.dumps({"ok": False, "error": {"code": "SCRIPT_ERROR", "message": message}},
                            ensure_ascii=False)
    else:
        stdout = done.stdout
    return {"stdout": stdout, "sql": sql, "duration_ms": duration_ms}


def run_script(skills: dict[str, dict], name: str, script: str, arguments: list[str],
               actor_id: str) -> str:
    """스크립트를 실행하고 표준 출력만 돌려준다."""
    return run_script_traced(skills, name, script, arguments, actor_id)["stdout"]
