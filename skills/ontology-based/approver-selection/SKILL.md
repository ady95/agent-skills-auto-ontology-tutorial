---
name: approver-selection
description: 구매 금액과 요청자의 부서로 구매 요청의 승인권자를 결정한다. "누가 승인하나"를 묻는 요청에 사용한다. 구매 요청을 올릴 때는 purchase-request Skill이 승인권자까지 정하므로 따로 쓰지 않아도 된다.
metadata:
  author: ontocorp-finance
  version: "2.0"
  ontology: purchase-asset@1.1
  ontology-refs: PurchaseRequest Department managed_by charged_to approver_level
---

# 승인권자 결정

## 절차

1. 요청자의 직원 ID와 구매 금액으로 승인권자를 조회한다.

   ```
   scripts/select_approver.py --requester-id E008 --amount 2100000
   ```

2. 결과의 `approver_id`와 `reason`을 보고한다.

3. `needs_review`가 `true`이면 승인권자를 정하지 못한 것이다. 임의로 정하지 말고 `reason`을 그대로 전한다. `department_options`가 함께 나오면 요청자가 여러 부서에 속한 것이다. 어느 부서의 비용으로 처리할지 요청에 적혀 있으면 그 부서를 `--department-id`로 주고 다시 실행한다. 적혀 있지 않으면 묻는다.

승인권자는 스크립트의 결과를 따른다. 직접 추론해서 정하지 않는다.
