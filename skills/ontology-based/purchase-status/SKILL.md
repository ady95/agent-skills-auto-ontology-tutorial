---
name: purchase-status
description: 구매 요청의 진행 상태와 승인 이력을 조회한다. "지난번 요청 어떻게 됐나", "승인됐나"처럼 이미 올린 구매 요청을 묻는 요청에 사용한다.
metadata:
  author: ontocorp-general-affairs
  version: "2.0"
  ontology: purchase-asset@1.1
  ontology-refs: PurchaseRequest Approval RequestStatus
---

# 구매 상태 조회

## 절차

1. 요청 번호를 알면 번호로, 모르면 요청자의 직원 ID로 조회한다.

   ```
   scripts/purchase_status.py --request-id PR-2027-0002
   scripts/purchase_status.py --requester-id E013
   ```

2. 상태를 다음과 같이 풀어서 보고한다.

   | 상태 | 뜻 |
   |---|---|
   | DRAFT | 초안. 아직 승인 요청 전 |
   | PENDING | 승인 대기 |
   | APPROVED | 승인 완료. 입고 전 |
   | REJECTED | 반려 |
   | RECEIVED | 입고 완료 |

3. 승인 대기이면 승인권자가 누구인지 함께 알려 준다.

4. 제품과 사람은 ID가 아니라 이름(`product_name`, `approver_name`)으로 보고한다. ID는 괄호 안에 덧붙인다.
