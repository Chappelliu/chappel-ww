"""拉取参考源码到 ref/（不进 git）。

产出：
  ref/coco-ww               https://github.com/wk321425/coco-ww，检出 25c80da
  ref/upstream              完整克隆 https://github.com/ok-oldking/ok-wuthering-waves
  ref/upstream-v3.8.0       git worktree，tag v3.8.0
  ref/upstream-v3.8.26      git worktree，tag v3.8.26

幂等：目标已存在且已检出正确提交就跳过。用系统 git。
ref/ 里的源码只当作数据和参考，不在里面执行任何脚本。

用法（仓库根）：
  "$PY" -X utf8 tools/fetch_refs.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REF = REPO / "ref"

COCO_URL = "https://github.com/wk321425/coco-ww.git"
COCO_COMMIT = "25c80da"
UPSTREAM_URL = "https://github.com/ok-oldking/ok-wuthering-waves.git"
UPSTREAM_TAGS = ["v3.8.0", "v3.8.26"]


def git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} 失败（{cwd or os.getcwd()}）:\n"
            f"stdout:\n{r.stdout}\nstderr:\n{r.stderr}"
        )
    return r.stdout


def has_commit(repo: Path, rev: str) -> bool:
    r = subprocess.run(
        ["git", "rev-parse", "--verify", f"{rev}^{{commit}}"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return r.returncode == 0


def head_is(repo: Path, rev: str) -> bool:
    try:
        head = git("rev-parse", "HEAD", cwd=repo).strip()
        want = git("rev-parse", f"{rev}^{{commit}}", cwd=repo).strip()
    except RuntimeError:
        return False
    return head == want


def fetch_coco() -> Path:
    dst = REF / "coco-ww"
    if not dst.exists():
        git("clone", COCO_URL, str(dst))
    if not has_commit(dst, COCO_COMMIT):
        git("fetch", "origin", COCO_COMMIT, cwd=dst)
        if not has_commit(dst, COCO_COMMIT):
            # 部分服务器不允许按 sha 取；拉全量历史再找
            git("fetch", "origin", cwd=dst)
    if not has_commit(dst, COCO_COMMIT):
        raise RuntimeError(f"ref/coco-ww 里找不到提交 {COCO_COMMIT}")
    if not head_is(dst, COCO_COMMIT):
        git("checkout", "--force", "--detach", COCO_COMMIT, cwd=dst)
    print(f"coco-ww: {git('rev-parse', 'HEAD', cwd=dst).strip()} @ {dst}")
    return dst


def fetch_upstream() -> Path:
    main = REF / "upstream"
    if not main.exists():
        git("clone", UPSTREAM_URL, str(main))
    git("fetch", "origin", "--tags", cwd=main)
    for tag in UPSTREAM_TAGS:
        if not has_commit(main, tag):
            raise RuntimeError(f"ref/upstream 里找不到 tag {tag}")
        dst = REF / f"upstream-{tag}"
        if dst.exists():
            if not head_is(dst, tag):
                # 已有工作区但不在该 tag 上（可能被改动过）：强制对齐到 tag
                git("checkout", "--force", "--detach", tag, cwd=dst)
        else:
            git("worktree", "add", "--detach", str(dst), tag, cwd=main)
        print(f"upstream-{tag}: {git('rev-parse', 'HEAD', cwd=dst).strip()} @ {dst}")
    return main


def main() -> int:
    REF.mkdir(parents=True, exist_ok=True)
    fetch_coco()
    fetch_upstream()
    return 0


if __name__ == "__main__":
    sys.exit(main())