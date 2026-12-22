---
name: asset-assignment
description: 창고에 있는 장비를 직원에게 배정하거나, 나중에 쓸 장비를 예약한다. "노트북을 배정해 주세요", "장비를 준비해 주세요", "입사자에게 장비를 지급해 주세요", "장비를 예약해 주세요" 같은 요청에 사용한다. 배정할 직원의 ID는 employee-identification Skill로 먼저 확정한다.
metadata:
  author: ontocorp-general-affairs
  version: "2.1"
  ontology: purchase-asset@1.1
  ontology-refs: Asset Employee Reservation available_stock assign_asset reserve_asset
---

# 자산 배정

## 절차

제품 ID(P로 시작)를 모르면 stock-check Skill로 먼저 확인한다. 제품 ID를 추측하지 않는다.

1. 배정할 수 있는 장비를 필요한 수량만큼 조회한다.

   ```
   scripts/find_assignable.py --product-id P-LT-STD --count 2
   ```

   `candidates`가 이번에 배정할 장비다. `enough`가 `false`이면 `shortage_quantity`만큼 모자란 것이다. 있는 만큼은 배정하고, 모자란 수량은 purchase-request Skill로 구매 요청한다.

2. `candidates`의 장비를 한 대씩 배정한다.

   ```
   scripts/assign.py --asset-id A-LT-001 --employee-id E015
   ```

3. 결과를 장비 ID와 직원별로 정리해 보고한다.

배정은 항상 오늘 기준으로 확인하고 오늘 내준다. 날짜를 받지 않는다.

## 예약

사용자가 예약을 요청했을 때만 쓴다. "배정", "지급", "준비"를 요청받았으면 위의 절차대로 배정한다. 입사 예정자라는 이유로 배정을 예약으로 바꾸지 않는다.

1. 그 기간 전체에 비어 있는 장비를 조회한다. 종료일은 포함하지 않는다.

   ```
   scripts/find_assignable.py --product-id P-LT-STD --count 1 --date 2027-03-16 --end-date 2027-03-30
   ```

2. `candidates`의 장비를 한 대씩 예약한다.

   ```
   scripts/reserve.py --asset-id A-LT-004 --employee-id E008 --start-date 2027-03-16 --end-date 2027-03-30
   ```

   예약은 장비를 잡아 둘 뿐 내주지 않는다. 종료일을 듣지 못했으면 사용자에게 묻는다.

## 거절되었을 때

`assign.py`와 `reserve.py`는 실행 전에 권한과 조건을 확인하고, 걸리면 실행하지 않는다. 오류의 `message`를 그대로 전한다.

- `PRECONDITION_FAILED`: 그 장비는 배정하거나 예약할 수 없다. 다른 장비를 `find_assignable.py`로 다시 찾는다.
- `NEEDS_REVIEW`: 배정하지 않는다. 담당자 검토가 필요하다고 보고한다.
- `FORBIDDEN`: 실행자에게 권한이 없다. 총무팀에 요청하도록 안내한다.
