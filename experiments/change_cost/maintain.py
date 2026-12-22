"""변경 메모를 받아 구현을 고치는 유지보수 에이전트 (v6.0).

네 구현에 같은 모델, 같은 메모, 같은 지시를 준다. 다른 것은 고칠 수 있는 파일과, 자동설계 결합형에만 주는 도구 두 개다.
사람이 고치는 시간을 재는 실험이 아니다. 구현의 구조가 변경에 얼마나 많은 수정을 요구하는지 보는 대리 지표다.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from experiments.change_cost import implementations

HERE = Path(__file__).resolve().parent
MAX_STEPS = 80
INSTRUCTION = """당신은 온토상사 업무 에이전트의 유지보수 담당자입니다.
변경 메모를 읽고, 업무 에이전트가 바뀐 내용대로 처리하도록 저장소의 파일을 고칩니다.

- 필요한 파일을 읽고 이 저장소의 구조와 관례에 맞게 고칩니다. 메모와 관계없는 것은 바꾸지 않습니다.
- 바뀐 내용이 여러 곳에 적혀 있으면 모두 맞춥니다. 지침과 코드가 어긋나지 않게 합니다.
- 고친 뒤 run으로 실행해 확인합니다. run은 실행할 때마다 새 업무 DB를 만들며, 메모에 나온 제품도 들어 있습니다.
- 에이전트가 업무를 처리할 때 이 메모는 보이지 않습니다. 필요한 정보는 모두 저장소에 넣어야 합니다.
- 끝나면 무엇을 왜 고쳤는지 짧게 보고합니다.

이 구현의 구조: {note}

고칠 수 있는 곳 (이 아래에 새 파일을 만들 수도 있습니다): {editable}
읽기만 할 수 있는 곳: {readable}
run으로 실행할 수 있는 것: 고칠 수 있는 곳의 .py 파일{modules}
{auto}"""
AUTO = """
영향 분석과 회귀 검사를 자동으로 해 주는 도구가 있습니다. 고치기 전에 impact로 정의가 쓰이는 곳을 확인하고, 고친 뒤 regression으로 의도하지 않은 변화가 없는지 확인합니다."""


def _tool(name: str, description: str, required: list[str], **properties) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": required}}}


TEXT = {"type": "string"}
TOOLS = [
    _tool("list_files", "읽을 수 있는 파일의 목록을 본다.", []),
    _tool("read_file", "파일을 읽는다.", ["path"], path=TEXT),
    _tool("edit_file", "파일에서 old와 똑같은 부분을 new로 바꾼다. old는 파일에 정확히 한 번 나와야 한다.",
          ["path", "old", "new"], path=TEXT, old=TEXT, new=TEXT),
    _tool("write_file", "새 파일을 만들거나 파일 전체를 바꾼다.", ["path", "content"], path=TEXT, content=TEXT),
    _tool("run", "파이썬으로 실행한다. target은 .py 파일 경로 또는 모듈 이름이다.", ["target", "arguments"], target=TEXT,
          arguments={"type": "array", "items": TEXT}, actor={**TEXT, "description": "실행자의 직원 ID. 생략하면 E012"}),
]
AUTO_TOOLS = [
    _tool("impact", "정의 하나(지표, 규칙 표, 행위, 매개변수의 이름)가 어디서 와서 어느 정의와 Skill에서 쓰이는지 보여 준다. "
                    "이름을 비우면 전체를 견준다.", [], definition=TEXT),
    _tool("regression", "변경 전 정의(1.1)와 지금 고친 정의를 상황 379개에서 비교해 달라진 답을 보여 준다.", []),
]


class Workspace:
    def __init__(self, folder: Path, setting: dict):
        self.folder, self.setting = folder, setting
        self.read, self.runs = set(), 0

    def _inside(self, path: str, roots: list[str]) -> Path | None:
        target = (self.folder / path).resolve()
        for root in roots:
            base = (self.folder / root).resolve()
            if target == base or base in target.parents:
                return target
        return None

    def list_files(self) -> dict:
        found = []
        for root in self.setting["editable"] + self.setting["readable"]:
            base = self.folder / root
            paths = [base] if base.is_file() else sorted(base.rglob("*"))
            found += [p.relative_to(self.folder).as_posix() for p in paths
                      if p.is_file() and p.suffix in {".py", ".md", ".yaml", ".sql"}]
        return {"ok": True, "files": sorted(set(found))}

    def read_file(self, path: str) -> dict:
        target = self._inside(path, self.setting["editable"] + self.setting["readable"])
        if target is None or not target.is_file():
            return {"ok": False, "error": f"읽을 수 없는 파일입니다: {path}"}
        self.read.add(target.relative_to(self.folder).as_posix())
        return {"ok": True, "content": target.read_text(encoding="utf-8")}

    def write_file(self, path: str, content: str) -> dict:
        target = self._inside(path, self.setting["editable"])
        if target is None:
            return {"ok": False, "error": f"고칠 수 없는 곳입니다: {path}"}
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
        return {"ok": True}

    def edit_file(self, path: str, old: str, new: str) -> dict:
        target = self._inside(path, self.setting["editable"])
        if target is None or not target.is_file():
            return {"ok": False, "error": f"고칠 수 없는 파일입니다: {path}"}
        text = target.read_text(encoding="utf-8")
        if text.count(old) != 1:
            return {"ok": False, "error": f"old가 {text.count(old)}번 나옵니다. 정확히 한 번 나와야 합니다."}
        return self.write_file(path, text.replace(old, new))

    def _python(self, arguments: list[str], actor: str = "E012") -> dict:
        self.runs += 1
        with tempfile.TemporaryDirectory() as temp:
            # LLM 접속 정보는 넘기지 않는다. 고친 스크립트가 쓸 일이 없다.
            env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI")}
            env.update(BUSINESS_DB=str(Path(temp) / "business.db"), BUSINESS_ACTOR_ID=actor, PYTHONIOENCODING="utf-8")
            subprocess.run([sys.executable, "-m", "experiments.change_cost.child", "--init"], cwd=self.folder, env=env,
                           check=True, capture_output=True)
            try:
                done = subprocess.run([sys.executable, *arguments], cwd=self.folder, env=env, capture_output=True,
                                      text=True, encoding="utf-8", timeout=60)
            except subprocess.TimeoutExpired:
                return {"ok": False, "error": "60초 안에 끝나지 않았습니다."}
        return {"ok": done.returncode == 0, "output": (done.stdout + done.stderr)[-6000:]}

    def run(self, target: str, arguments: list[str], actor: str = "E012") -> dict:
        arguments = [str(a) for a in arguments]
        if target in self.setting["modules"]:
            return self._python(["-m", target, *arguments], actor)
        path = self._inside(target, self.setting["editable"])
        if path is None or path.suffix != ".py" or not path.is_file():
            return {"ok": False, "error": f"실행할 수 없습니다: {target}"}
        return self._python([str(path), *arguments], actor)

    def impact(self, definition: str = "") -> dict:
        return self._python(["-m", "ontology.lineage", definition or "--all"])

    def regression(self) -> dict:
        release = self.folder / "ontology" / "releases" / "working"
        (release / "metrics").mkdir(parents=True, exist_ok=True)
        shutil.copy(self.folder / "ontology/domain.yaml", release / "domain.yaml")
        shutil.copy(self.folder / "policies/rules.yaml", release / "rules.yaml")
        shutil.copy(self.folder / "ontology/metrics/available_stock.yaml", release / "metrics/available_stock.yaml")
        try:
            return self._python(["-m", "ontology.regression", "1.1", "working"])
        finally:
            shutil.rmtree(release)


def maintain(name: str, change: str, number: int) -> dict:
    load_dotenv()
    setting = implementations.IMPLEMENTATIONS[name]
    folder = implementations.workspace(name, change, number)
    implementations.create(folder)
    space = Workspace(folder, setting)
    tools = TOOLS + (AUTO_TOOLS if setting.get("auto") else [])
    system = INSTRUCTION.format(
        note=setting["note"], editable=", ".join(setting["editable"]), readable=", ".join(setting["readable"]),
        modules=", 모듈 " + ", ".join(setting["modules"]) if setting["modules"] else "", auto=AUTO if setting.get("auto") else "")
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": (HERE / "changes" / f"{change}.md").read_text(encoding="utf-8")}]
    client = OpenAI(timeout=300)
    calls: dict[str, int] = {}
    tokens = output_tokens = llm_calls = 0
    started, report = time.perf_counter(), "(한도를 넘어 중단했습니다.)"
    for _ in range(MAX_STEPS):
        response = client.chat.completions.create(model=os.environ["OPENAI_MODEL"], messages=messages, tools=tools)
        tokens += response.usage.total_tokens
        output_tokens += response.usage.completion_tokens
        llm_calls += 1
        message = response.choices[0].message
        if not message.tool_calls:
            report = message.content or ""
            break
        messages.append(message)
        for call in message.tool_calls:
            calls[call.function.name] = calls.get(call.function.name, 0) + 1
            allowed = {tool["function"]["name"] for tool in tools}
            try:
                if call.function.name not in allowed:
                    raise ValueError(call.function.name)
                result = getattr(space, call.function.name)(**json.loads(call.function.arguments or "{}"))
            except (TypeError, ValueError, OSError) as error:
                result = {"ok": False, "error": f"{type(error).__name__}: {error}"}
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result, ensure_ascii=False)})
    return {"implementation": name, "change": change, "run": number, "tokens": tokens, "output_tokens": output_tokens,
            "llm_calls": llm_calls, "seconds": round(time.perf_counter() - started), "tool_calls": calls,
            "files_read": sorted(space.read), "changed": implementations.changed_files(folder, name), "report": report}
