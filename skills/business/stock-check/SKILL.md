---
name: stock-check
description: 제품의 창고 재고와 가용재고를 조회한다. "재고가 몇 대인가", "몇 대 남았나", "쓸 수 있는 장비가 있나"처럼 수량을 묻는 요청에 사용한다.
metadata:
  author: ontocorp-general-affairs
  version: "1.0"
---

# 재고 조회

## 절차

1. 제품 이름으로 재고를 조회한다.

   ```
   scripts/check_stock.py --product 노트북
   ```

2. 제품이 여러 개 나오면 요청에 맞는 제품을 고른다. 요청이 "노트북"처럼 넓으면 표준형을 기본으로 보고, 다른 제품도 있다는 점을 알린다.

3. 재고를 물으면 `available_quantity`(가용재고)로 답한다. 창고 수량과 예약 수량도 함께 알려 준다.

## 용어

- 창고 수량(`quantity_on_hand`): 창고에 보관 중인 수량
- 예약 수량(`reserved_quantity`): 진행 중인 예약이 걸린 수량
- 가용재고(`available_quantity`): 창고 수량에서 예약 수량을 뺀 수량
