"""비교하는 네 구현과 작업 폴더 (v6.0).

    skills-only        v2.0의 Skill 8개. 판단 기준이 Skill의 지침과 코드에 있다
    ontology-first     온톨로지와 규칙 표를 모두 읽는 에이전트. 업무별 Skill이 없다
    skills-first       v5.0의 운영본. Skill이 온톨로지와 규칙 표를 참조한다
    skills-first-auto  위와 같은 운영본에, 유지보수할 때 영향 분석과 회귀 검사 도구를 더 쓴다
"""

import shutil
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
WORK_DIR = PROJECT_DIR / "evaluation" / "results" / "change_cost"
COPY = ["agents", "auto_ontology", "business_system", "datasets", "evaluation", "experiments", "knowledge", "ontology",
        "policies", "skills"]

_SKILLS_FIRST = {
    "agent": "ontology", "skills_dir": "skills/ontology-based",
    "editable": ["skills/ontology-based", "ontology/domain.yaml", "ontology/metrics", "policies",
                 "ontology/actions.py", "ontology/store.py", "ontology/skill_support.py", "ontology/schema.py"],
    "readable": ["ontology/constraints.py", "ontology/paths.py", "business_system", "agents/ontology_agent"],
    "modules": ["ontology.schema", "ontology.store", "ontology.actions", "policies.engine", "ontology.skill_refs"],
    "note": "에이전트는 skills/ontology-based의 Skill로 업무를 처리합니다. Skill의 스크립트는 ontology/actions.py의 행위와 "
            "policies/engine.py의 규칙 평가를 부르고, 정의는 ontology/domain.yaml과 policies/rules.yaml에 있습니다.",
}
IMPLEMENTATIONS = {
    "skills-only": {
        "agent": "skills", "skills_dir": "skills/business", "editable": ["skills/business"],
        "readable": ["business_system", "agents/skills_agent"], "modules": [],
        "note": "에이전트는 skills/business의 Skill로 업무를 처리합니다. 판단 기준은 각 Skill의 SKILL.md와 scripts/에 있습니다.",
    },
    "ontology-first": {
        "agent": "ontology-first", "skills_dir": None,
        "editable": ["ontology/domain.yaml", "ontology/metrics", "policies/rules.yaml",
                     "experiments/knowledge_sources/prompt.md"],
        "readable": ["ontology/schema.py", "policies/engine.py", "business_system",
                     "experiments/change_cost/ontology_first.py", "experiments/knowledge_sources/agent.py"],
        "modules": ["ontology.schema", "ontology.store", "policies.engine"],
        "note": "에이전트는 업무별 Skill 없이, ontology/domain.yaml, ontology/metrics/, policies/rules.yaml의 내용 전체와 "
                "experiments/knowledge_sources/prompt.md의 업무 절차를 시스템 프롬프트로 읽고, SQL 조회와 배정, 반납, "
                "구매 요청 도구로 직접 처리합니다. 규칙 표를 읽고 판단하는 것은 에이전트이며 policies/engine.py는 실행되지 않습니다.",
    },
    "skills-first": _SKILLS_FIRST,
    "skills-first-auto": {**_SKILLS_FIRST, "auto": True},
}


def workspace(name: str, change: str, number: int) -> Path:
    return WORK_DIR / f"{name}.{change}.{number}"


def create(folder: Path) -> None:
    """저장소의 사본을 만든다. 유지보수 에이전트는 사본만 고친다."""
    if folder.exists():
        shutil.rmtree(folder)
    ignore = shutil.ignore_patterns("__pycache__", "results", "*.db", "_variant_*", "*.gz")
    for part in COPY:
        shutil.copytree(PROJECT_DIR / part, folder / part, ignore=ignore)


def changed_files(folder: Path, name: str) -> list[dict]:
    """고칠 수 있는 곳에서 원본과 달라진 파일과 줄 수. 줄 수는 git diff --no-index의 기준으로 센다."""
    import subprocess
    rows = []
    for part in IMPLEMENTATIONS[name]["editable"]:
        done = subprocess.run(["git", "diff", "--no-index", "--numstat", "-z", "--no-renames",
                               str(PROJECT_DIR / part), str(folder / part)], capture_output=True, text=True, encoding="utf-8")
        fields = done.stdout.split("\0")
        for index in range(0, len(fields) - 2, 3):
            added, removed, _ = fields[index].split("\t")
            old, new = fields[index + 1], fields[index + 2]
            path = new if new != "/dev/null" else old
            relative = path.replace("\\", "/").split(f"{folder.name}/", 1)[-1] if new != "/dev/null" else path
            if "__pycache__" in relative or "/results/" in old or relative.endswith((".db", ".gz")) or "_variant_" in relative:
                continue
            rows.append({"file": relative, "added": int(added) if added != "-" else 0,
                         "removed": int(removed) if removed != "-" else 0, "new": old == "/dev/null",
                         "deleted": new == "/dev/null"})
    return [row for row in rows if not row["deleted"]]
