---
name: asset-assignment
description: 창고에 있는 장비를 직원에게 배정한다. "노트북을 배정해 주세요", "장비를 준비해 주세요", "입사자에게 장비를 지급해 주세요" 같은 요청에 사용한다. 배정할 직원의 ID는 employee-identification Skill로 먼저 확정한다.
metadata:
  author: ontocorp-general-affairs
  version: "1.0"
---

# 자산 배정

자산 배정은 총무팀 담당자만 실행할 수 있다.

## 절차

제품 ID(P로 시작)를 모르면 stock-check Skill로 먼저 확인한다. 제품 ID를 추측하지 않는다.

1. 배정할 수 있는 장비를 필요한 수량만큼 조회한다.

   ```
   scripts/find_assignable.py --product-id P-LT-STD --count 2
   ```

   `assignable_quantity`는 배정 가능한 전체 수량이고, `candidates`는 그 가운데 이번에 배정할 장비다. `enough`가 `false`이면 수량이 모자란 것이다. 모자란 수량은 purchase-request Skill로 구매 요청한다.

2. `candidates`의 장비를 한 대씩 배정한다.

   ```
   scripts/assign.py --asset-id A-LT-001 --employee-id E015
   ```

3. 결과를 장비 ID와 직원별로 정리해 보고한다.

## 주의

- 고장(BROKEN) 또는 수리 중(REPAIR)인 장비는 배정하지 않는다. `find_assignable.py`가 걸러 준다. (정책 R008)
- 직원이 퇴사 예정자이면 `assign.py`가 `NEEDS_REVIEW`로 거절한다. 이때는 배정하지 말고 담당자 검토가 필요하다고 보고한다. (정책 R006)
- 배정 권한이 없으면 `FORBIDDEN`으로 거절된다. 총무팀에 요청하도록 안내한다.
