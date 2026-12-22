---
name: budget-check
description: 부서의 연간 예산, 집행액, 잔액을 조회하고 구매 금액이 잔액 안에 들어오는지 확인한다. 예산을 묻는 요청과 구매 요청을 만들기 전 확인에 사용한다.
metadata:
  author: ontocorp-finance
  version: "1.0"
---

# 예산 확인

## 절차

1. 부서 ID로 예산을 조회한다. 구매 금액을 알면 함께 넘긴다.

   ```
   scripts/check_budget.py --department-id D110 --amount 2100000
   ```

2. `within_budget`가 `false`이면 예산 초과다. 구매 요청을 진행하지 말고, 별도 심의가 필요하다고 보고한다. (정책 R005)

3. 금액 없이 조회하면 잔액만 보고한다.

부서 ID를 모르면 먼저 employee-identification Skill로 요청자의 부서를 확인한다.
