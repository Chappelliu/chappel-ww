# coco-ww 战斗与工坊并入 ok-ww 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改动 ok-ww 更新清单内任何文件的前提下，用「运行时替换」把 coco-ww 的队伍代码/工坊、精确等待、按键记录、按 F 开战、换队检测接进本地 ok-ww v3.8.26，并在上游更新后启动时自动三方合并。

**Architecture:** `python\Lib\site-packages\coco_merge.pth` 引导 `H:\ok-ww\coco-merge\runtime\coco_merge` 安装一个 import finder。5 个战斗模块从 `versions\<版本>\merged\` 加载（全有或全无）；新增模块从 `overlay\` 加载；`config` 正常执行后追加登记项。上游改了这 5 个文件时用 `git merge-file` 自动合并，子进程校验通过才启用，否则按纯上游运行并在角色代码页提示。

**Tech Stack:** Python 3.12.10（ok-ww 自带）、PySide6（ok-ww 自带）、unittest、Git for Windows（`git merge-file`）。

**Spec:** `docs/superpowers/specs/2026-12-11-coco-ww-merge-design.md`（每个任务开始前先读 spec 里对应小节；计划里的「§x.y」都指 spec 的小节）

## Global Constraints

- 解释器：`PY=/h/ok-ww/data/apps/ok-ww/python/python.exe`（Git Bash 写法），所有 Python 命令都用 `"$PY" -X utf8`。没有 pytest，测试一律 `unittest`。
- 仓库根：`H:\ok-ww\coco-merge`（git，分支 `master`，`core.autocrlf=false`）。所有命令在仓库根执行，除非另有说明。
- 本地安装：`WORKING=/h/ok-ww/data/apps/ok-ww/working`，`APP_DIR=/h/ok-ww/data/apps/ok-ww`，清单 `APP_DIR/pyappify-package.json`。
- **禁止修改**清单里列出的任何文件（`working\` 和 `python\` 下已有的文件）。只有 Task 12 的真实安装步骤可以往 `working\configs\custom_teams\`、`working\assets\char_heads\`、`python\Lib\site-packages\coco_merge_boot.py`、`python\Lib\site-packages\coco_merge.pth` 写**新**文件。其他任务的测试不得在 `H:\ok-ww\data` 下写任何东西。
- 参考源码（Task 1 拉取到 `ref\`，不进 git）：coco-ww `https://github.com/wk321425/coco-ww` 提交 `25c80da`；上游 `https://github.com/ok-oldking/ok-wuthering-waves` tag `v3.8.0`、`v3.8.26`。
- `versions\**\base` 和 `versions\**\merged` 里的文件：CRLF 换行，UTF-8，BOM 跟 base 一致。`.gitattributes` 对 `versions/** overlay/** data/**` 设 `-text`。
- 环境变量（全部由 `runtime/coco_merge/paths.py` 读取）：`COCO_MERGE_ROOT`、`COCO_MERGE_WORKING`、`COCO_MERGE_APP_DIR`、`COCO_MERGE_FORCE_VERSION`、`COCO_MERGE_GIT`（值 `__none__` 表示当作没有 git）、`COCO_MERGE_VALIDATION_TESTS`（逗号分隔的测试模块名；空字符串表示不跑）、`COCO_MERGE_SITE_PACKAGES`。
- 5 个目标模块 → 相对路径（`paths.TARGETS`，顺序固定）：`src.char.CharFactory`→`src/char/CharFactory.py`，`src.char.BaseChar`→`src/char/BaseChar.py`，`src.task.BaseCombatTask`→`src/task/BaseCombatTask.py`，`src.combat.CombatCheck`→`src/combat/CombatCheck.py`，`src.task.AutoCombatTask`→`src/task/AutoCombatTask.py`。
- config 登记项：`TAB_ENTRY = ["src.gui.SafeCharacterCodeTab", "SafeCharacterCodeTab"]`，`FSTART_ENTRY = ["src.combat.FKeyStart", "FStartCombatTask"]`。
- 只移植 spec §7.9 列出的内容；其余行为和 3.8.26 一致。拿不准时选 3.8.26 的行为；任何可能导致启动失败的路径都退回纯上游。
- `.pth`、boot、finder、config 追加任何地方都不得抛异常到 ok-ww。
- 面向用户的文字用中文。
- 每个任务结束提交一次，提交信息末尾加一行 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`。

## Review Focus

1. **更新器等非 ok-ww 进程**（`python -I package_apply.py`、`python -m pyappify.package_update`）也会执行 `.pth` → 必须完全不生效、不读写 state、不触发合并。测试：Task 3 `test_inert_when_not_main`。
2. **用户已有的队伍目录**（以前导入过、或改过内置队伍）→ 安装不得覆盖，重复安装结果不变。测试：Task 12 `test_install_never_overwrites_team_dirs`。
3. **上游重新发布同一个版本号但文件变了** → 生成新的合并版，旧目录改名为 `<V>.superseded-<时间>`，不能误用旧 merged。测试：Task 4 `test_same_version_different_base_supersedes`。
4. **合并锁残留**（ok-ww 合并到一半被杀）→ 超过 10 分钟的锁视为失效；新鲜的锁让本次直接暂停、不等待。测试：Task 4 `test_stale_lock_is_broken`、`test_fresh_lock_pauses_without_waiting`。
5. **ok-ww 热重载任务**（`importlib.reload`）→ 仍然加载合并版，不会半路变回上游。测试：Task 3 `test_reload_keeps_merged`。

---

## File Structure

```
.gitignore  .gitattributes  README.md
安装.cmd  卸载.cmd  重新合并.cmd                    Task 12
tools/fetch_refs.py                                  Task 1  拉取 ref
tools/make_base.py                                   Task 1  生成 versions/v3.8.26
tools/run_feature_tests.py                           Task 5  在 working 环境下跑 tests/feature
tools/run_upstream_tests.py                          Task 11 上游回归对比
tools/remerge.py                                     Task 4
tools/install.py  tools/uninstall.py                 Task 12
runtime/coco_merge/__init__.py                       Task 2  导出 status、acknowledge
runtime/coco_merge/paths.py                          Task 2  路径与常量
runtime/coco_merge/state.py                          Task 2  state.json / meta.json / 哈希
runtime/coco_merge/hook.py                           Task 3  finder、config 追加、模式判定、install()
runtime/coco_merge/merge.py                          Task 4  自动合并、锁、校验子进程
runtime/coco_merge/validate.py                       Task 4  python -m coco_merge.validate
site/coco_merge_boot.py  site/coco_merge.pth         Task 12
overlay/src/...  overlay/i18n/...                    Task 5、Task 10
data/custom_teams/...  data/char_heads/*.png         Task 5
versions/v3.8.26/{base,merged}/...  meta.json        Task 1 生成，Task 6–9 修改 merged
tests/unit/        不依赖 ok-ww 的单测（support.py 构造沙盒）
tests/feature/     依赖 ok-ww 的测试，经 tools/run_feature_tests.py 运行
docs/verification/ 回归结果、用户实机检查清单
```

---

### Task 1: 仓库骨架、参考源码、v3.8.26 基线

**Files:**
- Create: `.gitignore`（`ref/ logs/ state.json __pycache__/ *.pyc versions/*.tmp/`）、`.gitattributes`、`tools/fetch_refs.py`、`tools/make_base.py`、`versions/v3.8.26/base/**`、`versions/v3.8.26/merged/**`、`versions/v3.8.26/meta.json`
- Test: `tests/unit/test_base_version.py`

**Interfaces:**
- Produces: `ref/coco-ww`（检出 `25c80da`）、`ref/upstream`（完整克隆）、`ref/upstream-v3.8.0`、`ref/upstream-v3.8.26`（`git worktree` 检出）；`versions/v3.8.26/meta.json` = `{"upstream_version": "v3.8.26", "source": "manual", "from_version": null, "created": "<ISO8601>", "base_sha256": {"<rel>": "<hex>"}}`，`<rel>` 是 `paths.TARGETS` 的 5 个相对路径（正斜杠）。

- [ ] **Step 1: 写失败的测试** `tests/unit/test_base_version.py`
  - `test_base_bytes_equal_working`：对 5 个相对路径，`versions/v3.8.26/base/<rel>` 的字节 == `WORKING/<rel>` 的字节。
  - `test_meta_hashes_match_base`：`meta["base_sha256"][rel] == sha256(base/<rel>)`，且 `meta["upstream_version"] == "v3.8.26"`、`meta["source"] == "manual"`。
  - `test_merged_starts_as_copy_of_base`：此时 `merged/<rel>` 字节 == `base/<rel>`（Task 6 起这条删掉）。
  - `test_working_matches_upstream_tag_ignoring_eol`：`WORKING/<rel>` 和 `ref/upstream-v3.8.26/<rel>` 去掉 `\r` 后相等；`config.py` 也比。
- [ ] **Step 2: 运行，确认失败**：`"$PY" -X utf8 -m unittest tests.unit.test_base_version -v` → 报文件不存在。
- [ ] **Step 3: 实现 `tools/fetch_refs.py`**（幂等：已存在就跳过；用系统 `git`），运行一次。
- [ ] **Step 4: 实现 `tools/make_base.py`**：从 `WORKING` 按字节拷贝 5 个文件到 `base/` 和 `merged/`，写 `meta.json`。运行一次。
- [ ] **Step 5: 运行测试，全部通过。** 如果 `test_working_matches_upstream_tag_ignoring_eol` 失败，停下来报告，不要继续。
- [ ] **Step 6: 提交** `chore: scaffold repo, fetch refs, record v3.8.26 base`

---

### Task 2: 路径、状态、元数据

**Files:**
- Create: `runtime/coco_merge/__init__.py`、`runtime/coco_merge/paths.py`、`runtime/coco_merge/state.py`
- Test: `tests/unit/test_paths_state.py`

**Interfaces:**
- Produces（`paths.py`）：`TARGETS: dict[str, str]`（见 Global Constraints，有序）；`root() -> Path`（`COCO_MERGE_ROOT`，否则 `runtime` 的上一级）；`versions_dir() -> Path`、`overlay_dir() -> Path`、`logs_dir() -> Path`、`state_path() -> Path`（均在 `root()` 下）；`working() -> Path | None`（`COCO_MERGE_WORKING`，否则 `state["working"]`）；`app_dir() -> Path | None`（`COCO_MERGE_APP_DIR`，否则 `state["app_dir"]`）；`force_version_dir() -> Path | None`（`COCO_MERGE_FORCE_VERSION`，相对路径按 `versions_dir()` 解析）；`git_override() -> str | None`；`validation_tests() -> list[str] | None`（变量不存在返回 `None`，表示用默认列表）；`site_packages() -> Path | None`。
- Produces（`state.py`）：`sha256_file(path: Path) -> str`；`load_state() -> dict`（文件不存在返回 `{}`；JSON 损坏抛 `StateError`）；`save_state(state: dict) -> None`（写临时文件再 `os.replace`）；`read_meta(version_dir: Path) -> dict`；`write_meta(version_dir: Path, meta: dict) -> None`；`upstream_version(app_dir: Path) -> str`（读 `pyappify-package.json` 的 `version`）；`class StateError(Exception)`。
- state.json 字段：`working`、`app_dir`、`active_version`、`disabled`（bool）、`mode`（`"active"`/`"paused"`）、`last_event`（dict 或 null）、`acknowledged`（bool）、`failed`（`{版本: {"reason", "fingerprint", "log_dir"}}`）、`installed`（bool）。

- [ ] **Step 1: 写失败的测试**
  - `test_root_env_override`：设 `COCO_MERGE_ROOT=<tmp>` → `paths.root() == Path(tmp)`，`paths.state_path() == Path(tmp)/"state.json"`。
  - `test_working_from_state_then_env`：state 里 `working=A`，没设环境变量 → `A`；设 `COCO_MERGE_WORKING=B` → `B`。
  - `test_save_state_roundtrip_atomic`：保存后读取相等；目录里没有残留的临时文件。
  - `test_load_state_corrupt_raises`：写入 `"{bad"` → `StateError`。
  - `test_sha256_known_value`：内容 `b"abc"` → `"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"`。
  - `test_upstream_version`：`{"version": "v3.9.1"}` → `"v3.9.1"`。
  - `test_force_version_relative`：`COCO_MERGE_FORCE_VERSION=v9.tmp` → `versions_dir()/"v9.tmp"`。
- [ ] **Step 2: 运行确认失败**：`"$PY" -X utf8 -m unittest tests.unit.test_paths_state -v`
- [ ] **Step 3: 实现** `paths.py`、`state.py`；`__init__.py` 暂时为空（Task 3 再导出）。
- [ ] **Step 4: 运行，全部通过。**
- [ ] **Step 5: 提交** `feat(runtime): paths and state helpers`

---

### Task 3: Finder、模式判定、config 追加

**Files:**
- Create: `runtime/coco_merge/hook.py`、`tests/unit/support.py`
- Modify: `runtime/coco_merge/__init__.py`
- Test: `tests/unit/test_hook.py`

**Interfaces:**
- Consumes: Task 2 的 `paths`、`state`。
- Produces（`hook.py`）：
  - `install() -> None`：把 `CocoFinder()` 插到 `sys.meta_path[0]`，重复调用无副作用。
  - `class Decision`（dataclass）：`mode: str`（`"active"`/`"paused"`）、`version_dir: Path | None`、`reason: str`。
  - `decide() -> Decision`：spec §7.6 第 1–4 步。设了 `COCO_MERGE_FORCE_VERSION` 时直接返回该目录的 active，**不写** state.json（校验子进程运行时父进程正持有 state）。哈希不一致时调用 `try_auto_merge(state, cur_hashes) -> Decision`，本任务里它直接返回 `Decision("paused", None, "merge_unavailable")`，Task 4 替换成真实实现。结果写入 state 的 `mode`、`last_event`。整个函数不抛异常：出错返回 `Decision("paused", None, "error: <类型>")`。
  - `current_decision() -> Decision`：每个进程只算一次（加锁缓存）。
  - `patch_config(config: dict, mode: str) -> None`：按 spec §7.5，幂等。
  - `status() -> dict`：`{"mode", "active_version", "upstream_version", "last_event", "acknowledged", "reason"}`。
  - `acknowledge() -> None`：`state["acknowledged"] = True`。
  - `is_ok_ww_process() -> bool`：设了 `COCO_MERGE_FORCE_VERSION`，或者 `sys.argv[0]`（相对路径按 cwd 解析，`os.path.normcase`）等于 `working()/main.py` 或 `working()/main_debug.py`。结果按 `sys.argv[0]` 的值缓存，argv 变了重新算。
  - `log(msg: str) -> None`：追加到 `logs/hook.log`，自身吞掉所有异常。
- Produces（`tests/unit/support.py`）：`make_sandbox(tmp: Path, conflicting: bool = False) -> Sandbox`，`Sandbox` 字段 `root, working, app_dir, version`（`"v1"`）。沙盒内容：
  - `working/config.py`：`config = {"custom_tabs": [], "trigger_tasks": []}`。
  - `working/src/__init__.py`、`working/src/gui/__init__.py`；`src/char`、`src/task`、`src/combat` **没有** `__init__.py`（命名空间包，和本地 3.8.26 一致）。
  - 5 个目标文件：每个都是多行 CRLF 文本，含一行 `MARK = "upstream"`，并定义 spec §7.7 第 7 步列出的全部标记名（函数或类属性），保证 Task 4 的校验能通过。
  - `root/versions/v1/base/*`（同 working）和 `merged/*`（`MARK = "merged"`），以及 `meta.json`。
  - `root/overlay/src/char/Extra.py`、`root/overlay/src/gui/Extra2.py`（`MARK = "overlay"`），`root/overlay/src/newpkg/__init__.py` 和 `newpkg/mod.py`（`MARK = "overlay"`）。
  - `app_dir/pyappify-package.json`（`{"version": "v1"}`）；`state.json`（`active_version=v1`，`working`、`app_dir` 指向沙盒）。
  - `run_probe(sb, script_name="main.py", env=None) -> dict`：把一个探针脚本写成 `working/<script_name>`，用子进程执行（`PYTHONPATH=<仓库>/runtime`，`COCO_MERGE_ROOT=sb.root`，cwd=`sb.working`）。探针先 `import coco_merge.hook; coco_merge.hook.install()`，再导入 `config`、5 个目标、`src.char.Extra`、`src.newpkg.mod`，输出 JSON：各模块的 `MARK` 和 `__file__`、`config` 字典、`hook.status()`。

- [ ] **Step 1: 写失败的测试**（`tests/unit/test_hook.py`，都基于 `make_sandbox` 和 `run_probe`）
  - `test_active_when_base_matches`：5 个目标的 `MARK == "merged"`，`__file__` 位于 `versions/v1/merged` 下；`status()["mode"] == "active"`。
  - `test_paused_when_any_target_differs_all_or_nothing`：把 working 里 `BaseChar.py` 的 `MARK` 那一行改成别的值（和 merged 冲突）→ 5 个目标全部 `MARK == "upstream"`；`mode == "paused"`。
  - `test_overlay_served_in_both_modes`：启用和暂停两种情况下，`src.char.Extra.MARK == "overlay"`，`src.newpkg.mod.MARK == "overlay"`。
  - `test_config_patched_active`：`custom_tabs` 恰好包含一次 `TAB_ENTRY`；`trigger_tasks` 恰好包含一次 `FSTART_ENTRY`。
  - `test_config_patched_paused_tab_only`：暂停时有 `TAB_ENTRY`，没有 `FSTART_ENTRY`。
  - `test_patch_config_idempotent_and_creates_keys`（直接调用）：对 `{}` 调两次 → 两个键都存在，各一项。
  - `test_inert_when_not_main`：`run_probe(script_name="other.py")` → 目标 `MARK == "upstream"`，config 没有被追加，`state.json` 的修改时间不变。
  - `test_disabled_flag_pauses`：state `disabled: true` → 暂停，`reason == "disabled"`。
  - `test_corrupt_state_falls_back_to_upstream`：`state.json` 写成 `"{bad"` → 探针正常退出，目标 `MARK == "upstream"`。
  - `test_reload_keeps_merged`：探针里对 `src.task.AutoCombatTask` 调用 `importlib.reload` 后，`MARK` 仍是 `"merged"`。
  - `test_force_version_skips_decision`：`COCO_MERGE_FORCE_VERSION=v1` 且 working 有冲突改动 → 仍然启用 merged；`state.json` 的修改时间不变。
  - `test_overlay_wins_over_working_with_warning`：working 里也放一个 `src/char/Extra.py`（`MARK = "upstream"`）→ `MARK == "overlay"`，`logs/hook.log` 里有一条含 `src.char.Extra` 的警告。
  - `test_overlay_in_existing_regular_package`：`src.gui.Extra2.MARK == "overlay"`（`src.gui` 是 working 里的普通包）。
- [ ] **Step 2: 运行确认失败**：`"$PY" -X utf8 -m unittest tests.unit.test_hook -v`
- [ ] **Step 3: 实现 `hook.py`**。
  - 目标模块：`PathFinder.find_spec` 得到真实 spec，确认 `origin` 在 `working()` 下（`os.path.normcase`），再 `importlib.util.spec_from_file_location(fullname, merged_path)`。
  - `install()` 只插 finder，不读任何文件（spec §7.3）。overlay 索引在 `is_ok_ww_process()` 第一次为真时才建：扫描 `overlay/src/**/*.py` 得到 `{fullname: path}`，不包括 `overlay/src/__init__.py`；包用 `submodule_search_locations=[目录]`。要求 `sys.modules["src"].__path__` 包含 `working()/src`。working 里也有同名模块时记一条警告日志。
  - config：包装 loader 先执行真实 loader，再调用 `patch_config(module.config, mode)`；`patch_config` 出错只记日志。
  - finder 的 `find_spec` 整体包在 try/except 里，出错记日志并返回 `None`。
- [ ] **Step 4: `__init__.py` 导出** `status`、`acknowledge`（从 hook 导入，导入失败时提供返回 `{"mode": "unknown"}` 的替身）。
- [ ] **Step 5: 运行，全部通过。**
- [ ] **Step 6: 提交** `feat(runtime): import finder with all-or-nothing mode and config patch`

---

### Task 4: 启动时自动合并、校验、重新合并工具

**Files:**
- Create: `runtime/coco_merge/merge.py`、`runtime/coco_merge/validate.py`、`tools/remerge.py`
- Modify: `runtime/coco_merge/hook.py`（`try_auto_merge` 接上真实实现）
- Test: `tests/unit/test_merge.py`

**Interfaces:**
- Consumes: Task 2、Task 3（`Decision`、`log`、`support.make_sandbox`、`run_probe`）。
- Produces（`merge.py`）：
  - `find_git() -> str | None`：`COCO_MERGE_GIT == "__none__"` 返回 `None`；有其他值就用该值；否则先 `shutil.which("git")`，再试 `C:\Program Files\Git\cmd\git.exe`。
  - `fingerprint(old_dir: Path, cur_hashes: dict[str, str]) -> str`：对每个 rel 按顺序拼接 `rel`、旧 base 哈希、旧 merged 文件哈希、当前上游哈希，再整体 sha256。
  - `class MergeResult`（dataclass）：`ok: bool`、`version_dir: Path | None`、`reason: str`（`"merged"`、`"switched"`、`"conflict"`、`"validation"`、`"no_git"`、`"locked"`、`"git_error"`、`"skip_failed"`）、`changed: list[str]`、`log_dir: Path | None`、`details: str`。
  - `auto_merge(state: dict, cur_hashes: dict[str, str]) -> MergeResult`：spec §7.7 第 1–10 步。锁文件 `logs/merge.lock`：新建失败且锁的修改时间在 10 分钟以内 → `locked`；超过 10 分钟 → 删掉重来。同一版本号、`versions/V` 存在但 base 不一致 → 新结果生成后，把旧目录改名为 `V.superseded-<YYYYmmddHHMMSS>`。
  - `run_validation(candidate_dir: Path, working: Path, timeout: int = 180) -> tuple[bool, str]`：spec §7.7 第 7 步。`python.exe` 取 `sys.executable` 同目录；`creationflags=CREATE_NO_WINDOW`；`PYTHONPATH=<runtime>;<root>`；env 里设 `COCO_MERGE_FORCE_VERSION` 和 `COCO_MERGE_WORKING`。
- Produces（`validate.py`）：`MARKERS: list[tuple[str, str]]` = `[("src.char.CharFactory","apply_team_char_classes"), ("src.char.BaseChar","BaseChar.precise_wait"), ("src.char.BaseChar","BaseChar.release_inputs"), ("src.task.BaseCombatTask","BaseCombatTask.release_held_inputs"), ("src.task.BaseCombatTask","BaseCombatTask.detect_team_changed"), ("src.combat.CombatCheck","CombatCheck.f_grace_hold"), ("src.task.AutoCombatTask","AutoCombatTask.should_start_combat_by_key")]`；`OVERLAY_IMPORTS = ["src.char.CustomCharLoader", "src.combat.MacroKit", "src.combat.FKeyStart", "src.char.Workshop"]`；`DEFAULT_TESTS = ["tests.feature.test_precise_wait", "tests.feature.test_team_refresh", "tests.feature.test_f_key_start", "tests.feature.test_team_code"]`；`main() -> int`：按 spec §7.7 第 7 步依次检查——`import config` 后 `custom_tabs` 含 `TAB_ENTRY`；5 个目标的 `__file__` 在 `COCO_MERGE_FORCE_VERSION` 目录下；`MARKERS` 全部存在；导入 `OVERLAY_IMPORTS`；用 unittest 跑 `paths.validation_tests()`（`None` 时用 `DEFAULT_TESTS`）。任一失败把原因打印到 stdout 并返回 1。`OVERLAY_IMPORTS` 里的模块在 overlay 里不存在时（沙盒里）跳过，不算失败。
- Produces（`tools/remerge.py`）：`main(argv) -> int`：清掉 `state["failed"][当前上游版本]`，调用 `auto_merge`，把过程打印到控制台；成功返回 0，失败返回 1。
- `hook.try_auto_merge` 把 `MergeResult` 映射成 `Decision`；`last_event` 写成 `{"type": "merged"|"switched"|"paused", "from", "to", "files", "reason", "time"}`；`merged` 事件同时设 `acknowledged=False`。

- [ ] **Step 1: 写失败的测试**（沙盒里设 `COCO_MERGE_VALIDATION_TESTS=""`；用真实 git）
  - `test_clean_merge_promotes_new_version`：working 的 `AutoCombatTask.py` 末尾加一行 `UPSTREAM_NEW = 1`，`pyappify-package.json` 改成 `v2` → 探针看到 `MARK == "merged"` 且 `UPSTREAM_NEW == 1`；`versions/v2/meta.json` 存在，`source == "auto"`、`from_version == "v1"`；state `active_version == "v2"`、`last_event.type == "merged"`、`files == ["src/task/AutoCombatTask.py"]`、`acknowledged is False`；没有 `v2.tmp`。
  - `test_conflict_pauses_and_records`：沙盒用 `conflicting=True` → 暂停；`state.failed["v2"].reason == "conflict"`；`log_dir` 下有含 `<<<<<<<` 的文件；没有 `versions/v2` 和 `v2.tmp`。
  - `test_failed_fingerprint_not_retried`：冲突场景启动两次 → `logs/merge-v2-*` 目录只有 1 个，第二次 `reason == "skip_failed"`。
  - `test_remerge_clears_failure_and_retries`：冲突失败后，把 working 改成能干净合并的版本，运行 `tools/remerge.py` → 返回 0，`versions/v2` 存在，`failed` 里没有 `v2`。
  - `test_no_git_pauses`：`COCO_MERGE_GIT=__none__` → `reason == "no_git"`。
  - `test_validation_failure_pauses`：上游末尾加一行 `raise RuntimeError("boom")`（能干净合并）→ 暂停，`reason == "validation"`，`details` 里有 `boom`。
  - `test_existing_version_dir_reused`：预先放好 base 和当前一致的 `versions/v2`，再设 `COCO_MERGE_GIT=__none__` → 启用 v2，`last_event.type == "switched"`。
  - `test_same_version_different_base_supersedes`：版本号仍是 `v1`，上游改了一行（能干净合并）→ 新的 `versions/v1` 含这一行；存在 `versions/v1.superseded-*`。
  - `test_stale_lock_is_broken`：`logs/merge.lock` 修改时间设为 11 分钟前 → 合并正常完成。
  - `test_fresh_lock_pauses_without_waiting`：锁刚创建 → `reason == "locked"`，探针 10 秒内结束。
  - `test_merged_output_keeps_crlf`：合并后的文件里每个 `\n` 前都是 `\r`。
- [ ] **Step 2: 运行确认失败**：`"$PY" -X utf8 -m unittest tests.unit.test_merge -v`
- [ ] **Step 3: 实现 `merge.py`、`validate.py`、`tools/remerge.py`，把 `try_auto_merge` 接上。** `git merge-file -p <旧 merged> <旧 base> <当前上游>`，全部用临时文件和二进制读写，保持 CRLF。
- [ ] **Step 4: 运行 `tests.unit` 全部**（含 Task 3 的测试，`test_paused_when_any_target_differs_all_or_nothing` 仍应是冲突导致暂停）：`"$PY" -X utf8 -m unittest discover -s tests/unit -t . -v`，全部通过。
- [ ] **Step 5: 提交** `feat(runtime): auto three-way merge with validation and remerge tool`

---

### Task 5: overlay 非界面模块、数据、功能测试运行器

**Files:**
- Create（从 `ref/coco-ww` 按字节拷贝）：`overlay/src/char/{CustomCharLoader,Workshop,TeamDetails,TeamVariants}.py`、`overlay/src/combat/{MacroKit,AxisWatch,FKeyStart}.py`、`overlay/src/net_ssl.py`、`overlay/src/endgame/{__init__,characters,axis_catalog}.py`、`overlay/src/gui/team_details_i18n.py`、`overlay/i18n/<locale>/LC_MESSAGES/ok.mo`（coco 的全部语言）、`data/custom_teams/**`（coco `configs/custom_teams` 全部）、`data/char_heads/*.png`（coco `assets/char_heads` 全部）
- Create: `tools/run_feature_tests.py`、`tests/feature/__init__.py`、`tests/feature/test_overlay_closure.py`
- Port（改造自 `ref/coco-ww/tests`）：`tests/feature/test_team_code.py`、`tests/feature/test_team_details.py`、`tests/feature/test_net_ssl.py`

**Interfaces:**
- Consumes: Task 3 的 finder（运行器设 `COCO_MERGE_FORCE_VERSION=v3.8.26`）。
- Produces: `tools/run_feature_tests.py [模块名...]`：设置 `COCO_MERGE_ROOT`、`COCO_MERGE_WORKING=WORKING`、`COCO_MERGE_FORCE_VERSION`（默认 `v3.8.26`，可用 `--version` 改）；把 `WORKING`、`runtime`、仓库根加入 `sys.path`；`install()`；`chdir(WORKING)`；设 `QT_QPA_PLATFORM=offscreen`；运行 unittest（不给模块名时 discover `tests/feature`）。运行前后对 `WORKING/configs` 和 `WORKING/assets` 做文件清单和修改时间快照，有变化就以失败退出。退出码 0 表示全部通过。
- Produces: `tests/feature/test_overlay_closure.py` 里的 `EXCLUDED = ["src.endgame.roster", "src.endgame.planner", "src.endgame.team_code", "src.endgame.settings", "src.endgame.formation", "src.endgame.matrix_run", "src.endgame.tower_run", "src.endgame.wastes_run", "src.gui.EndgameTab", "src.gui.HomeTab", "src.gui.DashboardTab", "src.recorder", "src.task.MatrixTask", "src.task.TowerTask", "src.task.WastesTask", "src.task.con_ring", "src.timer_precision", "src.foreground_input", "src.log_feed"]`（Task 10 会复用）。

- [ ] **Step 1: 写失败的测试**
  - `test_overlay_closure.test_no_excluded_imports`：AST 扫描 `overlay/src/**/*.py`，任何 `import`/`from` 的目标以 `EXCLUDED` 中某项开头 → 失败。例外：处在 `try:` 块内、并且对应的 `except` 捕获 `ImportError`、`ModuleNotFoundError` 或 `Exception` 的导入。
  - `test_overlay_closure.test_overlay_modules_import`：逐个 `importlib.import_module` overlay 非界面模块，全部成功；`src.combat.MacroKit.__file__` 位于 `overlay` 下。
  - `test_overlay_closure.test_no_init_shadowing`：`overlay/src` 下的 `__init__.py` 只有 `overlay/src/endgame/__init__.py`。
  - `test_overlay_closure.test_data_counts`：`data/custom_teams` 下有 31 个目录，每个都有 `team.json`；`data/char_heads` 下 60 个 `.png`；`es_ES`、`ja_JP`、`ko_KR`、`zh_CN`、`zh_TW` 的 `overlay/i18n/<locale>/LC_MESSAGES/ok.mo` 都存在。
  - `test_overlay_closure.test_macrokit_path_resolves_in_overlay`：`CustomCharLoader.SHARED_TEAM_MODULES["src.combat.MacroKit"]` 指向的文件存在，并且在 `overlay` 下。
  - 移植 coco 的 `test_team_code`、`test_team_details`、`test_net_ssl`：保持原有断言；凡是会写文件的地方（队伍根目录、`Config`），都改成临时目录。
- [ ] **Step 2: 运行确认失败**：`"$PY" -X utf8 tools/run_feature_tests.py tests.feature.test_overlay_closure`
- [ ] **Step 3: 拷贝 overlay 和数据，实现 `run_feature_tests.py`。** overlay 里**只有** `src/endgame/__init__.py` 这一个 `__init__.py`（`src`、`src/gui` 在 working 里已经是包，`src/char`、`src/combat` 是命名空间包，都不能放）。overlay 文件不做修改；确有必要改的，在文件头注释写明改动和原因。
- [ ] **Step 4: 运行** `"$PY" -X utf8 tools/run_feature_tests.py` → 全部通过，快照检查通过。
- [ ] **Step 5: 提交** `feat(overlay): workshop/team-code modules, MacroKit, F-key watcher, data`

---

### Task 6: 队伍代码加载（合并版 CharFactory、BaseCombatTask.load_chars）

**Files:**
- Modify: `versions/v3.8.26/merged/src/char/CharFactory.py`、`versions/v3.8.26/merged/src/task/BaseCombatTask.py`
- Modify: `tests/unit/test_base_version.py`（删除 `test_merged_starts_as_copy_of_base`）
- Test: `tests/feature/test_team_loading.py`

**Interfaces:**
- Consumes: overlay 的 `src.char.CustomCharLoader`（`get_team_key`、`load_team_char_class`、`normalize_team`）。
- Produces: `src.char.CharFactory.apply_team_char_classes(task, chars) -> list`（spec §7.9，coco 版本，含 `team_code_overrides` 和 `same_team_prefix`）；`_find_registered_char(task, box, info, threshold=0.6)`；`BaseCombatTask.load_chars` 在 `reset_state` 循环之前调用 `apply_team_char_classes(self, self.chars)`。

- [ ] **Step 1: 写失败的测试** `tests/feature/test_team_loading.py`
  - `test_apply_swaps_to_team_classes`：临时队伍根目录里放 `data/custom_teams/Aemeath__Chisa__Denia`；三个内置角色对象经过 `apply_team_char_classes` 后，每个的 `type(...).__module__` 以 `"coco_ww_team_"` 开头，并保留原来的 `index`、`char_name`。
  - `test_apply_same_team_keeps_state`：给已经替换过的对象设 `x.foo = 1`，再 apply 一次 → 对象的 `foo == 1`。
  - `test_apply_no_team_code_is_noop`：没有队伍目录 → 对象原封不动（`is` 相同）。
  - `test_apply_incomplete_team_noop`：`chars` 里有 `None` → 原样返回。
  - `test_load_chars_calls_apply`：把 `src.task.BaseCombatTask.apply_team_char_classes` 换成记录调用的替身，用桩件跑 `load_chars` → 调用一次，参数是 `task.chars`。
  - `test_find_registered_char_default_threshold`：`inspect.signature(_find_registered_char).parameters["threshold"].default == 0.6`。
- [ ] **Step 2: 运行确认失败**：`"$PY" -X utf8 tools/run_feature_tests.py tests.feature.test_team_loading`
- [ ] **Step 3: 在 merged 的两个文件里移植**（只做 spec §7.9 里 CharFactory 的「导入」「`_find_registered_char`」「`apply_team_char_classes`」三项，以及 BaseCombatTask 的 `load_chars` 调用；`0.85` 阈值留给 Task 8）。保持 CRLF。
- [ ] **Step 4: 运行** `tools/run_feature_tests.py` 和 `tests/unit`，全部通过。
- [ ] **Step 5: 提交** `feat(merged): load team code after team detection`

---

### Task 7: 精确等待、按键记录、松键修复

**Files:**
- Modify: `versions/v3.8.26/merged/src/char/BaseChar.py`、`versions/v3.8.26/merged/src/task/BaseCombatTask.py`
- Port: `tests/feature/test_precise_wait.py`、`tests/feature/test_macrokit.py`（来自 coco）
- Test: `tests/feature/test_held_inputs.py`

**Interfaces:**
- Produces（BaseChar 模块）：`PRECISE_WAIT_SLICE = 0.05`；`class PreciseWaitPaused(BaseException)`；`precise_wait_blocked(executor) -> bool`；`BaseChar.precise_wait(self, sec: float) -> None`；`BaseChar._stop_precise_wait_if_paused(self, executor) -> None`；`BaseChar.release_inputs(self, wait_pause: bool = True) -> None`；`perform()` 按 spec §7.9 包一层（不带 `perform_watch`）。
- Produces（BaseCombatTask）：`_held() -> set[tuple[str, str]]`；`send_key_down(key, after_sleep=0)`、`send_key_up(key, after_sleep=0)`、`mouse_down(x=-1, y=-1, name=None, key="left")`、`mouse_up(name=None, key="left")` 记账后调用 super；`release_held_inputs(self, wait_pause: bool = True) -> list`。

- [ ] **Step 1: 写失败的测试**
  - 移植 coco 的 `test_precise_wait`：只删除依赖 `perform_watch`、`CharPerformTimeout`、硬超时的用例，并在文件头注释写明删了哪些。
  - 移植 coco 的 `test_macrokit`：只删除依赖 `BaseWWTask.note_team_hud`、`TEAM_HUD_GAP` 的用例；同时新增 `test_macro_wait_uses_precise_wait`，断言 MacroKit 的 `macro_wait` 调用了角色的 `precise_wait`。
  - `test_held_inputs.test_tracks_and_releases_only_own_keys`：`send_key_down("e")`、`mouse_down()`、`send_key_up("e")` 之后，`release_held_inputs()` 返回 `[("mouse", "left")]`，并且只发出这一个松开动作（用假 interaction 记录）。
  - `test_held_inputs.test_release_without_waiting_pause_uses_interaction`：`wait_pause=False` 时直接调用 `executor.interaction.mouse_up`，不经过 task 的 `mouse_up`。
  - `test_held_inputs.test_perform_releases_on_exception`：`do_perform` 里先 `mouse_down` 再抛 `NotInCombatException` → 异常照常抛出，且鼠标已经松开。
  - `test_held_inputs.test_heavy_attack_releases_mouse_when_sleep_raises`：`sleep` 抛异常 → `mouse_up` 被调用。
  - `test_held_inputs.test_precise_wait_slice_value`：`PRECISE_WAIT_SLICE == 0.05`。
- [ ] **Step 2: 运行确认失败。**
- [ ] **Step 3: 在 merged 的 BaseChar 和 BaseCombatTask 里移植** spec §7.9 对应条目（含 `heavy_click_forte`、`continues_right_click`、`heavy_attack` 的 try/finally，不加 `next_frame()`）。
- [ ] **Step 4: 运行** `tools/run_feature_tests.py` 和 `tests/unit`，全部通过。
- [ ] **Step 5: 提交** `feat(merged): precise wait and held-input tracking`

---

### Task 8: 战斗中换队检测

**Files:**
- Modify: `versions/v3.8.26/merged/src/task/BaseCombatTask.py`、`.../src/char/CharFactory.py`、`.../src/task/AutoCombatTask.py`
- Port: `tests/feature/test_team_refresh.py`（来自 coco）

**Interfaces:**
- Produces（BaseCombatTask）：`class TeamChangedException(BaseException)`；类属性 `auto_refresh_team = False`、`TEAM_CHECK_INTERVAL = 1.5`、`TEAM_OLD_KEEP_THRESHOLD = 0.72`、`TEAM_NEW_CONFIRM_THRESHOLD = 0.80`、`TEAM_SINGLE_SWAP_THRESHOLD = 0.85`；`detect_team_changed(self, force=False) -> bool`；`check_team_changed(self, force=False) -> bool`；`next_frame()` 重写。调用位置见 spec §7.9。
- Produces（BaseCombatTask，续）：`combat_once` 捕获 `TeamChangedException` → `self.chars = [None, None, None]`；`__init__` 和 `do_reset_to_false` 初始化/重置 `_team_check_at`、`_team_change_streak`、`_team_change_sig`、`_team_check_in_progress`。
- Produces（AutoCombatTask）：`auto_refresh_team = True`；战斗循环里的 `check_team_changed()`，以及对 `TeamChangedException` 和 `current_char is None` 的处理。
- Produces（CharFactory）：`get_char_by_pos` 复核旧角色时用 `threshold=0.85`。

- [ ] **Step 1: 写失败的测试**
  - 移植 coco 的 `test_team_refresh`（含提交 `11df4a7` 增加的用例），断言保持原样。
  - 新增 `test_thresholds`：`BaseCombatTask.TEAM_CHECK_INTERVAL == 1.5`、`TEAM_OLD_KEEP_THRESHOLD == 0.72`、`TEAM_NEW_CONFIRM_THRESHOLD == 0.80`、`TEAM_SINGLE_SWAP_THRESHOLD == 0.85`；`BaseCombatTask.auto_refresh_team is False`；`AutoCombatTask.auto_refresh_team is True`。
  - 新增 `test_team_changed_is_base_exception`：`issubclass(TeamChangedException, BaseException)`，并且 `not issubclass(TeamChangedException, Exception)`。
  - 新增 `test_check_team_changed_releases_inputs_before_raise`：`detect_team_changed` 被换成返回 True 的替身，且有按住的键 → 抛 `TeamChangedException` 之前已经调用 `release_held_inputs`。
- [ ] **Step 2: 运行确认失败。**
- [ ] **Step 3: 在 merged 里移植**（spec §7.9 换队检测相关条目，以及 AutoCombatTask 对应部分；不带 `check_perform_watch`、`timer_precision`）。
- [ ] **Step 4: 运行** `tools/run_feature_tests.py` 和 `tests/unit`，全部通过。
- [ ] **Step 5: 提交** `feat(merged): mid-combat team change detection`

---

### Task 9: 按 F 开战

**Files:**
- Modify: `versions/v3.8.26/merged/src/combat/CombatCheck.py`、`.../src/task/AutoCombatTask.py`
- Port: `tests/feature/test_f_key_start.py`（来自 coco）
- Test: `tests/feature/test_f_grace.py`

**Interfaces:**
- Consumes: overlay 的 `src.combat.FKeyStart`（`F_EXTRA_LIFETIME`、`f_key_watcher`、`float_config`、`GRACE_LOG_INTERVAL`、`GRACE_TARGET_INTERVAL`）。
- Produces（CombatCheck）：`should_start_combat_by_key() -> bool`、`start_combat_by_key() -> bool`、`f_grace_limit_seconds() -> float`、`f_grace_hold() -> bool`；`_f_grace_since`、`_f_grace_log`；`do_check_in_combat` 开头的按 F 分支。
- Produces（AutoCombatTask）：`F_START_KEY = '按 F 开始战斗'`、`F_DELAY_KEY = 'F 之后等待(秒)'`、`F_GRACE_KEY = '没锁到目标最多撑(秒)'`，默认值分别为 `True`、`0.0`、`10.0`；`f_start_delay` 上限 10.0，`f_grace_limit` 上限 600.0；`ABSORB_PROMPT_WINDOW = 1.0`；`F_PROMPT_REREAD_INTERVAL = 0.5`；以及 spec §7.9 列出的全部方法。

- [ ] **Step 1: 写失败的测试**
  - 移植 coco 的 `test_f_key_start`，断言保持原样。
  - `test_f_grace.test_defaults`：`AutoCombatTask` 的 `default_config` 里三项分别为 `True`、`0.0`、`10.0`。
  - `test_f_grace.test_target_enemy_holds_during_grace`：`target_visible` 换成返回 False 的替身，`_in_combat=True`，`_f_grace_since=time.time()` → `target_enemy(wait=True)` 返回 True，并且没有进入重新锁敌循环（中键只点一次）。
  - `test_f_grace.test_grace_ends_when_target_visible`：`target_visible` 返回 True → `_f_grace_since == -1`。
  - `test_f_grace.test_grace_expires_after_limit`：`f_grace_limit_seconds` 返回 10，`_f_grace_since = time.time() - 11` → `f_grace_hold()` 返回 False，且 `_f_grace_since == -1`。
  - `test_f_grace.test_do_check_in_combat_starts_by_key`：`_in_combat=False`，`should_start_combat_by_key` 返回 True，`start_combat_by_key` 返回 True → `do_check_in_combat()` 返回 True，且没有调用 `check_health_bar`。
  - `test_f_grace.test_base_combat_check_never_starts_by_key`：`CombatCheck.should_start_combat_by_key(任意实例)` 返回 False。
- [ ] **Step 2: 运行确认失败。**
- [ ] **Step 3: 在 merged 里移植。** 按 spec §7.9，在 3.8.26 的 `target_enemy` 里第一次 `target_visible()` 之后插入保护期判断；保护期在 `target_visible()` 返回 True 时结束（PC 和云游戏分支都要处理）。
- [ ] **Step 4: 运行** `tools/run_feature_tests.py` 和 `tests/unit`，全部通过。
- [ ] **Step 5: 提交** `feat(merged): start combat by physical F with grace period`

---

### Task 10: 角色代码页（外壳页、头像、翻译、横幅）

**Files:**
- Create（拷贝后改造）：`overlay/src/gui/CharacterCodeTab.py`
- Create: `overlay/src/gui/SafeCharacterCodeTab.py`、`overlay/src/gui/team_heads.py`、`overlay/src/gui/coco_tr.py`
- Test: `tests/feature/test_gui.py`；`tests/feature/test_overlay_closure.py` 的扫描范围扩大到界面模块

**Interfaces:**
- Consumes: `coco_merge.status()`、`coco_merge.acknowledge()`（Task 3；导入失败时视为 `{"mode": "unknown"}`，不显示横幅）。
- Produces:
  - `coco_tr.tr(key: str) -> str`：spec §7.12。
  - `team_heads.screen_ratio(widget=None) -> float`、`team_heads.head_pixmap(class_name, size=HEAD_SIZE, ratio=1.0, rover_form=None)`、`team_heads.team_strip(members, rover_form=None, ratio=1.0, size=TEAM_HEAD_SIZE)`，行为和 coco `EndgameTab` 里的同名函数一致；`HEAD_SIZE`、`TEAM_HEAD_SIZE` 取 coco 的值。
  - `SafeCharacterCodeTab(CustomTab)`：`name` 返回 `"角色代码"` 对应的 tr 文本（沿用 coco `CharacterCodeTab.name` 的 key）；`icon` 同 coco；内部持有 `self.inner`（成功时是 `CharacterCodeTab` 实例，失败时是 `None`）和 `self.error_text`（失败时的说明文字）；构造时用 `ok.Logger.get_logger` 记一行 `coco-merge: mode=... active=... upstream=... reason=...`（spec §7.8）。
  - `CharacterCodeTab`：所有 `self.tr(...)` 改走 `coco_tr.tr`；头像改从 `team_heads` 导入；`apply_team_char_classes` 容错导入；顶部横幅方法 `_status_banner_text(status: dict) -> tuple[str, str] | None`，返回 `(级别, 文本)`，级别为 `"info"` 或 `"warning"`。

- [ ] **Step 1: 写失败的测试** `tests/feature/test_gui.py`（offscreen，需要时创建 `QApplication`；`og.app` 用桩件，`tr` 原样返回 key，`locale.name()` 可配置）
  - `test_safe_tab_shows_error_when_inner_fails`：让 `CharacterCodeTab` 的构造抛 `RuntimeError("x")` → `SafeCharacterCodeTab()` 不抛异常，`inner is None`，`error_text` 里包含 `"x"` 和 `"logs"`。
  - `test_safe_tab_hosts_inner`：正常构造 → `isinstance(tab.inner, CharacterCodeTab)`。
  - `test_tr_fallback_zh_cn`：`locale="zh_CN"` → `tr("Create Team")` 等于 coco `zh_CN` 的 `.po` 文件里该条的 msgstr（测试里解析 `ref/coco-ww/i18n/zh_CN/LC_MESSAGES/ok.po` 得到期望值）。
  - `test_tr_fallback_unknown_locale_returns_key`：`locale="en_US"` → 返回原 key。
  - `test_banner_paused`：`{"mode": "paused", "reason": "conflict", ...}` → 级别 `"warning"`，文本包含 `"暂停"` 和 `"重新合并.cmd"`。
  - `test_banner_merged_unacked`：`{"mode": "active", "last_event": {"type": "merged", "to": "v3.8.27", "files": ["src/task/BaseCombatTask.py"]}, "acknowledged": False}` → 级别 `"info"`，文本包含 `"v3.8.27"` 和 `"BaseCombatTask.py"`。
  - `test_status_line_logged`：构造 `SafeCharacterCodeTab` 时 logger 收到一条以 `coco-merge: mode=` 开头的 info。
  - `test_ack_button_calls_acknowledge`：未确认的 merged 横幅里点「知道了」→ `coco_merge.acknowledge` 被调用一次，横幅隐藏。
  - `test_banner_none_when_acked_or_unknown`：已确认、或者 `mode == "unknown"` → 返回 `None`。
  - `test_imports_when_charfactory_lacks_apply`：临时删除 `src.char.CharFactory.apply_team_char_classes`，再 `importlib.reload(CharacterCodeTab 模块)` → 不报错。
  - `test_team_heads_no_endgame`：导入 `team_heads` 后，`"src.gui.EndgameTab" not in sys.modules`；在临时目录里放好 `assets/char_heads/Aemeath.png` 并切换过去，`head_pixmap("Aemeath", 64)` 返回非空 pixmap。
- [ ] **Step 2: 运行确认失败。**
- [ ] **Step 3: 实现。** `team_heads.py` 只抽 coco `EndgameTab.py` 里这 3 个函数，以及它们实际用到的常量、缓存和私有函数。`CharacterCodeTab` 改造时，在文件头注释列出改动。
- [ ] **Step 4: 运行** `tools/run_feature_tests.py` 和 `tests/unit`，全部通过（closure 扫描已经包含界面模块）。
- [ ] **Step 5: 提交** `feat(overlay): character code tab with safe host, banner, i18n fallback`

---

### Task 11: 上游回归对比

**Files:**
- Create: `tools/run_upstream_tests.py`、`docs/verification/upstream-regression.md`

**Interfaces:**
- Produces: `tools/run_upstream_tests.py [--only 模块名...]`：在 `ref/upstream-v3.8.26` 下用子进程运行它的 `tests`，跑两遍：(a) 纯上游；(b) 设 `COCO_MERGE_FORCE_VERSION=v3.8.26`、`COCO_MERGE_WORKING=ref/upstream-v3.8.26`、`PYTHONPATH=runtime`，并通过一个小的 sitecustomize 式入口先调用 `install()`。按每个测试 id 收集结果，输出「只在 (b) 失败」的列表。退出码 0 表示 (b) 的失败集合 ⊆ (a) 的失败集合；只在 (b) 通过的测试也列出来（不算失败，但要在报告里解释）。

- [ ] **Step 1: 实现 `run_upstream_tests.py`。**
- [ ] **Step 2: 先只跑** `--only TestAutoCombatTask TestBaseCombatTask TestCombatCheck TestCD TestCon TestChar TestCloudCombatTarget TestOneTimeCombatRestart` → 退出码 0。有新增失败就回到对应的 merged 文件修，直到 0。
- [ ] **Step 3: 跑全量** → 退出码 0。
- [ ] **Step 4: 把两遍的通过/失败统计、以及任何「两边都失败」的测试列表写进 `docs/verification/upstream-regression.md`。**
- [ ] **Step 5: 提交** `test: upstream v3.8.26 regression parity`

---

### Task 12: 安装、卸载、启动钩子、真机冒烟

**Files:**
- Create: `site/coco_merge_boot.py`、`site/coco_merge.pth`、`tools/install.py`、`tools/uninstall.py`、`安装.cmd`、`卸载.cmd`、`重新合并.cmd`、`README.md`、`docs/verification/manual-checklist.md`
- Test: `tests/unit/test_install.py`

**Interfaces:**
- Consumes: Task 2–4（`state`、`hook.install`、`merge.auto_merge`、`merge.run_validation`）。
- Produces: `install.main(argv) -> int`、`uninstall.main(argv) -> int`（参数 `--purge`）。目标路径都可以用环境变量覆盖（`COCO_MERGE_WORKING`、`COCO_MERGE_APP_DIR`、`COCO_MERGE_SITE_PACKAGES`）。`coco_merge_boot.py` 模板里有占位符 `__COCO_MERGE_ROOT__`，安装时替换成绝对路径；按 spec §7.3：整个文件包在 `try/except BaseException` 里，目录不存在就返回，把 `runtime` **追加**到 `sys.path` 末尾，再 `hook.install()`，出错写 `logs/boot.log`。安装记录拷进去的队伍目录名和头像文件名（`state["installed_files"]`），`--purge` 只删这些。三个 `.cmd` 都用 `%~dp0..\data\apps\ok-ww\python\python.exe -X utf8 tools\<x>.py %*`，结束时 `pause`。

- [ ] **Step 1: 写失败的测试** `tests/unit/test_install.py`（沙盒：假的 working、app_dir、site-packages；`COCO_MERGE_VALIDATION_TESTS=""`）
  - `test_install_writes_pth_and_boot`：site-packages 里出现 `coco_merge.pth`（内容恰好是 `import coco_merge_boot`）和 `coco_merge_boot.py`（不再含 `__COCO_MERGE_ROOT__`）；state 里 `installed is True`。
  - `test_install_never_overwrites_team_dirs`：预先放一个同名队伍目录，里面是 `mine.txt` → 安装后 `mine.txt` 还在，`team.json` 没有被写进去；再装一次，结果相同。
  - `test_install_copies_heads_without_overwrite`：已有的 `Aemeath.png` 字节不变；缺的头像补齐。
  - `test_install_aborts_when_merge_fails`：working 和 base 冲突 → 返回非 0，site-packages 里没有写任何文件。
  - `test_boot_never_raises`：在子进程里，把 `COCO_MERGE_ROOT` 指向不存在的目录，导入 boot → 退出码 0，没有任何 stderr 输出。
  - `test_uninstall_removes_hook_keeps_data`：卸载后两个文件不在了，state `installed is False`，队伍目录还在；加 `--purge` 后，安装时拷进去的队伍目录和头像被删除，用户自己的目录保留。
- [ ] **Step 2: 运行确认失败**：`"$PY" -X utf8 -m unittest tests.unit.test_install -v`
- [ ] **Step 3: 实现** install / uninstall / boot / 三个 `.cmd`。权限已确认：`H:\ok-ww\coco-merge` 继承了 `Authenticated Users: (OI)(CI)(M)`，管理员进程写的文件普通用户也能改，不需要额外改 ACL。
- [ ] **Step 4: 运行** `"$PY" -X utf8 -m unittest discover -s tests/unit -t . -v`，全部通过。
- [ ] **Step 5: 真实安装**：双击或运行 `安装.cmd`。确认输出里的校验通过；`state.json` 的 `mode` 为 `active`；清单内的文件一个都没变——用 `APP_DIR/pyappify-package.json` 抽查 `working` 下 5 个目标文件和 `config.py` 的 size 和 sha256 与清单一致。
- [ ] **Step 6: 启动冒烟**：在 `WORKING` 下运行 `"$PY" main.py`（不提权），等 40 秒。检查 `logs/hook.log` 里有 `mode=active`；ok-ww 自己的日志里有角色代码页的状态行；然后结束进程。如果 ok-ww 坚持要求管理员权限而启动失败，停下来请用户用 `ok-ww.cmd` 启动一次，并确认能看到「角色代码」页。
- [ ] **Step 7: 写** `README.md`（是什么、安装、卸载、重新合并、出问题看哪个日志、`.pth` 丢了怎么办）和 `docs/verification/manual-checklist.md`（spec §8 第 5 条的 7 项，再加一项「以管理员运行过 ok-ww 之后，双击 `重新合并.cmd` 能正常运行」）。
- [ ] **Step 8: 提交** `feat: installer, boot hook, docs; installed on local ok-ww`

---

## 执行顺序与依赖

1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10 → 11 → 12。Task 6–9 都改同一组 merged 文件，必须串行。Task 11 必须在所有 merged 改动之后。Task 12 的真实安装是唯一一个写入本地 ok-ww 的步骤。
