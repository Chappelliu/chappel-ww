"""上游 v3.8.26 回归对比（Task 11）。

跑两遍上游自带的 tests：
  (a) 纯上游：不装 finder
  (b) 启用合并版：装 finder，COCO_MERGE_FORCE_VERSION=v3.8.26

每个测试模块单独起一个子进程（cwd=ref/upstream-v3.8.26），各自设超时（默认 300 秒），
用自定义 TestResult 把每条测试的 id 和结果写成 JSON，不解析文本输出。

判定：退出码 0 表示 (b) 的失败集合（fail/error/timeout）是 (a) 失败集合的子集。

用法（仓库根）：
  "$PY" -X utf8 tools/run_upstream_tests.py [--only 模块名...] [--timeout 300]
  "$PY" -X utf8 tools/run_upstream_tests.py --child --pass b --module TestCombatCheck --out x.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUNTIME = REPO / "runtime"
UPSTREAM = REPO / "ref" / "upstream-v3.8.26"
WORKING = Path(r"H:\ok-ww\data\apps\ok-ww\working")
VERSION = "v3.8.26"
TARGET_RELS = {
    "src.char.CharFactory": "src/char/CharFactory.py",
    "src.char.BaseChar": "src/char/BaseChar.py",
    "src.task.BaseCombatTask": "src/task/BaseCombatTask.py",
    "src.combat.CombatCheck": "src/combat/CombatCheck.py",
    "src.task.AutoCombatTask": "src/task/AutoCombatTask.py",
}


# ---------------------------------------------------------------------------
# 子进程：跑一个模块


class JsonResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records: dict[str, str] = {}

    def _set(self, test, outcome):
        self.records[test.id()] = outcome

    def addSuccess(self, test):
        super().addSuccess(test)
        self._set(test, "pass")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._set(test, "fail")

    def addError(self, test, err):
        super().addError(test, err)
        self._set(test, "error")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._set(test, "skip")

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._set(test, "pass")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._set(test, "fail")


def verify_merged_modules() -> str:
    """(b) 里确认 5 个目标模块确实来自 COCO_MERGE_FORCE_VERSION 指向的 merged，
    避免「没换成合并版」也算通过。"""
    import importlib

    from coco_merge import paths

    merged = paths.force_version_dir() / "merged"
    problems = []
    for fullname, rel in TARGET_RELS.items():
        module = importlib.import_module(fullname)
        file = Path(getattr(module, "__file__", "") or "")
        want = (merged / rel).resolve()
        if file.resolve() != want:
            problems.append(f"{fullname}: {file} != {want}")
    return "\n".join(problems)


def child_main(args) -> int:
    sys.dont_write_bytecode = True
    os.chdir(UPSTREAM)
    # 顺序：runtime、上游 checkout、working（ok 框架只在 working 里有；src 优先用上游 checkout）
    for path in (str(WORKING), str(UPSTREAM), str(RUNTIME)):
        if path not in sys.path:
            sys.path.insert(0, path)

    if args.pass_ == "b":
        from coco_merge import hook

        hook.install()
        problems = verify_merged_modules()
        if problems:
            Path(args.out).write_text(
                json.dumps({"module": args.module, "tests": {}, "error": problems}, ensure_ascii=False),
                encoding="utf-8",
            )
            print(f"合并版校验失败：\n{problems}")
            return 3

    loader = unittest.TestLoader()
    try:
        module_path = UPSTREAM / "tests" / f"{args.module}.py"
        if not module_path.is_file():
            raise ImportError(f"找不到 {module_path}")
        spec = importlib.util.spec_from_file_location(args.module, module_path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[args.module] = module
        spec.loader.exec_module(module)
        suite = loader.loadTestsFromModule(module)
    except BaseException as e:
        Path(args.out).write_text(
            json.dumps(
                {"module": args.module, "tests": {f"{args.module}.import": "error"}, "error": repr(e)},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"导入 {args.module} 失败：{e!r}")
        return 2

    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2, resultclass=JsonResult)
    result = runner.run(suite)
    Path(args.out).write_text(
        json.dumps({"module": args.module, "tests": result.records}, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0 if result.wasSuccessful() else 1


# ---------------------------------------------------------------------------
# 父进程


def make_temp_root(base: Path) -> Path:
    root = base / "coco-merge-root"
    root.mkdir(parents=True, exist_ok=True)
    for name in ("versions", "overlay"):
        src = REPO / name
        if src.is_dir():
            shutil.copytree(src, root / name, dirs_exist_ok=True)
    return root


def list_modules() -> list[str]:
    return sorted(p.stem for p in UPSTREAM.joinpath("tests").glob("*.py") if p.name != "__init__.py")


def resolve_only(tokens: list[str] | None) -> list[str] | None:
    """--only 可以写模块名（TestCombatCheck）或类名（TestAutoCombatTask）。"""
    if not tokens:
        return None
    files = {p.stem: p for p in UPSTREAM.joinpath("tests").glob("*.py")}
    chosen = set()
    for token in tokens:
        if token in files:
            chosen.add(token)
            continue
        for stem, path in files.items():
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            if f"class {token}(" in text or f"class {token} (" in text:
                chosen.add(stem)
    return sorted(chosen)


def run_one(module: str, pass_: str, root: Path, log_dir: Path, timeout: int) -> dict:
    out = log_dir / f"{module}.{pass_}.json"
    log = log_dir / f"{module}.{pass_}.log"
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["QT_QPA_PLATFORM"] = "offscreen"
    env.pop("COCO_MERGE_FORCE_VERSION", None)
    env.pop("COCO_MERGE_WORKING", None)
    if pass_ == "b":
        env["COCO_MERGE_ROOT"] = str(root)
        env["COCO_MERGE_WORKING"] = str(UPSTREAM)
        env["COCO_MERGE_FORCE_VERSION"] = VERSION
        env["PYTHONPATH"] = os.pathsep.join([str(RUNTIME), str(UPSTREAM), str(WORKING)])
    else:
        env["PYTHONPATH"] = os.pathsep.join([str(UPSTREAM), str(WORKING)])

    cmd = [
        sys.executable, "-X", "utf8",
        str(Path(__file__).resolve()),
        "--child", "--pass", pass_, "--module", module, "--out", str(out),
    ]
    started = time.time()
    with open(log, "wb") as handle:
        try:
            proc = subprocess.run(
                cmd, cwd=str(UPSTREAM), env=env, stdout=handle, stderr=subprocess.STDOUT,
                timeout=timeout,
            )
            code = proc.returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            code = None
            timed_out = True
    elapsed = round(time.time() - started, 1)

    if timed_out:
        return {"module": module, "pass": pass_, "tests": {module: "timeout"},
                "elapsed": elapsed, "log": str(log)}
    if out.is_file():
        data = json.loads(out.read_text(encoding="utf-8"))
        data["pass"] = pass_
        data["elapsed"] = elapsed
        data["log"] = str(log)
        data["exit"] = code
        return data
    return {"module": module, "pass": pass_, "tests": {module: "error"},
            "elapsed": elapsed, "log": str(log), "exit": code}


def summarize(results: list[dict]) -> dict:
    counts = {"pass": 0, "fail": 0, "error": 0, "skip": 0, "timeout": 0}
    outcomes: dict[str, str] = {}
    for entry in results:
        for test_id, outcome in entry.get("tests", {}).items():
            outcomes[test_id] = outcome
            counts[outcome] = counts.get(outcome, 0) + 1
    return {"counts": counts, "outcomes": outcomes}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=None, help="只跑这些模块")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--pass", dest="pass_", choices=["a", "b"])
    parser.add_argument("--module")
    parser.add_argument("--out")
    parser.add_argument("--results", help="把汇总 JSON 写到这里")
    parser.add_argument("--log-dir", help="子进程日志目录")
    args = parser.parse_args(argv)

    if args.child:
        return child_main(args)

    modules = resolve_only(args.only) or list_modules()
    tmp = Path(tempfile.mkdtemp(prefix="coco-merge-upstream-"))
    root = make_temp_root(tmp)
    log_dir = Path(args.log_dir) if args.log_dir else (tmp / "logs")
    log_dir.mkdir(parents=True, exist_ok=True)

    print(f"临时根：{root}")
    print(f"日志目录：{log_dir}")
    print(f"模块数：{len(modules)}，超时：{args.timeout}s/模块")

    results = {"a": [], "b": []}
    for pass_ in ("a", "b"):
        print(f"\n===== 第 ({pass_}) 遍 =====")
        for index, module in enumerate(modules, 1):
            entry = run_one(module, pass_, root, log_dir, args.timeout)
            results[pass_].append(entry)
            outcomes = entry.get("tests", {})
            bad = {k: v for k, v in outcomes.items() if v in ("fail", "error", "timeout")}
            status = "ok" if not bad else f"{len(bad)} 个失败"
            print(f"[{pass_}] {index}/{len(modules)} {module}: {status} ({entry.get('elapsed')}s)")

    summary = {pass_: summarize(results[pass_]) for pass_ in ("a", "b")}
    a_fail = {k for k, v in summary["a"]["outcomes"].items() if v in ("fail", "error", "timeout")}
    b_fail = {k for k, v in summary["b"]["outcomes"].items() if v in ("fail", "error", "timeout")}
    only_b = sorted(b_fail - a_fail)
    only_a_pass = sorted(
        k for k in summary["b"]["outcomes"]
        if summary["b"]["outcomes"][k] == "pass" and summary["a"]["outcomes"].get(k) != "pass"
    )

    report = {
        "modules": modules,
        "timeout": args.timeout,
        "summary": summary,
        "a_failures": sorted(a_fail),
        "b_failures": sorted(b_fail),
        "only_b_failures": only_b,
        "only_b_passes": only_a_pass,
        "logs": str(log_dir),
        "results": results,
    }
    out_path = Path(args.results) if args.results else (tmp / "results.json")
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n===== 汇总 =====")
    for pass_ in ("a", "b"):
        counts = summary[pass_]["counts"]
        print(f"({pass_}) 通过 {counts['pass']} 失败 {counts['fail']} 错误 {counts['error']} "
              f"跳过 {counts['skip']} 超时 {counts['timeout']}")
    print(f"只在 (b) 失败：{len(only_b)}")
    for test_id in only_b:
        print(f"  - {test_id}")
    print(f"只在 (b) 通过：{len(only_a_pass)}")
    for test_id in only_a_pass:
        print(f"  - {test_id}")
    print(f"结果文件：{out_path}")
    return 0 if not only_b else 1


if __name__ == "__main__":
    sys.exit(main())