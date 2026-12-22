---
name: budget-check
description: 부서의 예산 잔액을 조회하고 구매 금액이 잔액 안에 들어오는지 확인한다. 예산을 묻는 요청에 사용한다. 구매 요청을 올릴 때는 purchase-request Skill이 예산까지 확인하므로 따로 쓰지 않아도 된다.
metadata:
  author: ontocorp-finance
  version: "2.0"
  ontology: purchase-asset@1.1
  ontology-refs: Budget Department budget_remaining
---

# 예산 확인

## 절차

1. 부서 ID로 예산 잔액을 조회한다. 구매 금액을 알면 함께 넘긴다.

   ```
   scripts/check_budget.py --department-id D110 --amount 2100000
   ```

2. `within_budget`가 `false`이면 진행할 수 없다. `message`를 그대로 전한다.

3. 금액 없이 조회하면 `budget_remaining`(예산 잔액)만 보고한다.

부서 ID를 모르면 먼저 employee-identification Skill로 요청자의 부서를 확인한다.
