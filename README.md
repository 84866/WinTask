# WinTask

> Windows 定时任务桌面工具：按计划自动启动/停止程序、关机重启、弹窗提醒，并把执行情况发到邮箱、汇总成每日报告。绿色软件，无需安装 Python。

当前版本 **V1.0.64**（2026-12-17）。

---

## 它解决什么问题

把"每天/每周要手动做的一堆 Windows 操作"交给一个常驻托盘的小程序：到点自动跑、错过会补、跑完发通知、每天出报告、全过程留日志。典型场景——定时采集行情、夜间数据同步、定期重启某个服务、上班前弹出提醒。

## 核心能力

- **六种动作**：启动程序 / 停止程序 / 终止进程 / 关机 / 重启 / 显示提醒
- **五种周期**：仅一次、每 N 分钟、每 N 小时、每 N 天、每 N 周、每 N 月，另可按星期重复（每天/工作日/周末/自定义）；支持结束日期、排除时间段（含跨午夜）、对齐整点
- **执行保障**：错过窗口的补跑确认（60 秒倒计时）、全局暂停调度、子日单位不参与补跑防止刷屏
- **邮件通知**：任务执行时/完成后发信，SSL/STARTTLS/无加密三种方式；兼容弱 DH 与域名不符的网关证书；SMTP 密码经 Windows DPAPI 加密落盘
- **每日报告**（P0）：按组汇总运行状态、失败明细、程序重启次数，可附 CSV；支持"仅异常时发送"、工作日/全选七天、当天只发一次，挂在现有 1 秒时钟上不新增定时器
- **运行历史**：每次执行记录成功/失败/跳过，每任务最近 50 条、全局最多 3000 条
- **结构化日志**：按天写 `logs/YYMMDD.log`，`[时间] [级别] [组件] 消息` 格式；启动/退出（含原因）成对记录，后台线程异常也落盘
- **运维友好**：单实例互斥（重复启动自动唤起已有窗口）、关闭窗口缩到托盘、导入/导出配置（可脱敏）、主机标识区分多机邮件

## 界面

浅色/深色双主题，左侧深色侧栏（导航 + 运行时长）+ 顶部页头（大时钟 + 倒计时 + 新建任务）+ 4 张 KPI 卡 + 月历面板 + 任务表格 + 底部操作栏（保存配置/暂停调度/导入导出/执行日志）。品牌图标为红白沙漏时钟。

> 说明：界面为 tkinter 手写布局，受限于 Tk 控件，彩色徽章为直角色块。

## 快速开始

### 运行（使用者）

1. 下载并解压分发包（`WinTask_vX.Y.Z_运行包.zip`），进入 `WinTask/` 文件夹。
2. 双击 `WinTask.exe`。⚠️ 必须与同级的 `_internal/` 一起保留，单独拷 EXE 无法启动。
3. 点右上角「＋ 新建任务」，填名称、动作、时间、周期，保存。
4. 关闭窗口后程序缩到系统托盘继续运行；右键托盘图标可「显示主窗口」或「退出」。

### 源码运行（开发者）

```bash
# Python 3.13.12
pip install -r requirements.txt
python task_scheduler.py
```

> 源码运行需要 Tcl/Tk；本机 python 若缺 Tcl 运行时，可把 `TCL_LIBRARY`/`TK_LIBRARY` 指向任一打包产物的 `_internal/_tcl_data`、`_internal/_tk_data`。

## 数据放在哪

| 内容 | 位置 |
|---|---|
| 配置（任务、邮件、日报、主题等） | `config/scheduler_config.json`（程序目录同级） |
| 运行历史 | `config/history.json` |
| 执行日志 | `logs/YYMMDD.log`（按天，默认保留 90 天） |
| 内部异常日志 | `logs/errors.log`（不按天、不清理） |
| 导出文件 | `导出/`（默认），也可自定义 |

配置整体落盘、原子写 + 3 份滚动备份；SMTP 密码以 `dpapi:` 前缀加密保存，仅当前用户/机器可解。

## 项目结构

```
WinTask/
├── task_scheduler.py     # 主程序：UI、调度挂载、配置/历史、托盘、日报、退出
├── scheduler_core.py     # 纯函数调度内核：下次执行时间推算、跳过/排除窗口判定
├── executor.py           # 执行引擎：到点触发、动作执行、通知回调、补跑对账
├── notifier.py           # SMTP 邮件器、SSL context、日报正文/CSV 构建
├── theme.py / widgets.py # 主题常量 / 自定义控件（主题化对话框、开关、胶囊等）
├── WinTask.spec          # PyInstaller onedir 打包配置
├── WinTask.ico / logo.png / avatar.gif  # 图标与品牌资源
├── tests/                # 52 个测试文件（pytest）
├── design/               # UI 设计稿
└── rNN_release.py / rNN_runtime_pack.py  # 出包脚本（历史版本保留）
```

## 开发与测试

```bash
# 测试（有 Tcl 环境的机器上）
pytest tests/ -q

# 本机缺 Tcl 时，指向打包产物的 Tcl/Tk 数据目录
export TCL_LIBRARY="E:/AI-tools/WinTask_v1.0.46_分享包/WinTask/_internal/_tcl_data"
export TK_LIBRARY="E:/AI-tools/WinTask_v1.0.46_分享包/WinTask/_internal/_tk_data"
pytest tests/ -q

# 质量门禁
python -m ruff check --select F task_scheduler.py
```

**构建**（onedir，产物约 71 MB）：

```bash
python -m PyInstaller WinTask.spec --noconfirm --clean
```

产出 `dist/WinTask/`（EXE + `_internal/`），分发时整文件夹一起拷走。

## 文档

| 文档 | 内容 |
|---|---|
| `发布说明.md` | 各版本功能与修复（含 V1.0.64 全部修订） |
| `技术文档.md` | 架构、模块、数据模型、关键实现 |
| `CHANGELOG.md` | 完整更新日志 |
| `项目索引导读.md` | 文件/脚本索引，按需查阅 |
| `构建说明.txt` | 构建环境与出包流程 |

## 安全与隐私

- SMTP 密码用 DPAPI 加密，跨机导入后需重设；导出配置默认不含密码（需显式勾选）。
- 建议仅在个人本机使用；不要把 `config/`、`logs/` 或导出的含密配置分享给不可信方。
- 旧 PAT 与登录密码曾在网络上暴露，相关凭据请视为已泄露并轮换。

---

*本项目为个人/内部运维场景的桌面工具，按"静态出包（build + pack）、不启动 EXE"的流程发布。*
