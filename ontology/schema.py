"""온톨로지 정의 파일의 형식과 참조를 검증한다.

두 단계로 확인한다.
  1. 형식: domain.yaml이 아래 모델에 맞는가. 서로 가리키는 이름이 모두 있는가. (load)
  2. 원천: 정의가 가리키는 테이블과 컬럼이 업무 DB에 실제로 있는가. (check_sources)

사용:
    python -m ontology.schema
"""

import sys
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ontology import paths

ONTOLOGY_DIR = Path(__file__).resolve().parent
DOMAIN_PATH = ONTOLOGY_DIR / "domain.yaml"   # 운영 중인 정의. 다른 버전은 paths.domain_path()가 정한다

Role = Literal["identifier", "attribute", "state", "time", "amount"]
Basis = Literal["declared_foreign_key", "value_inclusion", "junction_table"]
Cardinality = Literal["1", "0..1", "0..*", "1..*"]
PARAMETER_KINDS = {"date", "integer", "text"}


class Strict(BaseModel):
    """정의 파일에 모르는 항목이 있으면 오류로 본다. 오타를 조용히 넘기지 않기 위해서다."""
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class StateType(Strict):
    name: str
    column: str
    values: dict[str, str]


class Property(Strict):
    column: str
    role: Role
    description: str = ""
    unit: str | None = None
    state_type: str | None = None
    boundary: Literal["inclusive", "exclusive"] | None = None
    personal: bool = False

    @model_validator(mode="after")
    def state_needs_type(self):
        if (self.role == "state") != (self.state_type is not None):
            raise ValueError("role이 state인 속성에만 state_type을 적는다")
        return self


class ObjectType(Strict):
    name: str
    synonyms: list[str] = []
    description: str
    table: str
    key: str
    properties: dict[str, Property]
    sources: list[str] = []
    certified: bool = False

    @model_validator(mode="after")
    def key_is_property(self):
        if self.key not in self.properties or self.properties[self.key].role != "identifier":
            raise ValueError(f"key '{self.key}'는 identifier 역할의 속성이어야 한다")
        return self


class Via(Strict):
    table: str
    from_column: str
    to_column: str


class Temporal(Strict):
    start: str
    end: str
    end_boundary: Literal["inclusive", "exclusive"]


class LinkType(Strict):
    name: str
    source: str = Field(alias="from")
    target: str = Field(alias="to")
    column: str | None = None
    via: Via | None = None
    temporal: Temporal | None = None
    cardinality: Cardinality
    basis: Basis
    description: str = ""
    sources: list[str] = []
    certified: bool = False

    @model_validator(mode="after")
    def one_way_to_join(self):
        if (self.column is None) == (self.via is None):
            raise ValueError("column과 via 가운데 하나만 적는다")
        if self.temporal and not self.via:
            raise ValueError("temporal은 via와 함께 쓴다")
        return self


class Metric(Strict):
    name: str
    object: str
    description: str
    unit: str | None = None
    sql: str | None = None
    definition_file: str | None = None
    sources: list[str] = []
    certified: bool = False

    @model_validator(mode="after")
    def one_definition(self):
        if (self.sql is None) == (self.definition_file is None):
            raise ValueError("sql과 definition_file 가운데 하나만 적는다")
        return self


class Constraint(Strict):
    title: str
    objects: list[str]
    sql: str
    sources: list[str] = []
    certified: bool = False


class Parameter(Strict):
    type: str
    required: bool = True
    description: str = ""


class Precondition(Strict):
    id: str
    check: str
    rule: list[str]
    on_fail: Literal["block", "review"]
    message: str


class ActionType(Strict):
    name: str
    object: str
    description: str
    parameters: dict[str, Parameter]
    permission: str
    preconditions: list[Precondition]
    effect: str
    sources: list[str] = []
    certified: bool = False


class Permission(Strict):
    name: str
    description: str
    check: Literal["member_of_department", "actor_is_parameter"]
    department_id: str | None = None
    parameter: str | None = None


class Ontology(Strict):
    ontology: str
    version: str
    title: str
    state_types: dict[str, StateType]
    object_types: dict[str, ObjectType]
    link_types: dict[str, LinkType]
    metrics: dict[str, Metric]
    constraints: dict[str, Constraint]
    action_types: dict[str, ActionType]
    permissions: dict[str, Permission]

    @model_validator(mode="after")
    def references_resolve(self):
        """이름으로 서로를 가리키는 곳이 모두 실제 정의를 가리키는지 확인한다."""
        problems = []
        objects = self.object_types
        for name, item in objects.items():
            for prop_name, prop in item.properties.items():
                if prop.state_type and prop.state_type not in self.state_types:
                    problems.append(f"{name}.{prop_name}: 없는 상태 종류 {prop.state_type}")
        for name, link in self.link_types.items():
            for end in (link.source, link.target):
                if end not in objects:
                    problems.append(f"관계 {name}: 없는 객체 {end}")
            if link.column and link.source in objects and link.column.split(".")[0] != objects[link.source].table:
                problems.append(f"관계 {name}: column은 {link.source}의 테이블에 있어야 한다")
        for name, metric in self.metrics.items():
            if metric.object not in objects:
                problems.append(f"지표 {name}: 없는 객체 {metric.object}")
            if metric.definition_file and not (paths.ontology_dir() / metric.definition_file).is_file():
                problems.append(f"지표 {name}: 정의 파일이 없다 {metric.definition_file}")
        for name, constraint in self.constraints.items():
            for item in constraint.objects:
                if item not in objects:
                    problems.append(f"제약 {name}: 없는 객체 {item}")
        for name, action in self.action_types.items():
            if action.object not in objects:
                problems.append(f"행위 {name}: 없는 객체 {action.object}")
            if action.permission not in self.permissions:
                problems.append(f"행위 {name}: 없는 권한 {action.permission}")
            for param_name, param in action.parameters.items():
                if param.type not in objects and param.type not in PARAMETER_KINDS:
                    problems.append(f"행위 {name}.{param_name}: 없는 유형 {param.type}")
            ids = [p.id for p in action.preconditions]
            if len(ids) != len(set(ids)):
                problems.append(f"행위 {name}: 전제 조건 ID가 겹친다")
        for name, permission in self.permissions.items():
            needed = "department_id" if permission.check == "member_of_department" else "parameter"
            if getattr(permission, needed) is None:
                problems.append(f"권한 {name}: {needed}가 필요하다")
        if problems:
            raise ValueError("; ".join(problems))
        return self


def load(path: Path | None = None) -> Ontology:
    path = path or paths.domain_path()
    return Ontology.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def check_sources(ontology: Ontology, conn) -> list[str]:
    """정의가 가리키는 테이블, 컬럼, 상태값이 업무 DB와 맞는지 확인한다."""
    from auto_ontology import schema_analyzer

    schema = schema_analyzer.collect(conn)["tables"]
    allowed = schema_analyzer.allowed_values()
    columns = {table: {c["name"] for c in info["columns"]} for table, info in schema.items()}
    problems = []

    def has(table: str, column: str, where: str) -> None:
        if table not in columns:
            problems.append(f"{where}: 없는 테이블 {table}")
        elif column not in columns[table]:
            problems.append(f"{where}: 없는 컬럼 {table}.{column}")

    for name, item in ontology.object_types.items():
        has(item.table, item.properties[item.key].column, f"{name}.key")
        if item.table in schema and schema[item.table]["primary_key"] != [item.properties[item.key].column]:
            problems.append(f"{name}: key가 테이블의 기본 키와 다르다")
        for prop_name, prop in item.properties.items():
            has(item.table, prop.column, f"{name}.{prop_name}")
    for name, state in ontology.state_types.items():
        table, column = state.column.split(".")
        has(table, column, f"상태 {name}")
        if sorted(state.values) != sorted(allowed.get((table, column), [])):
            problems.append(f"상태 {name}: 값이 스키마의 허용 값과 다르다")
    for name, link in ontology.link_types.items():
        if link.column:
            table, column = link.column.split(".")
            has(table, column, f"관계 {name}")
            declared = any(fk["column"] == column and fk["table"] == ontology.object_types[link.target].table
                           for fk in schema.get(table, {}).get("foreign_keys", []))
            if (link.basis == "declared_foreign_key") != declared:
                problems.append(f"관계 {name}: basis가 스키마의 외래 키 선언과 맞지 않는다")
        else:
            for column in (link.via.from_column, link.via.to_column):
                has(link.via.table, column, f"관계 {name}")
            if link.temporal:
                for column in (link.temporal.start, link.temporal.end):
                    has(link.via.table, column, f"관계 {name}")
    return problems


def unmapped_columns(ontology: Ontology, conn) -> list[str]:
    """업무 DB에는 있는데 온톨로지의 어느 속성이나 관계도 가리키지 않는 컬럼."""
    from auto_ontology import schema_analyzer

    used = set()
    for item in ontology.object_types.values():
        used |= {f"{item.table}.{prop.column}" for prop in item.properties.values()}
    for link in ontology.link_types.values():
        if link.column:
            used.add(link.column)
        else:
            used |= {f"{link.via.table}.{c}" for c in (link.via.from_column, link.via.to_column)}
            if link.temporal:
                used |= {f"{link.via.table}.{c}" for c in (link.temporal.start, link.temporal.end)}
    every = [f"{table}.{c['name']}" for table, info in schema_analyzer.collect(conn)["tables"].items()
             for c in info["columns"]]
    return [name for name in every if name not in used]


def main() -> int:
    from business_system import db

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ontology = load()
    print(f"{ontology.title} {ontology.version}")
    print(f"  객체 {len(ontology.object_types)}, 상태 종류 {len(ontology.state_types)}, 관계 {len(ontology.link_types)}, "
          f"지표 {len(ontology.metrics)}, 제약 조건 {len(ontology.constraints)}, 행위 {len(ontology.action_types)}")
    properties = sum(len(item.properties) for item in ontology.object_types.values())
    print(f"  속성 {properties}개")
    conn = db.connect()
    problems = check_sources(ontology, conn)
    unmapped = unmapped_columns(ontology, conn)
    conn.close()
    print(f"형식 검사: 통과\n원천 검사: 문제 {len(problems)}건")
    for problem in problems:
        print(f"  {problem}")
    print(f"온톨로지가 가리키지 않는 컬럼 {len(unmapped)}개: {', '.join(unmapped) or '-'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
