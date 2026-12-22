---
name: offboarding-recovery
description: 퇴사하는 직원이 쓰던 장비를 회수하고, 퇴사하는 직원이 올려 둔 승인 대기 구매 요청을 찾는다. "퇴사자 장비를 회수해 주세요", "퇴사 예정자가 가진 장비를 알려 주세요", "퇴사 예정자가 올린 구매 요청이 남아 있나요" 같은 요청에 사용한다. 직원을 지정하지 않아도 퇴사 예정자 전체를 조회한다.
metadata:
  author: ontocorp-general-affairs
  version: "0.3"
  ontology: purchase-asset@1.1
  ontology-refs: Employee EmploymentStatus Asset Product PurchaseRequest RequestStatus held_by instance_of requested_by return_asset
---

# 퇴사자 장비 회수

회수는 장비 반납(`return_asset`)을 퇴사하는 직원에게 적용하는 일이다. 누가 대상이고 언제부터 회수하는지는 아직 후보이며 현업의 확인을 받지 않았다.

- 회수 대상자는 재직 상태가 퇴사 예정이거나 퇴사인 직원이다. (후보 K13)
- 퇴사일 7일 전부터 회수할 수 있다. 그 전에는 목록만 안내한다. (후보 K14)
- 회수 대상자가 올린 승인 대기 구매 요청이 있으면 함께 알린다. 요청을 취소하지는 않는다. (후보 K15)

## 절차

1. 회수 대상을 조회한다. 직원을 지정하지 않으면 회수 대상자 전체를 본다.

   ```
   scripts/list_targets.py --employee-id E013
   ```

2. `recoverable`이 `true`인 장비만 한 대씩 회수한다.

   ```
   scripts/recover.py --asset-id A-MN-007
   ```

   `recover.py`는 회수 대상자의 장비인지, 회수할 수 있는 날짜인지 확인한 뒤 반납 행위를 실행한다. `NOT_YET`이 나오면 회수하지 않고 `message`의 날짜를 전한다.

3. 회수한 장비, 아직 회수할 수 없는 장비와 회수할 수 있게 되는 날짜, 승인 대기 구매 요청을 나누어 보고한다.

회수한 장비를 다른 직원에게 내줄 수 있는지는 이 Skill이 답하지 않는다. 가용재고(`available_stock`)는 stock-check Skill로 확인한다.

`FORBIDDEN`이 나오면 실행자에게 권한이 없는 것이다. 총무팀에 요청하도록 안내한다.
