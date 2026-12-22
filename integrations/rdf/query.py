"""가용재고를 SPARQL로 묻고 SQL 정의의 결과와 비교한다.

사용:
    python -m integrations.rdf.query
"""

import sys
from datetime import date, timedelta

from rdflib import XSD, Literal

from integrations.rdf.export import ONTO, data_graph, entity
from ontology import store

AVAILABLE_STOCK = """
PREFIX onto: <https://example.org/ontocorp/purchase-asset#>
SELECT ?id WHERE {
  ?asset onto:instance_of ?product ;
         onto:Asset_status "NORMAL" ;
         onto:Asset_asset_id ?id .
  FILTER NOT EXISTS { ?asset onto:held_by ?user }
  FILTER NOT EXISTS {
    ?r onto:reserves ?asset ; onto:Reservation_status "ACTIVE" ;
       onto:Reservation_start_at ?start ; onto:Reservation_end_at ?end .
    FILTER (?start < ?requested_end && ?end > ?requested_start)
  }
}
ORDER BY ?id
"""


def available_stock(graph, product_id: str, day: str) -> list[str]:
    start = date.fromisoformat(day)
    moment = lambda d: Literal(f"{d.isoformat()}T00:00:00", datatype=XSD.dateTime)
    rows = graph.query(AVAILABLE_STOCK, initBindings={
        "product": entity("Product", product_id),
        "requested_start": moment(start), "requested_end": moment(start + timedelta(days=1))})
    return [str(row.id) for row in rows]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    graph = data_graph()
    products = [row["product_id"] for row in store.instances("Product", tracking="ASSET")]
    same = total = 0
    for product_id in products:
        for day in ("2027-03-02", "2027-03-08", "2027-03-16"):
            by_sql = store.metric("available_stock", product_id=product_id, date=day)["ids"]
            by_sparql = available_stock(graph, product_id, day)
            total += 1
            same += by_sql == by_sparql
            print(f"{product_id:<10}{day}  SQL {len(by_sql)}대  SPARQL {len(by_sparql)}대  "
                  f"{'일치' if by_sql == by_sparql else '다름'}")
    print(f"장비 ID 목록이 같은 것 {same}/{total}")
    return 0 if same == total else 1


if __name__ == "__main__":
    sys.exit(main())
