"""온톨로지 정의와 업무 DB를 함께 조회한다.

정의에서 답하는 것        describe, search, join_path
업무 DB에서 답하는 것     get, instances, related, metric

객체와 관계의 이름으로 묻고, 테이블과 컬럼은 정의에서 찾는다.

사용:
    python -m ontology.store describe Asset
    python -m ontology.store search 재고
    python -m ontology.store related Employee E010 member_of
    python -m ontology.store path Reservation Product
    python -m ontology.store metric available_stock P-LT-STD --date 2027-03-16
"""

import argparse
import functools
import json
import sys
from collections import deque
from datetime import datetime, timedelta

import yaml

from business_system import db
from ontology import paths, schema


@functools.lru_cache(maxsize=1)
def ontology() -> schema.Ontology:
    return schema.load()


def describe(object_type: str) -> dict:
    """객체 하나의 정의와, 그 객체에서 나가고 들어오는 관계."""
    item = ontology().object_types[object_type]
    links = ontology().link_types
    return {
        "object_type": object_type, "name": item.name, "synonyms": item.synonyms, "description": item.description,
        "table": item.table, "key": item.key,
        "properties": {name: prop.model_dump(exclude_defaults=True) for name, prop in item.properties.items()},
        "links_out": {name: {"to": link.target, "name": link.name, "cardinality": link.cardinality}
                      for name, link in links.items() if link.source == object_type},
        "links_in": {name: {"from": link.source, "name": link.name} for name, link in links.items()
                     if link.target == object_type},
        "metrics": [name for name, metric in ontology().metrics.items() if metric.object == object_type],
        "actions": [name for name, action in ontology().action_types.items() if action.object == object_type],
        "certified": item.certified,
    }


def _entries() -> list[dict]:
    """검색 대상. 객체, 속성, 상태값, 관계, 지표, 행위, 제약 조건을 한 줄씩으로 편다."""
    data = ontology()
    rows = []
    for name, item in data.object_types.items():
        rows.append({"kind": "object", "id": name, "name": item.name,
                     "text": " ".join([item.name, *item.synonyms, item.description]),
                     "where": f"{item.table} (키 {item.properties[item.key].column})"})
        for prop_name, prop in item.properties.items():
            rows.append({"kind": "property", "id": f"{name}.{prop_name}", "name": prop_name,
                         "text": f"{item.name} {prop_name} {prop.description}", "where": f"{item.table}.{prop.column}"})
    for name, state in data.state_types.items():
        rows.append({"kind": "state", "id": name, "name": state.name,
                     "text": " ".join([state.name, *state.values.values(), *state.values]),
                     "where": state.column, "values": state.values})
    for name, link in data.link_types.items():
        rows.append({"kind": "link", "id": name, "name": link.name,
                     "text": " ".join([link.name, link.description, data.object_types[link.source].name,
                                       data.object_types[link.target].name]),
                     "where": link.column or link.via.table, "from": link.source, "to": link.target})
    for name, metric in data.metrics.items():
        rows.append({"kind": "metric", "id": name, "name": metric.name,
                     "text": f"{metric.name} {metric.description}", "where": metric.definition_file or "sql"})
    for name, action in data.action_types.items():
        rows.append({"kind": "action", "id": name, "name": action.name,
                     "text": f"{action.name} {action.description}", "where": action.effect})
    for name, constraint in data.constraints.items():
        rows.append({"kind": "constraint", "id": name, "name": constraint.title, "text": constraint.title,
                     "where": ", ".join(constraint.objects)})
    return rows


def search(query: str, limit: int = 8) -> list[dict]:
    """단어가 겹치는 정도로 정의를 찾는다. 임베딩을 쓰지 않는 단순한 검색이다."""
    words = [word for word in query.replace(",", " ").split() if word]
    scored = []
    for entry in _entries():
        text = entry["text"].lower()
        score = sum(3 if word.lower() in entry["name"].lower() else 1 for word in words if word.lower() in text)
        if score:
            scored.append((score, entry))
    scored.sort(key=lambda pair: -pair[0])
    return [{key: value for key, value in entry.items() if key != "text"} | {"score": score}
            for score, entry in scored[:limit]]


def _select(object_type: str) -> str:
    item = ontology().object_types[object_type]
    columns = ", ".join(f"{prop.column} AS {name}" for name, prop in item.properties.items())
    return f"SELECT {columns} FROM {item.table}"


def get(object_type: str, key: str, conn=None) -> dict | None:
    item = ontology().object_types[object_type]
    own = conn or db.connect()
    try:
        row = own.execute(f"{_select(object_type)} WHERE {item.properties[item.key].column} = ?", (key,)).fetchone()
        return dict(row) if row else None
    finally:
        if conn is None:
            own.close()


def instances(object_type: str, conn=None, **filters) -> list[dict]:
    """객체의 인스턴스를 속성 이름으로 걸러 조회한다."""
    item = ontology().object_types[object_type]
    unknown = [name for name in filters if name not in item.properties]
    if unknown:
        raise KeyError(f"{object_type}에 없는 속성: {', '.join(unknown)}")
    where = " AND ".join(f"{item.properties[name].column} = ?" for name in filters)
    own = conn or db.connect()
    try:
        sql = _select(object_type) + (f" WHERE {where}" if where else "") + f" ORDER BY {item.properties[item.key].column}"
        return [dict(row) for row in own.execute(sql, tuple(filters.values()))]
    finally:
        if conn is None:
            own.close()


def related(object_type: str, key: str, link_name: str, as_of: str | None = None, conn=None,
            reverse: bool = False) -> list[dict]:
    """관계를 따라가 반대쪽 객체를 조회한다. 방향은 객체 유형으로 정한다.

    기간이 있는 관계는 as_of 날짜에 유효한 것만 돌려준다. 생략하면 업무 시각의 오늘이다.
    reverse는 to 쪽에서 from 쪽으로 거슬러 갈 때 쓴다. 양쪽 객체가 다르면 자동으로 정해진다.
    """
    data = ontology()
    link = data.link_types[link_name]
    if object_type not in (link.source, link.target):
        raise KeyError(f"{link_name}은 {object_type}의 관계가 아니다")
    # 양쪽이 같은 객체인 관계(상위 부서)는 reverse로 방향을 정한다.
    forward = object_type == link.source and not reverse
    other = link.target if forward else link.source
    other_item, this_item = data.object_types[other], data.object_types[object_type]
    other_key, this_key = other_item.properties[other_item.key].column, this_item.properties[this_item.key].column
    params: list = [key]
    if link.via:
        mine, theirs = (link.via.from_column, link.via.to_column) if forward else (link.via.to_column, link.via.from_column)
        sql = (f"{_select(other)} WHERE {other_key} IN "
               f"(SELECT {theirs} FROM {link.via.table} WHERE {mine} = ?")
        if link.temporal:
            day = as_of or db.today()
            end = ">=" if link.temporal.end_boundary == "inclusive" else ">"
            sql += f" AND {link.temporal.start} <= ? AND ({link.temporal.end} IS NULL OR {link.temporal.end} {end} ?)"
            params += [day, day]
        sql += ")"
    else:
        column = link.column.split(".")[1]
        if forward:
            sql = (f"{_select(other)} WHERE {other_key} = "
                   f"(SELECT {column} FROM {this_item.table} WHERE {this_key} = ?)")
        else:
            sql = f"{_select(other)} WHERE {column} = ?"
    own = conn or db.connect()
    try:
        return [dict(row) for row in own.execute(sql + f" ORDER BY {other_key}", params)]
    finally:
        if conn is None:
            own.close()


def join_condition(link_name: str) -> str:
    """관계 하나를 SQL의 조인 조건으로 옮긴다."""
    data = ontology()
    link = data.link_types[link_name]
    a, b = data.object_types[link.source], data.object_types[link.target]
    if link.via:
        return (f"{a.table}.{a.properties[a.key].column} = {link.via.table}.{link.via.from_column} AND "
                f"{link.via.table}.{link.via.to_column} = {b.table}.{b.properties[b.key].column}")
    return f"{link.column} = {b.table}.{b.properties[b.key].column}"


def join_path(start: str, goal: str) -> list[dict]:
    """두 객체를 잇는 가장 짧은 관계의 길과, 각 단계의 조인 조건."""
    data = ontology()
    queue, seen = deque([(start, [])]), {start}
    while queue:
        current, path = queue.popleft()
        if current == goal:
            return path
        for name, link in data.link_types.items():
            for here, there in ((link.source, link.target), (link.target, link.source)):
                if here != current or there in seen:
                    continue
                seen.add(there)
                queue.append((there, path + [{"link": name, "from": here, "to": there, "join": join_condition(name),
                                              "temporal": bool(link.temporal), "basis": link.basis}]))
    return []


def metric(name: str, conn=None, **params) -> dict:
    """지표를 계산한다. 계산식은 정의 파일에서 읽는다."""
    item = ontology().metrics[name]
    own = conn or db.connect()
    try:
        if item.definition_file:
            definition = yaml.safe_load((paths.ontology_dir() / item.definition_file).read_text(encoding="utf-8"))
            day = datetime.fromisoformat(params.pop("date", None) or db.today())
            end_date = params.pop("end_date", None)   # 기간으로 물을 때의 종료일 (그날은 포함하지 않는다)
            end = datetime.fromisoformat(end_date) if end_date else day + timedelta(days=1)
            bound = {"requested_start": day.isoformat(), "requested_end": end.isoformat(), **params}
            rows = [row[0] for row in own.execute(definition["sql"], bound)]
            return {"metric": name, "name": item.name, "as_of": day.date().isoformat(), "value": len(rows),
                    "unit": definition["unit"], "ids": rows,
                    "certification": definition["certification"]["status"]}
        row = own.execute(item.sql, params).fetchone()
        return {"metric": name, "name": item.name, "value": row[0] if row else None, "unit": item.unit,
                "certification": "certified" if item.certified else "draft"}
    finally:
        if conn is None:
            own.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="온톨로지 조회")
    parser.add_argument("command", choices=["describe", "search", "get", "related", "path", "metric"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--date")
    options = parser.parse_args()
    a = options.args
    if options.command == "describe":
        result = describe(a[0]) if a else [
            {"object_type": name, "name": item.name, "table": item.table, "properties": len(item.properties)}
            for name, item in ontology().object_types.items()]
    elif options.command == "search":
        result = search(" ".join(a))
    elif options.command == "get":
        result = get(a[0], a[1])
    elif options.command == "related":
        result = related(a[0], a[1], a[2], as_of=options.date)
    elif options.command == "path":
        result = join_path(a[0], a[1])
    else:
        extra = {"date": options.date} if options.date else {}
        key = "product_id" if a[0] == "available_stock" else "department_id"
        if a[0] == "budget_remaining":
            extra = {"fiscal_year": int((options.date or db.today())[:4])}
        result = metric(a[0], **{key: a[1]}, **extra)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
