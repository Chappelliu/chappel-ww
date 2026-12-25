"""检查 coco-ww 出了哪些新版本，以及它们有没有动到合并进来的文件。

数据来自 coco-ww 自己发布的更新索引（它的 update-index 分支）：
- releases.json：每个版本的版本号、发布时间、更新说明；
- manifests/<版本>.json：该版本所有文件的 sha256，两个版本一比就知道改了哪些文件。

只联网和解析，不碰界面；要放在后台线程里调用。
"""

import json
import re
from dataclasses import dataclass, field
from http.client import HTTPException
from typing import Optional
from urllib.request import Request

from src.char.Workshop import WORKSHOP_TIMEOUT, WORKSHOP_USER_AGENT
from src.net_ssl import open_url

# 本仓库已同步到的 coco-ww 版本。每次同步完 coco-ww 都要改这里，界面靠它算落后几个版本。
SYNCED_VERSION = "v2.0.9"

COCO_REPO = "wk321425/coco-ww"
INDEX_BRANCH = "update-index"
# 和工坊一样按顺序试：GitHub 最新但国内常连不上，后面的 jsDelivr 是备用
BASE_URLS = (
    f"https://raw.githubusercontent.com/{COCO_REPO}/{{ref}}/",
    f"https://cdn.jsdelivr.net/gh/{COCO_REPO}@{{ref}}/",
    f"https://fastly.jsdelivr.net/gh/{COCO_REPO}@{{ref}}/",
)
MAX_BYTES = 5_000_000

# 合并进来的 coco-ww 文件（coco-ww 里的路径）。coco-ww 的其他改动（自带角色打法、自动打本、
# 悬浮按键框等）没有合并，不算进来；i18n 随便改句界面文字就会变，也不算。
MERGED_FILES = frozenset((
    "src/char/BaseChar.py",
    "src/char/CharFactory.py",
    "src/char/CustomCharLoader.py",
    "src/char/TeamDetails.py",
    "src/char/TeamVariants.py",
    "src/char/Workshop.py",
    "src/char/builtin_code_history.json",
    "src/combat/AxisWatch.py",
    "src/combat/CombatCheck.py",
    "src/combat/FKeyStart.py",
    "src/combat/MacroKit.py",
    "src/endgame/__init__.py",
    "src/endgame/axis_catalog.py",
    "src/endgame/characters.py",
    "src/gui/CharacterCodeTab.py",
    "src/gui/team_details_i18n.py",
    "src/net_ssl.py",
    "src/task/AutoCombatTask.py",
    "src/task/BaseCombatTask.py",
))
MERGED_DIRS = ("assets/char_heads/", "configs/custom_teams/")

_VERSION = re.compile(r"v\d+(?:\.\d+)+")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_NOTES = re.compile(r"^## 更新内容\s*$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)


@dataclass
class CocoRelease:
    version: str
    date: str = ""
    notes: str = ""


@dataclass
class CocoUpdate:
    current: str
    latest: str
    behind: list = field(default_factory=list)  # 比 current 新的 CocoRelease，新的在前
    changed_files: Optional[list] = None  # 合并进来的文件里变了的；None 表示没查到

    def text(self):
        if not self.behind:
            return f"coco-ww：已合并 {self.current}，已是最新"
        text = f"coco-ww：已合并 {self.current}，最新 {self.latest}，落后 {len(self.behind)} 个版本"
        if self.changed_files is None:
            return text + "（没查到改了哪些文件）"
        if not self.changed_files:
            return text + "（合并进来的文件没有改动，不用急着同步）"
        return text + f"（合并进来的文件有 {len(self.changed_files)} 个改动，建议同步）"


def _version_key(version):
    parts = [int(part) for part in version[1:].split(".")]
    while parts and parts[-1] == 0:  # v2.1 和 v2.1.0 是同一个版本
        parts.pop()
    return parts


def _fetch_json(path, max_bytes, ref=INDEX_BRANCH):
    last_error = None
    for base in BASE_URLS:
        request = Request(base.format(ref=ref) + path, headers={"User-Agent": WORKSHOP_USER_AGENT})
        try:
            with open_url(request, timeout=WORKSHOP_TIMEOUT) as response:
                content = response.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise ValueError("返回的内容太大")
            return json.loads(content.decode("utf-8"))
        except (OSError, HTTPException, ValueError) as error:  # 连不上、断线、内容不对：换下一个入口
            last_error = error
    raise ValueError(f"GitHub 和 jsDelivr 都没取到（{last_error}）")


def _releases(payload):
    """索引里的正式版 {版本号: 原始条目}；预发布和格式不对的跳过。"""
    items = payload.get("releases") if isinstance(payload, dict) else None
    result = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("prerelease"):
            continue
        version = item.get("version")
        if isinstance(version, str) and _VERSION.fullmatch(version):
            result[version] = item
    if not result:
        raise ValueError("coco-ww 的更新索引格式不对")
    return result


def _notes(body):
    body = str(body or "").replace("\r\n", "\n")
    match = _NOTES.search(body)
    return (match.group(1) if match else body).strip()


def _merged_hashes(version, release):
    ref = str(release.get("manifest_ref") or "")
    payload = _fetch_json(f"manifests/{version}.json", MAX_BYTES,
                          ref=ref if _COMMIT.fullmatch(ref) else INDEX_BRANCH)
    return {
        path: info["sha256"] for path, info in payload["files"].items()
        if path in MERGED_FILES or path.startswith(MERGED_DIRS)
    }


def _changed_files(releases, current, latest):
    """两个版本之间，合并进来的文件里新增、删除、改过的；查不到返回 None，不能当成没改动。"""
    if current not in releases:
        return None
    try:
        old = _merged_hashes(current, releases[current])
        new = _merged_hashes(latest, releases[latest])
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return sorted(path for path in old.keys() | new.keys() if old.get(path) != new.get(path))


def check_update():
    """联网查一次，返回 CocoUpdate；取不到索引时抛 ValueError。"""
    releases = _releases(_fetch_json("releases.json", MAX_BYTES))
    newer = sorted((version for version in releases if _version_key(version) > _version_key(SYNCED_VERSION)),
                   key=_version_key, reverse=True)
    if not newer:
        return CocoUpdate(SYNCED_VERSION, SYNCED_VERSION)
    behind = [
        CocoRelease(version, str(releases[version].get("published_at") or "")[:10], _notes(releases[version].get("body")))
        for version in newer
    ]
    return CocoUpdate(SYNCED_VERSION, newer[0], behind, _changed_files(releases, SYNCED_VERSION, newer[0]))
