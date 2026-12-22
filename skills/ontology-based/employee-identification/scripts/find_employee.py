"""이름 또는 부서로 직원을 찾는다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="")
    parser.add_argument("--department", default="", help="부서 이름")
    parser.add_argument("--upcoming", action="store_true", help="입사 예정자만")
    args = parser.parse_args()

    if args.department:
        departments = api.find_departments(args.department)
        if len(departments) != 1:
            return {"count": 0, "employees": [], "note": f"부서를 하나로 정할 수 없습니다: {args.department}"}
        department = departments[0]
        members = api.list_department_members(department["department_id"], include_upcoming=True)
        employees = []
        for member in members:
            if args.name and args.name not in member["name"]:
                continue
            if args.upcoming and member["status"] != "PREHIRE":
                continue
            employees.append({
                "employee_id": member["employee_id"], "name": member["name"], "title": member["title"],
                "status": member["status"], "hire_date": member["hire_date"],
                "departments": [{"department_id": department["department_id"],
                                 "name": department["name"], "start_date": member["start_date"]}],
            })
        return {"count": len(employees), "employees": employees}

    employees = []
    for employee in api.find_employees(args.name):
        employees.append({key: employee[key] for key in
                          ("employee_id", "name", "title", "status", "hire_date",
                           "termination_date", "departments")})
    return {"count": len(employees), "employees": employees}


if __name__ == "__main__":
    run(main)
