"""安装 coco-merge 到本地 ok-ww（安装.cmd 调这个）。

幂等。只新建这些文件，绝不修改已有文件：
  working\\configs\\custom_teams\\<队伍目录>   已存在就跳过
  working\\assets\\char_heads\\*.png            已存在就跳过（含 cards/、variants/）
  python\\Lib\\site-packages\\coco_merge.pth
  python\\Lib\\site-packages\\coco_merge_boot.py

目标路径都可以用环境变量覆盖：COCO_MERGE_WORKING、COCO_MERGE_APP_DIR、
COCO_MERGE_SITE_PACKAGES、COCO_MERGE_DATA。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUNTIME = REPO / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from coco_merge import merge as merge_mod  # noqa: E402
from coco_merge import paths  # noqa: E402
from coco_merge import state as state_mod  # noqa: E402

DEFAULT_WORKING = Path(r"H:\ok-ww\data\apps\ok-ww\working")
DEFAULT_APP_DIR = Path(r"H:\ok-ww\data\apps\ok-ww")
DEFAULT_DATA = REPO / "data"
PTH_NAME = "coco_merge.pth"
BOOT_NAME = "coco_merge_boot.py"


def working_dir() -> Path:
    value = os.environ.get("COCO_MERGE_WORKING")
    return Path(value) if value else DEFAULT_WORKING


def app_dir() -> Path:
    value = os.environ.get("COCO_MERGE_APP_DIR")
    if value:
        return Path(value)
    return working_dir().parent


def data_dir() -> Path:
    value = os.environ.get("COCO_MERGE_DATA")
    return Path(value) if value else DEFAULT_DATA


def site_packages() -> Path:
    value = os.environ.get("COCO_MERGE_SITE_PACKAGES")
    if value:
        return Path(value)
    return app_dir() / "python" / "Lib" / "site-packages"


def render_boot(root: Path) -> str:
    template = (REPO / "site" / "coco_merge_boot.py").read_text(encoding="utf-8")
    return template.replace("__COCO_MERGE_ROOT__", str(root))


def verify_targets(working: Path) -> list[str]:
    """working 里 5 个目标文件 + config.py 必须和 base 一致（spec §7.13 第 1 步）。"""
    version_dir = paths.versions_dir() / state_mod.upstream_version(app_dir())
    problems = []
    for rel in list(paths.TARGETS.values()) + ["config.py"]:
        target = working / rel
        if not target.is_file():
            problems.append(f"缺少 {rel}")
            continue
        base = version_dir / "base" / rel
        if rel == "config.py":
            continue  # config.py 不在 base 里；只确认存在
        if not base.is_file():
            problems.append(f"缺少 base/{rel}")
            continue
        if state_mod.sha256_file(target) != state_mod.sha256_file(base):
            problems.append(f"{rel} 与 base 不一致")
    return problems


def copy_data(working: Path) -> list[str]:
    """拷贝队伍目录和头像；已存在的一律跳过。返回本次真正新建的相对路径。"""
    created: list[str] = []
    source = data_dir()

    teams_src = source / "custom_teams"
    teams_dst = working / "configs" / "custom_teams"
    if teams_src.is_dir():
        for team in sorted(teams_src.iterdir()):
            if not team.is_dir():
                continue
            target = teams_dst / team.name
            if target.exists():
                continue
            shutil.copytree(team, target)
            created.append(f"configs/custom_teams/{team.name}")

    heads_src = source / "char_heads"
    heads_dst = working / "assets" / "char_heads"
    if heads_src.is_dir():
        for src in sorted(heads_src.rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(heads_src)
            target = heads_dst / rel
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
            created.append(f"assets/char_heads/{rel.as_posix()}")

    return created


def write_site_files(root: Path, site: Path) -> None:
    site.mkdir(parents=True, exist_ok=True)
    (site / PTH_NAME).write_text("import coco_merge_boot\n", encoding="utf-8", newline="\n")
    (site / BOOT_NAME).write_text(render_boot(root), encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    working = working_dir()
    app = app_dir()
    site = site_packages()

    print(f"coco-merge 根目录：{REPO}")
    print(f"ok-ww working：{working}")
    print(f"ok-ww 应用目录：{app}")
    print(f"site-packages：{site}")

    if not (working / "main.py").is_file():
        print(f"找不到 ok-ww working（{working}），先确认安装路径。")
        return 1
    if not (app / "pyappify-package.json").is_file():
        print(f"找不到 {app / 'pyappify-package.json'}")
        return 1

    try:
        version = state_mod.upstream_version(app)
    except state_mod.StateError as e:
        print(f"读取上游版本失败：{e}")
        return 1
    print(f"上游版本：{version}")

    # 1. 检查 working 是否与 base 一致；不一致就先合并
    try:
        st = state_mod.load_state()
    except state_mod.StateError as e:
        print(f"state.json 损坏：{e}")
        return 1

    problems = verify_targets(working)
    if problems:
        print("working 与 base 不一致，先尝试自动合并：")
        for line in problems:
            print(f"  - {line}")
        cur_hashes = {
            rel: state_mod.sha256_file(working / rel) for rel in paths.TARGETS.values()
        }
        result = merge_mod.auto_merge(st, cur_hashes)
        if not result.ok:
            print(f"合并失败（{result.reason}），安装中止。")
            if result.details:
                print(result.details)
            if result.log_dir:
                print(f"合并日志：{result.log_dir}")
            return 1
        st["active_version"] = Path(result.version_dir).name
        st["mode"] = "active"
        state_mod.save_state(st)
        problems = verify_targets(working)
        if problems:
            print("合并后仍与 base 不一致，安装中止：")
            for line in problems:
                print(f"  - {line}")
            return 1
        print("自动合并完成。")
    else:
        print("working 的 5 个目标文件与 base 一致。")

    # 2. 写 state
    st["working"] = str(working)
    st["app_dir"] = str(app)
    st.setdefault("active_version", version)
    st.setdefault("failed", {})
    st["installed"] = True
    state_mod.save_state(st)

    # 3. 拷贝数据（已存在跳过）
    try:
        created = copy_data(working)
    except OSError as e:
        print(f"拷贝数据失败（权限或磁盘问题）：{e!r}")
        print("安装中止；请检查权限后重试。")
        return 1

    installed_files = set(st.get("installed_files") or [])
    installed_files.update(created)
    st["installed_files"] = sorted(installed_files)
    st["installed"] = True
    st["installed_at"] = datetime.now().isoformat(timespec="seconds")
    state_mod.save_state(st)
    print(f"新建数据文件/目录：{len(created)} 项")

    # 4. 写 site-packages 两个文件
    try:
        write_site_files(paths.root(), site)
    except OSError as e:
        print(f"写入 site-packages 失败（权限或磁盘问题）：{e!r}")
        print("安装中止；请检查权限后重试。")
        return 1
    print(f"已写入 {site / PTH_NAME} 和 {site / BOOT_NAME}")

    # 5. 校验现行版本
    print("开始校验…")
    active_dir = paths.versions_dir() / Path(st["active_version"])
    ok, details = merge_mod.run_validation(active_dir, working)
    if not ok:
        print("校验失败：")
        print(details)
        # 校验不过就不留下会加载合并版的钩子；数据文件保留（不影响 ok-ww）
        for name in (PTH_NAME, BOOT_NAME):
            try:
                (site / name).unlink()
            except OSError:
                pass
        st["installed"] = False
        state_mod.save_state(st)
        print("已移除启动钩子；安装中止。")
        return 1
    print("校验通过。")

    # 6. 总结
    st["mode"] = "active"
    state_mod.save_state(st)
    print("")
    print("安装完成。")
    print(f"  现行版本：{st['active_version']}")
    print(f"  模式：{st['mode']}")
    print(f"  已安装文件记录：{len(st['installed_files'])} 项")
    print("重启 ok-ww 后，角色代码页会出现在「游戏」区。")
    return 0


if __name__ == "__main__":
    sys.exit(main())