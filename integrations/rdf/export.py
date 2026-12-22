"""온톨로지 정의와 업무 DB를 RDF로 옮긴다.

    ontology_graph()  domain.yaml의 객체와 관계 → OWL 클래스와 속성
    data_graph()      업무 DB의 행 → 개체. 개인 정보로 표시된 속성은 옮기지 않는다

사용:
    python -m integrations.rdf.export --out build/rdf
"""

import argparse
import sys
from pathlib import Path

from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef
from rdflib.namespace import SKOS

from business_system import db
from ontology import store

ONTO = Namespace("https://example.org/ontocorp/purchase-asset#")
DATA = Namespace("https://example.org/ontocorp/data/")

# 정의의 역할을 XSD 자료형으로 옮긴다. 시각은 컬럼 값의 길이로 날짜와 시각을 가른다.
RANGES = {"identifier": XSD.string, "attribute": XSD.string, "state": XSD.string, "amount": XSD.integer}


def prop_uri(object_type: str, name: str) -> URIRef:
    return ONTO[f"{object_type}_{name}"]


def entity(object_type: str, key) -> URIRef:
    return DATA[f"{object_type}/{key}"]


def time_literal(value) -> Literal:
    if isinstance(value, int):
        return Literal(value)
    return Literal(value, datatype=XSD.dateTime if "T" in value else XSD.date)


def new_graph() -> Graph:
    graph = Graph()
    for prefix, namespace in (("onto", ONTO), ("data", DATA), ("skos", SKOS), ("owl", OWL)):
        graph.bind(prefix, namespace)
    return graph


def ontology_graph() -> Graph:
    data = store.ontology()
    graph = new_graph()
    root = URIRef(str(ONTO).rstrip("#"))
    graph.add((root, RDF.type, OWL.Ontology))
    graph.add((root, OWL.versionInfo, Literal(data.version)))
    for name, item in data.object_types.items():
        graph.add((ONTO[name], RDF.type, OWL.Class))
        graph.add((ONTO[name], RDFS.label, Literal(item.name, lang="ko")))
        graph.add((ONTO[name], RDFS.comment, Literal(item.description, lang="ko")))
        for synonym in item.synonyms:
            graph.add((ONTO[name], SKOS.altLabel, Literal(synonym, lang="ko")))
        for prop_name, prop in item.properties.items():
            uri = prop_uri(name, prop_name)
            graph.add((uri, RDF.type, OWL.DatatypeProperty))
            graph.add((uri, RDFS.domain, ONTO[name]))
            if prop.role in RANGES:
                graph.add((uri, RDFS.range, RANGES[prop.role]))
    for name, link in data.link_types.items():
        if link.temporal:
            # RDF의 관계 하나에는 기간을 적을 자리가 없다. 관계를 개체로 바꾼다.
            graph.add((ONTO.Membership, RDF.type, OWL.Class))
            graph.add((ONTO.Membership, RDFS.label, Literal(link.name, lang="ko")))
            for part, target in (("member", link.source), ("department", link.target)):
                graph.add((ONTO[f"Membership_{part}"], RDF.type, OWL.ObjectProperty))
                graph.add((ONTO[f"Membership_{part}"], RDFS.domain, ONTO.Membership))
                graph.add((ONTO[f"Membership_{part}"], RDFS.range, ONTO[target]))
            for part in ("start", "end"):
                graph.add((ONTO[f"Membership_{part}"], RDF.type, OWL.DatatypeProperty))
            continue
        graph.add((ONTO[name], RDF.type, OWL.ObjectProperty))
        graph.add((ONTO[name], RDFS.label, Literal(link.name, lang="ko")))
        graph.add((ONTO[name], RDFS.domain, ONTO[link.source]))
        graph.add((ONTO[name], RDFS.range, ONTO[link.target]))
        if link.cardinality in ("1", "0..1"):
            graph.add((ONTO[name], RDF.type, OWL.FunctionalProperty))
    # 정의 파일에는 없고 OWL로 옮기며 더한 것: 상위 부서의 상위 부서를 따라가는 추론용 속성
    graph.add((ONTO.within, RDF.type, OWL.ObjectProperty))
    graph.add((ONTO.within, RDF.type, OWL.TransitiveProperty))
    graph.add((ONTO.part_of, RDFS.subPropertyOf, ONTO.within))
    return graph


def data_graph(conn=None) -> Graph:
    data = store.ontology()
    graph = new_graph()
    own = conn or db.connect()
    try:
        for name, item in data.object_types.items():
            key_column = item.properties[item.key].column
            links = {link_name: link for link_name, link in data.link_types.items()
                     if link.source == name and link.column}
            for row in own.execute(f"SELECT * FROM {item.table}"):
                subject = entity(name, row[key_column])
                graph.add((subject, RDF.type, ONTO[name]))
                for prop_name, prop in item.properties.items():
                    value = row[prop.column]
                    if value is None or prop.personal:
                        continue
                    literal = time_literal(value) if prop.role == "time" else Literal(value)
                    graph.add((subject, prop_uri(name, prop_name), literal))
                for link_name, link in links.items():
                    value = row[link.column.split(".")[1]]
                    if value is not None:
                        graph.add((subject, ONTO[link_name], entity(link.target, value)))
        for link in (link for link in data.link_types.values() if link.temporal):
            for row in own.execute(f"SELECT * FROM {link.via.table}"):
                employee, department = row[link.via.from_column], row[link.via.to_column]
                subject = DATA[f"Membership/{employee}-{department}-{row[link.temporal.start]}"]
                graph.add((subject, RDF.type, ONTO.Membership))
                graph.add((subject, ONTO.Membership_member, entity(link.source, employee)))
                graph.add((subject, ONTO.Membership_department, entity(link.target, department)))
                for part, column in (("start", link.temporal.start), ("end", link.temporal.end)):
                    if row[column] is not None:
                        graph.add((subject, ONTO[f"Membership_{part}"], time_literal(row[column])))
    finally:
        if conn is None:
            own.close()
    return graph


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="온톨로지와 업무 데이터를 Turtle로 내보낸다")
    parser.add_argument("--out", type=Path, default=Path("build/rdf"))
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    schema, data = ontology_graph(), data_graph()
    schema.serialize(out / "ontology.ttl", format="turtle", encoding="utf-8")
    data.serialize(out / "data.ttl", format="turtle", encoding="utf-8")
    count = lambda kind: len(set(schema.subjects(RDF.type, kind)))
    print(f"ontology.ttl  트리플 {len(schema)}개 (클래스 {count(OWL.Class)}, "
          f"객체 속성 {count(OWL.ObjectProperty)}, 자료 속성 {count(OWL.DatatypeProperty)})")
    print(f"data.ttl      트리플 {len(data)}개 (개체 {len(set(data.subjects(RDF.type, None)))}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
