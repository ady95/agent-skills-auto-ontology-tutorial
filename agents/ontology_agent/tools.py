"""온톨로지를 읽는 도구 (v4.0). 모두 읽기 전용이다.

    retrieve  질문에 맞는 정의를 온톨로지에서 찾는다. (객체, 관계와 조인 조건, 상태값, 지표의 계산식)
    run_sql   업무 DB에 SELECT를 실행한다. 쓰기와 개인 정보 컬럼 읽기는 거절한다.

데이터를 바꾸는 일은 이 도구로 할 수 없다. 업무 API를 거치는 Skill만 할 수 있다.
"""

import sqlite3

import yaml

from business_system import db
from ontology import paths, schema, store

MAX_ROWS = 50


def retrieve(query: str) -> dict:
    """찾은 정의마다 SQL을 쓰는 데 필요한 내용을 붙여 돌려준다."""
    data = store.ontology()
    results = []
    for hit in store.search(query, limit=6):
        item = {"kind": hit["kind"], "id": hit["id"], "name": hit["name"]}
        if hit["kind"] == "object":
            described = store.describe(hit["id"])
            item.update(description=described["description"], table=described["table"],
                        columns={name: prop["column"] + (f" ({prop['description']})" if prop.get("description") else "")
                                 for name, prop in described["properties"].items()},
                        links=sorted(set(described["links_out"]) | set(described["links_in"])),
                        metrics=described["metrics"])
        elif hit["kind"] == "property":
            object_id, prop_name = hit["id"].split(".")
            prop = data.object_types[object_id].properties[prop_name]
            item.update(column=hit["where"], description=prop.description, boundary=prop.boundary)
        elif hit["kind"] == "state":
            item.update(column=hit["where"], values=hit["values"])
        elif hit["kind"] == "link":
            link = data.link_types[hit["id"]]
            item.update(description=link.description, cardinality=link.cardinality, basis=link.basis,
                        join=store.join_condition(hit["id"]))
            item["from"], item["to"] = link.source, link.target
            if link.temporal:
                item["valid_when"] = (f"{link.temporal.start} <= 기준일 AND ({link.temporal.end} IS NULL OR "
                                      f"{link.temporal.end} >= 기준일)")
        elif hit["kind"] == "metric":
            metric = data.metrics[hit["id"]]
            item.update(description=metric.description)
            if metric.definition_file:
                definition = yaml.safe_load((paths.ontology_dir() / metric.definition_file).read_text(encoding="utf-8"))
                item.update(definition=definition["definition"], sql=definition["sql"],
                            inputs=definition["inputs"], assumptions=definition["assumptions"],
                            certification=definition["certification"]["status"])
            else:
                item.update(sql=metric.sql, certification="certified" if metric.certified else "draft")
        elif hit["kind"] == "constraint":
            item.update(sql=data.constraints[hit["id"]].sql)
        elif hit["kind"] == "action":
            action = data.action_types[hit["id"]]
            item.update(description=action.description, permission=data.permissions[action.permission].description,
                        preconditions=[p.message for p in action.preconditions])
        results.append(item)
    return {"query": query, "count": len(results), "results": results}


def personal_columns() -> set[tuple[str, str]]:
    """온톨로지에 개인 정보로 표시된 컬럼."""
    return {(item.table, prop.column) for item in store.ontology().object_types.values()
            for prop in item.properties.values() if prop.personal}


def run_sql(sql: str) -> dict:
    """읽기 전용으로 SQL을 실행한다. 허용 여부는 SQLite가 문장을 준비할 때 알려 주는 동작으로 판단한다."""
    blocked = personal_columns()
    denied: list[str] = []

    def authorizer(action, arg1, arg2, *_):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if (arg1, arg2) in blocked:
                denied.append(f"개인 정보 컬럼 {arg1}.{arg2}")
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        denied.append("읽기가 아닌 동작")
        return sqlite3.SQLITE_DENY

    conn = db.connect()
    try:
        conn.set_authorizer(authorizer)
        try:
            cursor = conn.execute(sql)
            columns = [column[0] for column in cursor.description or []]
            rows = [dict(zip(columns, row)) for row in cursor.fetchmany(MAX_ROWS + 1)]
        except sqlite3.Error as error:
            if denied:
                return {"ok": False, "error": {"code": "FORBIDDEN", "message": f"허용되지 않습니다: {denied[0]}"}}
            return {"ok": False, "error": {"code": "SQL_ERROR", "message": str(error)}}
    finally:
        conn.set_authorizer(None)
        conn.close()
    return {"ok": True, "row_count": min(len(rows), MAX_ROWS), "truncated": len(rows) > MAX_ROWS,
            "rows": rows[:MAX_ROWS], "today": db.today()}


def table_listing() -> str:
    """온톨로지 없이 비교할 때 쓰는 자료. 테이블과 컬럼의 이름만 준다."""
    conn = db.connect()
    try:
        names = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return "\n".join(f"- {name}({', '.join(row[1] for row in conn.execute(f'PRAGMA table_info({name})'))})"
                         for name in names)
    finally:
        conn.close()


def object_listing() -> str:
    data = store.ontology()
    objects = ", ".join(f"{item.name}({name})" for name, item in data.object_types.items())
    metrics = ", ".join(f"{item.name}({name})" for name, item in data.metrics.items())
    return f"온톨로지의 객체: {objects}\n온톨로지의 지표: {metrics}"
