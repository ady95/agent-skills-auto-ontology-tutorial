"""제약 조건을 업무 DB에 대 본다.

domain.yaml의 constraints에 적힌 SQL은 조건을 어긴 행을 돌려준다. 결과가 비어 있으면 지켜진 것이다.

사용:
    python -m ontology.constraints
"""

import sys

from business_system import db
from ontology import store


def check(conn=None, only: list[str] | None = None) -> list[dict]:
    own = conn or db.connect()
    try:
        rows = []
        for name, constraint in store.ontology().constraints.items():
            if only and name not in only:
                continue
            params = {"today": db.today()} if ":today" in constraint.sql else {}
            violations = [row[0] for row in own.execute(constraint.sql, params)]
            rows.append({"id": name, "title": constraint.title, "objects": constraint.objects,
                         "violations": violations, "sources": constraint.sources})
        return rows
    finally:
        if conn is None:
            own.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rows = check()
    print(f"{'ID':<5}{'위반':<6}제약 조건")
    for row in rows:
        print(f"{row['id']:<5}{len(row['violations']):<8}{row['title']}")
        if row["violations"]:
            print(f"{'':<13}위반: {', '.join(str(v) for v in row['violations'])}")
    broken = [row for row in rows if row["violations"]]
    print(f"\n제약 조건 {len(rows)}개 가운데 지켜진 것 {len(rows) - len(broken)}개, 위반이 있는 것 {len(broken)}개")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
