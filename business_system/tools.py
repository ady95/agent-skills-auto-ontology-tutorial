"""업무 API를 LLM이 호출할 수 있는 도구(Tool)로 감싼다.

- TOOL_SCHEMAS: 모델에 전달할 도구 정의 (OpenAI Chat Completions 형식)
- call_tool(): 모델이 고른 도구를 실행하고 결과를 JSON 문자열로 돌려준다

변경 도구의 actor_id는 모델이 정하지 않는다. 에이전트를 실행한 사용자의 ID를
call_tool()이 직접 넣는다. 모델이 다른 사람의 권한을 빌려 쓰지 못하게 하기 위해서다.
"""

import inspect
import json

from business_system import api

READ_TOOLS = [
    api.find_employees,
    api.get_employee,
    api.get_department,
    api.list_products,
    api.get_inventory,
    api.list_assets,
    api.list_reservations,
    api.list_employee_assets,
    api.get_budget,
    api.get_purchase_request,
    api.list_purchase_requests,
]
WRITE_TOOLS = [
    api.create_purchase_request,
    api.submit_purchase_request,
    api.decide_purchase_request,
    api.assign_asset,
    api.return_asset,
]
_FUNCTIONS = {function.__name__: function for function in READ_TOOLS + WRITE_TOOLS}
_JSON_TYPES = {str: "string", int: "integer", bool: "boolean"}


def _json_type(annotation) -> str:
    for python_type, json_type in _JSON_TYPES.items():
        if annotation is python_type or python_type in getattr(annotation, "__args__", ()):
            return json_type
    return "string"


def _schema(function) -> dict:
    properties, required = {}, []
    for name, parameter in inspect.signature(function).parameters.items():
        if name == "actor_id":
            continue  # 실행자는 모델이 아니라 call_tool()이 채운다
        properties[name] = {"type": _json_type(parameter.annotation)}
        if parameter.default is inspect.Parameter.empty:
            required.append(name)
    return {
        "type": "function",
        "function": {
            "name": function.__name__,
            "description": inspect.getdoc(function).split("\n\n")[0],
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOL_SCHEMAS = [_schema(function) for function in READ_TOOLS + WRITE_TOOLS]
READ_TOOL_SCHEMAS = [_schema(function) for function in READ_TOOLS]


def call_tool(name: str, arguments: dict | str, actor_id: str) -> str:
    """도구를 실행한다. 성공과 실패 모두 JSON 문자열로 돌려준다."""
    if isinstance(arguments, str):
        arguments = json.loads(arguments or "{}")
    function = _FUNCTIONS.get(name)
    if function is None:
        return json.dumps({"ok": False, "error": {"code": "UNKNOWN_TOOL", "message": name}},
                          ensure_ascii=False)

    arguments = {key: value for key, value in arguments.items() if key != "actor_id"}
    if "actor_id" in inspect.signature(function).parameters:
        arguments["actor_id"] = actor_id
    try:
        result = function(**arguments)
    except api.BusinessError as error:
        return json.dumps({"ok": False, "error": {"code": error.code, "message": error.message}},
                          ensure_ascii=False)
    except TypeError as error:
        return json.dumps({"ok": False, "error": {"code": "INVALID", "message": str(error)}},
                          ensure_ascii=False)
    return json.dumps({"ok": True, "result": result}, ensure_ascii=False)
