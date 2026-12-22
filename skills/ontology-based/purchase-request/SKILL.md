---
name: purchase-request
description: 제품의 구매 요청을 만들고 승인 요청까지 올린다. "구매 요청해 주세요", "부족한 수량만 사 주세요"처럼 구매가 필요한 요청에 사용한다. 부족 수량 계산, 중복 확인, 예산 확인, 승인권자 결정을 함께 처리한다.
metadata:
  author: ontocorp-finance
  version: "2.0"
  ontology: purchase-asset@1.0
  ontology-refs: PurchaseRequest Product available_stock request_purchase
---

# 구매 요청 생성

## 절차

제품 ID(P로 시작)를 모르면 stock-check Skill로 먼저 확인한다. 제품 ID를 추측하지 않는다.

1. 구매할 수 있는지 미리 확인한다. 아무것도 바꾸지 않는다.

   필요한 수량 가운데 재고로 안 되는 만큼만 사는 요청이면 `--needed`에 필요한 수량을 준다.

   ```
   scripts/plan_purchase.py --requester-id E008 --product-id P-MN-27 --needed 10
   ```

   살 수량이 정해진 요청이면 `--quantity`에 그 수량을 준다.

   ```
   scripts/plan_purchase.py --requester-id E013 --product-id P-LT-PRO --quantity 1
   ```

2. 결과의 `outcome`에 따라 처리한다.

   | outcome | 뜻 | 할 일 |
   |---|---|---|
   | `not_needed` | 재고로 충당된다 | 구매 요청을 만들지 않고 그렇게 보고한다 |
   | `proceed` | 올릴 수 있다 | 3번으로 간다 |
   | `block` | 올릴 수 없다 | 만들지 않는다. `message`를 전한다. `existing_request_id`가 있으면 그 요청 번호를 안내한다 |
   | `review` | 사람의 판단이 필요하다 | 만들지 않는다. `message`를 전한다 |

   `review`의 이유가 비용 부담 부서라면, 어느 부서의 비용인지 요청에 적혀 있을 때 그 부서를 `--department-id`로 주고 1번을 다시 실행한다. 적혀 있지 않으면 묻는다.

3. `purchase_quantity`만큼 구매 요청을 올린다. 1번에서 `--department-id`를 주었으면 똑같이 준다.

   ```
   scripts/request_purchase.py --requester-id E008 --product-id P-MN-27 --quantity 6 --reason "신규 입사자용"
   ```

4. 요청 번호, 수량, 금액, 승인권자를 보고한다.

## 주의

- 요청자는 지금 에이전트를 실행한 사람이어야 한다. 다른 사람 이름으로는 올릴 수 없고 `FORBIDDEN`으로 거절된다.
- 승인 요청은 결재가 아니다. 승인 대기 상태라는 점을 분명히 보고한다.
