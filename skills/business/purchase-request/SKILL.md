---
name: purchase-request
description: 재고가 부족한 제품의 구매 요청을 만들고 승인 요청까지 올린다. "구매 요청해 주세요", "부족한 수량만 사 주세요"처럼 구매가 필요한 요청에 사용한다. 승인권자는 approver-selection, 예산은 budget-check Skill로 먼저 확인한다.
metadata:
  author: ontocorp-finance
  version: "1.0"
---

# 구매 요청 생성

## 절차

제품 ID(P로 시작)를 모르면 stock-check Skill로 먼저 확인한다. 제품 ID를 추측하지 않는다.

1. 필요한 수량 가운데 몇 대를 사야 하는지 계산한다.

   ```
   scripts/calc_shortage.py --product-id P-MN-27 --needed 10
   ```

   `shortage_quantity`가 0이면 구매 요청을 만들지 않는다. 재고로 충당할 수 있다고 보고하고 끝낸다. (정책 R001)

2. `shortage_amount`로 승인권자를 정한다. approver-selection Skill을 사용한다.

3. 요청자 부서의 예산을 확인한다. budget-check Skill을 사용한다. 예산을 초과하면 요청을 만들지 않고 별도 심의가 필요하다고 보고한다. (정책 R005)

4. 구매 요청을 만들고 승인 요청을 올린다.

   ```
   scripts/create_request.py --requester-id E008 --product-id P-MN-27 --quantity 6 --approver-id E001 --reason "신규 입사자용"
   ```

5. 결과를 보고한다. `duplicate`가 `true`이면 같은 요청이 이미 진행 중이라는 뜻이다. 새로 만들지 않았다고 알리고 기존 요청 번호를 안내한다. (정책 R007)

## 주의

- 요청자는 지금 에이전트를 실행한 사람이어야 한다. 다른 사람 이름으로 승인 요청을 올릴 수 없다.
- 승인 요청은 결재가 아니다. 승인 대기 상태라는 점을 분명히 보고한다.
