"""Skill 디렉터리를 읽어 목록을 만들고, 지침과 스크립트를 필요할 때 불러온다.

Agent Skills 명세의 단계적 공개(progressive disclosure)를 따른다.
  1단계  시작할 때는 모든 Skill의 name과 description만 읽는다.
  2단계  Skill을 쓰기로 하면 SKILL.md 본문을 읽는다.
  3단계  스크립트는 실행할 때만 사용한다.
"""

import os
import re
import subprocess
import sys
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


def discover() -> dict[str, dict]:
    skills = {}
    for skill_file in sorted(SKILLS_DIR.glob("*/SKILL.md")):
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


def run_script(skills: dict[str, dict], name: str, script: str, arguments: list[str],
               actor_id: str) -> str:
    """3단계: Skill의 스크립트를 실행하고 표준 출력을 돌려준다."""
    skill = skills.get(name)
    if skill is None:
        return f'{{"ok": false, "error": {{"code": "UNKNOWN_SKILL", "message": "{name}"}}}}'
    path = skill["dir"] / "scripts" / Path(script).name
    if not path.is_file():
        return f'{{"ok": false, "error": {{"code": "UNKNOWN_SCRIPT", "message": "{script}"}}}}'

    # 실행자는 모델이 넘긴 인자가 아니라 환경 변수로 전달한다.
    env = dict(os.environ, BUSINESS_ACTOR_ID=actor_id, PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, str(path), *[str(a) for a in arguments]],
                          cwd=PROJECT_DIR, env=env, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        message = (done.stderr.strip().splitlines() or ["스크립트 실행 실패"])[-1]
        return '{"ok": false, "error": {"code": "SCRIPT_ERROR", "message": %s}}' % repr(message).replace("'", '"')
    return done.stdout
