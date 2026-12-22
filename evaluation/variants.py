"""Skill 변형 묶음을 만든다. 회귀 테스트에서 "고친 뒤"를 평가할 때 쓴다.

skills/business를 skills/_variant_<이름>으로 복사한 뒤 정해진 수정을 적용한다.
원본은 건드리지 않는다. 에이전트는 환경 변수 SKILLS_DIR로 변형 묶음을 읽는다.
"""

import shutil
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
SOURCE = PROJECT_DIR / "skills" / "business"


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise ValueError(f"바꿀 부분을 찾지 못했습니다: {path.name}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


def reservation_aware(folder: Path) -> None:
    """자산 배정 Skill이 진행 중인 예약이 걸린 장비를 후보에서 뺀다."""
    _replace(
        folder / "asset-assignment" / "scripts" / "find_assignable.py",
        '''    assignable = [asset for asset in in_warehouse if asset["status"] == "NORMAL"]
''',
        '''    # 정책 R002: 예약이 걸린 장비는 제외한다.
    reserved = {r["asset_id"] for r in api.list_reservations(args.product_id) if r["status"] == "ACTIVE"}
    assignable = [asset for asset in in_warehouse
                  if asset["status"] == "NORMAL" and asset["asset_id"] not in reserved]
    note_rule("R002", "요청 기간과 겹치는 예약이 있는 자산은 제외한다.",
              f"진행 중인 예약 {len(reserved)}건의 장비 제외")
''',
    )


VARIANTS = {"reservation-aware": reservation_aware}


def build(name: str) -> Path:
    folder = PROJECT_DIR / "skills" / f"_variant_{name}"
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(SOURCE, folder, ignore=shutil.ignore_patterns("__pycache__"))
    VARIANTS[name](folder)
    return folder
