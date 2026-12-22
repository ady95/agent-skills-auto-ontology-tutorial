---
name: approver-selection
description: 구매 금액과 요청자의 부서로 구매 요청의 승인권자를 결정한다. 구매 요청을 올리기 전, 또는 "누가 승인하나"를 묻는 요청에 사용한다.
metadata:
  author: ontocorp-finance
  version: "1.0"
---

# 승인권자 결정

## 절차

1. 요청자의 직원 ID와 구매 금액으로 승인권자를 조회한다.

   ```
   scripts/select_approver.py --requester-id E008 --amount 2100000
   ```

2. 결과의 `approver_id`를 구매 요청의 승인권자로 사용한다. `rule`과 `reason`을 함께 보고한다.

3. `needs_review`가 `true`이면 승인권자를 정하지 못한 것이다. 임의로 정하지 말고 총무팀에 확인을 요청한다.

## 기준

- 100만 원 미만: 요청자가 속한 팀의 팀장 (정책 R003)
- 100만 원 이상: 요청자가 속한 본부의 본부장 (정책 R004)
- 승인권자가 요청자 본인이면 한 단계 위 부서장에게 올린다.

승인권자는 스크립트의 결과를 따른다. 직접 추론해서 정하지 않는다.
