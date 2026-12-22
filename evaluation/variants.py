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


# --- shared-stock: 세 Skill이 공통 함수 하나로 재고를 센다 (v3.5) -----------------

_HEADER = '''"""{doc}"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import stock
from business_system.script_support import note_rule, run


def _note(result: dict) -> None:
    excluded = result["excluded"]
    note_rule("R008", "고장 또는 수리 중인 자산은 배정하지 않는다.", f"{{excluded['not_normal']}}대 제외")
    note_rule("R002", "요청 기간과 겹치는 예약이 있는 자산은 제외한다.",
              f"기준일 {{result['as_of']}}에 예약이 걸린 {{excluded['reserved']}}대 제외")

'''

_CHECK_STOCK = _HEADER.format(doc="제품의 창고 수량과 기준일의 가용재고를 조회한다. (공통 함수 사용)") + '''
def main() -> dict:
    from business_system import api

    parser = argparse.ArgumentParser()
    parser.add_argument("--product", required=True, help="제품 이름 또는 제품 ID")
    parser.add_argument("--date", help="기준일 (YYYY-MM-DD). 생략하면 오늘")
    args = parser.parse_args()

    products = api.list_products(args.product)
    if not products:
        products = [p for p in api.list_products("") if p["product_id"] == args.product]
    stocks = []
    for product in products:
        result = stock.available_stock(product["product_id"], args.date)
        _note(result)
        stocks.append({
            "product_id": result["product_id"],
            "name": result["name"],
            "as_of": result["as_of"],
            "quantity_on_hand": result["quantity_on_hand"],
            "reserved_quantity": result["excluded"]["reserved"],
            "not_normal_quantity": result["excluded"]["not_normal"],
            "available_quantity": result["available_quantity"],
        })
    return {"count": len(stocks), "stocks": stocks}


if __name__ == "__main__":
    run(main)
'''

_FIND_ASSIGNABLE = _HEADER.format(doc="기준일에 배정할 수 있는 장비를 고른다. (공통 함수 사용)") + '''
def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--date", help="기준일 (YYYY-MM-DD). 생략하면 오늘")
    args = parser.parse_args()

    result = stock.available_stock(args.product_id, args.date)
    _note(result)
    return {
        "product_id": args.product_id,
        "as_of": result["as_of"],
        "warehouse_quantity": result["quantity_on_hand"],
        "assignable_quantity": result["available_quantity"],
        "requested_quantity": args.count,
        "enough": result["available_quantity"] >= args.count,
        "candidates": result["asset_ids"][:args.count],
    }


if __name__ == "__main__":
    run(main)
'''

_CALC_SHORTAGE = _HEADER.format(doc="필요 수량에서 기준일의 가용재고를 빼 구매할 수량과 금액을 계산한다. (공통 함수 사용)") + '''
def main() -> dict:
    from business_system import api

    parser = argparse.ArgumentParser()
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--needed", type=int, required=True)
    parser.add_argument("--date", help="기준일 (YYYY-MM-DD). 생략하면 오늘")
    args = parser.parse_args()

    result = stock.available_stock(args.product_id, args.date)
    _note(result)
    unit_price = next(p["unit_price"] for p in api.list_products("") if p["product_id"] == args.product_id)
    available = result["available_quantity"]
    shortage = max(args.needed - available, 0)
    note_rule("R001", "배정 가능한 기존 자산을 우선 사용한다.",
              f"필요 {args.needed} - 가용재고 {available} = 부족 {shortage}")
    return {
        "product_id": args.product_id,
        "name": result["name"],
        "as_of": result["as_of"],
        "needed_quantity": args.needed,
        "stock_quantity": available,
        "shortage_quantity": shortage,
        "unit_price": unit_price,
        "shortage_amount": shortage * unit_price,
    }


if __name__ == "__main__":
    run(main)
'''


def shared_stock(folder: Path) -> None:
    """세 Skill의 재고 계산을 business_system.stock.available_stock 하나로 바꾼다."""
    for skill, script, text in (("stock-check", "check_stock.py", _CHECK_STOCK),
                                ("asset-assignment", "find_assignable.py", _FIND_ASSIGNABLE),
                                ("purchase-request", "calc_shortage.py", _CALC_SHORTAGE)):
        (folder / skill / "scripts" / script).write_text(text, encoding="utf-8", newline="\n")

    _replace(folder / "stock-check" / "SKILL.md",
             "   scripts/check_stock.py --product 노트북\n   ```\n",
             "   scripts/check_stock.py --product 노트북\n   scripts/check_stock.py --product 노트북 --date 2027-03-16\n   ```\n\n"
             "   특정 날짜를 기준으로 물으면 `--date`에 그 날짜를 준다. 생략하면 오늘 기준이다.\n")
    _replace(folder / "stock-check" / "SKILL.md",
             "- 가용재고(`available_quantity`): 창고 수량에서 예약 수량을 뺀 수량",
             "- 사용 불가 수량(`not_normal_quantity`): 고장 또는 수리 중인 수량\n"
             "- 가용재고(`available_quantity`): 기준일에 쓸 수 있는 수량. 정상 상태이고 배정되지 않았으며 "
             "기준일에 걸린 예약이 없는 장비의 수")
    _replace(folder / "stock-check" / "SKILL.md",
             "- 예약 수량(`reserved_quantity`): 진행 중인 예약이 걸린 수량",
             "- 예약 수량(`reserved_quantity`): 기준일에 예약이 걸려 있는 수량")
    _replace(folder / "asset-assignment" / "SKILL.md",
             "- 고장(BROKEN) 또는 수리 중(REPAIR)인 장비는 배정하지 않는다. `find_assignable.py`가 걸러 준다. (정책 R008)",
             "- 고장(BROKEN) 또는 수리 중(REPAIR)인 장비와 기준일에 예약이 걸린 장비는 배정하지 않는다. "
             "`find_assignable.py`가 걸러 준다. (정책 R002, R008)\n"
             "- 장비를 쓰기 시작할 날짜가 정해져 있으면 `find_assignable.py`에 `--date`로 준다.")


VARIANTS["shared-stock"] = shared_stock


# --- limit200: 승인 한도를 200만 원으로 올린다 (v5.0의 정책 변경 실험) -------------------

def limit200(folder: Path) -> None:
    """공통 함수를 쓰는 묶음(shared-stock)에서 승인 한도가 적힌 다섯 줄을 고친다."""
    shared_stock(folder)
    script = folder / "approver-selection" / "scripts" / "select_approver.py"
    _replace(script, "TEAM_LEAD_LIMIT = 1_000_000", "TEAM_LEAD_LIMIT = 2_000_000")
    _replace(script, '"100만 원 미만 구매는 팀장이 승인한다."', '"200만 원 미만 구매는 팀장이 승인한다."')
    _replace(script, '"100만 원 이상 구매는 본부장이 승인한다."', '"200만 원 이상 구매는 본부장이 승인한다."')
    guide = folder / "approver-selection" / "SKILL.md"
    _replace(guide, "- 100만 원 미만:", "- 200만 원 미만:")
    _replace(guide, "- 100만 원 이상:", "- 200만 원 이상:")


VARIANTS["limit200"] = limit200
