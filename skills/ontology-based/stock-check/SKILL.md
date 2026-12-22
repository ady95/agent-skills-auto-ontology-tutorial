---
name: stock-check
description: 제품의 창고 수량과 가용재고를 조회한다. "재고가 몇 대인가", "몇 대 남았나", "쓸 수 있는 장비가 있나"처럼 수량을 묻는 요청에 사용한다.
metadata:
  author: ontocorp-general-affairs
  version: "2.0"
  ontology: purchase-asset@1.1
  ontology-refs: Product StockRecord available_stock
---

# 재고 조회

## 절차

1. 제품 이름으로 재고를 조회한다. 특정 날짜를 기준으로 물으면 `--date`에 그 날짜를 준다. 생략하면 오늘 기준이다.

   ```
   scripts/check_stock.py --product 노트북
   scripts/check_stock.py --product 노트북 --date 2027-03-16
   ```

2. 제품이 여러 개 나오면 요청에 맞는 제품을 고른다. 요청이 "노트북"처럼 넓으면 표준형을 기본으로 보고, 다른 제품도 있다는 점을 알린다.

3. 재고를 물으면 `available_stock`(가용재고)로 답한다. `warehouse_quantity`(창고 수량)는 고장 난 장비와 예약된 장비를 포함한 수량이므로 재고로 답하지 않는다.

용어의 정의는 온톨로지에 있다. 가용재고의 뜻을 설명해야 하면 `available_stock`의 정의를 따른다.
