# coco-ww 战斗与工坊并入本地 ok-ww：设计

- 日期：2026-12-11
- 状态：已确认（2026-12-11）
- 本地安装：`H:\ok-ww`（ok-ww v3.8.26，Global 配置，pyappify 打包）
- 本仓库：`H:\ok-ww\coco-merge`（git）

标注约定：**〔用户定〕** 是用户在讨论中拍板的；**〔Claude 定〕** 是 Claude 替用户做的决定，用户可以推翻；没标的是事实或推论。

---

## 1. 背景与目的

用户在用上游 ok-ww v3.8.26（日常、多账号等全部功能），想要 coco-ww（wk321425/coco-ww，从 ok-ww v3.8.0 分出的战斗专用版）里的**队伍代码与在线工坊**，以及支撑这些队伍代码在高难本里好用的几样**战斗底层能力**。

用户的用法：会打深塔、矩阵、海墟这类要先站好位、按 F 开打的挑战；会在战斗中途暂停、自己接手操作。

做法上不能破坏 ok-ww 自带的增量更新，上游以后的修复和新角色还要能跟上。

## 2. 目标

1. 在本地 ok-ww 上提供 〔用户定〕：
   - **角色代码页 + 在线工坊**：队伍列表、多份代码存档、编辑、导入/内置切换、工坊浏览/筛选/下载、导出分享（用 coco-ww 的实现）。
   - **队伍代码加载**：认出队伍后，把三个角色换成队伍代码里的类。
   - **31 支内置队伍代码** 和它们依赖的 **MacroKit**。
   - **精确等待**：队伍代码的宏等待不插战斗判定；暂停（含游戏最小化、前台模式下游戏不在前台）时立即松开程序按住的键，恢复后宏从头跑。
   - **按键记录**：记住程序自己按住的键/鼠标，暂停、脱战、角色倒地、停任务、换队时统一松开，不碰用户自己按的键。
   - **按 F 开战**：挑战/副本里检测到物理 F 后直接进入战斗，带保护期；三项设置放在自动战斗卡片里。
   - **战斗中换队检测**：同一场战斗里队伍栏换人（如海墟上下半过图）时重新认人、换对应队伍代码；顺带补认开战时没认出的格子。
2. **不改动 pyappify 更新清单里的任何文件** 〔用户定：不下整包〕，增量更新照常。
3. **上游更新后自动适配** 〔用户定：启动时自动合并〕：
   - 上游没动 5 个战斗文件 → 照常启用，用户无感。
   - 动了 → 启动时自动三方合并；合并干净且通过校验就启用，并提示「已自动合并上游 vX 的改动」；否则本次按纯上游运行并提示暂停原因。

## 3. 非目标（明确不带）

coco-ww 的这些东西都不搬：
- 重写过的约 40 个内置角色（`src/char/*.py` 的 coco 版本）。
- 30 秒单次上场硬超时（`perform_watch` / `CharPerformTimeout` / `native_perform` 相关）。
- 防饿死切人（`_starvation_guard_*`、`STARVE_*`、`MAIN_DPS_MAX_WAIT`）、`switchable`。
- 刷 4C 残血判活、看到声骸二次确认（`boss_still_alive`、`END_CONFIRM_SECONDS`、血条判定重构）。
- coco 的协奏读数改动（`con_ring.py`、`con_hud_visible`）、CD 读数、放技能超时（`NATIVE_SKILL_TIME_OUT`、`LIBERATION_CLICK_TIME_OUT`）、`hold_key`/`hold_mouse`/`tap_until`/`attack_while` 等原生角色工具。
- 跑轴记录与复盘（`src/recorder/`）、自动打本（深塔/矩阵/海墟任务、`EndgameTab`、`src/endgame/` 里除下面列出的两个数据模块之外的全部）、首页、仪表盘。
- 角色库（`src/endgame/roster.py`）〔Claude 定〕：导出队伍时命座改为手填。
- `timer_precision`（计时精度日志）、`foreground_input`、`log_feed`、coco 的在线更新。
- `BaseWWTask.note_team_hud`（MacroKit 会退回自己记 HUD 的路径）。
- coco 对 `ok/`（ok-script 框架）的任何改动。

## 4. 反目标（做出来但算失败的情况）

- 钩子或合并出任何错误导致 **ok-ww 启动失败**。钩子必须在出错时退回正常加载。
- **新旧混用**：5 个战斗文件必须全部用合并版，或全部用上游原版，不能一部分一部分。
- **没有队伍代码的队伍打法变了**。例外：被打断时松开程序按住的键，以及几处「出异常也保证松键」的修复。
- 改动了清单内的任何文件（`working` 下或 `python` 下），导致增量更新失败、改下整包。
- 松开了用户自己按住的键。
- 合并失败时一声不吭：用户必须能在界面上看到 coco 功能是暂停的，以及为什么暂停。

## 5. 已知事实与约束

### 5.1 本地安装

| 项 | 值 |
|---|---|
| 安装根 | `H:\ok-ww`（启动脚本 `ok-ww.cmd`、`ok-ww-updater.cmd` 在这里） |
| 应用目录 | `H:\ok-ww\data\apps\ok-ww` |
| 源码 / 运行目录 | `...\working`（`main.py` 所在，启动时的 cwd） |
| Python | `...\python`，CPython 3.12.10 完整版（不是 embeddable）。site 正常加载，`Lib\site-packages\pywin32.pth` 已在用 `.pth` 机制 |
| 清单 | `...\pyappify-package.json`，`version: v3.8.26`，7340 个文件（`working/` 下 790 个，`python/` 下其余） |
| 启动 | `ok-ww.cmd` 先请求管理员权限，设 `PYTHONNOUSERSITE=1` 等，cd 到 `working`，`pythonw.exe main.py` |
| 测试工具 | 内置 Python 没有 pytest，用 `python -m unittest` |
| git | 本机有 Git for Windows |

### 5.2 更新器行为（读 `working/pyappify/package_apply.py` 得出）

- 两个版本清单里都没有的文件（用户数据、设置、日志）**永远不碰**。新增文件放进 `working` 或 `python` 都安全。
- 增量更新只核对它要写或删的文件；但写完后 `verify()` 会核对**新清单里每个文件的大小**，任何一个不对就整体回滚，改下整包。所以只要改过任何一个清单内文件，每次更新都会下整包，并把那个文件换回上游版本。
- 安装根下的启动脚本，更新器不动。
- 更新器自己用 `python -I package_apply.py` 运行，site-packages 里的 `.pth` 在这个进程里也会执行。`python -m pyappify.package_update` 运行时 `PYTHONPATH=working`。钩子在这两种进程里必须什么都不做。
- 更新方式是 ok-ww 设置里的「手动更新 / 自动更新」。本设计两种都支持，不需要改。

### 5.3 上游节奏

v3.8.1 到 v3.8.26 共 26 次发版：只动了 `config.py` 的 6 次；动了 5 个战斗文件中任意一个的 8 次（约三分之一）；其余没动。

### 5.4 参考源码（实现时放到 `ref/`，不进 git）

| 名称 | 来源 | 用途 |
|---|---|---|
| coco-ww | `https://github.com/wk321425/coco-ww`，提交 `25c80da`（v2.0.2） | 要移植的代码、内置队伍、头像、翻译、测试 |
| 上游 v3.8.0 | `https://github.com/ok-oldking/ok-wuthering-waves` tag `v3.8.0` | coco-ww 的分叉点，看 coco 改了什么 |
| 上游 v3.8.26 | 同上 tag `v3.8.26` | 和本地 `working` 一致；带 `tests/` 回归测试 |

coco-ww 和上游都是 AGPL-3.0，个人使用。

### 5.5 兼容性调研结论

- 对 31 支内置队伍和工坊 71 个压缩包（共 399 个文件）做了静态扫描：工坊代码用到的方法名在 3.8.26 里都有；内置队伍缺的全部在 `MacroKit.py`。MacroKit 自己依赖的框架内容（如 `BaseCombatTask.con_colors`）3.8.26 都有。只核对了名字，行为要实机验证。
- 工坊页需要的 12 个 `ok.ui.qt.kit.*` 等框架界面模块，3.8.26 都有。
- 工坊页的 198 处界面文字走 `tr()`，键是英文，中文在 coco 的 `i18n/*/LC_MESSAGES/ok.mo`。ok-ww 的翻译文件在清单里，不能改。
- 精确等待需要的 `executor.pause_start`、`executor.blocked_by_pause()`、`task.in_sleep_check`，3.8.26 都有。
- 按 F 开战需要的 `absorb_echo_text`、`f_search_box`、`Labels.pick_up_f_hcenter_vcenter`、`is_open_world_auto_combat`、`middle_click`、`hwnd.is_foreground`，3.8.26 都有。
- 3.8.26 的 `AutoCombatTask.py` 和 v3.8.0 完全相同。

## 6. 方案比较

| 方案 | 做法 | 结论 |
|---|---|---|
| A. 直接改清单内文件，更新后补回 | 在 `working` 里改 6 个文件；更新后脚本补回 | 否决：每次更新都会下整包，挂钩被覆盖 |
| B. 做成 ok-ww 插件（`ok_import`） | 运行时给核心类打补丁 | 否决：`config.py` 里 `'plugin': False`，还是得改清单内文件；运行时改 6 个核心类更脆、更难查 |
| C. 「更新并补回」包装脚本 | 先还原原文件 → 更新 → 补回 | 否决：只有走这个脚本才不下整包，在 ok-ww 里点更新照样下整包 |
| **D. 运行时替换（选定）〔用户定〕** | 原文件不动；`.pth` 启动钩子在导入时换成合并版；`config` 加载后追加登记项 | 增量更新照常；上游没动这几个文件时零维护 |

冲突策略：**启动时自动合并（选定）〔用户定〕**；另一选项是「先暂停、用户确认后再合并」。

## 7. 设计

### 7.1 总体

```
Python 启动
  └─ site-packages/coco_merge.pth → import coco_merge_boot        （新文件，清单外）
        └─ 把 H:\ok-ww\coco-merge\runtime 加进 sys.path，安装 import finder
ok-ww 启动 (main.py)
  ├─ import config          → 正常加载，之后追加工坊页 / F 开战兼容任务的登记
  ├─ import src.char.CharFactory / BaseChar / task.BaseCombatTask / combat.CombatCheck / task.AutoCombatTask
  │     → 启用：从 coco-merge/versions/<版本>/merged/ 加载合并版
  │     → 暂停：放行，加载 working 里的上游原版
  └─ import src.char.CustomCharLoader、src.gui.CharacterCodeTab、src.combat.MacroKit …
        → 不管启用还是暂停，都从 coco-merge/overlay/ 加载
```

### 7.2 目录布局 〔Claude 定〕

```
H:\ok-ww\coco-merge\
  README.md                 给用户：是什么、怎么装/卸、出问题看哪里
  安装.cmd  卸载.cmd  重新合并.cmd   （都用 ..\data\apps\ok-ww\python\python.exe 跑对应 .py）
  tools\install.py  uninstall.py  remerge.py
  runtime\coco_merge\       钩子、状态、合并、校验（会被 sys.path 引入）
  site\coco_merge_boot.py   安装时拷进 site-packages 的引导文件模板
  site\coco_merge.pth       一行：import coco_merge_boot
  overlay\src\...           新增模块（7.10）
  overlay\i18n\<locale>\LC_MESSAGES\ok.mo   coco 的翻译（7.12）
  data\custom_teams\...     31 支内置队伍（安装时拷进 working）
  data\char_heads\*.png     60 张头像（安装时拷进 working\assets）
  versions\v3.8.26\base\<相对路径>     上游原版的 5 个文件
  versions\v3.8.26\merged\<相对路径>   合并版的 5 个文件
  versions\v3.8.26\meta.json           来源、各文件 sha256、生成方式（手工/自动）
  state.json                现行版本、模式、最近事件、失败记录（不进 git）
  logs\                     钩子日志、合并记录（不进 git）
  ref\                      参考源码（不进 git）
  tests\                    unittest
  docs\
```

`<相对路径>` 相对于 `working`，例如 `src/task/BaseCombatTask.py`。

### 7.3 启动钩子

- `coco_merge.pth`（放 `python\Lib\site-packages\`）只有一行：`import coco_merge_boot`。
- `coco_merge_boot.py`（同目录）：安装脚本写入 coco-merge 的绝对路径常量。整个文件包在 `try/except BaseException` 里，出错只写日志（`coco-merge\logs\boot.log`，写不了就算了），绝不抛出。逻辑：coco-merge 目录不存在就直接返回；把 `runtime` **追加**到 `sys.path` 末尾；`import coco_merge.hook; coco_merge.hook.install()`。
- `install()` 只往 `sys.meta_path` 最前面插一个 finder，重复调用无副作用。`.pth` 阶段不做任何判断和文件读取，保持启动开销接近零。

### 7.4 Finder 行为

拦截两类模块名：
- **目标模块**（5 个）：`src.char.CharFactory`、`src.char.BaseChar`、`src.task.BaseCombatTask`、`src.combat.CombatCheck`、`src.task.AutoCombatTask`。
- **overlay 模块**：`overlay\src\` 下所有模块和包（启动时建索引）。
- 另外单独处理 `config`（7.5）。

**生效条件**（不满足就返回 `None`，交给正常导入）：
1. 进程是 ok-ww 本身：`sys.argv[0]` 解析后是 `working\main.py` 或 `working\main_debug.py`；或者设置了环境变量 `COCO_MERGE_FORCE_VERSION`（供校验子进程和测试用）。
2. `working` 路径取自 `state.json`；该模块的正常查找结果（用 `importlib.machinery.PathFinder.find_spec`）位于这个 `working` 下（路径比较用 `os.path.normcase`）。overlay 模块则要求 `sys.modules['src'].__path__` 包含这个 `working\src`。

**目标模块**：模式为「启用」时，用 `spec_from_file_location(fullname, <merged 文件>)` 返回合并版。`__file__` 指向 coco-merge 里的文件，报错堆栈也就指向实际运行的代码。模式为「暂停」时返回 `None`。

**overlay 模块**：始终从 overlay 返回（包要设 `submodule_search_locations`）。如果 `working` 里也出现了同名模块（上游以后新增了同名文件），记一条警告日志，仍用 overlay 的。

**任何异常**：记日志，返回 `None`。

**模式判定**（7.6）在**本进程第一次**拦截到 `config` 或任一目标模块时做一次，加锁，结果缓存到进程结束。热重载（`importlib.reload`）沿用缓存的模式。

### 7.5 `config` 追加

不替换 `config.py`。拦截 `config` 时，用一个包装 loader：先执行真实的 `working\config.py`，然后修改模块里的 `config` 字典：
- 启用时：`custom_tabs` 追加 `["src.gui.SafeCharacterCodeTab", "SafeCharacterCodeTab"]`；`trigger_tasks` 追加 `["src.combat.FKeyStart", "FStartCombatTask"]`（隐藏的兼容壳，持宏的队伍代码按类名找它读按 F 设置）。
- 暂停时：只追加 `SafeCharacterCodeTab`。不登记 `FStartCombatTask`：上游的 `AutoCombatTask` 没有 `f_start_enabled`，登记了会出错；找不到这个任务时，队伍代码会按「开、0 秒」处理。

**为什么要登记外壳页**：3.8.26 的 `ok/ui/qt/MainWindow.py` 对 `custom_tabs` 里的每一项直接 `init_class_by_name(...)` 实例化，外面没有 try/except。页面构造只要抛一次异常，主窗口就起不来，违反反目标。所以登记 overlay 里的 `SafeCharacterCodeTab`（继承 `ok.ui.qt.widget.CustomTab`，提供 `name`、`icon`、`add_after_default_tabs`）：它在自己的构造函数里 try/except 地导入并创建真正的 `CharacterCodeTab`，嵌进自己的布局；失败时显示一段错误说明（异常摘要和日志位置），并写日志。外壳页自身只依赖 3.8.26 一定有的东西。
- 键不存在就建空列表；已经有同名项就不重复加。
- 这一步出错只记日志，不影响 `config` 本身。

上游改 `config.py` 不影响本设计，因为我们不替换它。

### 7.6 模式判定（启用 / 暂停）

1. `state.json` 里 `disabled: true`（用户手动关）→ 暂停。
2. 计算 `working` 里 5 个目标文件的 sha256，和现行版本 `versions/<active>/meta.json` 里的 base 哈希比对：**全部相同** → 启用。
3. 有不同 → 走 7.7 自动合并。成功 → 启用（新版本）；失败 → 暂停。
4. 环境变量 `COCO_MERGE_FORCE_VERSION=<版本目录>` 时直接用该目录、跳过合并（校验子进程和测试用）。

结果写入 `state.json` 的 `mode`、`last_event`，并写日志。对外提供 `coco_merge.status()`，返回 `{mode, active_version, upstream_version, last_event, acknowledged}`，供界面用。

### 7.7 启动时自动合并

1. 读 `data\apps\ok-ww\pyappify-package.json` 的 `version`，记为 V。
2. 如果 `versions/V` 已经存在，且它的 base 哈希和当前 5 个文件一致 → 直接把现行版本切到 V，不用合并。
3. 如果 `state.failed[V]` 存在，且记录的「合并输入指纹」（旧 base、旧 merged、当前上游 5 个文件的哈希）和这次相同 → 不重试，直接暂停。`重新合并.cmd` 会清掉这条记录。
4. 找 git：`shutil.which("git")`，再试 `C:\Program Files\Git\cmd\git.exe`。找不到 → 失败，原因「找不到 git」。
5. 逐个文件处理：上游文件和旧 base 相同 → 候选 merged 直接沿用旧 merged；不同 → `git merge-file -p <旧 merged> <旧 base> <当前上游>`。退出码 0 表示干净；大于 0 表示有冲突，整体失败；小于 0 表示出错，整体失败。
6. 把候选写到 `versions/V.tmp/`：base 是当前上游的副本，merged 是合并结果，再写 `meta.json`。
7. **校验**（子进程）：用 `python.exe`（不是 `pythonw.exe`），加 `CREATE_NO_WINDOW` 避免弹黑框；cwd 设为 `working`；环境变量 `COCO_MERGE_FORCE_VERSION=V.tmp`，并把 `PYTHONPATH` 设为 coco-merge 的 `runtime` 目录（安装前、或者 `.pth` 不在时也要能跑）；超时 180 秒；运行 `python -m coco_merge.validate`：
   - `import config`，确认已经追加 `SafeCharacterCodeTab`。
   - 导入 5 个目标模块，确认 `__file__` 在候选目录里。
   - 标记检查：`CharFactory.apply_team_char_classes`、`BaseChar.precise_wait`、`BaseChar.release_inputs`、`BaseCombatTask.release_held_inputs`、`BaseCombatTask.detect_team_changed`、`CombatCheck.f_grace_hold`、`AutoCombatTask.should_start_combat_by_key` 都存在。
   - 导入 overlay 里的 `CustomCharLoader`、`MacroKit`、`FKeyStart`、`Workshop`。
   - 运行快速单测子集（不涉及 GUI，目标 30 秒内）。
   - 退出码 0 才算通过。
8. **通过**：把 `V.tmp` 重命名为 `V`，`active_version = V`，`last_event = {type: "merged", from, to: V, files: [改动的文件], time}`，`acknowledged = false`，模式为启用。
9. **失败**：删除 `V.tmp`。把冲突输出（带冲突标记的文件）或校验输出存到 `logs/merge-V-<时间>/`。`failed[V] = {reason, fingerprint, log_dir}`，`last_event = {type: "paused", reason, version: V}`，本次模式为暂停。
10. 用文件锁（`logs/merge.lock`）防止两个进程同时合并。拿不到锁就按暂停处理，不阻塞启动。
11. 合并加校验在界面出现之前执行，可能让启动多出十几秒；只在上游动了这 5 个文件之后的那一次启动发生。

`versions/<V>` 是运行时生成的，不会自动提交 git；需要时人工 `git add` 留档。

### 7.8 提示 〔Claude 定〕

- **角色代码页顶部横幅**，内容来自 `coco_merge.status()`：
  - 启用，且 `last_event` 是没确认过的 merged：蓝色提示「已自动合并上游 vX 的改动（改动文件：…）」，带「知道了」按钮，点后写 `acknowledged = true`。
  - 暂停：橙色警告，写明原因（有冲突的文件、校验失败、找不到 git、用户关闭）和后果：队伍代码不会在战斗里生效，按 F 开战、换队检测、精确等待都不可用。附处理办法：运行 `H:\ok-ww\coco-merge\重新合并.cmd`，或者把 `logs` 里的合并记录发给 Claude。
- 角色代码页创建时，用 ok 的 Logger 记一行状态，让 `ok-script.log` 里也能看到。
- 暂停时角色代码页照常可以打开，可以浏览、下载、编辑，只是不在战斗里生效。

### 7.9 五个战斗文件的合并内容

初始的 `versions\v3.8.26\` 由实现者**手工移植**生成（`meta.json` 标注 `manual`）。此后的版本才由 7.7 的自动合并生成。

**字节级要求**：
- `base` 是本地 `working` 里文件的**原始字节**副本，不是 git 检出的版本。实测本地 5 个目标文件是 LF、`config.py` 是 CRLF（git 检出的上游源码换行取决于 `core.autocrlf`，不能拿来当 base）。实现时先确认它们和上游 tag v3.8.26 的内容一致（忽略换行符差异）。
- `merged` 必须和 `base` 保持同样的换行（跟 base 走，不得混用）和编码（UTF-8，有没有 BOM 跟着 base 走）。否则 `git merge-file` 会把每一行都当成冲突。
- 仓库里给 `versions/**`、`overlay/**`、`data/**` 配上 `.gitattributes` 的 `-text`，保证 git 不改字节。`__pycache__/` 进 `.gitignore`。

以 3.8.26 的文件为底，**只移植下面列出的部分**（来源：coco `25c80da` 的同名文件；对照 `ref` 里 v3.8.0 → coco 的 diff 定位）。其余行为保持 3.8.26 原样。

**`src/char/CharFactory.py`**
- 导入 `get_team_key, load_team_char_class, normalize_team`（来自 `src.char.CustomCharLoader`）。
- `_find_registered_char(task, box, info, threshold=0.6)`：加阈值参数，默认值保持 0.6。
- `get_char_by_pos`：复核旧角色时用 `threshold=0.85`（换队检测提交 `24fc455` 的一部分，防止已经换下的角色被当成还在）。
- `apply_team_char_classes(task, chars)`：照 coco 版本，包括 `team_code_overrides` 的 `getattr` 读取（没有就是 `None`），以及同队热重载时保留状态的 `same_team_prefix` 判断（提交 `11df4a7`）。

**`src/char/BaseChar.py`**
- 导入 `FinishedException`；常量 `PRECISE_WAIT_SLICE = 0.05`；`class PreciseWaitPaused(BaseException)`；函数 `precise_wait_blocked(executor)`。
- `perform()` 包一层：记录 `task.precise_perform = (self, executor.pause_start)`。捕获 `PreciseWaitPaused` 时：`release_inputs()`，再 `task.executor.next_frame()`。捕获 `BaseException` 时：`release_inputs()` 后重新抛出。`finally` 里恢复之前的 `precise_perform`。**不带** `perform_watch` 和 `CharPerformTimeout`。
- `release_inputs(wait_pause=True)`、`precise_wait(sec)`、`_stop_precise_wait_if_paused(executor)`。
- 「出异常也保证松键」〔Claude 定〕：`heavy_click_forte`、`continues_right_click`、`heavy_attack` 改成 `try/finally` 松键。**不带** coco 在这些循环里额外加的 `next_frame()`。

**`src/task/BaseCombatTask.py`**
- 从 `CharFactory` 导入 `_find_registered_char, apply_team_char_classes, char_dict, char_names, get_char_by_pos`。
- **按键记录**：`_held()`；重写 `send_key_down`、`send_key_up`、`mouse_down`、`mouse_up`，记账后调用 `super()`，签名和 3.8.26 的 `ok/task/task.py` 一致；`release_held_inputs(wait_pause=True)`。
- **换队检测**：`class TeamChangedException(BaseException)`；类属性 `auto_refresh_team = False`、`TEAM_CHECK_INTERVAL = 1.5`、`TEAM_OLD_KEEP_THRESHOLD = 0.72`、`TEAM_NEW_CONFIRM_THRESHOLD = 0.80`、`TEAM_SINGLE_SWAP_THRESHOLD = 0.85`；`__init__` 和 `do_reset_to_false` 里初始化/重置 `_team_check_at`、`_team_change_streak`、`_team_change_sig`、`_team_check_in_progress`；`detect_team_changed(force=False)`；`check_team_changed(force=False)`。
- 调用 `check_team_changed()` 的位置：`sleep_check()` 开头（在 `skip_combat_check` 判断之前）、`check_combat()` 开头、切人等待循环里（`check_combat()` 之后），以及新增的 `next_frame()` 重写（`in_sleep_check` 时跳过，然后 `return super().next_frame()`）。**不带** `check_perform_watch`。
- `combat_once`：捕获 `TeamChangedException` → `self.chars = [None, None, None]`。
- `load_chars`：认完三个人、处理完队伍人数之后，在 `reset_state` 循环之前，调用 `apply_team_char_classes(self, self.chars)`。
- **不带**：防饿死、`switchable`、`perform_watch`、协奏读数改动、`con_colors` 搬家、传送点和 `set_key` 改动（这两处上游已经有等价修复）。

**`src/combat/CombatCheck.py`**
- 从 `src.combat.FKeyStart` 导入 `GRACE_LOG_INTERVAL, GRACE_TARGET_INTERVAL`。
- `__init__`：`self._f_grace_since = -1.0`、`self._f_grace_log = 0.0`；`reset_to_false`（或 `do_reset_to_false`）里把 `_f_grace_since` 重置为 -1。
- 新方法：`should_start_combat_by_key()` 默认返回 False；`start_combat_by_key()` 默认返回 False；`f_grace_limit_seconds()` 默认返回 0.0；`f_grace_hold()` 照 coco 实现。
- `do_check_in_combat` 开头：`if not self._in_combat and self.should_start_combat_by_key(): return self.start_combat_by_key()`。
- 3.8.26 的 `target_enemy` 结构变了（有 `target_visible()` 和云游戏分支）：在第一次 `if self.target_visible(): return True` 之后、重新锁敌之前，插入 `if self.f_grace_hold(): return True`。保护期结束：`target_visible()` 返回 True 时（PC 和云游戏都算）把 `_f_grace_since` 置为 -1。实现方式由实现者定，例如像 coco 那样把 `has_target` 拆成 `has_target`（结束保护期）和 `find_target`，或者在 `target_visible` 里处理。
- **不带**：`END_CONFIRM_SECONDS`、`boss_still_alive`、`has_boss_health_bar`、`_health_bar_min_size` 的重构。

**`src/task/AutoCombatTask.py`**（3.8.26 和 v3.8.0 相同，可以以 coco 版本为蓝本，去掉不带的部分）
- 按 F 开战：`F_START_KEY / F_DELAY_KEY / F_GRACE_KEY` 三个配置项（默认 True / 0.0 / 10.0）和中文说明；`ABSORB_PROMPT_WINDOW`、`F_PROMPT_REREAD_INTERVAL`；属性 `f_start_enabled`、`f_start_delay`、`f_grace_limit`；方法 `f_grace_limit_seconds`、`on_create`（启动 `f_key_watcher`）、`is_game_foreground`、`last_f_press`、`drop_pending_f_press`、`find_f_prompt`、`f_prompt_is_absorb`、`note_f_prompt`、`pressed_to_absorb`、`should_start_combat_by_key`、`start_combat_by_key`；`enable`、`combat_end` 的重写；`_f_consumed`。
- 换队检测：`auto_refresh_team = True`；战斗循环开头 `self.check_team_changed()`；捕获 `TeamChangedException` → `BaseCombatTask.combat_end(self)`、`reset_auto_combat('team changed')`、`return`；`current_char is None` 时同样处理。
- **不带**：`timer_precision`。

### 7.10 overlay 模块

以 coco `25c80da` 为准拷贝，必要时改造：

| 模块 | 处理 |
|---|---|
| `src/char/CustomCharLoader.py` | 原样。核对 `SHARED_TEAM_MODULES` 指向 overlay 里的 MacroKit；队伍目录相对 cwd，落在 `working\configs\custom_teams` |
| `src/char/Workshop.py`、`TeamDetails.py`、`TeamVariants.py` | 原样 |
| `src/gui/SafeCharacterCodeTab.py` | **新写**：7.5 的外壳页，构造失败时显示错误而不是抛出 |
| `src/gui/CharacterCodeTab.py` | 改造：头像函数改从 `team_heads` 导入；`apply_team_char_classes` 的导入改成容错（暂停时上游 CharFactory 没有这个函数），失败时给一个什么都不做的替身；加 7.8 的横幅；`tr` 加 7.12 的兜底；`src.endgame.roster` 保持现有的 try/except（不带 roster，导出时命座手填） |
| `src/gui/team_heads.py` | **新写**：从 coco `src/gui/EndgameTab.py` 抽出 `screen_ratio`、`head_pixmap`、`team_strip`，以及它们用到的常量、缓存和私有辅助函数，不引入 EndgameTab 的其他内容 |
| `src/gui/team_details_i18n.py` | 原样 |
| `src/combat/MacroKit.py`、`AxisWatch.py`、`FKeyStart.py` | 原样 |
| `src/net_ssl.py` | 原样（`truststore`/`certifi` 是可选依赖，没有就退回系统默认） |
| `src/endgame/__init__.py`、`characters.py`、`axis_catalog.py` | 原样（工坊的配置卡片要用） |

要求：overlay 模块不能直接或间接导入第 3 节列出的不带的模块。用依赖扫描加导入测试保证这一点。

### 7.11 数据文件（安装时拷贝，已存在就不覆盖）

- `working\configs\custom_teams\<队伍目录>`：coco 的 31 支内置队伍。目标目录已存在的跳过，不覆盖用户改过的版本。
- `working\assets\char_heads\*.png`：60 张头像。
- 这些都在清单外，更新不会碰。卸载时默认保留，`--purge` 才删除。

### 7.11a 默认设置 〔Claude 定〕

- 按 F 开战默认开启，等待 0 秒，保护期 10 秒，和 coco-ww 一致。用户可以在自动战斗卡片里关掉。
- 换队检测在自动战斗里始终开启（coco-ww 也没有开关）。

### 7.11b 路径覆盖（给测试和沙盒用）

运行时代码里所有路径（coco-merge 根目录、`working`、应用目录、`state.json`）都要能用环境变量覆盖，例如 `COCO_MERGE_ROOT`、`COCO_MERGE_WORKING`、`COCO_MERGE_APP_DIR`。这样单测、合并沙盒、上游回归测试（cwd 是上游 v3.8.26 的检出目录）都能在不碰真实安装的情况下跑。具体变量名由实现者定。

### 7.12 翻译 〔Claude 定〕

overlay 模块里的 `tr(key)` 查找顺序：先 `og.app.tr(key)`；结果等于 key（ok-ww 没有这条译文）时，按当前语言（`og.app.locale.name()`）查 `overlay\i18n\<locale>\LC_MESSAGES\ok.mo`（拷自 coco，用 `gettext.translation` 加载并缓存）；还没有就返回 key。实现成一个公共函数放在 overlay 里，各模块共用。自动战斗卡片里按 F 开战的设置项名和说明本身就是中文，不用处理。

### 7.13 安装、卸载、重新合并

- **安装**（`安装.cmd` 调 `tools\install.py`，幂等）：
  1. 检查：`working` 里 5 个文件的哈希必须等于 `versions\<当前上游版本>\base`；不等就先走一遍 7.7 合并，失败则中止并说明原因。
  2. 写 `state.json`（记录 `working`、应用目录、`active_version`）。
  3. 拷贝数据文件（7.11）。
  4. 把 `coco_merge_boot.py`（写入 coco-merge 路径）和 `coco_merge.pth` 写进 `python\Lib\site-packages\`。
  5. 用和 7.7 第 7 步相同的方式跑一次校验（指向现行版本）。
  6. 输出总结。
- **卸载**（`卸载.cmd`）：删除 site-packages 里的这两个文件，`state.json` 标记为已卸载；数据文件保留，除非加 `--purge`。
- **重新合并**（`重新合并.cmd`）：清掉 `failed` 记录，用 7.7 同一套代码立即合并加校验，在控制台输出过程；成功后提示重启 ok-ww。
- 三个 `.cmd` 都用相对路径找 `..\data\apps\ok-ww\python\python.exe`，不需要管理员权限（`H:` 盘对用户可写，实现时确认）。

## 8. 验证

1. **coco-merge 自身的单测**（unittest）：
   - finder：判定逻辑；全部替换或全部放行；在非 ok-ww 进程里不生效；出异常时退回正常导入；overlay 的包和子模块能正常加载。
   - `config` 追加：幂等；暂停时只追加角色代码页。
   - 合并：干净合并后切换版本；有冲突时暂停并保存记录；校验失败时暂停；找不到 git 时暂停；同样的输入失败过不重试；`重新合并` 会清掉失败记录。
   - 合并的测试在临时沙盒目录里构造假的 `working` 和应用目录，不碰真实安装。
2. **移植 coco 的测试**并按需改造：`test_precise_wait`、`test_f_key_start`、`test_team_refresh`、`test_team_code`、`test_macrokit`、`test_team_details`、`test_net_ssl`。`test_macrokit_hud_watchdog` 依赖不带的 `note_team_hud`，只保留和 MacroKit 自身回退路径有关的用例，或者整个不移植并说明原因。
3. **上游回归**：上游 v3.8.26 的 `tests/` 先在纯上游下跑一遍，得到基线（哪些通过、哪些失败）；再在启用合并版的情况下跑同一套。两次通过的集合必须一致，重点是 `TestAutoCombatTask`、`TestBaseCombatTask`、`TestCombatCheck`、`TestCD`、`TestCon`、`TestChar`、`TestCloudCombatTarget`、`TestOneTimeCombatRestart`。
4. **真机启动冒烟**：安装后启动 ok-ww，确认窗口能起来、出现角色代码页、日志里有 coco-merge 状态行、关闭时正常退出。`ok-ww.cmd` 会弹管理员权限确认，实现者自己启动不了的话，请用户点一次并确认结果。
5. **用户实机检查清单**（实现完成后交给用户）：
   1. 角色代码页能打开，工坊列表能加载，能下载一支队伍。
   2. 一支有队伍代码的队伍能正常打。
   3. 中途暂停：按住的键立刻松开；恢复后宏从头跑。
   4. 深塔或矩阵里按 F 立即开打；大世界里按 F、捡声骸不会误触发。
   5. 海墟上下半过图换队后，换成新队伍的打法。
   6. 没有队伍代码的队伍打法和以前一样。
   7. 日常等其他任务不受影响。

## 9. 风险

| 风险 | 说明 / 应对 |
|---|---|
| 队伍代码在 3.8.26 底座上的手感 | 只核对了名字。基类计时和读屏细节和 coco 不同，只能实机发现 |
| 工坊页依赖 coco 那一版的界面框架 | 本地 ok-script 更新；能导入不代表显示完全正常，冒烟和实机时留意 |
| 自动合并「干净」但逻辑不对 | 有校验和快速单测兜底，仍不能完全保证；提示会写明改动了哪些文件，方便回头查 |
| 启动变慢 | 只在上游改了这 5 个文件之后的那一次启动，多十几秒 |
| `.pth` 丢失 | 比如更新器整体换掉 Python 环境。此时 coco 功能消失、角色代码页也没了，界面上看不到原因。README 写明：重跑 `安装.cmd` |
| 依赖 git | 没有 git 时无法自动合并，会暂停并提示 |
| 管理员进程生成的文件权限 | ok-ww 以管理员身份运行，钩子写的 `state.json`、`logs`、`versions` 之后普通权限的脚本可能改不了。实现时确认继承的 ACL，必要时在写入后放宽权限 |
| 上游新增了和 overlay 同名的模块 | overlay 优先，同时记警告日志 |

## 10. 留给实现者的决定

- 5 个文件里每处改动的具体位置和写法（照 7.9 的范围）。
- `team_heads.py` 具体抽出哪些辅助函数。
- 横幅的样式。
- 测试具体怎么改造。
- `state.json` 和 `meta.json` 的具体字段（满足 7.6、7.7、7.8 的需要）。
- 日志格式。

**有疑问时的原则**：拿不准的行为，选「和 3.8.26 原来一样」的那个；任何会让启动失败的路径，都改成退回纯上游。
