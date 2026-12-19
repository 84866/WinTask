# WinTask 更新日志

## V1.0.64 (2026-12-17) — 补退出兜底日志（修订 70，日志梳理第 1 条）

- **加** 会话结束兜底日志：`main()` 的 finally 一律调 `_log_session_end(app, reason)`，`_quit` 已写则去重、否则补一条带退出方式的 shutdown。
- **加** `shutdown(reason=)` 字段；`_quit` 写「托盘菜单退出」并置 `_exit_logged`。
- **加** `main()` 追踪退出原因（正常/SystemExit/Ctrl+C/异常）。强杀不可覆盖（用户态代码来不及跑）。
- **验** `tests/test_session_end_log_rev70.py`（9 例）+ 相邻共 40 例全过。
- **包** 源码包 30.69 MiB / 运行包 18.58 MiB，静态出包未启 EXE。日志梳理其余优化项（合并启动重复写盘、errors.log 轮转、跨零点心跳）未做。

## V1.0.63 (2026-12-16) — 正确性三补丁（修订 69，来自体检 Top3）

- **修** 日报漏发/重发：过点即发（不再卡 17:00 那一分钟）+ 去重日期落配置（`last_sent_date`，重启不重发）+ 对话框保存保留该日期。
- **修** `_save_history` 与追加线程并发吞记录：持 `_log_lock` 浅拷贝快照后再原子写。
- **加** 全局 `threading.excepthook`：后台线程未捕获异常写 `logs/errors.log`（无控制台不再静默）。
- **验** `tests/test_correctness_rev69.py`（11 例）+ 相邻测试共 59 例全过；日报测试改用真实 datetime 子类。
- **包** 源码包 30.69 MiB / 运行包 18.58 MiB，静态出包未启 EXE；源码包内无历史出包脚本。

## V1.0.62 (2026-12-16) — 小尺寸图标清晰度优化（修订 68）

- **修**：任务栏/标题栏/托盘图标显示差（三个叠加根因）：
  - ICO 小帧（16~64）由红瓣时钟缩小改为白描边红沙漏方案，去细时钟刻度；16px 白像素占比 0→17.1%，沙漏轮廓清晰可辨。大帧（128/256）保留用户确认的红瓣时钟。
  - 托盘图标从 256→64 两次缩放改为直接取 64 帧，细节不再丢失。
  - `iconbitmap(default=)` 改为直接 `iconbitmap(ico)`（发 WM_SETICON），新增 Toplevel hook 让所有弹窗自动设同一图标。
- **验**：`tests/test_icons_clarity_rev68.py`（9 例）+ 图标测试共 14 例全过；WM_GETICON 实证主窗+弹窗图标句柄有效。
- **包**：源码包 30.68 MiB / 运行包 18.57 MiB，静态出包未启 EXE。旧 ICO 备份在 `新图标_待替换/旧图标备份_v2/`。

## V1.0.61 (2026-12-16) — 每日报告 P0（修订 67）

- 新增「设置 → 每日报告设置」：开关/时间/星期(含全选七天)/内容/仅异常/CSV/测试发送。默认关闭、工作日、17:00。
- 挂 1 秒 tick 到点当天只发一次；按组汇总+失败明细+WinTask 自身重启次数；CSV 附件(utf-8-sig)。
- notifier 加 build_daily_report/send_report/_send 附件支持。新增 test_daily_report_rev67(10例)。
- 静态出包两种包，未启 EXE。P1(内存/进程监控)未做，界面标注待 P1。

## V1.0.60 (2026-12-16) — 全部图标更换为沙漏时钟（修订 66）

- 采用「红瓣时钟_v2_环内版」：原 LOGO 上下红瓣成沙漏 + 白色时钟，保留手绘质感。
- WinTask.ico 9 帧（16~256，≤40 简化版防糊）、logo.png 256 RGBA 透明；白底转透明 + 预乘 alpha。
- 覆盖 EXE 文件图标 / 标题栏 / 任务栏 / 各 Toplevel / 侧栏 logo / 托盘图标。旧图标已备份。
- ExtractIconExW 实测 EXE 内嵌图标有效。静态出包两种包，未启 EXE。

## V1.0.59 (2026-12-16) — 修复邮件 DH_KEY_TOO_SMALL（修订 64）

- notifier.py 新增 smtp_ssl_context()：SECLEVEL=1（兼容弱 DH）+ check_hostname=False（兼容域名不符证书），保留 CERT_REQUIRED（证书链仍验证）。
- SSL / STARTTLS 两分支都传该 context。真实握手实测通过（TLSv1.2）。
- 新增 test_smtp_seclevel_rev64.py；相邻邮件测试 61 例全过。静态出包两种包，未启 EXE。

## V1.0.58 (2026-12-16) — 修复托盘单击无反应（修订 63）

- 根因两个静默 bug：托盘回调在后台线程调 root.after 抛 RuntimeError 被吞；Tk 无 winfo_state() 方法（应 state()）AttributeError 被吞。
- 修复：托盘回调改投递 queue.Queue，主线程 after(120ms) 轮询执行；toggle 用 root.state()。
- 回归测试改为真实 Tk+pystray 端到端（旧 FakeRoot 测试恰好漏掉真 bug）。30 例全过。
- 源码分享包首次用新名 `WinTask_v1.0.58_源码分享包.zip`；两种包同源。静态出包未启 EXE。

## V1.0.57b (2026-12-16) — 拆分两种分发包（修订 62b，不升版）

- 新增「纯运行包」`WinTask_v1.0.57_运行包.zip`（18.65 MiB，只含 WinTask/+校验.txt，白名单收集），供运维直接双击运行。
- 原 `WinTask_v1.0.57.zip`（30.76 MiB）保留为「源码分享包」供开发者。
- 程序版本不变；不 build、不启动 EXE、不 taskkill。详见 `发布说明.md` 修订 62b。

## V1.0.57 (2026-12-16) — 包瘦身：排除无用的 numpy/OpenBLAS（修订 62）

- `WinTask.spec` excludes 加 numpy/scipy/pandas/matplotlib；出包脚本加"WinTask/ 内不得有 numpy"硬断言。
- ZIP 42.12 → 30.76 MiB（-11.35 MiB），_internal 65.71 → 39.01 MiB，程序本体无 numpy 残留。
- 关键引导文件与 PIL 插件完好，三处 MD5 一致。静态出包（build+pack），未启动 EXE。详见 `发布说明.md` 修订 62。

## V1.0.56 (2026-12-16) — 托盘图标单击显示/隐藏主窗（修订 61）

- 单击右下角托盘图标：窗口隐藏→显示并置前，窗口可见/最小化→收回托盘（toggle）。此前点图标无反应。
- 右键菜单「显示主窗口」统一走 `_bring_to_front()`（deiconify+lift+focus_force），不再只 deiconify。
- 实现：借 pystray `default=True, visible=False` 隐藏菜单项承接单击，与右键菜单语义分离；回调经 `_call_on_ui` 切主线程。
- 静态出包（build+pack），未启动 EXE。详见 `发布说明.md` 修订 61。

## V1.0.55 (2026-12-16) — KPI 卡改单行布局（修订 60）

- **诉求**：KPI 卡标签与数字从上下两行改成同排，标签左、数字右，数值 18pt。
- **改动**：`_build_kpi_row` 加横向 Frame 同排；新增 `FS_KPI_INLINE=18`（不改 `FS_METRIC=24`，别处依赖）；中间 Frame 登记主题。卡高 76→44px，`_update_kpi()` 不动。
- **验证**：新增 `tests/test_kpi_inline_rev60.py`（7 例）+ 相邻 22 例全过。
- **出包**：只 build + pack，不启动 EXE。
- `APP_VERSION`：`V1.0.54` → `V1.0.55`；ZIP：`WinTask_v1.0.55.zip`。

## V1.0.54 (2026-12-16) — 主界面重复信息精简（修订 59）

- **诉求**：时钟/统计/下次执行/运行状态四处重复，用户确认方案 2 中度收敛。
- **改动**：删侧栏大时钟；副标题改「当前筛选：X · 共N条」；任务行下次执行只留相对时间（去重复日期）；底栏 count_lbl 置空；侧栏「进程在线 · 下次」保留（语义不同）。纯展示层，新增 0 个定时器。
- **验证**：新增 `tests/test_dedup_rev59.py`（9 例）+ 相邻 UI 测试 13 例全过。
- **出包**：按用户要求只 build + pack 静态出包，不启动 EXE / 不跑真机验收。
- `APP_VERSION`：`V1.0.53` → `V1.0.54`；ZIP：`WinTask_v1.0.54.zip`。

## V1.0.53 (2026-12-16) — 邮件耗时改为中文时分秒（修订 58）

- **诉求**：邮件「耗时：204s」改为「3分24秒」。
- **改动**：`notifier.py` 新增 `format_duration_hms()`（省略 0 单位、最大到小时）；邮件默认正文 + 自定义模板 `{duration}` 两处同步，口径一致；脏输入不抛异常。日志/历史/气泡仍保留秒数。
- **验证**：新增 `tests/test_duration_hms_rev58.py` + 修正 `test_email.py` 两处旧断言，相关 64 例全绿。
- `APP_VERSION`：`V1.0.52` → `V1.0.53`；ZIP：`WinTask_v1.0.53.zip`。

## V1.0.52 (2026-12-16) — 导出默认目录改为程序目录下 export（修订 57）

- **诉求**：导出配置默认保存到"当前运行程序目录的 export 目录"。
- **改动**：`EXPORT_SUBDIR` 中文「导出」→ 英文 `export`；`_export_default_dir()` 返回 `<BASE_DIR>/export` 并自动创建；对话框文案去掉中文引号；docstring 同步。
- **保留（已确认）**：记住上次导出目录逻辑不动；老「导出」文件夹不删不迁；onedir 下 BASE_DIR 仍取 EXE 所在目录。
- **验证**：新增 `tests/test_export_dir_rev57.py`（6 例）+ `test_export_naming.py` 共 69 例全绿。
- `APP_VERSION`：`V1.0.51` → `V1.0.52`；ZIP：`WinTask_v1.0.52.zip`。

## V1.0.51 (2026-12-16) — 版本号上移：标题栏带版本 + 页头徽标，侧栏移除（修订 56）

- **诉求**：左下角侧栏版本号不显眼，要显示在左上角标题中。拍板口径：方案 A（系统标题栏）+ 页头暖灰底徽标两处都加、左下角移除、文案 `WinTask v1.0.51`。
- **改动**：新增单一来源常量 `MAIN_WINDOW_TITLE`（:261），`root.title()` 带版本；页头「定时任务」右侧加版本徽标（浅/暗两套配色，主题切换回写）；移除侧栏 `sidebar_version_lbl`；`_find_main_window()` 精确匹配改 `startswith()` 前缀匹配（否则单实例唤起静默失效）。
- **连带**：`r58_release.py` launch 标题断言改子串 `"Windows 定时任务工具"`（旧全串断言在新标题下不成立）。
- **验证**：新增 `tests/test_title_version_rev56.py`（10 例）+ 全量 pytest 通过。
- `APP_VERSION`：`V1.0.50` → `V1.0.51`；ZIP：`WinTask_v1.0.51.zip`。

## V1.0.50 (2026-10-09) — 导出配置默认值：范围=全部、SMTP 密码=开启（修订 55）

- **诉求**：整机搬迁 / 备份时每次都要手动改「导出内容」为「全部（含邮件配置）」、再打开「同时导出 SMTP 密码」，太啰嗦。
- **改动**：`ExportConfigDialog` 的「导出内容」默认档改为「全部（含邮件配置）」（`default_scope=EXPORT_SCOPE_ALL`）；「同时导出 SMTP 密码」开关默认开启，且初值跟随范围（只有「全部」档才开）；默认开启后打开对话框即显示红色明文警示条。
- **不变项**：两项均不写回配置；「开关只在『全部』档可用、离开自动关闭」联动不变；未勾选时导出 JSON 无 `password` 键。
- **验证**：新增 `tests/test_export_defaults_rev55.py`（11 例）+ 更新 `tests/test_export_naming.py` 旧默认断言。
- `APP_VERSION`：`V1.0.49` → `V1.0.50`；官方命名 ZIP：`WinTask_v1.0.50.zip`。

## V1.0.49 (2026-10-09) — 修复：节假日日历等应用设置不随「导出 / 导入配置」走（修订 54）

- **报障**：「节假日设置」对话框里编辑的日历，自动保存的 `config/scheduler_config.json` 与「导出配置」JSON 里都没有。
- **根因**：导出端 `_build_export_payload` 硬编码 4 项白名单、导入端 `_import_config` 硬编码 2 项白名单，漏掉 `holidays` / `workdays_makeup` / `catchup_backlog_days` / `groups` / `group_mode`，且静默丢弃（导入日志照写「含设置=True」）。
- **修复**：导出 / 导入共用「排除法」口径 `settings_for_export`（除本机属性 `MACHINE_LOCAL_SETTING_KEYS`、邮件配置、`_` 前缀内部键外全部随配置走）；新增 `_apply_imported_settings`，合并后即时注入调度内核（`set_holiday_calendar`）、同步分组视图（`group_mode`）、同步回溯补跑天数、主题即时生效；主机标识 / 备注仍走独立「同时导入主机标识」勾选项（默认保留本机）。
- **验证**：`tests/test_export_holidays_rev54.py`（13 例，含源码白名单守卫）+ 端到端 `_verify_rev54.py`（真实 Tk，A 导出 → B 导入 → 落盘 → 再导出，16 项全绿）。
- `APP_VERSION`：`V1.0.48` → `V1.0.49`；官方命名 ZIP：`WinTask_v1.0.49.zip`。

## V1.0.48 (2026-10-09) — 侧栏「运行时长」簇（修订 53）

- **侧栏新增「运行时长」簇**（「进程在线」与「版本」之间）：系统已开机（不含睡眠，经 `GetTickCount64` 推算）+ 程序已运行（复用 `self._start_time`，与退出日志同源），各带起算时刻；粒度到「分」（`_fmt_duration_min`），每秒刷新（不新增定时器）。
- 全部颜色经 `self._sb()` 取用并登记 `_theme_sidebar_widgets` / `_rt_fg_widgets`，浅/暗主题切换正常重着色。无调度语义改动。
- `APP_VERSION`：`V1.0.47` → `V1.0.48`；官方命名 ZIP：`WinTask_v1.0.48.zip`。

## V1.0.47 (2026-10-08) — 跳过节假日落位调整 + 排除周末改名 + 置灰态修复（修订 52）

- **界面微调（无调度语义改动）**：「跳过节假日」从「高级选项」折叠区上移至「计划 → 选项」行，与「跳过周末」（原「排除周末」改名）「对齐整点」同排（顺序：跳过周末 → 跳过节假日 → 对齐整点）；「选项」行提升为段级常驻，② 跳过节假日 三周期可见、① ③ 仅「每 N 单位」模式显示。
- **跳过节假日说明挂 hover 提示**（复用既有 tooltip 机制）；高级选项徽章口径由 3 类收紧为 2 类（结束日期 / 排除时间段）。
- **P1 修复**：`widgets.ToggleSwitch` 置灰态改用 `muted` 配色且 `set_state` 立即重绘，置灰/可用视觉可辨。
- **向后兼容**：存档键 `skip_holidays` / `exclude_weekends` 与读写位置不变；旧任务升级无感。
- `APP_VERSION`：`V1.0.46` → `V1.0.47`。

## V1.0.46 (2026-10-08) — 项目更名：WinTask → WinTask（修订 51）

- **纯品牌/命名统一，无功能改动**：`APP_NAME` `WinTask`→`WinTask`；窗口标题/托盘/关于/导出前缀/开机自启注册表项随之更新；单实例互斥 `MUTEX_NAME` 与主机标识环境变量 `WINTASK_HOST_ID`→`WINTASK_HOST_ID` 同步改名；`WinTask.ico`→`WinTask.ico`、`WinTask.spec` 的 `name='WinTask'`（`WinTask/WinTask.exe` + `_internal/`）；文档/设计稿/构建验收脚本路径统一。
- **升级兼容**：`_migrate_legacy_files()` 新增更名迁移分支，首次启动从同级/父级旧 `WinTask*` 目录复制 `config/scheduler_config.json` 与 `history.json`，历史任务不丢失。
- `APP_VERSION`：`V1.0.45` → `V1.0.46`。

## V1.0.45 (2026-10-02) — 侧栏图标几何修复：日志「半张纸」+ 设置「雪花散点」（修订 50）

- **根因**：`widgets.py` 的 `_ICONS` 手绘矢量（`file` / `settings`）几何坐标写漏——`file` 轮廓折线止于 `(6,21)` 未回到起点 `(6,3)`，左边框缺失，渲染成开口 Γ 形「半张纸」；`settings` 为「外圈 + 内圈 + 8 根两头不粘的短线」，窄尺寸退化成一簇散点（雪花）。两类问题读代码看不出来，只有渲染才暴露。
- **修复**：`file` 折线补回收尾点 `(6,3)` 闭合轮廓；`settings` 改「单内圈 r=2.6 + 8 根放射线，内端落在圈外缘」的规整齿轮形（与设计稿一致）。其余 29 个图标零改动。
- **测试**：新增 `tests/test_icons_geometry.py`（5 例，`ast` 静态解析 `_ICONS`，不依赖 Tcl）——「除 10 个本该开口的图标外任何 poly 轮廓必须首尾闭合」+ `file` 闭合含左边框 + `settings` 只能一圈且 8 射线必须探到圈上 + `sun` 射线容差；变异验证（换回旧几何）三项立即转红。
- `APP_VERSION`：`V1.0.44` → `V1.0.45`。

## V1.0.44 (2026-09-30) — 界面微调：侧栏系统时钟 + 页头「下次执行」样式提级 + 侧栏导航文案精简（修订 49）

- **侧栏系统时钟**：底部「进程在线」之上新增 `HH:MM:SS` 系统时钟（`Consolas 24pt bold`，等宽防抖动），挂既有 1 秒刷新定时器，不新增定时器。
- **页头「下次执行」提级**：副标题由单行改为「统计文字 · 下次执行 时间」三段，时间与「下次执行」用主色 + `Consolas 15pt bold`（与右上角大时钟同视觉语言），带秒、沿用 30 秒刷新。
- **侧栏导航文案精简**：`页面`→`概览`、`定时任务`→`任务`、`执行日志`→`日志`（纯文案替换，行高/图标/徽章位置不变）；页头大标题、窗口标题、菜单/工具栏/日志查看器名称保留全称。
- `APP_VERSION`：`V1.0.43` → `V1.0.44`。

## V1.0.43 (2026-09-30) — 跳过节假日：全局日历 + 每任务开关 + 双入口设置（修订 48）

- **跳过节假日（全局日历 + opt-in 开关）**：编辑任务「计划/高级」段新增「跳过节假日」开关（默认关、升级无感、对所有周期类型生效）；`scheduler_core` 新增 `_is_skipped` 共享助手，统一替换 `is_due_now`/`compute_next_scheduled`/`collect_backlog`/`_is_missed` 四处 `skip_dates` 直查，天然堵死「节假日照样跑 / 跳过下一次失效」两类故障；「跳过下一次」「立即执行并跳过」零改动即自动命中正确日期。
- **节假日设置对话框**：菜单「文件 → 节假日设置...」+「设置」对话框按钮双入口；多行编辑 + 实时统计「N 段假期 · 共 M 天」+ 坏行标红拦截不写回；支持 `20260101`/`2026-01-01`/区间 `~` 或 `,`（含端点、自动交换先后）；落在 `scheduler_config.json`，启动注入内核。
- `APP_VERSION`：`V1.0.42` → `V1.0.43`。

## V1.0.42 (2026-09-30) — 完成通知：视为成功的退出码白名单 + 三态文案 + 防卡死超时（修订 47，方案A+D）

- **视为成功的退出码白名单（方案A）**：编辑任务「通知」段新增「视为成功的退出码」输入（默认 `0`，例 `0,255`），白名单内（含 0）一律视为成功——解决 `.bat/.cmd` 末行 `ssh`/`robocopy`/`xcopy` 固定返回 `255/1` 导致正常结束被误判「执行失败」的问题；`executor._parse_success_codes` 容错解析（逗号/分号/空白、支持 `0x` 十六进制、空/全非法回退 `[0]`）。
- **完成邮件三态文案（方案D）**：成功(0)→「执行成功」；白名单命中(非0)→「执行结束（退出码 N，已按约定视为正常）」；其它→「执行失败」。`notifier.build_message` 与 `executor._completion_watcher` 同步三态（`ext["_exit_status"]`）；旧调用方/测试缺省按 `success` 布尔回退，兼容无回归。
- **防卡死超时暴露到界面**：「通知」段新增「防卡死超时」（秒，默认 `0`=不限），实际 `wait_timeout` 作为 `proc.wait(timeout=)` 传入（逻辑此前已有，本次仅暴露）。
- 触发条件「仅成功(退出码0)」/「仅失败(退出码≠0)」语义随白名单联动（=在白名单 / =不在白名单；默认白名单仅 `0` 时与旧行为一致）。
- `APP_VERSION`：`V1.0.41` → `V1.0.42`。

## V1.0.41 (2026-09-30) — 注释关闭「隐藏窗口运行」功能（修订 46）

- **注释关闭隐藏窗口运行**：`task_scheduler.py` 编辑弹窗「通知」段「隐藏窗口运行」勾选行 + 分隔线整段注释，UI 不再显示该开关；回填 / 动作联动 / 落盘 / 执行取参 / 补跑第三参 一并关掉；`executor.py` 取参改 `hidden=False` 且 `startupinfo`（`STARTF_USESHOWWINDOW` / `SW_HIDE`）隐藏实现整段注释（误传 `hidden=True` 也不再隐藏窗口）；专测该开关的断言同步禁用。所有改动标注 `[已禁用]` 与恢复清单。
- `APP_VERSION`：`V1.0.40` → `V1.0.41`。

## V1.0.40 (2026-09-30) — 编辑任务弹窗 UI 微调（分段标题两字 + 分组/动作合并一行，修订 45）

- **分段标题两字化**：`基本信息` → `基本`、`执行计划` → `计划`、`提醒与通知` → `通知`。
- **分组 / 动作类型合并一行**：原各占一整行（约 41px），现改为同一行左右并排（左：分组；右：动作类型），标签列宽 96px、两半 50/50；保留四引用，联动/回填不受影响。
- **默认主题**：沿用「跟随程序当前主题」（浅色默认、暗色可选），无新增主题代码。
- `APP_VERSION`：`V1.0.39` → `V1.0.40`。

## V1.0.39 (2026-09-30) — 编辑任务弹窗单表单改造 + teardown 告警修复（修订 44）

- **编辑任务弹窗单表单**：取消 4 页签，改为单个可滚动表单、4 段直接铺陈（基本信息 / 执行计划 / 提醒与通知 / 高级）；`_section_header` 改「▎蓝条 + 加粗」分段标题；执行计划段加 `next_band` 蓝色「下次运行」信息条（格式 `MM-DD HH:MM（N小时后）`）；高级项默认收起；动作选「显示提醒」时隐藏「程序路径 / 工作目录」整行；`minsize(660,520)` → `(660,440)`。
- **teardown 告警修复**：新增 `_call_on_ui` 线程安全包裹，把执行器 / 托盘 / IPC 工作线程回主线程的 9 处 `self.root.after(0, ...)` 改为先 `winfo_exists()` 守护 + `try/except`，杜绝 `RuntimeError: main thread is not in main loop`。
- `APP_VERSION`：`V1.0.37` → `V1.0.39`。

## V1.0.37 (2026-09-29) — 错过执行回溯补跑 + 全量跳过留痕（R1 + R5，修订 43）

- **R1 回溯补跑（消除 P0-1/2/3）**：`scheduler_core.collect_backlog(tasks, now, backlog_days=7)` 回看最近 7 天每个启用日级任务、每个命中日期，生成 `{task, target, date}`（排除子日级、路径无效、尚未到点的日期）；`executor._scan_backlog` 在**启动首轮 tick** 与**每日 0 点切换**时调用，用 App 侧 `history.json` 对账（`_has_run_on`）——当天已执行/跳过则标记 `_triggered` 防重复跑，否则进待确认队列弹 `CatchUpDialog`（默认执行，60s 超时）。
- **R5 全量留痕（消除 P1-2）**：补跑候选携带真实 `_missed_date` / `_missed_target`，`_apply_catchup` 据此写 `history.json`（杜绝「多日回溯却记成今天」）；用户选择「跳过」也写 `_append_history(..., "skip", "用户选择不补跑（错过窗口，原定 {date} {time}）", "catchup", ts=真实时刻)`，可审计。
- **新增设置**：「回溯补跑天数（1–30，默认 7）」，实时同步 `executor._backlog_days`。
- 新增测试 `tests/test_backlog_r1.py`（8 例）；保留旧 `executor._is_missed` 静态转发，既有单测零改动。
- `APP_VERSION`：`V1.0.36` → `V1.0.37`。

## V1.0.36 (2026-09-29) — 侧栏「运行日志」空壳项删除 + 跳过→WARN（修订 42）

- **侧栏「运行日志」空壳项删除（方案 A）**：该入口与「执行日志」共用同一查看器、同一份 `logs/YYMMDD.log`，无任何独立数据/视图，徽章恒空；删除其侧栏项、图标映射、徽章条件。
- **跳过→WARN**：`_log_event` 补 `("跳过","skip","skipped")→WARN` 分支，错过执行以 WARN 级呈现。
- `APP_VERSION`：`V1.0.35` → `V1.0.36`。

## V1.0.35 (2026-09-29) — 侧栏左上角精简（修订 41）

> 在 V1.0.34（侧栏底部品牌 logo 恢复）基础上，按用户要求精简左侧栏左上角品牌区。
> **改动**：① 移除侧栏「＋ 新建任务」主色按钮及其与页面区的分隔线（新建任务入口仍由右上角工具栏 `new_task_btn` 承担）；② 移除 LOGO 右侧「Scheduler / Windows 定时任务」两行品牌字样，左上角仅保留小红伞 logo 作为唯一品牌 mark；③ `_render_sidebar_logo()` 的 `resize` 由 32×32 放大到 **64×64**；④ 同步清理 `_theme_sidebar_widgets` 元组与 `_apply_theme()` 死代码分支。
> 测试：侧栏专项 pytest **10 项全绿**（含「左上角仅 LOGO、无按钮无品牌字样」断言）；`APP_VERSION`：`V1.0.34` → `V1.0.35`。
> 出包脚本：`r41_release.py`；官方命名 ZIP：`WinTask_v1.0.35.zip`。

## V1.0.34 (2026-09-29) — 侧栏底部品牌 logo（小红伞）恢复

> 在 V1.0.33（退出邮件任务标识兜底 + 退出码语义化）基础上，恢复「侧栏左下角品牌 logo（小红伞）」。
> **背景（用户报障）**：用户反馈前期版本里侧栏左下角小红伞 LOGO 没了。排查区分两处小红伞：① 系统托盘（右下角通知区）图标由 `_create_tray_image()` 加载 `WinTask.ico`，onedir 运行态正常，但只在关闭主窗口时缩到托盘出现（长期设计）；② 侧栏底部品牌 logo 在「修订 26 界面优化 M2 品牌去重」被主动移除、换成「下次执行」列表（非 bug）。用户选择恢复第 ② 处。
> 修复：`_build_sidebar_clock()` 的 `box` 容器「下次执行」标题之上重建 logo Label，新增 `_render_sidebar_logo()` 加载 `logo.png`（56×56），缺失时回退「S」字标（绝不因图标问题启动失败）；logo 加入 `_theme_sidebar_widgets` 随主题重渲。logo 与「下次执行」列表共存。
> 附带修复：回退字标初版裸写字号 `26` 触发 `test_ui_polish_rev18::test_no_numeric_font_literals_left` 失败，已改用 `FS_BRAND` 常量。
> 测试：新增 `tests/test_sidebar_logo.py::test_sidebar_logo_restored`；侧栏 logo 专项 8 项全绿；`APP_VERSION`：`V1.0.33` → `V1.0.34`。
> 出包脚本：`r39_release.py`；官方命名 ZIP：`WinTask_v1.0.34.zip`。

## V1.0.33 (2026-09-28) — 退出邮件任务标识兜底 + 退出码语义化

> 在 V1.0.32（任务执行失败排查 + 4 处连带修复）基础上，修复「完成（退出）通知邮件丢失任务标识」的问题。
> **根因（程序通知模板设计缺陷）**：`start` 邮件走默认结构（含 `任务「name」`），而 `complete` 邮件若任务设了 `notify_complete_subject`/`notify_complete_body` 会整段替换默认主题与正文；任务「1」恰配 `{name}`/`{exit_code}`，致完成邮件只剩裸任务名/裸退出码；且退出码大数（如 `3221225786`=`0xC000013A`，进程被中断/控制台关闭）无语义。
> 修复：模板只能加内容、不能让邮件失去任务标识——主题四兜底（含名+附加→尊重 / 只给名→回退默认 / 不含名→前置任务名 / 留空→默认）、正文两兜底（不含名→前置「任务名称：/状态：」抬头）；新增 `explain_exit_code`/`format_exit_code` 把常见退出码翻译成人话；短任务名走词边界正则避免误判；`task_scheduler.py` 新增 `{id}` 占位符。
> 测试：新增 `tests/test_rev38_email_identity.py`（13 例）+ 同步 2 条过期断言；邮件相关 pytest 39 项全绿；`APP_VERSION`：`V1.0.32` → `V1.0.33`。
> 出包脚本：`r38_release.py`；官方命名 ZIP：`WinTask_v1.0.33.zip`。

## V1.0.32 (2026-09-28) — 任务执行失败排查 + 4 处连带修复

> 在 V1.0.31（编辑任务弹窗页签化改造）基础上，修复用户报障「任务【1】执行失败（退出码 1 | 耗时 0s）」的连带缺陷。
> **根因在用户脚本，非程序 bug**：任务【1】的 `D:\1.CMD` 为 `timeout 120`；WinTask 由 `pythonw` 无控制台启动，`timeout.exe` 检测 stdin 被重定向即「错误: 不支持输入重新定向，立即退出此进程。」并以退出码 1 自杀（~0.2s）；6 种启动方式全部复现。用户侧改用 `ping -n 121 127.0.0.1 >nul` 或 `powershell Start-Sleep -Seconds 120` 即可。
> 程序侧连带修复 4 处：① 子进程输出中文乱码（UTF-8 读 GBK → 二进制读写 + 自适应解码）；② 失败气泡/日志无原因（现带子进程输出末行）；③ 列表统计滞后（`_on_history` 写历史后合并刷新列表）；④ 侧栏品牌副标题裁切「WS 定」（并排一行改两行堆叠）。
> 测试套件 8 个失败均为 V1.0.31 页签化 redesign 的过期/脆弱断言，已更新（0 失败）；`APP_VERSION`：`V1.0.31` → `V1.0.32`。
> 出包脚本：`r37_release.py`；官方命名 ZIP：`WinTask_v1.0.32.zip`。

## V1.0.31 (2026-09-24) — 编辑任务弹窗「页签化」改造

> 在 V1.0.30（构建修订 1–34 正式发布）基础上，解决「编辑定时任务」弹窗过长需滚动的问题。
> 源改动仅限 `task_scheduler.py` 的 `TaskEditDialog`：4 个页签（基本信息 / 执行计划 / 提醒与通知 / 高级）、
> 邮件模板默认折叠、第三层 `LabelFrame` 降为浅底子卡、开关行 56px 全局生效、弹窗宽 760；
> 切页按当前页内容自适应高度，默认态不滚动。
> 出包脚本：`r36_release.py`；官方命名 ZIP：`WinTask_v1.0.31.zip`；`APP_VERSION`：`V1.0.30` → `V1.0.31`。

## V1.0.30 (2026-09-24) — 正式发布版本号升级

> 基于 V1.0.27 全部构建修订（1–34）的**正式发布版**，仅做**版本号升级**
> `APP_VERSION`：`V1.0.27` → `V1.0.30`（关于对话框 / 启动日志 / 导出 `app_version` / 文档同步更新）；
> 源码与打包形态与「构建修订 34」完全一致（已含方案A：批处理运行结束邮件通知 + 修订 34 完成通知修复 + 修订 32 `base_library.zip` 致命缺陷修复）。
> 出包脚本：`r35_release.py`；官方命名 ZIP：`WinTask_v1.0.30.zip`。

## V1.0.27 (2026-09-16) — 主界面方案 A 信息层增强

> 参考 Red ClockWise 类桌面时钟 + 计划任务工具的「时间感 + 日历 + 周期可视化 + 概览」思路，对 WinTask 主界面做信息层增强（保留既有卡片列表/暗色主题/开机自启骨架，不推倒重来）。

- **新增：顶部时间条**：左侧大时钟卡片（日期/星期 + `HH:MM:SS` + 「距下一个任务」实时倒计时，复用 1 秒循环）；右侧 4 张 KPI 概览卡——**任务总数 / 启用中 / 今日待执行 / 近 7 日失败**，随任务与运行历史动态刷新（30 秒顺带刷新近 7 日失败）。
- **新增：左侧月历面板**（`MiniCalendar`，Canvas 自绘）：有任务的日期打蓝点、今日高亮；点击某日即按该日筛选任务（搜索栏出现「📅 月/日 ✕」清除）；上/下月导航；`set_palette` 跟随暗色主题。
- **新增：任务行星期胶囊**（`WeekdayChips`）：「按星期重复」任务以「一二三四五六日」星期胶囊可视化周期，替代纯文本「每天」；行悬停/选中重绘不覆盖芯片配色。
- **新增组件**（`widgets.py`）：`BigClock` / `MiniCalendar` / `WeekdayChips`，均支持 `palette` 暗色主题；`theme.py` 增配 `soft / accent2 / cal_today / cal_sel / cal_dot / cal_weekend / cal_other` 双主题常量；`task_scheduler.py` 导入 `matches_on_date` 供月历打点与「今日待执行」KPI。
- **版本**：`APP_VERSION` 升 `V1.0.27`；关于对话框、文档同步更新。

### V1.0.27 构建修订 23（2026-09-22）— 默认时刻取下一个整点 + 危险动作（关机/重启）处理

- **默认时刻**：`_default_time_str()` 由「下一个 5 分钟刻度」改为「下一个整点」（`13:24 → 14:00`、`23:xx → 23:59` 跨日夹取），杜绝新建任务「什么都不改就保存、几分钟后真触发」。
- **危险动作（关机/重启）暂不予提供**：`TaskEditDialog.ACTIONS` 下拉中「关机」「重启」以**注释**禁用，UI 不再暴露此两项；保留恢复清单（取消注释 + 同步 `VALID_ACTIONS` / `executor` / `theme.ACTION_STYLE` / `widgets.ACTION_ICONS` 即可恢复）。
- **纵深防御保留**：`DANGEROUS_ACTIONS` 常量与 `_ok()` 保存前二次确认、执行器运行时确认与执行逻辑均保留——既有「关机/重启」任务编辑/保存仍弹确认、到点仍执行；且**未**从 `VALID_ACTIONS` 移除，避免老任务加载失败。
- **测试**：新增 `tests/test_dangerous_save_confirm.py`（5 例）+ 修正 `tests/test_time_field.py` 旧断言；pytest 累计 **315 例全绿**。

### V1.0.27 构建修订 24（2026-09-23）— 阶段 P0：遮罩 z-order 修复 + 执行日期框 1px 修复

- **遮罩层级修复 (D1)**：`_build_scrim` 原 `sc.lower(self)` 把遮罩压到主窗之下，弹窗打开时主窗不压暗。改为 `sc.lift(parent)` + `self.lift(sc)`，层级固定「主窗 < 遮罩 < 弹窗」；保留 `SCRIM_ALPHA=0.45`，映射后再次断言透明度规避 DWM 竞态。
- **执行日期框修复 (D5)**：`once_date_entry` 裸 `RoundedEntry` 仅 `pack(side="left")` 塌成 1px（`RoundedEntry` Frame 仅给 height、width 只传内嵌 Entry）。改为定宽容器（`width=140,height=32` + `pack_propagate(False)`）+ 内部 `fill`，沿用 `_dd_cell`。
- **测试**：`tests/test_time_field.py` 18 例全绿；`ruff` / `mypy` 源文件 0 错；pytest 累计 **315 例全绿**（本修订未新增测试）。

### V1.0.27 构建修订 25（2026-09-23）— 阶段 P1 弹窗：标题去重 + 分组下拉 Dropdown 化

- **标题去重 (D2)**：`TaskEditDialog._build_header` 原同时渲染大标题「编辑/新建定时任务」（与系统标题栏 `self.title` 重复），且新建态 `task` 为空时渲染 `ID ——`。改为系统标题栏保留为窗口唯一标题，自定义头部去掉重复大标题、改显示动作导向副标题（新建态「配置一个定时执行的动作 · 配置自动保存」、编辑态「ID <id> · 配置自动保存」），新建态不再泄漏 `ID ——`。
- **分组下拉 Dropdown 化 (D3)**：「分组」由原生 `ttk.Combobox` 改为自定义 `widgets.Dropdown`（经 `self._dd_cell` 包裹，与「动作类型」统一控件语言）；`on_select` 回写 `group_var`，选「＋新建分组…」经 `Dropdown.set_options` + `set_value` 刷新（新增 `Dropdown.set_options`：替换选项、保留当前选中、弹层同步刷新）；并纳入 `_sync_dropdowns` 使编辑既有分组任务时下拉默认选中对应分组。
- **测试**：`tests/test_groups.py` 13 例全绿（`test_edit_dialog_group_default_and_options` 改断言 `group_dropdown._opts`）；`ruff` / `mypy` 源文件 0 错。

### V1.0.27 构建修订 26（2026-09-23）— 阶段 P1 主窗：侧栏「下次执行」+ 导航分层 + 分段标签 + 空表 CTA

- **侧栏「下次执行」迷你列表 (M2)**：左下角原 84×84 品牌 logo（修订 4 引入）改为「下次执行」迷你列表——最多 3 条启用任务、按下次执行升序（`compute_next_scheduled`，与页头副标题同源），每行「任务名（≤7 字）+ `MM-DD HH:MM`」；无启用任务显示「暂无待执行任务」。1 秒定时器每 30 秒顺带刷新，任务增删改后 `_refresh_list` 即时刷新；暗色主题经 `_apply_theme` 重绘动态行。旧 `_render_sidebar_logo` 已删除。
- **导航分层 (M3)**：侧栏菜单拆「动作区 / 页面区」——顶部「＋ 新建任务」升级主色实心按钮，其下分隔线 +「页面」小标题，再下为「定时任务 / 执行日志 / 运行日志 / 设置」。原 key=`new` 导航项移除。
- **分段标签 (M5)**：「平铺 / 按分组」分段控件补文字标签为「平铺视图 / 按分组」。
- **空表引导 CTA (M6)**：列表真正为空时中央显示「还没有任何定时任务」+「＋ 新建第一个任务」主色按钮（开新建弹窗）；仅当已有任务被筛选过滤为空时显示「没有匹配的任务」。
- **测试**：新增 `tests/test_p1_main.py`（4 例）+ 重写 `tests/test_sidebar_logo.py`（覆盖迷你列表）；`ruff` / `mypy` 源文件 0 错。

### V1.0.27 构建修订 27（2026-09-23）— 阶段 P2：原生步进器自定义化 + KPI 精简

- **自定义步进器 `RoundedStepper` (D6)**：`widgets.py` 新增 `RoundedStepper`（圆角 `[−] 值 [＋]`，同 `RoundedEntry` 的 `RC_WIDGET` 圆角语言），取代三处原生 `ttk.Spinbox`（「每 N 单位」「提前 N 秒」「日志保留天数」）。中间为可输入 `Entry`（保留键入），对外接口兼容 Spinbox：`.get()` / `.set(v)` / `.configure(state="normal"|"disabled")`。
- **KPI 精简 5→4 (M4)**：`_build_kpi_row` 去掉「分组数」卡（4 卡：任务总数/已启用/今日待执行/近 7 日失败）；分组数迁到工具栏 `group_count_lbl`「分组 N」（紧邻「管理分组」，`_update_kpi` 内刷新、`_apply_theme` 重着色）。
- **品牌去重 (M1)**：经核验已由 修订 26（M2 移除侧栏底部 logo）覆盖；窗口标题栏是 `_find_main_hwnd`（`:319`）的查找目标，按设计稿 Q3 保留，未再改动。
- **测试**：新增 `tests/test_p2.py`（4 例）；`tests/test_groups.py::test_kpi_groups_count` 改断言工具栏 `group_count_lbl`；`ruff` / `mypy` 源文件 0 错。

### V1.0.27 构建修订 28（2026-09-23）— 收尾验证：任务表「表头 ↔ 行」固定列对齐修复

- **问题（几何审计发现）**：`scripts/audit_layout.py` 报「第 2 列（计划）左边缘对齐差 9px」。表头与每个任务行是各自独立的 grid；行「计划」列（星期胶囊 + 时间）实际宽 ≈177px > minsize 168 → 该行第 0 列比表头窄，固定列整体右移 9px。
- **修复**：`_sync_table_header` 取所有行固定列最大实际宽度，统一回写表头与每一行同名列 `minsize`（列宽跨行一致）；改由 `list_inner <Configure>`（几何稳定后）触发并加幂等判定；新增 `tests/test_layout.py::test_table_header_aligns_with_rows`。
- **顺带修正**：审计脚本过期的「导入结果键固定三项」→ 四项（修订 14 已加 `import_host_id`）；同步修正 `ImportConfigDialog` 文档串。
- **验证**：`scripts/audit_layout.py` **exit 0 / 全部通过**（表头↔行四列 0px、KPI 4 卡、遮罩 1.82、暗色无残色、导出/导入对话框）；`ruff` / `mypy` 源文件 0 错。

### V1.0.27 构建修订 34（2026-09-24）— 修正「完成通知」手动执行不同源 + 面板布局 + 回归护栏

- **背景（实机报障）**：编辑任务里新增的「完成通知设置」面板显示不正常，「运行后未看到想要的结果」。
- **功能主因**：主窗口「立即执行」走 `SchedulerApp._execute_task` 这条**独立于调度器**的旧路径——只取 PID、随即发完成信、历史 detail 写空，使「等待程序运行结束再通知」对手动执行完全失效（批处理还在跑信已发、不含退出码/耗时/输出）。修复：手动执行「启动」分支改走 `executor._execute_action(...)` + `_spawn_completion_watcher(..., source="manual")`，与调度执行**同源**；`source` 仅用于运行历史标记（manual/schedule）。
- **面板显示修复**：① 触发条件下拉容器只给 height 未给 width，`pack_propagate(False)` 下塌成 1px → 显式 `width=200,height=32`；② 模板提示标签缺 `wraplength` 被裁 → 加 `wraplength=440,justify=left`；③ 6 个占位符芯片挤一行（≈654px）溢出 → 改每行 3 个两行；④ 触发条件下拉未随加载任务同步 → 纳入 `_sync_dropdowns`。
- **模板回退修复**：主题/正文原按「一对」判断，只填主题、正文留空时正文几乎空 → 改**逐字段独立回退**（任一留空即回退默认结构），与界面「留空用默认」一致。
- **回归修复（修订 33 引入）**：`_execute_action` 返回契约由 2 元组 `(ok, detail)` 升为 3 元组 `(ok, detail, proc)`；「停止/终止进程」分支原误写 `return self._stop_program(path), "", None`（产生 `((ok,detail),"",None)` 嵌套错包）→ 改 `ok, detail = self._stop_program(path); return ok, detail, None`。同步修正 `tests/test_workdir_rev13.py`/`tests/test_process_kill.py` 受返回契约与 `capture` 形参影响的断言。
- **测试**：新增 `tests/test_rev34_fixes.py`（真机端到端——手动「立即执行」真 .cmd 断言退出码≠0/耗时/输出/历史 manual、模板逐字段回退、4 项 UI 护栏）；关联用例全绿；`ruff`/`mypy` 源文件 0 错；解压级启动验收 PASS ✅。

### V1.0.27 构建修订 33（2026-09-24）— 新增「批处理运行结束邮件通知」（方案A）

- **背景**：原「执行完成后通知」动作返回即发——「启动」动作 `subprocess.Popen` 非阻塞，批处理还在跑信已发出。需求是「批处理真正跑完」那一刻的通知。
- **核心改动**：
  1. `executor._start_program` 改返回 **Popen 对象**（原仅 PID），使监听线程能 `proc.wait()`。
  2. `executor._fire`：动作=「启动」且开启 `wait_for_exit` 时**派发独立 daemon 监听线程** `_completion_watcher`——绝不在调度主循环 `proc.wait()`（会卡死每秒轮询）。线程拿到退出码/耗时/输出尾部后按触发条件发信、写运行历史（真实成败）、退出码≠0 弹失败气泡。
  3. 输出捕获：开启时把 stdout/stderr 重定向到**临时文件**（不管道）规避管道缓冲满死锁；监听线程读末尾 N 行，可另存正式日志。
  4. `notifier.build_message` 支持**完成阶段任务级模板**，占位符 `{name}{action}{time}{exit_code}{duration}{status}{detail}{stdout}{host}`；模板为空默认完成正文追加退出码/耗时/输出尾部。旧签名与测试兼容。
  5. 任务编辑对话框「完成通知设置」面板：`等待程序运行结束再通知`（新任务默认开/旧任务默认关）、触发条件、捕获输出+末尾行数+另存日志、主题/正文模板+占位符快捷插入。
- **兼容性**：关闭 `wait_for_exit` 或旧任务（无该字段）→ 完全沿用旧行为（启动即视作完成、立即发信）；`notify_on_complete` 总开关仍生效，不会重复发信。
- **验证**：`ruff`/`mypy` 全绿；`tests/test_email.py` 15 例（含 6 例新增）全过；解压级启动验收 PASS ✅。

### V1.0.27 构建修订 32（2026-09-24）— 修复打包误排除 `base_library.zip`（致命）

- **现象**：用户解压修订 31 正式包后双击 `WinTask.exe` 报 `Failed to start embedded python interpreter!`，无法启动。
- **根因**：`r31_release.py` 为拦截「旧分享包 ZIP 被打进新包」，把 `.zip` 加进**按裸扩展名**排除的 `EXCLUDE_FILES`；而 onedir 的解释器引导文件 `WinTask/_internal/base_library.zip`（1.4 MiB）同为 `.zip`，被静默排除 → bootloader 无法初始化解释器。**恰好少 1 个文件**，EXE 与其余 1001 个文件完好（EXE MD5 仍 `6ca735b0…`）。
- **为何旧校验全过**：`testzip` OK / 条目数 1060 / 三处 MD5 一致 / 12 项「关键项」齐全 —— 校验清单不含启动引导文件，也没有「解压后真机启动」环节。教训：**「包能解开」≠「程序能跑」**。
- **修复**：① `EXCLUDE_FILES` 去 `.zip`，`.zip` 仅在**根目录**（相对路径无分隔符）时排除；② `need` 硬断言加入 `_internal/base_library.zip`、`_internal/python313.dll`；③ 新增「`WinTask/` 条目数 == 磁盘按同规则期望值」断言，把静默丢文件变成当场 FAIL；④ `r31_release.py` 同步拆雷；⑤ 新增 `scripts/verify_extract_launch.py`（解压级启动验收，支持原地验已解压目录）。
- **验证**：`r32_release.py` pack → `WinTask_v1.0.27.zip`（30.61 MiB / **1061** 条目，比坏包多 1 = `base_library.zip`；条目 ZIP=1003 / 期望=1003；三处 MD5 一致）。解压级验收 **PASS ✅**（进程存活 + 窗口标题 `WinTask` + 无错误弹窗）。用户已解压的坏副本就地补回该文件后原地复验通过。

### V1.0.27 构建修订 31（2026-09-24）— 正式发布包

- **文档定版**：`发布说明.md` 版本行改为「修订 1–30 于 2026-09-24 定版发布」+「最终正式发布包」说明；删除已过时的已知限制「依赖未锁版本」（修订 30 已锁）。
- **门禁复跑**：ruff `All checks passed`、mypy `Success: no issues found in 6 source files`（源码自修订 29/30 未改）。
- **出包**：`r31_release.py` 仅 pack（复用 `dist/WinTask`），产出官方命名 ZIP `WinTask_v1.0.27.zip`。
- **踩坑**：初版 pack 未排除 `.zip` 扩展名，把根目录残留的旧分享包 ZIP（30 MiB）打进新包 → 体积翻倍 61 MiB。修法即修订 32 的「只排除根目录 ZIP」。

### V1.0.27 构建修订 30（2026-09-24）— 依赖锁定（保证出包可复现）

- **重写 `requirements.txt`**：由 3 行 `>=` 松散约束改为**精确版本 + 分层**（运行时 `pillow==12.3.0` / `pystray==0.19.5` / `pywin32==312`；构建 `pyinstaller==6.21.0`；测试 `pytest==9.1.1` / `pytest-timeout==2.4.0`；质量闸门 `ruff==0.16.7` / `mypy==2.3.1`），补齐此前漏写的 `pywin32`。
- **新增 `requirements.lock.txt`**：隔离 venv（`envs/wintask_build`，Python 3.13.12）内 `pip freeze` 全量锁定 **24 个包**（含 altgraph / pyinstaller-hooks-contrib / pywin32-ctypes 等传递依赖），可字节级复现。
- **踩坑**：托管 base 环境混入大量无关包（akshare / pandas / pywebview / vosk…）不可直接 freeze；Git Bash 下调 base Python 建 venv 建不出目录，须改用 PowerShell 调 Windows 原生 python。
- **出包**：分享包纳入 `requirements.lock.txt`（EXE MD5 不变，ZIP 30.61 MiB / 1061 条目）。

### V1.0.27 构建修订 29（2026-09-24）— 日级「下次执行」也套用「排除时间段」

- **消除已知限制第 1 条**：`scheduler_core.compute_next_scheduled` 日级分支此前只跳过 `skip_dates`，未套用 `_in_exclude_window`（子日级 interval 分支已套）→ 列表「下次执行」会显示一个落在排除时段内的时刻，而运行时 `is_due_now` 会抑制它，显示与行为不一致。
- **修复**：日级分支 `return target` 前加 `if _in_exclude_window(target, task): continue`。日级时刻固定，恒在窗口内 → 返回 `None`（显示「-」，与「永不执行」一致）；窗口外或恰在 `[start, end)` 的 end → 行为不变。
- **测试**：`tests/test_scheduling_boundaries.py` 新增 3 例；`ruff` / `mypy` 源文件 0 错。

### V1.0.27 构建修订 22（2026-09-22）— 状态指示器职责切分（方案②）

- **问题修复**：主窗口同一屏两个「运行中」互相矛盾——页头胶囊是真实调度状态（`运行中`/`已暂停`，绑定 `self.suspended`），左下侧栏 `sidebar_status_lbl` 却是硬编码「Scheduler 运行中」的装饰性标语（点「暂停调度」后仍绿着说「运行中」）。
- **方案②职责切分**：页头胶囊保持**唯一权威**调度状态；左下侧栏改为**互补**信息「进程在线 · 下次 HH:MM」（无启用任务时「进程在线 · 暂无待执行」），新增 `_next_scheduled_time()`（与页头副标题同源）与 `_update_sidebar_status()`，`_refresh_list` 与 30s 定时 tick 各调一次。
- **还债**：`sidebar_dot` / `sidebar_status_lbl` 绿点+绿字统一改走新增 `theme.SIDEBAR_DARK["ok"]` + 类常量 `SIDEBAR_OK`，重着色不再硬编码绿，明暗自洽、点与字同色。
- **测试**：新增 `tests/test_sidebar_status.py`（5 例）；pytest 累计 **310 例全绿**。

### V1.0.27 构建修订 21（2026-09-21）— 任务分组功能（P0 视图 + P1 管理）

- **新增：任务分组**（P0 视图 + P1 管理）。任务新增 `group` 字段（缺省 `未分组`）；配置新增 `groups`（用户分组名，`未分组` 为内置隐含）与 `group_mode`（`flat` / `grouped`）。**旧配置升级零破坏**：`_load_config` 自动补齐默认，并把引用了已失效分组的任务归回 `未分组`。
- **视图切换**：工具栏搜索框右侧新增 `平铺 / 按分组` 分段；切换即时刷新并把偏好写入 `group_mode` 落盘（下次启动保持）；默认 `flat` 与旧版完全一致。
- **编辑对话框**：`TaskEditDialog` 在「名称」下方新增 96px 右对齐「分组」下拉（`未分组 / 各分组 / ＋新建分组…`），选「＋新建分组…」即弹窗建组；保存把 `group` 落入任务。
- **列表可折叠分组标题**：`group_mode=grouped` 时按 `未分组 → 用户分组顺序` 渲染组头（折叠箭头 + 组名 + 数量徽章 + 管理入口），点击折叠/展开；搜索 / 状态 / 月历筛选叠加生效；折叠态仅内存（不写盘，P2 再议）。
- **管理分组对话框**：工具栏「管理分组」——新建 / 重命名（同步改写组内任务）/ `↑↓` 排序 / 删除（组内任务移回 `未分组` + 二次确认）；`未分组` 内置不可改名删除；改动即时落盘并刷新列表与 KPI。
- **KPI**：由 4 张扩为 **5 张**等宽卡（新增「分组数」）。
- **测试**：新增 `tests/test_groups.py`（13 例）。全量 pytest **305 例通过**（修订 20 为 292 例，+13）；ruff / mypy / 真机启动 15s 全过。

### V1.0.27 构建修订 20（2026-09-21）— 交付物清理 + 邮件测试异步 + 启动路径可达性校验

- **P0-1**：清理调试/排障遗留文件（`_stash_r16/r17/r19`、`task_scheduler.py.bak_rev14_struct`、排障脚本、`nul` 设备名文件），归档移出分享包；硬化 `r19_release.py` 打包排除（`_stash_*` / `*.bak` / 设备名 `nul` / `con` / `prn` / …）。
- **P0-2**：`notifier.send_test` 改异步（后台线程 + `on_result` 回调），修复 UI 线程同步发信最坏卡 15s；`EmailSettingsDialog` 经 `after(0, ...)` marshal 回主线程弹窗。
- **P0-3**：`executor.py` 跳过判定回退 `shutil.which`（修复 `notepad.exe` 这类 PATH 命令名被静默跳过）；新增 `SchedulerApp._validate_task_paths()` 在启动时校验已启用任务路径可达性，不可达则状态栏 / 启动弹窗显式暴露。路径可达性刻意不入纯函数 `validate_task`，以免污染刷新契约。
- **测试**：P0-3 用例改测应用层 `_validate_task_paths`；补 `send_test` 异步与 executor PATH 用例。全量 pytest **292 例通过**；ruff / mypy / 真机启动 15s 全过。

### V1.0.27 构建修订 19（2026-09-18）— 界面美化 P1：圆角统一到卡片

- **背景（承接 rev18 的「未纳入」清单）**：rev18 §9.17.1 ② 诊断指出圆角控件 42 处 vs 直角 1px 描边 15 处（KPI 卡 / 月历面板 / 搜索框 / 表头），两套语言并存；rev18 受篇幅所限只做字号令牌化，圆角统一列为本轮。并补齐 rev18 主动跳过的「变量安全的占位文案」。
- **圆角令牌化（`theme.py`）**：新增 `RC_WIDGET=6`（输入框/小组件）/ `RC_CARD=8`（卡片/容器/弹窗分区）/ `RC_DIALOG=10`（对话框外框）/ `RC_PILL=20`（胶囊），统一圆角语言。
- **容器改圆角卡**：主窗口 KPI / 月历 / 表格容器 / 搜索框由直角 `tk.Frame` 改为 `RoundedCard(fill_role="surface", border_role="border")`（RC_CARD=8）；弹窗 `_section_header` 每个分区包进 `RoundedCard(fill_role="subtle", border_role="border")`，卡间距 14px，取代「1px 分隔线 + 12px 间距」。
- **尺寸收敛**：任务表表头 `height 30 → 40`；弹窗开关行（`hidden_chk` / `warning_sw` / `notify_sw` / `enabled_toggle`）`height 60 → 52`。
- **输入框真圆角**：新增 `RoundedEntry`（`Frame` + 内嵌 `tk.Entry(bd=0)`，RC_WIDGET=6），替换原直角 `tk.Entry`，搜索框与弹窗三输入框统一圆角语言。
- **变量安全占位（修复 rev18 留白）**：`add_placeholder(entry, ui_fn, text, var=None)` 用独立 `ph_var` 叠加提示，聚焦清空、失焦还原，**绝不写入业务 `textvariable`**；绑定变量的输入框显式传 `var`（如 `self.name_var`），新建任务占位 `_ph_on=True` 且 `name_var` 仍空、编辑态有值不占位且原值保留。
- **修复（本轮阻塞 bug）**：`RoundedEntry` 是 `tk.Frame` 子类，其 `configure/config/cget` 是 Frame 真实方法、不转发到内部 `Entry`，导致 `entry.configure(textvariable=v)` 抛 `unknown option "-textvariable"`。已显式 override 并按 `ENTRY_OPTS` 拆分转发；`ENTRY_OPTS` 不含 `bg`（Frame 外底色 ≠ Entry surface，语义不同）。
- **测试**：新增 `tests/test_ui_polish_rev19.py`（12 例）；既有 `tests/test_ui_polish.py::test_modern_components` 的分区计数断言随结构（分区卡嵌套进 `RoundedCard`）更新为按 `RoundedCard` + `fill_role=="subtle"` 识别。pytest 总量 **285 例全绿**（修订 18 为 273 例，+12）。门禁 ruff / mypy / pytest / 真机启动 15s 全过。

### V1.0.27 构建修订 18（2026-09-18）— 界面美化 P0（字号令牌化 + 层级收敛 + 对齐修复）

- **背景（量化诊断）**：用户反馈「界面有点糙」。根因不在配色，而在**字号层级断裂** —— 全项目 `UI_FONT, N` 实测分布 `7×1、8×36、9×43、10×27、11×2、14×1、15×6、16×1、20×2`：**79 处压在 8–9px，而 12/13px 完全缺失**，层级只剩「极小」与「极大」两端。次要成因是**圆角/描边两套语言并存**（直角 1px 描边 15 处 vs 圆角控件 42 处），该项列为下一轮。
- **字号全量令牌化（最大项）**：`theme.py` 新增 `FS_TITLE 17 / FS_SECTION 13 / FS_BODY 11 / FS_HINT 10 / FS_METRIC 24 / FS_BRAND 15`；`task_scheduler.py`（110 处 `font=` + 23 处 `font_size=`）与 `widgets.py`（9 + 4 处）全部替换为令牌 ⇒ 源码中**再无任何数字字号字面量**，也不会再出现 <10px 档位。
- **下拉文字左对齐**：`Dropdown` 的显示标签 `pack(fill="x", expand=True)` 未设 `anchor`，`tk.Label` 默认 `anchor="center"` 使全宽下拉文字居中飘着（「动作类型」最明显）→ 加 `anchor="w"`。
- **侧栏**：底部装饰 logo **132×132 → 84×84**（原尺寸独占侧栏约 160px，装饰压过导航）；品牌副标题「主页面」→「Windows 定时任务」；菜单项行高 40 → 42。
- **同行控件等高**：搜索框 `ipady 5→6`、分段筛选 `pady 4→6`，实测均 36px（差值 0，此前差 5px）。
- **时间行「仅一次」定宽**：`_dd_cell` 新增 `width`（定宽时 `sticky="w"`），3 选项的满宽空盒 ≈330px → **118px**。
- **底栏 44 → 56px + 按钮主次**：「导入 / 导出」改实心蓝主按钮；并修掉连带缺陷——`_apply_theme` 原会把底栏三颗按钮统一改回描边，**切一次主题主按钮就退化**，已加分支保持主色。
- **遮罩**：`SCRIM_ALPHA 0.35 → 0.45`。
- **测试**：新增 `tests/test_ui_polish_rev18.py`（13 例）。pytest 总量 **273 例全绿**（修订 17 为 260 例，+13）。门禁 ruff / mypy / pytest / 真机启动 15s 全过。
- **未纳入**：圆角统一到卡片（下一轮，用户已确认）、表头 40px、弹窗分区浅底卡、开关行 52px、输入框真圆角；**变量安全的占位文案**（现有 `_add_placeholder` 会把提示文字直接写进 `Entry`，而弹窗输入框是 `textvariable` 绑定的，照搬会把提示语存成任务名，须先重写）。

### V1.0.27 构建修订 17（2026-09-18）— 时间字段改为可手动输入 + 默认时间取「略晚于当前」

- **修复（用户报「时间显示不完整」）**：新建/编辑任务弹窗点开「时间」下拉后，表单中间出现**一列孤零零的数字**（00、01、02…）向下延伸盖住其它控件。根因是自绘 `Dropdown` 的浮层**只给位置、不给尺寸**（`geometry(f"+{x}+{y}")`）——小时 24 项浮层实测 **38×890px**、分钟 60 项 **38×2222px**（屏幕仅 1440px 高），宽度比控件 54px 还窄；又因浮层底色与表单同为白色，界面上**看不出是一块浮层**。列表短的同一控件（3~4 项）完全正常，故只在「时间」暴露。
- **方案：绕过，而不是修补**。时间字段改为**可直接键入**（不再依赖浮层），问题从源头消失；浮层尺寸缺陷留作后续项，去服务其它仍用大列表的场景。
- **新增 `TimeField` / `_TimeSegment`（`widgets.py`）**：96×32 单个视觉整体（小时段 + `:` + 分钟段）。数字直入、**满两位自动跳段**、`:` 跳段；`↑`/`↓` ±1（Shift ±5）、滚轮 ±1，到边界**夹取不环绕**；失焦补零 + 越界夹取（`25`→`23`、`75`→`59`）并红描边 0.8s；`Esc` 还原；点击全选；空值回落 `08`/`00`。时间字段 126px → **96px**；「排除时间段」4 个下拉（24/60/24/60 项）→ **2 个输入框**（86px）。
- **兼容（零改动替换）**：`hour_dd` / `minute_dd` 保留为两个「段」的别名（段实现 `get()` / `set_value()`），`_time_from_ui()` / `_ok()` / `_load_task()` 均**无需改动**；唯一改动是 `_sync_dropdowns()` 改调 `dd.set_value(val)`，并给 `Dropdown` 补同名方法统一同步路径。
- **行为变更：默认时间**。新建任务的时间默认值由写死的 `08:00` 改为**「严格晚于当前的下一个 5 分钟刻度」**（秒位归零后向上取整，最多晚 5 分钟；跨日夹 `23:59`）。此前当天较晚时新建「仅一次」任务，`08:00` 已过去 → 保存后会被判定到点而**立即执行一次**。**已有任务的时间不受影响**。
- **测试**：新增 `tests/test_time_field.py`（18 例）；`tests/test_dialog.py` 两条时间用例由 `_select` 改为「键入」驱动（保留「界面 = 唯一真值来源」约定）。pytest 总量 **260 例全绿**（修订 15 为 242 例，本修订 +18）。
- **门禁**：`ruff` / `mypy`（6 源文件）/ `pytest`（260 例）/ 真机启动 `LAUNCH_ALIVE_15s=True` 全过。

### V1.0.27 构建修订 16（2026-09-18）— 打包改 onedir + 首屏拆分（启动提速）

- **修复**：冷启动慢。头号因子是 **onefile**——每次启动把约 30MB 解压到 `%TEMP%\_MEIxxxx`，企业机杀软还会对新临时文件做全量扫描（额外 1–3s）。
- **改动**：① `WinTask.spec` 由 onefile 改 **onedir**（`EXE(exclude_binaries=True)` + `COLLECT(...)`），产物 `dist/WinTask/WinTask.exe`（≈5.5MiB）+ `_internal/`（≈65MiB），总计 ≈71MiB；② `SchedulerApp.__init__` **首屏拆分**——先 `Tk()` + 标题 + 图标 + 菜单 + `update_idletasks()` 让骨架先 paint，重活（`_build_ui` / `_load_config` / `_load_history` / `_start_executor` / IPC 监听）移入 `root.after(0, _populate_app)`，`_purge_old_logs` 再延后到 `after(2000)`。
- **测试**：`tests/conftest.py` 的 `gui_app` fixture 在构造后补 `app.root.update()`，触发延迟构建，保证测试拿到与旧版一致的完整应用。
- **破坏性变更（分发形态）**：交付物变为 **`WinTask/` 文件夹**，必须连同 `_internal/` 一起交付（单独拿 EXE 无法启动）；`校验.txt` 路径变为 `WinTask/WinTask.exe`；`scripts/verify_build.py` 的 15 MiB 单文件闸门对 onedir 会**误报**。
- **文档**：本次最初以「极简出包」（只构建 + 打包、跳过文档注入）交付，故修订 16 的完整说明在修订 17 一并补齐（见 `技术文档.md` §9.15）。

### V1.0.27 构建修订 15（2026-09-18）— 修复导入后底部操作栏被挤掉（grid 三列布局）

- **修复**：导入配置（文件名较长）后底部操作栏「暂停调度」「保存配置」被长文件名文本挤掉，只剩「导入/导出」。底栏 `foot` 由 `pack` 改 `grid` 三列（按钮列 weight=0 永不被挤）；`count_lbl` 去重「已导入」；状态文本超长中段省略；`_build_mainarea` 底栏先占位（任意高度锁 44px）；重写兜底函数不再丢 `padx`。
- **测试**：新增 `tests/test_layout.py`（4 例）。pytest 总量 **242 例全绿**（修订 14 为 238 例，本修订 +4）。
- **门禁**：`ruff`、`mypy`（6 源文件）、`pytest`（242 例）、`verify_build.py` 通过；真机启动验证通过。

### V1.0.27 构建修订 14（2026-09-17）— 主机标识功能落地（设置 / 邮件注入 / 导入默认不覆盖）

- **新增「主机标识」完整功能**（此前仅有设计稿，未落代码）：
  - 设置对话框新增「主机标识设置…」入口（`HostIdSettingsDialog`）：`host_id` / `host_note` 输入、
    只读自动采集（当前标识 / 来源 / 计算机名 / IPv4 / 系统 / 版本）、环境变量 `WINTASK_HOST_ID` 覆盖警示、邮件注入开关 + 实时预览。
  - 取值链：环境变量 > 配置 `host_id` > 真实主机名 > `'host'` 兜底。
  - 邮件注入（`notifier`）：主题加 `【标识】` 前缀、正文加来源块（主机标识 / 计算机 / IP / 位置），默认开启；IPv4 取不到不显示回环地址；`build_message` 第 5 参 `host_info=None` 保留旧格式（向后兼容）。
  - 导入/导出：导出携带 `host_id`/`host_note`（换机迁移）；导入默认**不覆盖**本机标识，勾选「同时导入主机标识」才写入。
- **测试**：新增 `tests/test_host_id.py`（24 例）；`tests/test_export_naming.py` 参数化清单移除 `host_id`、复选行 `3→4`。pytest 总量 **238 例全绿**（本修订新增 `tests/test_host_id.py` 24 例、`tests/test_export_naming.py` 补 3 例）。
- **门禁**：`ruff`（All checks passed）、`mypy`（6 源文件 no issues）、`pytest`（238 例）、`verify_build.py` 通过；真机启动验证通过。
- **EXE**：重建 `WinTask.exe`（29.80 MiB / 31,254,138 B / 合法 PE，MD5 `318f108cb4cb4752076920f8239a2eb6`，SHA256 `7d6225ba192889173c8d3c29743f9d6eb713ffe22fe803d2fd1d1ee1f47e8150`）。

### V1.0.27 构建修订 1（2026-09-16）— 修复启动崩溃 + 补 UI 回归测试

> 首次构建出的 EXE 双击即报错退出（`NameError: name 'datetime' is not defined`）。经排查为 2 处真 bug，源码/文档在同一版本号内修订，未另起版本（沿用 V1.0.25「二次修订」先例）。

- **修复 ①：`widgets.py` 缺 `datetime` 导入 → 启动即崩**。`MiniCalendar.__init__` 直接调用 `datetime.now()`，但该文件顶部未导入 `datetime`（只有 3 处函数内临时 import），于是启动路径 `_build_ui → _build_mainarea → _build_calendar_panel → MiniCalendar()` 抛 `NameError`，`--windowed` 的 EXE 便弹出错误对话框。已将 `datetime` 提升为模块级导入，并删除 3 处函数内临时 import。
- **修复 ②：大时钟时间恒为空**。`BigClock.set_now()` 只更新了日期标签、漏更新 `time_lbl`，`HH:MM:SS` 永远不显示。已补 `self.time_lbl.config(text=now.strftime("%H:%M:%S"))`。
- **健壮性：`calendar` 提为模块级导入**。原 `_compute_due_days` / `MiniCalendar._draw` 在函数内 `import calendar as _cal`，PyInstaller 静态分析有漏打包风险，一并提升到模块顶部。
- **Lint：清除 4 处 `E741`（歧义变量名 `l`）与 1 处 `I001`（导入未排序）**，`ruff check` 恢复全绿（否则 CI 的 lint 闸门会红）。
- **测试：新增 `tests/test_ui_v1027.py`（10 例）**——直接实例化 `MiniCalendar` / `BigClock` / `WeekdayChips`，覆盖构造、跨年导航、任务日打点、命中星期高亮、KPI、按日筛选、主题切换重着色。pytest 总量 **106 → 116 例全绿**。
  - **漏网原因**：既有 `test_ui_smoke.py::test_gui_build` 本会构造完整应用、足以拦住该崩溃，但它需要 `pywin32/pystray`，出包环境未装、只跑了 `py_compile`（仅语法检查，查不到未定义名）。此后发布流程固定为 **ruff + mypy + pytest + 构建冒烟 + 真机启动验证** 五步。
- **发布物**：Windows 本机重构建 `WinTask.exe`（**29.45 MiB**、合法 PE），`scripts/verify_build.py` 冒烟通过，真机启动验证通过（主界面窗口正常出现，非错误对话框）。

### V1.0.27 构建修订 2（2026-09-17）— 更换程序图标 + 修复时序敏感测试

> 应需求更换程序 ICO；同一版本号内继续修订（沿用「二次修订」先例）。

- **变更：程序图标更换为红白风车**。新增 `WinTask.ico`（多尺寸 256/128/64/48/32/24/16，圆角外透明；由素材 PNG 裁边、四角洪水填充做 alpha、深蓝配色外溢消除缩放光晕后生成）。三处统一生效：
  - ① **EXE 内嵌图标**：`WinTask.spec` 增加 `icon=` 与 `datas` 双引用；构建日志出现 `Copying icon to EXE`，并已用 `ExtractIconExW` 从 EXE 资源回读确认。
  - ② **窗口/任务栏图标**：`task_scheduler.py` 新增模块级 `_set_window_icon(win)`，在 `SchedulerApp.__init__` 中 `iconbitmap(default=ico)`——`default=` 使后续 Toplevel 对话框一并继承；已从运行中窗口句柄回读图标确认。
  - ③ **托盘图标**：`_create_tray_image()` 优先加载 `WinTask.ico`，失败回退原内置蓝圆「S」。
- **新增测试：`tests/test_icon_v1027.py`（3 例）**——守卫 ico 存在且含 256/16/32 档、`_set_window_icon` 正常调用且异常静默（绝不影响启动）、spec 以 `icon=` 与 `datas` 双重引用。pytest 总量 **116 → 119 例全绿**。
- **顺带修复：`tests/test_subday_trigger.py` 时序假失败**。每分钟 / 每小时用例在 3 秒窗口跨越**分钟或整点边界**时会（正确地）落入两个触发窗口而触发 2 次，导致断言 `<= 1` 偶发失败（实测 06:44:59 → 06:45:00）。已把断言改为「同一触发窗口内不重复」(`len(不同窗口) == len(触发次数)`)，语义等价且消除抖动。
- **发布物**：重构建 `WinTask.exe`（**29.53 MiB**、合法 PE），`ruff` / `mypy` / `pytest`(119) / `verify_build.py` / 真机启动 五步全绿。

### V1.0.27 构建修订 3（2026-09-17）— 修复浅色/深色双主题「残色」缺陷

> 用户截图反馈浅色/深色两种主题下界面存在明显「残色」（白块、浅色边框、浅灰字）。经像素级分析与控件树审计定位到多类未重着色控件，源码/文档在同一版本号内修订（沿用「二次修订」先例）。

- **现象（双主题均可见）**：深色模式下主区域顶部出现白色块、月历面板白底、任务列表白底、搜索框/状态栏浅色边框；浅色模式下「已禁用」筛选后搜索栏残留空灰块、侧栏品牌副标题为浅灰色字、部分线性图标按钮缺背景。
- **根因 ①：`MiniCalendar` 自重着色缺失**。`set_palette` 仅把新调色板存进 `self._pal`，从未回写自身与 `top/wk/grid` 三个容器的 `bg`；`IconCanvas.set_color(color)` 也只改前景、不碰 `bg`，导致月历面板在主题切换后仍是浅色旧底。
- **根因 ②：主窗口漏登记控件**。`_apply_theme` 依赖 `_theme_main_widgets` 列表重着色，但标题/副标题/调度指示点/调度状态文本/搜索图标画布/列表画布/列表内框/计数标签/状态标签此前未登记，主题切换时这些控件保持浅色旧值。
- **根因 ③：空筛选胶囊未隐藏**。`_update_cal_reset_btn` 在未选日期时只清空文字不 `pack_forget`，遗留在搜索栏中的空 `Button` 形成浅色空灰块。
- **根因 ④：高亮边框（highlightbackground）不参与主题**。`_apply_theme` 重着色 `bg/fg` 但不处理 `highlightthickness>0` 控件的 `highlightbackground`，卡片/搜索框在深色下仍保留浅色 `#E5E7EB` 边框。
- **根因 ⑤：侧栏品牌副标题匿名存储**。`brand_sub_lbl` 未具名，侧栏重着色循环漏掉它，深色下保持浅灰 `#6B7280` 字。
- **修复**：`MiniCalendar.set_palette` 重写——统一重设容器/标签 `bg` 与星期标签/到期圆点配色，`IconCanvas.set_color` 增加 `bg` 参数；主窗口补登 9 个遗漏控件；`_update_cal_reset_btn` 未选日期时 `pack_forget()`；`_apply_theme` 新增 `highlightbackground` 随主题切换；侧栏品牌标签具名化并随侧栏主题重着色。
- **测试：新增 `tests/test_theme_light_residue.py`（4 例）**——遍历控件树审计深色模式下不应出现的浅色背景/边框/前景，并校验空筛选胶囊不占空间；任何残色回归都会令其失败。pytest 总量 **119 → 123 例全绿**。
- **发布物**：重构建 `WinTask.exe`（**29.54 MiB**、合法 PE），`ruff` / `mypy` / `pytest`(123) / `verify_build.py` / 真机启动 五步全绿；浅色/深色主题均验证无残色。

### V1.0.27 构建修订 4（2026-09-17）— 修复 Header 副标题裁切 + 侧栏底部改显品牌 logo

> 用户截图反馈主界面存在「显示问题」，并要求把左下角显示日期/时间的位置改为显示图片内容。

- **现象 ①（显示缺陷）**：主区顶部 Header 固定 `height=70` + `pack_propagate(False)`，`title_box` 实际只分到 `70-28=42px`，副标题「添加、编辑、删除计划任务」被压缩到约 **3px**（仅露字头，不可读）。像素分析确认副标题文本带高仅 4px（应为 ~17px 行高）。
- **根因 ①**：Header 高度写死且禁止子控件撑开；标题（37px）已占满，副标题无空间。
- **修复 ①**：移除固定高与 `pack_propagate(False)`，改由内容自适应（实测 Header 90px、副标题 23px 完整显示）。
- **变更 ②（用户要求）**：侧栏左下角原「日期/星期/时间」翻页时钟（V1.0.22）改为展示**品牌 logo 图片**（`logo.png` 红白风车）。`_build_sidebar_clock` 重写为创建 logo 容器 + Label，新增 `_render_sidebar_logo()` 按当前侧栏底色用 Pillow 合成、随主题重着色；1 秒定时器保留，仅用于刷新顶部大时钟。旧 `_clock_blocks` 及翻页三块结构移除。
- **打包资源**：`logo.png`（256×256，由 `WinTask.ico` 的 256px 帧导出）加入 `WinTask.spec` 的 `datas`，运行时 `_resource_path("logo.png")` 定位；已确认打入 EXE 归档（与 `WinTask.ico` / `avatar.gif` 同列）。
- **测试**：新增 `tests/test_sidebar_logo.py`（5 例：容器 pack / 资源存在且 256×256 / 浅深双主题合成 / 旧 `_clock_blocks` 已移除 / 大时钟仍刷新）；`tests/test_layout.py` 新增 `test_header_subtitle_not_clipped`（1 例，断言副标题实际高 ≥ 内容所需高）；退役 `tests/test_clock.py`（5 例翻页时钟用例）。pytest 总量 **123 → 124 例全绿**（18 个测试文件）。
- **发布物**：重构建 `WinTask.exe`（**29.57 MiB**、合法 PE），`ruff` / `mypy` / `pytest`(124) / `verify_build.py` 全绿；Header 副标题实测 23px 完整、侧栏 logo 132×132 正常合成。

### V1.0.27 构建修订 5（2026-09-17）— 修复新建/编辑对话框「时间」字段下拉框被裁切

> 用户截图反馈新建/编辑定时任务弹窗的「时间」字段仅显示 `:` 分隔符，小时/分钟下拉框不可见。

- **根因**：「时间」字段的小时/分钟下拉由「只设 width、未设 height」且调用 `pack_propagate(False)` 的 `Frame` 包裹 27px 高的自定义 `Dropdown` 构成。tkinter 中 `pack_propagate(False)` 在只设 width 时不会按子控件高度自适应，而是把 Frame 高度压到约 **1px**，将 27px 的下拉框裁切，界面只剩 `:` 可见。相同写法还藏在「每 N 单位」下拉（`width=92`）与「排除时间段」起/止下拉（`width=50`，`_time_dd` 局部函数）里。
- **修复**：给这 4 个定宽 `Frame`（时间字段 `hw`/`mw`、每 N 单位 `uw`、排除时间段 `_time_dd` 内的 `w`）补 `height=28`，使 27px 高的下拉框完整渲染。
- **测试**：新增 `tests/test_layout.py::test_task_dialog_time_fields_not_collapsed`，断言四个下拉 `winfo_height() >= winfo_reqheight()`（均 ≥27px，而非 1px）。pytest 总量 **124 → 125 例全绿**。
- **发布物**：重构建 `WinTask.exe`（**29.58 MiB**、合法 PE，MD5 `c5aae998458911544dd43183eeccf20f`），`ruff` / `mypy` / `pytest` / `verify_build.py` 全绿。注：打包时根目录 `WinTask.exe` 被本机运行中实例（PID 1652）占用未能就地覆盖，新构建已正确打入分享包 ZIP，并以 `WinTask.exe.new` 暂存于包根，关闭运行中实例后改名覆盖即可生效。

### V1.0.27 构建修订 6（2026-09-17）— 更换品牌 logo 与程序图标（新版「小红伞」素材）

> 用户提供高清「小红伞」素材图（1024×993，红／白／银 8 叶风车），要求侧栏 logo 与程序图标均改用该素材。

- **素材处理**：原图背景为白色，而风车的白叶片本身也是白色，按颜色直接去背会把叶片一起吃掉。改用「边界洪水填充 + 孔洞填充」：由图形外部把连通白色标为背景，再把被灰度描边封住的白叶片内部补回；末对 alpha 做高斯平滑抗锯齿。原图底部**昵图网水印**（y 963–983）在裁切时排除，风车实际范围 x 88–933 / y 89–938。
- **抠图核验（3 项）**：8 条**叶片中心线**前景占比 96–100%；8 条**间隙中心线 0%**；旋转 45° 轮廓 **IoU = 0.950**（8 重对称成立）。
- **资源重建**：`logo.png` 改为 **256×256 RGBA**（藏蓝圆角方块 `#232838` + 风车，圆角半径 22.6%、风车内缩 85.5%、四角透明）；`WinTask.ico` 重建为 **7 档（256/128/64/48/32/24/16）**，≤48px 档先做轻微高斯模糊以压掉粗纹理噪点、保证小尺寸可辨。
- **图标核验（强证据）**：EXE 内图标组数 = 1；`ExtractIconExW`（取自 **shell32**，写成 user32 会报 `function not found`）提取的 32px 帧与**新 ICO 帧平均绝对差 0.00**（逐像素一致），与旧 ICO 差 36.48；归档内 `logo.png` MD5 与磁盘一致。
- **门禁**：`ruff`（6 源文件 All checks passed）、`mypy`（6 源文件 Success: no issues）、`pytest` **125 例全绿**、`verify_build.py` 通过。
- **发布物**：重构建 `WinTask.exe`（**29.75 MiB** / 31,193,672 B / 合法 PE，MD5 `c71bec972e6700171e08ef5c21d01769`）；分享包 ZIP 41 条目、`testzip` OK、无构建/运行残留，ZIP 内 EXE 与根 EXE 及 `校验.txt` 三者 MD5 一致。
- **原件备份**：旧 `logo.png`（MD5 `3f98f418fadf80ba576fcfa9ad14be30`）与旧 `WinTask.ico`（MD5 `44edda15d82ca0a84ef81faff628d39f`）已备份至 `E:\AI-tools\_build_artifacts_v1.0.27\`。

### V1.0.27 构建修订 7（2026-09-17）— 主窗口按设计稿重做版式（令牌化 + 任务表 + 月历五态）

> 用户提供重设计稿效果图，要求把主窗口改成设计稿的版式。**范围仅主窗口**，不含新建/编辑弹窗；侧栏与弹窗维持原样。

- **设计令牌**：`theme.py` 由零散取色收敛为一套令牌（中性灰阶 + 单一主色），新增 `subtle`/`sunken`/`text3`/`primary_soft`/`ok_text`/`border_strong`/`cal_sel_bg`/`cal_sel_fg`，旧键名全部保留。
- **大时钟压缩进页头**：`BigClock` 由「大卡片（38pt 时间 + 大留白）」重写为页头右侧一行紧凑时钟（横向 `HH:MM:SS` + 日期/星期 + 倒计时），保留 `date_lbl`/`time_lbl`/`cd_lbl` 与 1 秒刷新；页头副标题改为动态汇总「共 N 个任务 · M 个已启用 · 下次执行 HH:MM」。
- **KPI 行**：4 张等宽等高卡（实测均 96px）；数值为 0 用主文字色、非 0 才用语义色。
- **工具栏**：搜索框 + 分段控件（选中项白底加粗）+ 两个图标按钮（刷新下次执行 / 显示隐藏月历，折叠后任务表 714 → 1036px）；日期筛选提示移至底栏。
- **月历五态**（`MiniCalendar` 重做）：今天=主色实心圆（圆点改白）、已选中=浅蓝底 + 1px 主色描边、有任务=4px 圆点、周末=灰字、**非本月=更浅灰但可点击**；新增「今天」复位按钮；底栏图例。
- **任务表**：`_make_task_row` 由 3 列卡片行改为 4 列表格（任务/计划/状态/操作）+ 行间分隔线；任务列加动作图标方块；新增 `_format_plan_cell()` 压缩周几为区间；**星期胶囊由任务列移入计划列**（消除与「周一至五」文案的重复表达），任务行高度 96px → **69px**。
- **底栏**：「导入配置 / 导出配置」合并为「导入 / 导出」+ 下拉菜单（`_post_io_menu`）。
- **表头对齐**：表头与行是两套独立 grid，新增 `_sync_table_header()` 在 `after_idle` 按滚动条实宽补白表头右侧，实测四列边缘偏差 **0px**。
- **无肉眼核验**：几何审计脚本逐项判定全部通过（列对齐、KPI 等高、页头未裁切不重叠、双栏宽度、行高与图标、暗色无残色）；另实测折叠月历 / 刷新 / 筛选清除 / 分段切换 / 今天按钮 均可正常运作。
- **门禁**：`ruff` All checks passed、`mypy` 6 源文件 no issues、`pytest` **126 例全绿**（新增 2 例，共 127；`test_single_instance_mutex` 因本机有运行实例持有互斥体而跳过）。`test_layout.py`、`test_history_batch.py` 中依赖旧 3 列结构的位置已更新。
- **发布物**：重构建 `WinTask.exe`（**29.75 MiB** / 31,199,952 B / 合法 PE，MD5 `6a0e477a1d22a7691b3c70b0c3a039c3`）；分享包 ZIP `testzip` OK、无构建/运行残留，ZIP 内 EXE 与根 EXE 及 `校验.txt` 三者一致。

### V1.0.27 构建修订 8（2026-09-17）— 新建／编辑定时任务弹窗按设计稿重做

> 修订 7 只改了主窗口，用户随即反馈弹窗仍与设计稿不符。本次把弹窗按同一份设计稿重做，**只动布局与样式，业务逻辑、配置字段、组件接口一律未变**。

- **遮罩层（新增）**：`_build_scrim()` 在主窗口上方铺一层 **35% 深色遮罩**（独立 `Toplevel` + `overrideredirect` + `-alpha=0.35`，尺寸贴合主窗口并 `lower(self)` 压到弹窗之下）；`destroy()` 重写为先销毁遮罩再销毁弹窗；主窗口 `winfo_viewable()` 为假时不铺（避免污染 headless 环境）。`_request_close()` 统一关闭路径，绑定在 Esc / 标题栏 `×` / 「取消」三处。
- **头 / 尾固定**：`_build_scrollable()` 改为三行结构（header / Canvas+Scrollbar / footer），仅中间行 `weight=1`。原先把标题写在滚动区里，内容一长标题滚走、保存键可能被挤出屏幕。**头尾用自适应高度**（实测头 84px、底栏 59px），不写死 `height` + `pack_propagate(False)`（那正是修订 5 的病因）。窗口宽度 **660 → 720**（`minsize 660 / maxsize 760`），`_fit_window` 的高度估算计入 header。
- **单列栅格**：废弃「左列基本信息 + 右列提醒」的双列瀑布与每项一层描边卡；新增 `_form_row` / `_row_label` / `_sub_cell` / `_dd_cell` / `_entry` 五个栅格辅助，全弹窗共用「标签列 96px + 控件列 1fr」，行距 12px。实测所有行标签左边缘完全一致。
- **开关行化**：新增 `_switch_row()`（左两行文字 + 右 `ToggleSwitch`）与 `_row_divider()`，取代三张浅灰卡片；「执行前提醒」子行与邮件选项在开关关闭时 `pack_forget()`，开启时 `pack(after=开关所在行)` 插回原位。
- **执行日期快捷**：新增 `_quick_date(offset)` / `_pick_date()`，即「今天 / 明天 / 自定义…」；`_pick_date` 用带格式校验的小 `Toplevel` 兜底（tkinter 无原生日期选择器）。
- **高级选项折叠行**：整宽浅色带 + 三角 + 「展开 ▼」，新增 `_update_advanced_badge()` 显示「N 项已配置」（统计「结束日期」与「启用排除时间段」，0 项时隐藏）。
- **字段标签层级改由颜色承担**：按设计稿改为常规字重的次要色（不再加粗）。长标签（如「程序路径（显示提醒无需…）」）会撑宽 96px 列导致控件错位，改为**短标签 + 字段下方灰色说明行** `path_hint`（按动作联动、空文本 `grid_remove()` 收起），信息不丢。
- **踩坑与修复（4 处）**：① `-ipady` 是 pack/grid 的选项而非 `Entry` 构造选项 → 新增 `_PaddedEntry` 子类在 `grid()/pack()` 时补默认值；② 控件在**构造时**就绑定 master，先建 `Dropdown(r, ...)` 再 `pack` 进新容器会报 `geometry manager ... already has slaves managed by grid` → `_dd_cell` 改为接收工厂函数、由定高容器创建控件；③ `grab_set()` 在同进程多 `Tk()` 场景会抛 `another application has grab` 并连锁失败 → 包 `try/except tk.TclError` 降级为非模态；④ 折叠区控件无几何（坐标为 0）→ 布局断言只统计 `winfo_ismapped()` 的控件。
- **测试**：`test_layout.py` 新增 `test_task_dialog_structure_and_grid`（头尾归属固定层、头/尾实高、行标签左边缘一致性、控件不塌缩、分区标题带数量）与 `test_task_dialog_date_shortcuts_and_advanced_badge`（今天/明天、徽章计数、折叠展开）。`test_ui_polish.py` 三处按新契约更新：路径自解释改为断言 `path_hint`、`test_field_hierarchy` 由「加粗」改为「常规字重 + 次要色 + 标签列对齐」、`test_modern_components` 的「两列布局」改为「三个分区标题带按单列自上而下」。pytest **126 → 128 例全绿**。
- **无肉眼核验**：`scripts/audit_layout.py` 新增 **[8] 编辑弹窗** 段（真机），除结构断言外用 **GDI 屏幕取点**验证遮罩生效——打开前后同点亮度比 ≈ `1/(1-0.35)` = **1.54**（实测 246→160、255→166，连续两次运行完全一致）。取点须按 `GetDeviceCaps(DESKTOPHORZRES)/winfo_screenwidth()` 做 **DPI 换算**（本机 1.5×；DPI 非感知进程里 Tk 报逻辑像素、屏幕 DC 用物理像素，不换算会误判「遮罩没生效」），并在取点前把窗口临时置顶。
- **发布物**：重构建 `WinTask.exe`（**29.76 MiB** / 31,210,127 B / 合法 PE，MD5 `40bba6ecd72a313cc096342ed4fd5e64`），`logo.png` / `WinTask.ico` / `avatar.gif` 三件资源已确认内嵌且与磁盘逐字节一致；`ruff` / `mypy` / `pytest`(128) / `verify_build.py` / `scripts/audit_layout.py`(46 项) 全绿。
- **原件备份**：改动前的 `task_scheduler.py` / `widgets.py` / `theme.py` 与 `tests/test_layout.py` / `tests/test_ui_polish.py`（扁平命名）备份至 `E:\AI-tools\_build_artifacts_v1.0.27\R8_before_20260917_130905\`——本次改动前未先备份，该副本取自**修订 7 的分享包 ZIP**（ZIP 内含全部源码），并已验证不含本次新增的 `_build_scrim` / `_dd_cell` 工厂签名 / `_PaddedEntry`、且仍为 `left_col`/`right_col` 双列布局。

### V1.0.27 构建修订 9（2026-09-17）— 修复「新建任务未到设定时间就被执行」

> 用户反馈：新建任务、设定一个尚未到来的时间，保存后任务立刻被执行了一次。

- **根因一（直接原因）：时间下拉未回写变量**。`Dropdown` 只维护自身 `_value` 与标签，**回写外部变量必须显式传 `on_select`**；弹窗 6 个自定义下拉中仅 `hour_dd` / `minute_dd` 漏传。界面选 15:30（下拉显示 15:30）但 `hour_var` 仍为默认 `08`、`minute_var` 为 `00` → 保存成 `time="08:00"`；「仅一次」的 `once_date` 又被自动填成**今天** → 08:00 已过 → 执行器 `now >= target` 成立 → **建完即执行**。同源缺陷：改时间后「下次执行」预览不刷新（此前只有 `repeat_var` 注册 trace）。
- **根因二：显示与执行语义相反**。`compute_next_scheduled` 明确「当天时刻若已过则从明天起算」（一次性任务返回 `None`，界面显示 `-`）；`executor` 用的 `is_due_now` 只看「今天命中」不看时刻是否已过，叠加「当天无触发记录即执行」，而触发记录是进程内状态、新建任务天然没有 → 必执行一次。程序启动由 `_is_missed` + 补跑对话框兜住，运行中新建不经过该路径。
- **修复 ①**：`hour_dd`/`minute_dd` 补 `on_select`；`hour_var`/`minute_var` 注册 trace → 「下次执行」预览跟随时间变化。
- **修复 ②**：新增 `TaskEditDialog._time_from_ui()`，**以界面实际显示的下拉值**为真值来源并回写变量，`_ok()` 改由它取值——同类「漏绑」不会再静默吞掉用户改动。（`_update_next_execution()` 仍读变量：载入任务时 `_update_repeat_ui()` 先于 `_sync_dropdowns()` 触发，读下拉会覆盖已载入的时间。）
- **修复 ③**：新增 `SchedulerApp._guard_past_time_on_create()`；新建任务若目标时刻今天已过，保存前弹「执行时刻已过」确认框——顺延（once → `once_date` 推明天；weekly/interval → 今天写入 `skip_dates`）或立即执行一次。**仅对新建介入**，编辑已有任务不弹窗。
- **端到端验证**：真机跑执行器循环（把 `_fire` 换成记录器以免真拉起程序）——「2 小时后」任务触发 **0** 次；「今天已过时刻」任务触发 1 次（即被拦截的场景）；顺延到明天后触发 **0** 次。
- **测试**：`tests/test_dialog.py` 新增 3 例（回写与保存值一致 + `is_due_now` 目标时刻校验、编辑改时间生效、新建拦截三种分支）。pytest **128 → 131 例全绿**。
- **发布物**：重构建 `WinTask.exe`（**29.77 MiB** / 31,211,953 B / 合法 PE，MD5 `a4785e2ee73670d8d786937a905e677d`）；`ruff` / `mypy` / `pytest`(131) / `verify_build.py` / `scripts/audit_layout.py`(46 项) 全绿。
- **原件备份**：`task_scheduler.py` / `widgets.py` / `tests/test_dialog.py` 改动前版本备份至 `E:\AI-tools\_build_artifacts_v1.0.27\R9_before_20260917_134821\`（取自修订 8 的分享包 ZIP，已验证不含本次新增符号）。

### V1.0.27 构建修订 10（2026-09-17）— 导出配置：默认文件名带日期时间 + 可携带应用设置

- **需求**：导出配置文件时提供**默认文件名**且**带日期时间**。用户决策：时间戳**到秒**、文件名**带主机标识**、默认导出**任务 + 应用设置**、并提供「导出 SMTP 密码」开关（**默认关闭且不记忆**）。
- **默认文件名**：`WinTask_配置_{主机标识}_{YYYY-MM-DD}_{HHMMSS}.json`。
  - 到**秒**：多机部署时同一分钟内会连导数台机器的配置，到分必然撞名，系统加 `(1)` 后无法判断新旧。
  - 日期用连字符全格式，与日志的 `%y%m%d`（`logs/260917.log`）**故意不同**——日志是程序内部文件无人阅读，导出文件要发邮件给人看，可读性优先。
  - 主机标识三级取值：**环境变量 `WINTASK_HOST_ID` → 配置 `host_id` → 真实主机名 → `host`**，末级兜底保证不出现空段。
- **文件名清洗（5 条规则）**：非法字符 `\ / : * ? " < > |` 与控制字符 → `-` 并合并连续 `-`；去首尾的点 / 空格 / 连字符 / 下划线；恰好等于保留设备名（`CON`/`PRN`/`AUX`/`NUL`/`COM1-9`/`LPT1-9`，不分大小写）时追加 `-host`；主机段截 24 字符；清洗后为空回落 `host`。
- **顺带修掉一个数据丢失缺陷**：导出只写 `{"tasks"}`，而程序自己落盘写 `{"tasks","settings"}` —— **两处 schema 不一致**，导出丢掉了**全部设置**（邮件配置、提醒提前量、日志保留天数、主题），换机导入后邮件通知**静默失效**。现导出对齐落盘 schema。
- **导出文件新增 `_meta`**：`app` / `app_version` / `exported_at` / `host_id` / `task_count` / `schema` / `scope` / `has_password`。
- **导出范围三档**：`仅任务` / `任务 + 应用设置`（默认）/ `全部（含邮件配置）`；**导出始终是全量任务**，不受列表筛选影响（按筛选导出会让交接文件缺任务）。
- **SMTP 密码默认不导出**，且未勾选时 `password` 键**整个不存在**而非空串——写成空串会在导入端把目标机已配好的密码**清空并静默失效**。开关仅在「全部」档可用、**离开该档自动关闭**（避免「开着却无效」的静置开关）、**不写回配置**。
- **机器属性永不导出、导入时永不覆盖**：`host_id` / `autostart` / `last_export_dir` / `last_import_dir`。它们是「这台机器」的属性而非「这套任务」的配置——被覆盖后 A 机配置分发到 B 机，B 机就变成了 A 机的名字。
- **新增 `ExportConfigDialog` / `ImportConfigDialog`**：写盘前可见文件名（分段着色预览，**预览与实际保存的是同一字符串**）、目标目录、导出范围、明文密码警示条；导入侧显示来源机器 / 导出时间 / 程序版本 / 文件内容，逐项选择「任务 / 应用设置 / 邮件配置」（邮件默认不勾），底部固定列出**不会被覆盖**的本机属性。
- **导入健壮性**：旧版文件（无 `_meta`）按 `schema=1` 正常导入；`schema` 高于本程序支持值时**中止并提示**，不做半解析；设置按白名单导入（只认 `log_retention_days` / `theme`）；导入主题时**立即切换界面**，避免「配置变了界面没变」。
- **目录记忆**：新增 `last_export_dir` / `last_import_dir`（导入导出分开记）；目录被删或失效时**静默回落**「我的文档」→ 程序目录。
- **重构**：把「遮罩层 / Esc 关闭 / 居中对齐」从 `TaskEditDialog` 上提到 `ThemedDialog` 基类（三个对话框共用，原先只有一份）；新增自绘单选/复选指示器（纯 tkinter，不依赖 PIL）。`theme.py` 新增令牌 `primary_line`（浅 `#B5D4F4` / 暗 `#2B4A78`），两个字典同时写入。
- **测试**：新增 `tests/test_export_naming.py`（**58 例**）。pytest **131 → 189 例全绿**（1 例互斥体测试因本机运行实例环境性跳过）。
- **发布物**：重构建 `WinTask.exe`（**29.79 MiB** / 31,232,046 B / 合法 PE，MD5 `63751092c140dfa9e90fb69cfdd8ee96`）；`ruff` / `mypy` / `pytest`(189) / `verify_build.py` / `scripts/audit_layout.py`(**62 项**，新增 [9] 导出导入对话框 16 项) 全绿。
- **原件备份**：`task_scheduler.py` / `widgets.py` / `tests/test_dialog.py` 改动前版本备份至 `E:\AI-tools\_build_artifacts_v1.0.27\R10_before_20260917_140624\`（已断言不含本次新增符号）。

### V1.0.27 构建修订 11（2026-09-17）— 导出 / 导入默认目录改为「程序运行目录\导出」

- **需求**：导出配置文件时，默认导出到**程序当前运行目录下的「导出」文件夹**。
- **默认目录**：`<程序运行目录>\导出`（打包态 = EXE 同级目录；开发态 = 源码目录），**不存在时自动创建**。
- **优先级**：上次用过的目录（仍存在）> `程序目录\导出` > 程序运行目录。首次导出落在「导出」文件夹；此后若手动改到别处会记住那个目录。
- **提示如实区分**：「保存位置」右侧显示「已记住上次导出目录」还是「默认位置：程序目录下的「导出」文件夹」——避免「以为在用默认值、其实在用历史值」。
- **为什么不用「我的文档」**：程序要铺到多台服务器，导出物是给运维取走的交接件；固定子目录既好找，也能被脚本按固定路径抓取。
- **健壮性**：程序目录建不出「导出」子目录（如只读安装目录）时逐级回落到程序目录 →「我的文档」，绝不让导出失败。
- **打包安全**：`导出/` 与 `config/`、`logs/` 一同列入分享包排除目录，避免用户导出物被打进下一个 ZIP。
- **新增**：常量 `EXPORT_SUBDIR = "导出"`、模块函数 `_export_default_dir()`、方法 `SchedulerApp._dir_is_remembered()`；`ExportConfigDialog` 增加 `remembered` 参数。
- **测试**：`tests/test_export_naming.py` 新增 3 例。pytest **189 → 192 例全绿**。
- **发布物**：重构建 `WinTask.exe`（**29.79 MiB**，合法 PE）；`ruff` / `mypy` / `pytest`(192) / `scripts/audit_layout.py`(62 项) 全绿。

### V1.0.27 构建修订 12（2026-09-17）— 专业结构化日志 + 底部保存配置 + 导入兜底

> 用户三项诉求：① 导入配置后底部按钮消失；② 底部要「保存配置」按钮；③ 日志要专业（启动 / 执行定时任务 / 退出全记录）。

- **① 排查 + 加固**：两个无头复现脚本实测导入后底部按钮 `winfo_manager` 仍为 `"pack"`、footer 高 44px、无残留遮罩——导入逻辑本身未见缺陷（同类误报）。仍加固：`ImportConfigDialog._ok` 在 `destroy()` 前 `grab_release()`（修 OK 与取消/Esc 的 grab 不对称）；新增 `SchedulerApp._ensure_footer_visible()`，导入保存后幂等重新 `pack` footer 与全部底部按钮并 `lift()` 主窗口，回收残留遮罩/抓取。
- **② 底部「保存配置」按钮**：底部右侧新增幽灵按钮「保存配置」，与文件菜单同源（均调 `_save_config`），登记进 `footer_btns` 随主题重着色，便于随时手动落盘（原子写 + 3 份滚动备份）。
- **③ 专业结构化日志（核心）**：新增 `AppLogger`（线程安全、按天滚动 `logs/YYMMDD.log`，格式 `[YYYY-MM-DD HH:MM:SS.mmm] [LEVEL] [Component] 消息`，四级 + 级别过滤，写盘失败降级不抛异常）。覆盖全生命周期：启动（版本/pid/os/python/主机标识/主题/自启/配置/日志目录）、配置加载、调度启动、暂停/恢复、保存、导入（决策+完成）、导出（成功+失败）、任务增删改/启停/重命名/复制、一次性完成自动禁用、错过补跑、执行器警告与明细、退出（运行时长+任务基线）、第二实例拦截、未捕获异常。`executor.py` 同步增强执行明细（带路径与结果）/提醒内容/执行前警告/异常路径。查看器新增 WARN 配色并按关键词把成功类标绿。
- **测试**：新增 `tests/test_logging_rev12.py`（**11 例**）。pytest **193 → 204 例全绿**。
- **门禁**：`ruff`（All checks passed）/ `mypy`（6 源文件 no issues）/ `pytest`(204) / `verify_build.py` / `audit_layout.py`(62 项) 全绿。
- **发布物**：重构建 `WinTask.exe`（**29.79 MiB** / 31,242,164 B / 合法 PE，MD5 `4c824483dafcbab2ec2c5e1fce6462cc`，SHA256 `667f140002de1bdb36088aab2d3fff5388132db1b57d13e0dc12232cf114f1cf`）。

### V1.0.27 构建修订 13（2026-09-17）— 修复被启动程序继承本程序工作目录（相对路径产物落错地方）

> 用户报：定时任务调用 `E:\Services\BKSQL\BK80.CMD`，脚本里 `SET "OUTPUT_DIR=.\BK80wood"`，
> 运行后 `BK80wood` 却出现在 **WinTask 自己所在目录**，而不是脚本所在目录。

- **根因**：`executor.TaskExecutor._start_program` 调 `subprocess.Popen(cmd, ...)` 时**未传 `cwd`**，
  子进程继承父进程工作目录（双击启动时即 EXE 所在目录），脚本里的 `.\xxx` 相对路径便落到 WinTask 目录。
  手动双击该脚本时 CWD 是脚本自己所在目录，所以「手动跑没事、交给调度器就跑偏」。
  已用等价脚本实测复现：旧行为下子进程 `%CD%` = `...\WinTask`，产物落在该目录、脚本目录反而为空。
- **修复**：新增 `TaskExecutor._resolve_workdir(path, workdir)`，默认把工作目录设为**被启动程序自身所在目录**
  （等价手动双击），优先级：任务显式 `workdir`（存在）> `os.path.dirname(path)`（存在）> `None`（继承，维持旧行为）。
  路径两端引号自动剥离；显式目录不存在时静默回退并在运行日志注明，**绝不抛异常**。
- **新增每任务「工作目录」选项**：编辑弹窗在「命令参数」下增加「工作目录 可选」行（输入框 + 浏览… + 实时提示，
  填了不存在的目录时提示变警示色但不阻塞保存）；仅「启动」动作可用，其它动作保存时强制清空。
- **四处调用面全部透传**（否则界面字段等于摆设）：`_fire`、`SchedulerApp._execute_task`、
  `SchedulerApp._apply_catchup`、以及唯一真正 `Popen` 的 `_start_program(path, args, hidden, workdir="")`。
  参数为**追加型可选**，既有 4 参数调用不受影响。
- **可观测**：执行日志新增实际工作目录，如 `已启动 (PID=1234) | 工作目录=E:\Services\BKSQL`；
  配置的目录不存在时写明「（配置的「X」不存在，已回退到程序所在目录）」。
- **兼容性**：配置无需迁移——`_load_config` 对任务不做键白名单，`workdir` 随任务字典原样存取，
  导入/导出（导出任务=`True`）一并带走；**旧配置没有该键 → 空串 → 走默认规则**。
- **测试**：新增 `tests/test_workdir_rev13.py`（**17 例**）——解析规则 4 例、`Popen` 实收参数 3 例、
  动作/日志透传 3 例、对话框字段 4 例，以及**真机端到端 1 例**（造等价 `.CMD`，把父进程 CWD 切到
  「模拟 WinTask 目录」，断言产物只出现在脚本目录、且**没有**出现在模拟的 WinTask 目录）。
  另含引号容错等。pytest **204 → 221 例全绿**。
- **门禁**：`ruff`（All checks passed）/ `mypy`（6 源文件 no issues）/ `pytest`(221) / `verify_build.py` 全绿。
  （构建期修掉 mypy 新报的 `Popen` 重载不匹配：`Popen` 的 `cwd` 改用 if/else 两个显式分支，不用 `**kwargs` 字典。）
- **发布物**：重构建 `WinTask.exe`（**29.80 MiB** / 31,245,689 B / 合法 PE，MD5 `62b6714f5714eee833bf3ac000f958d9`，SHA256 `8bacbe775defcc5c60773d1f7d1c5228c33d68bb90bd69c91d408c5750375a62`）。

## V1.0.26 (2026-09-13) — 正式发布

> 自 V1.0.25 以来的正式发布版本：含一项用户可见新功能（开机自动启动）与两项工程化加固（CI 四闸门、调度边界不变量测试）。

- **新增：开机自动启动（P0-3）**：设置中新增开关，写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\WinTask`，开机拉起本程序（打包后指向 EXE）；仅 Windows 生效，导入/导出配置不影响该开关；非 Windows 下开关显示「（仅 Windows 支持）」并静默降级。
- **工程化：CI 加固为四道闸门（P0-1）**：`lint`(ruff) / `type-check`(mypy) / `test`(pytest) / `build-smoke`(PyInstaller 出 EXE + 校验)；mypy 顺手修复了「手动执行/补跑路径 `TaskExecutor` 被当作类方法未绑定调用」的真 bug（运行时 `self._launched` 会崩溃）。
- **工程化：调度边界不变量测试（P0-2）**：新增 23 例边界测试（跨午夜 / 跨月 / 排除窗口半开边界 / 一次性跨日 / 错过补跑 / DST 墙钟契约），pytest 总量 **106 例全绿**。
- **发布说明**：见 `发布说明.md`（运行 EXE、「关于」对话框应显示 V1.0.26、Windows 上勾选开机自启后重启验证、构建冒烟校验体积≥15MiB）。

## 工程化（2026-09-13）— CI 加固为四道闸门：ruff + mypy + pytest + 构建冒烟

> P0-1：此前 CI 仅跑 pytest，无法拦住「能测过但出包坏 / 类型隐患」类回归。本轮把质量闸门补齐。

- **CI 重写为四个独立 job（`.github/workflows/ci.yml`）**：`lint`(ruff) / `type-check`(mypy) / `test`(pytest) / `build-smoke`(PyInstaller 出 EXE + 校验)，任一失败即阻断合并；ruff 与 mypy 配置统一收口到 `pyproject.toml`（`[tool.ruff]` / `[tool.mypy]`）。
- **ruff 配置**：选取高信号规则 `F`(pyflakes) / `E4,E7,E9`(pycodestyle 结构) / `I`(isort) / `UP`(PEP 585/604 现代化)；刻意忽略 `BLE001`(有意盲捕 Exception 的 GUI 韧性)、`S110`(有意 try/except/pass)、`DTZ`(本地时间调度器 naive datetime 是刻意选择) 等假阳性规则。一次 `--fix` 清理 129 处（未使用导入 / 注解现代化）。
- **mypy 配置**：`ignore_missing_imports`（PIL/pystray 可选依赖无桩）；关闭 tkinter 桩噪声 `arg-type`/`attr-defined`/`misc`，保留 `call-arg` 与 `assignment` 以抓真 bug。
- **mypy 抓出并修复的真 bug（手动执行/补跑路径）**：`task_scheduler.py` 中 `TaskExecutor._execute_action / _start_program / _stop_program` 被当作**类方法**未绑定调用（`action` 会被当成 `self`，`self._launched` 运行时崩溃）。改为调用实例 `self.executor._execute_action(...)`，并在 `_execute_task` 入口加 `self.executor is None` 守卫。该路径此前无测试覆盖。
- **构建冒烟（`scripts/verify_build.py` + 新 `build-smoke` job）**：出包后校验 EXE 存在、体积 `>= 15 MiB`、且为合法 PE。15 MiB 阈值专门拦住历史上出现过的 **12.17MB 残缺 onefile** 回归（正常约 19.9MB）；不启动 GUI，headless 环境不会挂起。
- 同步修复：ruff 自动清理误删了测试依赖的「重导出」符号（`_aligned_time` / `ACTION_STYLE` / `_split_addresses` / `smtplib` / `ssl`），已在对应导入行加 `# noqa: F401` 保留。
- 验证：本地 `ruff check` 0 错、`mypy` 0 错、**80 个 pytest 全绿**；`verify_build.py` 对 19.9MB EXE 通过、对 0.1MB 残次文件按体积拦截。

## 工程质量（2026-09-13）— P0-2 调度边界不变量测试

> 调度器最易「静默算错」的是边界：跨午夜、跨月、排除窗口边界、一次性跨日、错过补跑、DST。此前仅有主路径覆盖（compute_next_scheduled / _is_missed 在 test_features/test_interval 有测），边界场景缺用例。本轮补一张「不变量」测试表，作为 CI `test` 闸门的一部分。

- 新增 `tests/test_scheduling_boundaries.py`（**23 例，全绿**），覆盖：
  - **不变量**：`compute_next_scheduled` 日级永远严格晚于 `now`，且落点时间==配置 `time`、落点日期命中周期。
  - **跨午夜**：排除窗口 `[22:00, 06:00)` 的半开边界（start 命中 / end 不命中）；子日对齐 `now=23:50 / 每 30 分钟 -> 次日 00:00`；`is_due_now` 在跨午夜排除窗口内当天不触发。
  - **跨月**：每 2 天（起点 01-30 -> 02-01）、每 1 月（31 号任务跳过无 31 天的 2 月，落到 03-31）、每 2 月（起点 01-15 -> 03-15）、每周四跨月（01-30(五) -> 02-05(四)）。
  - **排除窗口边界**：半开区间 `[start, end)` 在普通窗口与跨午夜窗口的取值；子日路径 `compute_next_scheduled` 跳过窗口内时刻（每小时 + 排除 10:00-11:00，09:30 起 -> 落到 11:00）。
  - **一次性跨日**：未来日期命中、过去日期返回 `None`。
  - **对齐(_aligned_time)**：整点倍数落点与 `23:00 + 1h` 跨午夜落次日 00:00。
  - **错过补跑(_is_missed)**：已过目标时刻=True；落在排除窗口 / 在跳过列表 / 超期(until) 均=False。
  - **DST / 时区（文档化当前契约）**：子日调度基于「锚点 + 固定时长 timedelta」推算（非墙钟对齐，跨 DST 墙钟会漂移，已知限制）；日级调度基于日历日算术，故跨 DST 墙钟时间保持不变（春令时前夕每天 08:00 -> 3/8 仍 08:00）—— 两用例锁定该行为。
- 已知限制（已写入测试文档串，未改代码）：**日级 `compute_next_scheduled` 不套用排除窗口**，只有子日路径与 `is_due_now` 套用；即列表「下次执行」可能显示一个落在排除窗口内的时刻（运行时 `is_due_now` 仍会抑制，不崩溃）。后续可让日级也套用排除窗口，届时相应测试需更新。
- 验证：本地 **pytest 全绿（80 + 23 = 103 例）**；无 GUI / 无外部依赖，可在 `windows-latest` 正常跑。

## 功能（2026-09-13）— P0-3 增加「开机自动启动」

> 常驻调度器的刚需。此前设置里完全没有开机自启选项，用户只能手动把 EXE 丢进启动文件夹。本轮在「设置」中加入开关，写入 Windows 注册表 Run 键。

- **注册表自启（`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `WinTask` 项）**：新增模块函数 `set_autostart(enabled)` / `get_autostart()`；值为带引号的 `sys.executable`，开机直接拉起本程序（打包后指向 EXE，开发态指向解释器）。
- **设置对话框新增「开机自动启动」开关**（`_show_settings`）：用 `ToggleSwitch` 呈现；仅状态变化时才写注册表，`_apply` 中调用 `set_autostart` 并同步 `settings["autostart"]`；写入失败（如缺权限）弹警告且不污染状态。
- **真值来源为注册表**：`settings["autostart"]` 仅作展示/缓存，启动时与每次加载配置时都由 `get_autostart()` 从注册表回读覆盖——避免「导入导出配置」误改开机自启。
- **跨平台降级**：非 Windows（`winreg` 不可用）下开关显示为「（仅 Windows 支持）」且函数静默 no-op，保证程序仍能启动。
- 测试：新增 `tests/test_autostart.py`（3 例），用 `monkeypatch` 注入假 `winreg` 验证 set/get 一致性与降级，**不触碰真实注册表**；pytest 总量升到 **106 例全绿**。

## V1.0.25 (2026-09-12) — UI 重设计：卡片式任务行 / 执行日志统计页 / 暗色主题

> 本轮把此前输出的设计效果图落地为代码：任务行卡片化、执行日志页结构化、新增全局暗色主题，并抽出主题访问器以支撑双主题。

- **任务行卡片化（贴合设计稿）**
  - 原任务列表为扁平行（纯白底无边框）；现改为**带 1px 描边的卡片**，行间距加大，视觉层级更清晰，与设计效果图一致。
  - 选中/悬停底色、状态徽章（已启用/已禁用）、P1-2「⚠ 配置错误」红标、历史统计（✓/✗/↻）等行为保持不变。
- **执行日志页重设计（mockup 2 落地）**
  - 原 `_show_log_viewer` 仅为「日期下拉 + 纯文本 dump」，信息密度低、成败难辨。
  - 现改为**顶部统计卡片（今日执行 / 成功 / 失败 / 成功率）+ 结构化日志行**：每行含时间（等宽）、任务/动作描述、结果彩色徽章（成功=绿、失败=红、其它=灰）；统计数字由当日日志实时解析得出。日期切换 / 刷新 / 清空当前日期逻辑保留。
- **新增全局暗色主题（mockup 3 落地）**
  - `theme.py` 新增与浅色同构的 `UI_DARK` / `SIDEBAR_DARK` 调色板。
  - `SchedulerApp` 新增主题访问器 `_ui(key)` / `_sb(key)`：所有主窗口颜色（侧栏、主区、任务行、搜索框、筛选胶囊、底部栏、日志页）一律经访问器取色，浅色路径行为与旧版完全一致。
  - 侧栏底部新增**主题切换按钮**（🌙 暗色主题 / ☀️ 浅色主题），点击即整窗重着色（侧栏、主区、时钟、任务行、筛选、调度指示、状态栏），并持久化到 `settings["theme"]`（随配置落盘，下次启动自动恢复）。
  - 默认仍为浅色；`_apply_theme()` 集中重着色，`_load_config` 在启动读到 `"theme":"dark"` 时自动应用。
- 兼容性：所有对外符号/测试调用面不变；**80 个 pytest 用例 0 失败全绿**。

### 暗色主题补全（V1.0.25 二次修订）
> 首版 V1.0.25 仅重着色了背景 + 筛选胶囊 + 列表行 + 调度指示，静态文字前景、按钮（新建任务/页脚幽灵按钮）、搜索占位符与四个对话框仍硬编码浅色 `UI[...]` 常量，导致暗色下「深字深底」不可读、弹窗始终浅色。本次补全：
- `_apply_theme()` 新增静态前景重着色：标题/副标题/搜索图标/`count_lbl`/`status_lbl` 的 `fg` 随主题切换；持久按钮（主按钮、页脚幽灵按钮）整体重着色。
- `_ghost_button` / `_primary_button` / `_icon_button` / `_add_placeholder` 全部改走 `self._ui(...)`，跟随主题。
- 四个对话框（`TaskEditDialog` / `HistoryDialog` / `CatchUpDialog` / `EmailSettingsDialog`）改为继承 `ThemedDialog`，构造时由主程序传入当前调色板 `palette=self._ui_palette()`，内部 `UI["x"]` 统一改写为 `self._ui("x")`；`HistoryDialog.RESULT_META` 改为存颜色键、运行时解析。弹窗按需新建，始终匹配当前主题。
- 验证：探针确认主窗口与对话框在暗色下 `bg`/`fg` 均正确、且可切回浅色；**80 个 pytest 用例全绿**。

### 主窗口线性图标化与全局去 emoji（V1.0.25 三次修订）
> 此前主窗口仍残留系统 emoji（侧栏 📝⏰📋📊⚙、搜索 🔍、主题切换 🌙、行内 ✎、状态 ⚠）与状态符号 ✓✗↻，视觉割裂、与设计稿不一致。本次补齐「严格按图实现」的最后一环：
- `widgets.IconCanvas` 新增 `moon` / `sun` 线性图标；侧栏导航、搜索、主题切换、任务行操作按钮（▶/✎/⋮ → play/pencil/dots）全部改用 `IconCanvas` 线性图标，主题切换随 `_apply_theme` 实时换色（浅色显示「暗色主题」/ 暗色显示「浅色主题」）。
- 全局移除界面 emoji：侧栏/主题/行内 emoji 改为线性图标；状态栏与校验提示的 ⚠、副标题与行内统计的 ✓✗↻、帮助文本的 ☐☑ 改为中文文案（成功/失败/跳过/配置错误/复选框），保证不依赖 emoji 字体、跨环境渲染一致。
- 同步更新相关测试（`test_ui_polish` / `test_layout` / `test_features` / `test_validation` / `test_history_batch`）以匹配线性图标与中文统计文案；`Dropdown` 修复 `self._root` 覆盖 `Widget._root()` 导致的销毁期 `TypeError`。
- 验证：**80 个 pytest 全绿**；重建 `WinTask.exe` 刷新至 `release/WinTask_v1.0.25/`。

## V1.0.24 (2026-09-12) — 异常可见化 / 历史缓冲 / 代码清理与拆分 / 密码加密

> 本轮落实代码评审中的 **P0-1（静默吞异常）**、**P0-3（history 高频写盘）**、**P1（死代码清理 + 调度双份逻辑归并）**、**P2（模块拆分 + SMTP 密码 DPAPI 加密）**。功能与界面无变化，纯可靠性与可维护性升级。

- **P0-1：内部异常不再被静默吞掉**
  - 原历史/配置写盘失败、`_log_event` 执行日志写盘失败等路径存在 `except Exception: pass` 或仅 `print`，配置/历史可能悄悄丢失且无任何提示。
  - 新增模块级 `_log_error(msg)`：同时写入 `logs/errors.log` 并输出到 stderr，自身写盘失败也绝不抛出。
  - `_save_history` 写盘失败 → `_log_error("运行历史写盘失败: …")` 并保留脏位以便下次 flush 重试；`_log_event` 失败 → `_log_error("执行日志写盘失败: …")`。
- **P0-3：运行历史由「每次追加全量写盘」改为「缓冲 + 周期刷盘」**
  - 原 `_append_history` 每次调用都 `_save_history` 全量重写 `history.json`；「每 N 分钟」等 subday 任务会每分钟反复写整文件，磁盘与 CPU 空耗。
  - 现 `_append_history` 仅置 `_history_dirty` 脏位；主线程每 15 秒由 `_periodic_history_flush`（经 `root.after(15000)` 自调度）统一落盘；退出时 `_quit` 调 `_flush_history` 兜底，避免丢失最近 15 秒记录。
  - `_save_history` 改 `backup_count=0`（不滚动备份历史文件，降低高频写盘开销）；写盘失败保留脏位以便重试。
- **P1：死代码清理 + 调度双份逻辑归并**
  - 删除约 946 行冗余代码：`resource_path`、重复的本地 `EmailNotifier`/`TaskExecutor`/`compute_next_scheduled`/`_aligned_time`/`_rounded_rect`/`ToggleSwitch`/`RoundedChip`、`_update_sched_indicator` 重复实现、未使用的 `_build_*` 残留与 `_DummyChk`。
  - 调度判定统一收敛到 `scheduler_core`：`is_due_now(task, now)`（当前是否到点）、`matches_on_date(task, d)`（某日期是否命中）、`compute_next_scheduled`（下次执行）、`_subday_period`/`_interval_day_matches`/`_in_exclude_window`/`_is_missed`。`TaskExecutor.run` 与 `compute_next_scheduled` 原各自实现周期/排除/skip 判定，现共用内核，消除漂移风险。
  - `TaskExecutor` 保留 `_subday_period`/`_interval_day_matches`/`_is_missed` 静态代理方法（转发至 `scheduler_core`），维持既有测试/打桩调用面。
- **P2：模块拆分（4286 行单体 → 6 个内聚模块）+ SMTP 密码加密**
  - 拆分：`theme.py`（UI 常量与 `_rounded_rect`）、`scheduler_core.py`（纯调度内核，无 tkinter/线程依赖）、`notifier.py`（`EmailNotifier` + DPAPI 加解密）、`widgets.py`（`ToggleSwitch`/`RoundedChip`）、`executor.py`（`TaskExecutor`）、`task_scheduler.py`（GUI 主程序，重导出关键符号以保障既有 `from task_scheduler import …` 测试可用）。
  - SMTP 密码落盘加密：新增 `protect_email_password` / `unprotect_email_password`，基于 **Windows DPAPI**（`CryptProtectData`/`CryptUnprotectData`）在保存配置时加密、加载时解密，**内存中始终为明文**，磁盘上以 `dpapi:` 前缀存储；非 Windows 或 DPAPI 不可用时自动降级为明文（加密）/空串（解密），不阻断使用。
- **P1-1：测试体系升级（独立脚本 → 统一 pytest 套件 + CI）**
  - 原 10 个独立 `test_v1_0_*.py` 脚本（各自 `check()`/`sys.exit`、模块级 `SchedulerApp()` 实例化、各自 `tempfile` 隔离）迁移为 `tests/` 下 10 个 pytest 模块（`test_email` / `test_interval` / `test_dialog` / `test_subday_trigger` / `test_ui_smoke` / `test_features` / `test_history_batch` / `test_ui_polish` / `test_layout` / `test_clock`），根目录旧脚本已删除。
  - 共享 fixtures（`tests/conftest.py`）：`isolated_config`（经 `monkeypatch` 把 `CONFIG_DIR/CONFIG_FILE/HISTORY_FILE/LOG_DIR` 重定向到 `tmp_path`，不污染真实 `config/`）、`gui_app`（启动 `SchedulerApp` 并安全拆除——停止并 join 后台执行线程、关闭 IPC、销毁 Tk 根；**不调用 `_quit()`**，因其会 `sys.exit(0)`）、`tk_root`（withdraw 的 Tk 根）。
  - 修复 `test_email` 原模块级 `TaskExecutor._is_missed = staticmethod(...)` 打桩跨测试泄漏：改为 `monkeypatch.setattr` 按测试自动还原。
  - 新增 `pyproject.toml`（`[tool.pytest.ini_options]`：`pythonpath = ["."]`、`testpaths = ["tests"]`）与 `.github/workflows/ci.yml`（windows-latest + Python 3.13，安装 `pytest/pillow/pystray/pywin32` 并运行 `pytest -v`，push/PR 自动触发）。
  - 修复一处**跨语言脆弱断言**：`test_features.test_failure_notification` 原硬断言英文 `"No such file"`，在中文 Windows 区报 `[WinError 2] 系统找不到指定的文件。` 会误判失败；改为语义容错（命中 `No such file`/`[WinError 2]`/`找不到`/`not exist` 任一即算文件未找到）。
- **P1-2：任务配置校验（解决脏数据静默不触发）**
  - 根因：手改/导入的配置里若出现 `time:"25:99"` 之类脏数据，原 `_parse_time` 仅做 split/int、不校验范围，返回 `(25,99)`；`is_due_now` 构造 `datetime(...,25,99)` 抛 `ValueError` 被吞 → 任务**永不动且无任何提示**，`compute_next_scheduled` 构造同款 datetime 更会直接崩溃。
  - **`_parse_time` 修复（V1.0.24 P1-2）**：对 `0<=时<=23 / 0<=分<=59` 做范围校验，越界与格式错一律返回 `None`；`is_due_now`/`_is_missed`/`compute_next_scheduled` 因此优雅返回「不触发 / 无下次」，不再崩溃或静默失效。
  - 新增 `scheduler_core.validate_task(task)`：集中校验整条任务，捕捉会让任务永不被触发却无提示的脏数据——`time` 缺失/格式错/越界、`repeat` 未知、`weekly` 未选星期或星期越界、`interval` 间隔数非法/单位未知、`once` 缺 `once_date` 或日期格式错、`启动/停止/终止进程` 缺 `path`、`until`/`start_date`/`exclude` 时间格式错。返回错误说明列表（空=通过）。
  - UI 暴露：每次刷新 `_refresh_list` 前 `_validate_all()` 同步校验；无效任务在列表行内显示红色 **「⚠ 配置错误」** 徽章 + 悬停 tooltip（逐条错误）；启动时状态栏提示「N 个任务配置有误，将不会触发」，并（非 pytest 环境）弹窗汇总，杜绝脏数据无感知。
  - 新增 `tests/test_validation.py`：**20 个用例**覆盖 `validate_task` 各类脏数据与 GUI 行内红标/校验计数集成。
- **P2-4：进程终止按 PID 精确执行（不再 taskkill 通杀同名进程）**
  - 根因：原「停止 / 终止进程」动作执行 `taskkill /F /IM <exe名>`，会**强制杀死系统里所有同名进程**——包括用户自己手动打开的其它同程序窗口（如多个 notepad、自研工具多实例），误伤面大。
  - 修复：`TaskExecutor` 新增进程 PID 注册表 `self._launched`（exe 基名 → 本执行器 `Popen` 拉起的子进程 PID 列表）；`_start_program` 启动后记录 `proc.pid`；`_stop_program` 改为**只按记录的 PID 精确终止**（`taskkill /F /T /PID <pid>`，`/T` 连子进程一起结束），注册表为空（非本程序启动的进程）时**绝不回退到 `/IM` 通杀**，仅记日志「未找到本程序启动的 X，未执行通杀（安全）」。
  - 健壮性：`_stop_program` 终止前先用 `_pid_alive(pid)` 探测存活、剔除已退出的 PID，避免对「已退出但 PID 被系统复用」的进程误杀；`_pid_alive` 跨平台（Windows 用 `OpenProcess` 探测，其它平台用 `os.kill(pid,0)`）。
  - 日志：`_fire` 现按 `_execute_action` 返回的 `(ok, detail)` 写执行日志——「已终止 N 个本程序启动的 X 进程 (PID: …)」或「未找到本程序启动的 X，未执行通杀」。
  - 设计取舍：PID 注册表为**内存态**，调度器重启后不跨进程保留（避免误杀被复用 PID 的无关进程）；需要停止某进程时，应通过本程序的「启动」任务配对触发，而非对外部已存在进程通杀。
  - 新增 `tests/test_process_kill.py`：**6 个用例**——启动记录 PID、停止按 `/PID` 且含 `/T` 且**绝不含 `/IM`**、非本程序进程不发起任何 taskkill、死 PID 自动清理、`_pid_alive` 存活探测、`_execute_action` 路由与日志 detail。
- **P2-7：DPAPI 解密失败可见提示（解决密码静默失效）**
  - 根因：原 `unprotect_email_password` 在密文无法还原（**配置跨机导入**、系统 DPAPI 主密钥变更、或密文损坏）时**静默返回空串**，内存中 `settings.email.password` 变 `""`，但用户无感知——邮件通知配置看似完好，实际发信时必然失败。
  - 修复：`notifier` 新增 `unprotect_email_password_safe(stored) -> (plain, ok)`；`task_scheduler._load_config` 检测到「密文以 `dpapi:` 开头、本应可解密（Windows）却 `ok=False`」时置位 `self._email_password_invalid = True`。
  - 区分预期场景：**非 Windows 环境本就无法解密**，属预期行为，不误报（由 `_platform_has_win32()` 守卫）。
  - UI 暴露：启动后（与 P1-2 任务校验共用 `_surface_validation`）状态栏提示「⚠ SMTP 密码解密失败，邮件通知已失效（请重新设置）」；并（非 pytest 环境）弹窗告知「配置文件中的密码无法在本机还原（可能因跨机导入或系统主密钥变更），请到『设置』重新填写 SMTP 密码」；pytest 下不弹窗（与 P1-2 同一 `PYTEST_CURRENT_TEST` 守卫）。
  - 新增 `tests/test_dpapi.py`：**8 个用例**——`unprotect_email_password_safe` 明文透传/损坏返回 `ok=False`/真实 DPAPI 往返；`_load_config` 置位失效标志；非 Windows 不误报；`_surface_validation` 状态栏含 SMTP 提示；`_show_validation_popup` 文案含失效说明且配置干净时跳过弹窗。
- 全部 **80 个 pytest 用例 0 失败全绿**（含 email 路由/通知、interval 周期、features、history 批量、UI、对话框、subday 触发、布局、时钟、UI 冒烟、任务配置校验、进程精确终止、DPAPI 解密失效提示等）。
- 兼容性：`TaskExecutor._subday_period`/`_interval_day_matches`/`_is_missed` 仍可作为类方法调用；`from task_scheduler import _aligned_time, compute_next_scheduled, …` 仍可用（重导出）；`on_skip` 回调签名仍为 `(tid, cleaned_skip_dates)`。

## V1.0.23 (2026-09-12) — 稳定性与并发加固

> 本轮针对代码评审中的 **P0-4（30s 刷新空转）** 与 **P0-2（共享配置并发竞态）** 进行修复。功能与界面无变化，纯可靠性升级。

- **P0-4：修复「下次执行」30 秒刷新空转**
  - 原 `_tick_next_column` 每 30 秒把文字写入 `grid_remove()` 隐藏的占位 Label（`next_main`/`next_sub`），刷新实际发生在不可见控件上——既无效又空耗 CPU。
  - 现改为时间列内**可见**的两个 Label（下一执行日期时间 + 「X天后/小时后/分钟后」相对倒计时），`_tick_next_column` 的刷新真正落到可见界面，实现实时倒计时。保留 `info["next_main"]`/`info["next_sub"]` 引用以免破坏旧测试断言。
- **P0-2：消除后台线程与 UI 线程共享可变状态的竞态**
  - 调度的执行线程 `get_tasks` 由 `list(self.tasks)`（浅拷贝，**共享同一批 task 字典对象**）改为 `copy.deepcopy(self.tasks)` **深拷贝快照**。后台线程不再直接修改 `self.tasks` 内的字典，读/写彻底隔离。
  - 新增 `_cfg_lock = threading.Lock()`，串行化 `_save_config` 的原子写，杜绝后台回写与用户手动保存/开关并发写同一 `scheduler_config.json` 导致的内容互相覆盖或文件半截损坏。
  - Skip Once 过期清理：原逻辑在后台线程直接 `task["skip_dates"]=cleaned` 再回调；现改为把清理结果 `(tid, cleaned_skip_dates)` 经 `on_skip` 传回主线程，由新增的 `_apply_skip_dates` 在**主线程**写回真实配置——深拷贝场景下不再丢失清理结果。
  - 一次性任务禁用、失败通知等仍统一经 `root.after(0)` 回到主线程，未变。
- 新增/复用回归测试：`test_v1_0_14_ui.py` 的 `tick_next` 用例验证可见 Label 刷新路径；全部 10 个测试脚本 **0 失败**全绿。
- 兼容性：旧测试中对 `info["next_main"]`/`info["next_sub"]` 的 `.config(text=...)` 调用依旧有效；`on_skip` 回调签名变更为 `(tid, cleaned_skip_dates)`，仅影响内部调用。

## V1.0.22 (2026-08-23)

- **侧栏底部翻页时钟**（按设计稿，左下角显示当前系统日期/星期/时间）：
  - 三个深色方块（MMDD 日期 / 周一~周日 / HH:MM 时间），每块内顶部小标签 + 主数字（14px 等宽 Consolas bold 白字）+ 中央 1px 翻页缝 + 缝下方小数字（日期块下方为年份 2026、时间块下方为秒 0~59），完整复现翻页时钟的"上半/翻页/下半"视觉。
  - 每秒由 `_clock_tick` 刷新（`root.after(1000)`），离开时随主窗口关闭自动停止（`_clock_after_id` + `winfo_exists` 守护）。
  - 常量 `WEEKDAY_CN = ["周一"..]`，`SIDEBAR_CLOCK_BG / FG / DIM / GAP` 单独定义便于调色。
- 新增回归测试 `test_v1_0_22_clock.py`（11 项）：3 块存在/内容非占位/格式正确（日期 4 位数字 + 星期中文 + 时间 HH:MM + 秒 2 位 + 年份 4 位）、Consolas 字体、位置在侧栏中、多次刷新幂等。
- 全部测试通过：V1.0.22 共 11 项，累计回归 **184 项**全绿（11+29+37+33+33+3+3+18+11+6）。

## V1.0.21 (2026-08-22)

- **主窗口整体重设计**（按设计稿，含**左侧深色侧栏**）：
  - **左侧深色侧栏**（220 宽，背景 `#111827`）：品牌区（S 蓝方块 logo + "Scheduler 主页面"）、5 菜单项（📝 新建任务 / ⏰ 定时任务 / 📋 执行日志 / 📊 运行日志 / ⚙ 设置）；选中项左侧 3px 蓝色高亮条 + 文字变白，hover 变深；底部状态区"Scheduler 运行中"（绿点）+ 版本号。
  - **侧栏徽章**（V1.0.21 新增）："执行日志"菜单项右侧实时显示今日日志行数（refresh 触发：列表刷新 / 启动）。
  - **主区域**（替代 V1.0.14 横向单列布局）：标题"定时任务"+ 描述"添加、编辑、删除计划任务" + 紧凑搜索/筛选（"全部/已启用/已禁用" 标签）+ 3 列极简列表 + 底部 Footer（任务统计 + 状态 + 暂停调度/导入/导出按钮）。
  - **列表卡片极简化（3 列）**：第 1 列时间（16px 粗体 HH:MM + 8px 灰字 MM-DD 下次日期）；第 2 列任务名（12px 粗体）+ 副标题（9px 灰：动作/路径 + 历史统计"✓1 ✗0 ↻0"）；第 3 列状态徽章（已启用绿/已禁用灰）+ 操作按钮 ▶/✎/⋮。
  - **窗口尺寸调整**：1060x620 → **1280x720**（`minsize 1100x560`）。
  - **历史统计位置变更**：从"状态徽章下方小字"移到"任务名副标题里"（更紧凑）；运行历史明细仍由右键菜单「运行历史…」查看。
  - **保留所有现有功能**：运行历史、批量操作（Ctrl/Shift 多选）、右键菜单、托盘气泡、对齐整点、配置原子写、邮件通知、失败通知、单实例锁等均不变；编辑对话框仍为 V1.0.20 方向 B 风格（两列布局 + ToggleSwitch + RoundedChip）。
  - **向后兼容**：`info["chk"]` / `info["next_main"]` / `info["next_sub"]` 保留占位（`_DummyChk` / 真实 Label 隐藏），让 V1.0.14 的 `_tick_next_column` 与测试断言不挂。
- 新增回归测试 `test_v1_0_21_layout.py`（29 项）：覆盖侧栏 5 菜单项存在/默认选中/切换高亮、徽章刷新、主区域布局、3 列网格、状态徽章/操作按钮/历史统计并入副标题、禁用任务名灰色。
- 全部测试通过：V1.0.21 共 29 项，累计回归 **174 项**全绿。

## V1.0.20 (2026-08-22)

- **编辑任务对话框整体重做**（对照专业设计稿的「方向 B」，风格与主界面完全统一）：
  - **顶部标题栏**：蓝色图标方块 + 标题 + 副标题（任务 ID · 配置自动保存）+ 右侧**现代化开关**（ToggleSwitch，绿=开 / 灰=关）与关闭按钮。
  - **单页两列布局**：主体改为左右两列——左列「基本信息 + 执行计划」，右列「提醒与通知 + 高级选项」，信息密度更高、扫视更省力；窗口加宽至 660px。
  - **自定义组件**：新增 `ToggleSwitch`（Canvas 绘制的滑动开关，绑定 BooleanVar、支持禁用态）与 `RoundedChip`（圆角胶囊选择器）两个组件类，重复日期「一~日」与「工作日/每天/周末/全不选」快捷按钮全部胶囊化，选中蓝底白字、未选中白底灰字。
  - **提醒与通知开关卡片**：隐藏窗口运行 / 执行前提醒（含提前秒数）/ 执行后邮件通知改为三张浅色卡片 + 现代化开关，每项带说明文字（如「仅启动动作可用」）。
  - **动作类型可视化 chip**：彩色图标块 + 动作文字 + ▼（启动▶绿 / 停止⏸红 / 终止✖紫 / 关机⏻灰 / 重启⟳蓝 / 提醒🔔琥珀），点击弹出菜单即时联动。
  - **字段层级**：分区标题前 3px 蓝色短横线锚点；所有字段标签加粗。
  - **字段联动 label 自解释**：「显示提醒」→ 路径标签提示无需路径、参数行变「提醒内容」；「关机/重启」→「程序路径（本动作无需）」；「终止进程」→「进程名」。
  - **底部固定栏**：取消 / 保存按钮与「下次执行」实时预览固定在滚动区之外，始终可见。
- 新增回归测试 `test_v1_0_20_ui_polish.py`（36 项）：覆盖 ToggleSwitch 点击/禁用、RoundedChip 选中回显与更新、动作 chip 联动、字段自适应标签、底部固定栏位置、字段加粗、顶部启用开关。
- 全部测试通过：V1.0.20 共 36 项，累计回归 **141 项**全绿。
- **微调修复（2026-08-22 晚）**：用户反馈对话框与主列表横向重叠导致右列被遮——新增 `_center_on_parent` 在 `__init__` 末尾将对话框居中于父窗口，确保 660 宽对话框不再溢出与主窗口重叠；新增窗位断言（沙箱环境自动跳过）。测试增至 37 项。

## V1.0.19 (2026-08-22)

- **新增运行历史统计**：每次执行自动记录「成功 / 失败 / 跳过」+ 时间 + 来源（调度 / 手动 / 补跑）+ 详情，持久化到 `config/history.json`（每任务保留最近 50 条、全局最多 3000 条，自动裁剪防膨胀）。
  - 卡片状态徽章下方显示「成功 N · 失败 M」统计（有跳过再加「· 跳过 K」），一眼看出任务健康度。
  - 右键或「⋮」菜单新增「运行历史…」，弹出明细对话框：时间 / 结果（成功绿 / 失败红 / 跳过灰）/ 来源 / 详情，支持一键清空。
  - 记录点全覆盖：调度到点执行、立即执行（手动）、启动补跑、补跑跳过。
- **任务批量操作（多选）**：
  - 按住 **Ctrl 点击**可多选/取消任务，**Shift 点击**可范围选择（配合搜索/筛选作用于当前列表）。
  - 选中多个任务后右键弹出**批量启用 / 批量禁用 / 批量删除**菜单，一键处理整组任务。
  - 单选时菜单不变（启用/禁用/重命名/编辑/删除/复制/运行历史/立即执行/跳过下一次/立即执行并跳过）。
- 新增回归测试 `test_v1_0_19_history_batch.py`（31 项）：覆盖历史追加/裁剪/持久化/统计/清空/重载、调度线程回调记录点、多选（Ctrl/Shift）逻辑、批量启停/删除、历史对话框、卡片统计标签渲染。
- 全部测试通过：V1.0.19 共 31 项，累计回归 **105 项**全绿。

## V1.0.18 (2026-08-22)

- **新增「对齐整点」模式**：在编辑任务对话框「每 N 单位」下，单位选**分钟 / 小时**时可勾选「对齐整点」——忽略「时间」字段的分钟偏移，以当天 `00:00` 为锚点按周期对齐边界触发（如每 2 小时 → `00:00 / 02:00 / ... / 22:00`，每 30 分钟 → `:00 / :30`）。彻底解决「整点提醒」这类任务名与触发时刻不符的困惑。
  - 调度引擎新增纯函数 `_aligned_time(now, period, future)`：`future=True` 推算严格未来的下一个对齐时刻（列表「下次执行」显示）；`future=False` 返回当前时刻所在周期区间起点（调度循环判定到点），跨天自动回落到次日 `00:00`。
  - 兼容：未勾选的任务保持原有「从『时间』起按固定周期」语义，旧配置无需迁移。
- **配置原子写 + 自动备份 + 损坏自恢复**：
  - 保存改为「写临时文件 → `os.replace` 原子替换」，写盘中断不会再产生半截损坏的配置文件。
  - 每次保存前自动滚动保留最近 **3 份**备份（`scheduler_config.json.bak` / `.bak.1` / `.bak.2`）。
  - 启动加载时若主配置损坏，自动按 `.bak → .bak.1 → .bak.2` 顺序尝试恢复，恢复成功弹提示并回写，避免任务列表全部丢失。
- **执行失败通知**：任务动作执行失败（如启动的程序不存在、无权限等）时，无论是否开启邮件，都会弹出**托盘气泡 / 浮窗失败提醒**（显示任务名与失败原因），补跑失败同样提醒；失败日志与失败邮件逻辑保持不变。
- **单实例加固**：`main()` 改为 `try/finally` 释放命名互斥体，正常退出与异常退出都不会遗留互斥句柄。
- 新增回归测试 `test_v1_0_18_features.py`（33 项）：覆盖对齐整点推算与触发边界、原子写与滚动备份、损坏恢复、失败通知回调、单实例互斥判定、对话框 align 字段读写。
- 全部测试通过：V1.0.18 共 33 项、V1.0.17 subday 3 项、V1.0.16 对话框 3 项、V1.0.14 UI 18 项、V1.0.13 每 N 单位 11 项、V1.0.11 邮件 6 项，共 **74 项**。

## V1.0.17 (2026-08-22)

- **修复严重 bug**：「每 N 分钟 / 每 N 小时」任务在同一触发窗口内会被**每秒重复触发**。
  - 根因：subday（分钟/小时）调度使用秒级触发键 `...YYYYMMDDHHMMSS`，而 `_triggered` 清理逻辑只保留以当天日期 `YYYY-MM-DD` 结尾的键，导致秒级键在下一轮循环就被误删，同一 `fire_time` 被反复判定为"未触发"。
  - 修复：将 subday 触发键格式改为 `{tid}:exec:{HHMMSS}:{date_key}`，既保留秒级去重，又与清理逻辑兼容，同一窗口内只触发一次。
- 新增回归测试 `test_v1_0_17_subday_trigger.py`：覆盖每分钟、每小时任务在触发窗口内仅触发一次，以及触发键格式校验。
- 全部测试通过：V1.0.17 subday 3 项、V1.0.16 对话框 3 项、V1.0.14 UI 18 项、V1.0.13 每 N 单位 11 项、V1.0.11 邮件 6 项，共 41 项。

## V1.0.16 (2026-07-26)

- **编辑任务对话框重设计**：参考设计图，将原来纵向堆叠的表单重构为**分组卡片式布局**（基本信息 / 执行计划 / 提醒与通知 / 高级选项四个分区），整体风格与主列表的卡片式界面统一。
  - **顶部标题栏**：标题（编辑定时任务 / 新建定时任务）+ 右侧「启用」复选框 + 关闭（✕）按钮。
  - **基本信息**：任务名称、动作类型（下拉）、程序路径（含「浏览…」按钮）、命令参数，按动作类型自适应启用/禁用与标签（启动/终止进程显示路径，显示提醒显示提醒内容，关机/重启隐藏路径）。
  - **执行计划**：时间（时:分下拉）+ 周期（仅一次 / 每 N 单位 / 按星期重复）。
    - 按星期重复：日（一~日）可点选彩色胶囊 + 快捷选择（工作日 / 每天 / 周末 / 全不选）。
    - 每 N 单位：数量 + 单位（分钟/小时/天/周/月）+ 排除周末（仅天）+ 单位说明提示。
    - 仅一次：指定执行日期（YYYY-MM-DD）。
  - **提醒与通知**：隐藏窗口运行、执行前提醒（带提前秒数）、执行后邮件通知（可展开收件人与「执行开始时/完成后通知」子选项）。
  - **高级选项**：可折叠，含结束日期、排除时间段（起止时间，支持跨午夜）。
  - **底部栏**：实时「下次执行: xx-xx xx:xx（相对时间）」提示 + 取消 / 保存任务。
- **修复**：去掉 `TaskEditDialog.__init__` 中的 `wait_visibility()` 阻塞调用（在无窗口管理器的环境下会永久挂起），改用 `update_idletasks()`，真实 Windows 环境与自动化测试均可正常工作。
- 新增运行时冒烟测试 `test_v1_0_16_dialog.py`（3 项）：编辑/新建模式构建、周期切换、星期胶囊状态，全部通过。回归测试（V1.0.14 UI 18 项、V1.0.13 每 N 单位 11 项、V1.0.11 邮件 6 项）无回退。

## V1.0.15 (2026-07-26)

- **界面微调和头像动画**：将左上角 Header 的时钟 emoji（🕒）替换为 **GIF 动画头像**（`avatar.gif`）。
  - 新增模块级资源加载函数 `_resource_path(filename)`：PyInstaller 单文件 EXE 运行时从 `_MEIPASS` 临时目录读取，开发态从程序根目录读取。
  - 新增 `_AnimatedGifLabel` 组件：使用 Pillow 解析 GIF 全部帧，按 Header 背景色合成透明部分，以 120ms 间隔循环播放；加载失败或缺失 `avatar.gif` 时自动回退到时钟 emoji。
  - 调整 import 结构：PIL 的 `Image`/`ImageDraw`/`ImageTk`/`ImageSequence` 统一在顶部 `try` 中导入，并设置 `HAS_PIL` 标志；`HAS_PYSTRAY = HAS_PIL` 保持托盘图标依赖关系。
  - 打包命令同步增加 `--add-data "avatar.gif;."`，确保单文件 EXE 内嵌头像资源。
- 回归测试：V1.0.14 UI 测试（18 项）、V1.0.13 每 N 单位测试（11 项）、V1.0.11 邮件测试（6 项）全部通过。

## V1.0.14 (2026-07-26)

- **界面改造：全新卡片式现代界面**（参考设计图，方案 A：自定义 Canvas + 行卡片，替换原 `ttk.Treeview`）。
  - **顶部 Header**：左侧品牌 Logo（🕒）+「WinTask / 定时任务管理」标题；右侧「导入配置」「导出配置」「＋ 新建任务」（蓝色主按钮）。
  - **筛选栏**：搜索框（按**任务名称或程序路径**实时过滤）+ 「全部 / 已启用 / 已禁用」胶囊筛选 + 右侧「调度状态: 运行中 / 已暂停」状态指示（绿点/灰点）。
  - **卡片式任务列表**：每条任务为一张卡片行，信息聚合为 7 列——复选框、任务名称（粗体名称 + 灰色路径/提醒内容子行 + 动作图标）、动作彩色徽章、计划（时间 + 周期摘要）、下次执行（时间 + 相对时间如「2天后」）、状态徽章（已启用绿/已禁用灰）、行内操作按钮（▶ 立即执行 / ✎ 编辑 / ⋮ 更多）。
  - **交互**：单击选中、悬停高亮、双击编辑、右键或「⋮」弹出上下文菜单（启用/禁用/重命名/编辑/删除/复制/立即执行/跳过下一次/立即执行并跳过）；复选框直接切换启用状态；鼠标滚轮滚动列表。
  - **底部 Footer**：左侧「共 N 个任务 · 已导入: xxx.json」统计与实时状态信息；右侧「暂停调度」「执行日志」按钮。
  - 动作徽章配色：启动=绿、停止=红、终止进程=紫、关机=灰、重启=蓝、显示提醒=琥珀。
  - 保留原菜单栏（文件/查看/帮助）作为设置、退出、关于等入口。
- **修复**：`文件-暂停调度` 菜单项标签切换的历史缺陷（`add_command` 返回 `None` 导致 `entryconfigure` 报「bad menu entry index」），改用 `index("end")` 记录菜单项索引。
- 新增运行时冒烟测试 `test_v1_0_14_ui.py`（18 项）：相对时间/省略号纯函数、GUI 构建、选中/悬停、筛选、搜索、切换启用、下次执行刷新、暂停指示，全部通过。
- 界面为浅色卡片风格；受 tkinter 限制，彩色徽章为直角色块（非圆角），其余布局与设计图一致。

## V1.0.13 (2026-07-26)

- **增强：「每 N 天」扩展为「每 N 单位」**，间隔单位从仅「天」扩展为**分钟 / 小时 / 天 / 周 / 月**五种（参考 System Scheduler 的 Every N Days/Minutes/Hours/Weeks/Months 设计）。
  - 编辑任务对话框「执行周期 - 每 N 单位」：数量输入框后新增**单位下拉框**（分钟/小时/天/周/月），并按所选单位显示对应的说明提示。
  - **单位语义**：
    - **分钟 / 小时**：当天从「时间」（HH:MM）起，按固定周期在**全天内连续重复**触发（如 08:00 起每 5 分钟、每 2 小时）。
    - **天**：从起始日按「时间」每 N 天执行一次（原有行为，`天` 仍可勾选「排除周末」）。
    - **周**：从起始日的同一星期几每 N 周执行一次。
    - **月**：从起始日的同一号数每 N 月执行一次（若某月无该号数则当月跳过）。
  - 「排除周末」仅在单位为「天」时可用；切换到其它单位时自动禁用并清空。
  - 分钟/小时级为连续重复，**不参与「错过窗口补跑」判定**（避免启动时弹出大量补跑项）；天/周/月仍参与补跑。
  - 列表「下次执行」列（`compute_next_scheduled`）、调度触发（`run`）、错过判定（`_is_missed`）三处统一改用新的间隔判定逻辑，分钟/小时按周期精确推算下一次时间。
  - 列表「周期」摘要按单位显示，如「每5分钟」「每2小时」「每3天（排除周末）」「每2周」「每1月」。
- **向后兼容**：旧配置的「每 N 天」任务无 `every_unit` 字段时自动按「天」处理，行为不变。
- 任务配置新增 `every_unit` 字段（`minutes`/`hours`/`days`/`weeks`/`months`，缺省 `days`）。
- 帮助文档第 3 条同步更新为「每 N 单位（分钟/小时/天/周/月，『天』可排除周末）」。
- 新增单元测试 `test_v1_0_13_interval.py`（11 项）：单位周期换算、天/周/月命中判定、排除周末、分钟/小时下一次时间推算、错过判定、旧配置兼容，全部通过。

## V1.0.12 (2026-07-26)

- **交互优化**：编辑任务对话框中「执行周期」默认改为「仅一次」，并将「仅一次」与「按星期重复」的位置对换。
  - 单选按钮顺序调整为：**仅一次 → 每 N 单位 → 按星期重复**。
  - 新增任务时默认选中「仅一次」，执行日期自动填入当前系统日期（沿用 V1.0.11 的默认日期逻辑）。
  - 编辑已有任务时，若任务未指定周期字段，也默认按「仅一次」处理。
  - 列表「周期」摘要、调度引擎、`compute_next_scheduled`、`_is_missed` 等读取周期字段的缺省回退值同步改为 `once`，与新默认值保持一致。
- 帮助文档第 3 条同步更新。

## V1.0.11 (2026-07-26)

- **新增：邮件通知功能**（针对「部分指定的定时任务，在执行时及完成后发邮件提醒」的场景）。
  - **全局 SMTP 配置**：「文件 - 设置 - 邮件通知设置」新增独立对话框，可配置：
    - 启用开关、SMTP 服务器、端口、加密方式（SSL / STARTTLS / 无加密，切换时端口自动填推荐值 465 / 587 / 25）；
    - 登录账号与密码、发件人（From）、默认收件人（逗号分隔，任务未单独填收件人时使用）。
    - 内置「发送测试邮件」按钮，可用默认收件人验证 SMTP 配置是否可用。
  - **每任务邮件开关**：编辑任务对话框新增「邮件通知 (可选)」分组：
    - 「任务执行时发邮件通知」主开关；展开后可分别勾选「执行开始时通知」与「执行完成后通知」；
    - 「收件人」输入框（逗号分隔；留空则使用全局默认收件人）。
  - **触发时机**：指定任务在以下三种路径执行时，均会在「执行时」与「完成后」两个时机发邮件：
    - 调度引擎到点自动执行；
    - 启动后「错过窗口补跑」执行；
    - 手动「立即执行」/「立即执行并跳过」。
  - **邮件内容**：主题为 `[WinTask] 任务「<名称>」开始执行` 或 `…执行成功/失败`；正文含任务名称、动作、触发阶段、状态、执行时间、计算机名，失败时附异常详情。
  - **健壮性**：
    - 全局未开启、或任务未勾选「发邮件通知」、或无任何收件人（任务级与默认均为空）→ 静默跳过，不打扰；
    - 邮件发送在**后台线程**进行，不阻塞调度线程，也不影响任务本身执行；
    - SMTP 发送失败仅写入执行日志（级别「邮件」），不会让任务失败或崩溃；成功发送也会记日志便于排查。
    - 收件人若只写了本地部分（如 139 手机号 `13552261922`），自动用默认收件人的域名补全为完整邮箱（如 `13552261922@139.com`）。
  - **配置落盘**：SMTP 配置写入 `config/scheduler_config.json` 的 `settings.email` 字段；每任务的邮件字段随任务保存，旧任务缺字段时默认「未开启 / 开启起止通知」。

## V1.0.10 (2026-07-26)

- **新增：单实例互斥（CreateMutex）**：第二实例自动退出并激活已有窗口，确保同一时间只有一个实例运行。

## V1.0.9 (2026-07-26)

- **目录结构重整 + 日志按天滚动 + 保留清理**：配置移至 `config/`，日志按天存于 `logs/YYMMDD.log`，可设保留天数（默认 90 天）自动清理。

## V1.0.8 (2026-07-26)

- **优化**：补跑日志区分「用户确认」与「系统默认（超时未选择）」。

## V1.0.7 (2026-07-26)

- **新增**：错过窗口补跑确认（程序在目标时间后启动，弹窗列出漏跑任务，默认执行 + 60 秒倒计时）。

## V1.0.6 (2026-07-26)

- **新增**：排除时间段（Don't run between…）与执行日志。

## V1.0.5 (2026-07-26)

- **新增**：任务右键菜单、下次执行列、复选框启用、全局暂停调度。

## V1.0.4 (2026-07-26)

- **新增**：六种动作、执行周期选项、任务有效期 Until。

## V1.0.3 (2026-07-26)

- **新增**：导入 / 导出配置。

## V1.0.2 (2026-07-26)

- **改进**：执行前警告提前量按任务可配置。

## V1.0.1 (2026-07-26)

- **新增**：每任务执行前警告。

## V1.0.0 (2026-07-26)

首个正式版本。
