"""WinTask 邮件通知（V1.0.24 从 task_scheduler.py 拆分）。

含 SMTP 邮件通知器、地址解析辅助，以及 SMTP 密码的 Windows DPAPI 加密保护
（V1.0.24 / P2 密码加密）：配置落盘时以 CryptProtectData 加密，内存中始终为明文，
避免明文密码长期驻留磁盘。
"""

import base64
import ctypes
import os
import re
import smtplib
import socket
import ssl
import sys
import threading
from datetime import datetime
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# ---------- SMTP 密码 DPAPI 保护（P2 密码加密） ----------

# 标记前缀：配置文件中的密码若以该前缀开头，表示已由 DPAPI 加密（base64 编码）。
_DPAPI_PREFIX = "dpapi:"

_DPAPI_AVAILABLE = (sys.platform == "win32" and hasattr(ctypes, "windll"))


def _dpapi_encrypt(plain: str) -> str:
    """使用 Windows DPAPI（CRYPT_PROTECT_PROMPT_STRUCT=NULL）加密字符串，返回 base64。"""
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = plain.encode("utf-16-le")
    blob_in = DATA_BLOB(len(buf), ctypes.cast(ctypes.create_string_buffer(buf, len(buf)),
                                              ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB(0, None)
    if not ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise ctypes.WinError()
    try:
        size = int(blob_out.cbData)
        raw = ctypes.string_at(blob_out.pbData, size)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    return base64.b64encode(raw).decode("ascii")


def _dpapi_decrypt(b64: str) -> str:
    """解密 DPAPI base64 字符串，返回明文。"""
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.POINTER(ctypes.c_char))]

    raw = base64.b64decode(b64)
    blob_in = DATA_BLOB(len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)),
                                              ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB(0, None)
    if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise ctypes.WinError()
    try:
        size = int(blob_out.cbData)
        out = ctypes.string_at(blob_out.pbData, size)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    return out.decode("utf-16-le")


def protect_email_password(plain: str) -> str:
    """落盘前加密 SMTP 密码；非 Windows / 空密码直接原样返回。已加密（带前缀）则幂等。"""
    if not plain or plain.startswith(_DPAPI_PREFIX):
        return plain
    if not _DPAPI_AVAILABLE:
        return plain  # 跨平台开发态：保留明文，避免无法解密
    try:
        return _DPAPI_PREFIX + _dpapi_encrypt(plain)
    except Exception:
        return plain  # 加密失败则回退明文，保证可用


def unprotect_email_password(stored: str) -> str:
    """读取配置后还原 SMTP 密码为内存明文；非 Windows 或无法解密返回空串（不泄露密文）。"""
    if not stored or not stored.startswith(_DPAPI_PREFIX):
        return stored
    if not _DPAPI_AVAILABLE:
        return ""
    try:
        return _dpapi_decrypt(stored[len(_DPAPI_PREFIX):])
    except Exception:
        return ""


def unprotect_email_password_safe(stored: str):
    """同 :func:`unprotect_email_password`，但返回 ``(plain, ok)`` 二元组。

    ``ok`` 为 ``False`` 仅表示「密文以 ``dpapi:`` 开头却无法还原」——
    典型场景：配置跨机导入、系统主密钥（DPAPI master key）变更、或密文损坏。
    非 Windows 环境本就无法解密，同样返回 ``ok=False``，但属于预期行为，
    调用方应结合平台判断，勿据此误报密码失效。
    """
    if not stored or not stored.startswith(_DPAPI_PREFIX):
        return stored, True
    if not _DPAPI_AVAILABLE:
        return "", False
    try:
        return _dpapi_decrypt(stored[len(_DPAPI_PREFIX):]), True
    except Exception:
        return "", False


def _split_addresses(text: str) -> list[str]:
    """把逗号/分号/空白分隔的地址串拆成去重后的地址列表。"""
    if not text:
        return []
    addrs = [a.strip() for a in re.split(r"[;,;\s]+", text) if a.strip()]
    # 去重保序
    seen = set()
    out = []
    for a in addrs:
        if a not in seen:
            seen.add(a)
            out.append(a)
    return out


def _complete_addresses(addrs: list[str], default_addrs: list[str]) -> list[str]:
    """把不含 '@' 的本地部分（如手机号）用默认收件人的域名补全成完整邮箱。"""
    if not addrs:
        return addrs
    # 从默认收件人中取第一个可用的域名
    domain = ""
    for d in default_addrs:
        if "@" in d:
            domain = d.split("@", 1)[1].strip()
            if domain:
                break
    if not domain:
        return addrs
    out = []
    for a in addrs:
        if "@" not in a and a:
            out.append(f"{a}@{domain}")
        else:
            out.append(a)
    return out


# ---------- 主机标识（多机部署邮件来源识别，V1.0.27 构建修订 14） ----------
#
# 与 task_scheduler._resolve_host_id 取值逻辑保持一致：环境变量 > 配置 host_id > 真实
# 主机名。邮件侧额外需要「开关 + 网卡 IP」，故集中在此，供 _send_worker / send_test /
# 设置对话框预览共用同一套取值。

HOST_ID_ENV = "WINTASK_HOST_ID"
HOST_ID_FALLBACK = "host"


def resolve_host_label(settings=None):
    """主机标识三级取值：环境变量 > 配置 host_id > 真实主机名 > 'host'。

    与 ``task_scheduler._resolve_host_id`` 保持一致——末级兜底保证永不出现
    ``【】`` 空括号。
    """
    try:
        env = os.environ.get(HOST_ID_ENV, "").strip()
    except Exception:
        env = ""
    if env:
        return env
    if isinstance(settings, dict):
        cfg = str(settings.get("host_id") or "").strip()
        if cfg:
            return cfg
    try:
        name = socket.gethostname().strip()
    except Exception:
        name = ""
    return name or HOST_ID_FALLBACK


def local_ip_for(smtp_host, port=25):
    """取本机用于访问 SMTP 的网卡 IP。

    UDP connect 不真正发包，却能让系统选定「与 SMTP 通信时会用的那块网卡」，
    对排查最有意义；取不到（无网络 / DNS 失败 / 仅回环）时返回空串，由调用方
    省略 IP 行——绝不显示 ``127.0.0.1`` 误导排查。
    """
    if not smtp_host:
        return ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect((smtp_host, int(port) if port else 25))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return ""


def _source_block_lines(hi):
    """邮件正文来源信息块：主机标识 / 计算机 / IP 地址 / 位置（有则显示）。"""
    lines = []
    label = (hi.get("label") or "").strip()
    host = (hi.get("host") or "").strip()
    ip = (hi.get("ip") or "").strip()
    note = (hi.get("note") or "").strip()
    if label:
        lines.append(f"主机标识：{label}")
    if host:
        lines.append(f"计算机：{host}")
    if ip:
        lines.append(f"IP 地址：{ip}")
    if note:
        lines.append(f"位置：{note}")
    return lines


def build_host_info(settings=None, smtp_host=None, smtp_port=25):
    """组装邮件注入所需的本机来源信息（标签 + 开关 + 网络）。

    返回 dict：label/source/host/ip/note/in_subject/in_body。``source`` 用于设置
    页回显「当前生效来源」，``in_subject``/``in_body`` 取自 ``email.host_in_subject``
    / ``email.host_in_body``（默认开）。
    """
    settings = settings if isinstance(settings, dict) else {}
    email = settings.get("email") if isinstance(settings.get("email"), dict) else {}
    if smtp_host is None:
        smtp_host = (email.get("smtp_host") or "").strip()
    try:
        port = int(smtp_port if smtp_port is not None else email.get("port", 25))
    except (TypeError, ValueError):
        port = 25
    label = resolve_host_label(settings)
    env = os.environ.get(HOST_ID_ENV, "").strip()
    if env:
        source = "环境变量"
    elif (settings.get("host_id") or "").strip():
        source = "配置文件"
    else:
        source = "真实主机名(兜底)"
    return {
        "label": label,
        "source": source,
        "host": socket.gethostname() or "",
        "ip": local_ip_for(smtp_host, port),
        "note": (settings.get("host_note") or "").strip(),
        "in_subject": bool(email.get("host_in_subject", True)),
        "in_body": bool(email.get("host_in_body", True)),
    }


def _prefix_subject(subject, hi):
    """按开关给主题加【标识】前缀；未开启或标签为空则保持原样。"""
    if hi and hi.get("in_subject") and (hi.get("label") or "").strip():
        return f"【{hi['label']}】{subject}"
    return subject


# ---------- 退出码语义化（构建修订 38） ----------
#
# Windows 的退出码经常是「没人看得懂的大数」：3221225786 = 0xC000013A
# （STATUS_CONTROL_C_EXIT，进程被 Ctrl+C / 控制台关闭而中断）。直接写进邮件等于没写，
# 用户报「退出邮件只有一串数字」。这里把最常见的几种翻译成一句人话，无法识别的
# 大数则给出十六进制，至少能拿去搜索。

_EXIT_CODE_NOTES = {
    1: "一般性错误（命令/脚本返回失败）",
    2: "用法错误或未找到指定文件",
    3: "未找到指定路径",
    5: "拒绝访问",
    9009: "命令或程序未找到（cmd 常见）",
    3221225477: "访问违规（0xC0000005）",
    3221225725: "栈溢出（0xC00000FD）",
    3221225781: "找不到依赖的 DLL（0xC0000135）",
    3221225786: "进程被中断或控制台被关闭（0xC000013A）",
    3221225794: "DLL 初始化失败（0xC0000142）",
}


def explain_exit_code(code) -> str:
    """把退出码翻译成可读说明；成功(0) 或无法识别时返回空串（调用方不追加括号）。"""
    try:
        n = int(code)
    except (TypeError, ValueError):
        return ""
    if n == 0:
        return ""                       # 0 = 成功，状态行已表达，不重复
    note = _EXIT_CODE_NOTES.get(n)
    if note:
        return note
    if n < 0 or n > 0xFFFF:
        return f"0x{n & 0xFFFFFFFF:08X}（异常退出）"
    return ""


def format_exit_code(code) -> str:
    """退出码的展示形式：识别到说明时写成 ``<原值>（说明）``，否则原值。"""
    txt = str(code)
    note = explain_exit_code(code)
    return f"{txt}（{note}）" if note else txt


# ---------- 耗时语义化（V1.0.53 构建修订 58） ----------
# 邮件原来直接写 ``耗时：204s``，收件人要自己换算成几分几秒。改成中文
# 时分秒、省略值为 0 的单位：11→"11秒"、204→"3分24秒"、3725→"1小时2分5秒"。
# 最大只到小时（不换算成天）——单次任务耗时很少超过 1 天，小时数大也无妨。

def format_duration_hms(seconds) -> str:
    """把秒数格式化为「N小时N分N秒」，省略为 0 的单位；无法解析返回原样文本。

    - 0 → "0秒"
    - 59 → "59秒"；60 → "1分"；204 → "3分24秒"
    - 3600 → "1小时"；3725 → "1小时2分5秒"；403200 → "112小时"
    - 不显示「天」：单次任务耗时很少超过 24h，小时数直接累加更直观。

    放在 notifier.py 而非 task_scheduler.py：消息渲染归通知模块，避免跨模块
    引用引发循环依赖；task_scheduler 的 _log_format_seconds 输出英文 3m24s
    且只到分，格式与本需求不符。
    """
    try:
        s = int(round(float(seconds)))
    except (TypeError, ValueError):
        # 脏输入回退成占位串，不能返回空——否则邮件里出现「耗时：」空白行
        return str(seconds).strip() or "未知"
    if s < 0:
        s = 0
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}小时")
    if m:
        parts.append(f"{m}分")
    if sec or not parts:
        parts.append(f"{sec}秒")
    return "".join(parts)


# ---------- 模板「任务标识」判定（构建修订 38） ----------

# 包装符号（中英文括号/书名号/引号/分隔符）——判定「模板是否只给了任务名」时忽略它们。
_TEMPLATE_WRAPPERS_RE = re.compile(r"[「」『』\[\]【】〔〕()（）<>《》\"'“”‘’:：,，.。、;；|\s]+")


def mentions_name(text: str, name: str) -> bool:
    """文本里是否「提到了」任务名（模板兜底判定用）。

    不能直接用 ``name in text``：任务名可能极短——本例用户就把任务命名为「1」，
    而 ``"1" in "3221225786"`` 为真，于是「模板已含任务名」被判成立、兜底失效，
    退出邮件退化成裸 ``3221225786``（正是用户截图里那封）。故长度 ≤2 的名字
    要求处于「非字母数字」边界上才算提到。
    """
    if not name or not text or name not in text:
        return False
    if len(name) > 2:
        return True
    return re.search(
        rf"(?<![0-9A-Za-z]){re.escape(name)}(?![0-9A-Za-z])", text) is not None


def _template_extra_info(text: str, name: str) -> str:
    """去掉任务名与包装符号后模板剩下的内容；空串 = 模板「只给了任务名」。"""
    t = text.replace(name, "") if name else text
    return _TEMPLATE_WRAPPERS_RE.sub("", t)


def smtp_ssl_context():
    """构造 SMTP 用的 TLS context：SECLEVEL=1 兼容弱 DH 服务器（修订 64）。

    背景：部分企业邮箱（如 mail.keystock.com.cn:465）仍用 1024 位 DH 参数，
    Python 3.13 随附的 OpenSSL 3.x 默认 SECLEVEL=2 要求 >=2048 位，握手直接
    抛 `SSL: DH_KEY_TOO_SMALL`。把安全级别降到 1 后握手成功（实测 TLSv1.2）。

    同时 `check_hostname=False`：企业邮箱网关证书常见「证书链有效但域名不符」
    （实测 mail.keystock.com.cn 的证书是 *.gw.com.cn），主机名不匹配会报
    CERTIFICATE_VERIFY_FAILED。**只关主机名核对，verify_mode 仍是 CERT_REQUIRED**，
    证书链照样验证——比 CERT_NONE（完全忽略证书）安全得多。
    老 OpenSSL 若不认 `@SECLEVEL` 语法则忽略该步，不报错。
    """
    ctx = ssl.create_default_context()
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    except ssl.SSLError:
        pass
    ctx.check_hostname = False  # 保留 verify_mode=CERT_REQUIRED（仍验证书链）
    return ctx


# ---------- 每日报告（修订 67 / V1.0.61）----------

def build_daily_report(tasks: list[dict], history: list[dict], host: str,
                       day: str, restart_count: int, sections: dict) -> tuple[str, str, bool]:
    """构建每日报告正文 + CSV 内容（纯函数，不碰 Tk/网络，便于测试）。

    tasks: 任务字典列表（含 name/group）；history: 运行历史（含 tid/ts/result/detail）；
    day: 'YYYY-MM-DD'；restart_count: 当日 WinTask 自身重启次数；
    sections: {'tasks','failures','restarts',...} 内容开关。
    返回 (subject, body, csv_text, has_error) 四元组。
    """
    name_by_tid = {str(t.get("id")): t.get("name", "?") for t in tasks}
    group_by_tid = {str(t.get("id")): (t.get("group") or "未分组") for t in tasks}
    day_recs = [r for r in history if str(r.get("ts", "")).startswith(day)]
    ok_n = sum(1 for r in day_recs if r.get("result") == "success")
    fail_recs = [r for r in day_recs if r.get("result") not in ("success", "skip")]
    has_error = bool(fail_recs)

    lines = ["WinTask 每日任务运行报告", f"主机：{host}　日期：{day}",
             f"统计：成功 {ok_n} / 失败 {len(fail_recs)}", ""]
    if sections.get("tasks", True):
        by_group: dict[str, list[int]] = {}
        for r in day_recs:
            g = group_by_tid.get(str(r.get("tid")), "未分组")
            s = by_group.setdefault(g, [0, 0])
            if r.get("result") == "success":
                s[0] += 1
            elif r.get("result") not in ("skip",):
                s[1] += 1
        lines.append("【各组运行状态】")
        if by_group:
            for g in sorted(by_group):
                s, f = by_group[g]
                lines.append(f"  {g}: 成功 {s} / 失败 {f}")
        else:
            lines.append("  当日无运行记录")
        lines.append("")
    if sections.get("failures", True):
        lines.append("【失败明细】")
        if fail_recs:
            for r in fail_recs:
                lines.append(f"  {r.get('ts','')} {name_by_tid.get(str(r.get('tid')), '?')} "
                             f"→ {r.get('result','')} {r.get('detail','')}")
        else:
            lines.append("  无失败")
        lines.append("")
    if sections.get("restarts", True):
        lines.append(f"【程序重启记录】当日 WinTask 重启 {restart_count} 次")
        lines.append("")

    # CSV：全部当日记录
    csv_lines = ["tid,任务名,分组,时间,结果,详情,来源"]
    for r in day_recs:
        tid = str(r.get("tid", ""))
        row = [tid, name_by_tid.get(tid, "?"), group_by_tid.get(tid, "未分组"),
               r.get("ts", ""), r.get("result", ""), r.get("detail", ""), r.get("source", "")]
        csv_lines.append(",".join('"' + str(v).replace('"', '""') + '"' for v in row))
    subject = f"【每日报告】{host} · {day} · 成功 {ok_n} / 失败 {len(fail_recs)}"
    return subject, "\n".join(lines), "\n".join(csv_lines), has_error


class EmailNotifier:
    """邮件通知器：从 settings_provider 实时读取 SMTP 配置并发送通知邮件。"""

    SECURITY_SSL = "ssl"
    SECURITY_STARTTLS = "starttls"
    SECURITY_NONE = "none"

    def __init__(self, settings_provider, on_log=None):
        self._settings_provider = settings_provider  # 返回 self.settings（实时）
        self._on_log = on_log  # 发送失败时的日志回调 (task, level, message)
        self._lock = threading.Lock()  # 串行化 SMTP 连接，避免并发打爆服务器

    # ---- 配置读取 ----

    def _cfg(self) -> dict:
        s = self._settings_provider() or {}
        cfg = s.get("email") or {}
        if not isinstance(cfg, dict):
            return {}
        return cfg

    @staticmethod
    def enabled_globally(cfg: dict) -> bool:
        """全局层面是否具备发送条件：已开启且配置了 SMTP 主机与发件人。"""
        return bool(cfg.get("enabled")) and bool(cfg.get("smtp_host")) and bool(cfg.get("sender"))

    def should_notify(self, task: dict) -> bool:
        """该任务是否应当触发邮件（全局开启 + 任务启用邮件）。"""
        return self.enabled_globally(self._cfg()) and bool(task.get("notify_email"))

    def resolve_recipients(self, task: dict, cfg: dict) -> list[str]:
        """解析收件人：优先用任务级 email_recipients，否则回退默认收件人。

        若任务级收件人只写了本地部分（如 139 手机号），自动用默认收件人的
        域名补全为完整邮箱，减少因漏写 '@139.com' 导致的发送失败。
        """
        defaults = _split_addresses(cfg.get("default_recipients") or "")
        rec = _split_addresses(task.get("email_recipients") or "")
        if rec:
            return _complete_addresses(rec, defaults)
        return defaults

    # ---- 邮件内容 ----

    @staticmethod
    def build_message(task: dict, stage: str, success: bool, detail: str, host_info=None):
        """构建 (subject, body)。stage: 'start' | 'complete'。

        ``host_info`` 为可选 dict（由 :func:`build_host_info` 组装）；为 ``None`` 时
        保持旧格式 —— 主题不加【标识】前缀、正文只含 ``计算机：`` 行，从而兼容既有
        测试（``tests/test_email.py`` 以 4 个位置参数调用，不改即通过）。

        完成阶段（stage=='complete'）支持**任务级模板**（构建修订 33 / 方案A）：
        ``task['notify_complete_subject']`` / ``task['notify_complete_body']`` 非空时按模板
        渲染，占位符：

          {name} {id} {action} {time} {exit_code} {duration} {status} {detail} {stdout} {host}

        其中 ``_exit_code`` / ``_duration`` / ``_stdout`` 由完成监听线程注入到 task 副本。
        构建修订 34：主题与正文模板**各自独立判定**——某个字段留空即回退默认结构（默认
        完成正文含任务名/时间/退出码/耗时/输出尾部），不会再出现「只填主题 → 正文空」。

        构建修订 38：模板**不得让邮件失去任务标识**。主题若不含任务名则前置
        ``任务「{name}」``（只给任务名、判断不出成败时回退默认主题）；正文模板若不含
        任务名则前置「任务名称：/状态：」抬头。退出码统一经 :func:`format_exit_code`
        渲染（如 ``3221225786（进程被中断或控制台被关闭（0xC000013A））``）。
        """
        name = task.get("name", "")
        action = task.get("action", "")
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        host = socket.gethostname()
        # 完成监听线程注入的扩展字段（方案A）
        exit_code = task.get("_exit_code")
        duration = task.get("_duration")
        stdout = task.get("_stdout", "")

        hi = host_info if isinstance(host_info, dict) else {}
        in_subject = bool(hi.get("in_subject")) and bool((hi.get("label") or "").strip())
        in_body = bool(hi.get("in_body"))

        # V1.0.42（方案D）：三态状态文案。executor 通过 ext["_exit_status"] 区分
        #   success(rc==0) / ended_ok(rc 在白名单且非 0) / failed(rc 不在白名单)；
        # 缺省时按 success 布尔回退，保证旧调用方/测试不受影响。
        exit_status = task.get("_exit_status", "success" if success else "failed")
        if exit_status == "ended_ok":
            status_word = "已正常结束"
        elif exit_status == "success":
            status_word = "成功"
        else:
            status_word = "失败"

        # ---- 先构建默认结构（主题 + 正文），模板只覆盖**非空**的那一个字段 ----
        # 构建修订 34：原先主题/正文是「一对」判断（任一非空即整体走模板），于是
        # 只填主题、正文留空时会得到一封正文几乎为空的邮件（只剩「详情：」一行），
        # 与界面提示「留空用默认」不符。现改为逐字段回退，语义与提示一致。
        #
        # 构建修订 38（用户报「退出邮件看不出是哪个任务」）：模板可以自定义，但**不得
        # 让邮件失去任务标识**——规则见下方 complete 分支注释。
        if stage == "start":
            verb = "开始执行"
            status_line = "状态：执行中"
            default_core = f"任务「{name}」开始执行"
        else:
            verb = "执行完成"
            if exit_status == "ended_ok":
                _note = (f"（退出码 {exit_code}，已按约定视为正常）"
                         if exit_code is not None else "（已按约定视为正常）")
                status_line = f"状态：已正常结束{_note}"
                default_core = f"任务「{name}」执行结束{_note}"
            else:
                status_line = f"状态：{status_word}"
                default_core = f"任务「{name}」执行{status_word}"
        core = default_core
        lines = [
            "WinTask 邮件通知",
            f"任务名称：{name}",
            f"动作：{action}",
            f"触发阶段：{verb}",
            status_line,
            f"执行时间：{ts}",
        ]
        if stage == "complete":
            if exit_code is not None:
                lines.append(f"退出码：{format_exit_code(exit_code)}")
            if duration is not None:
                lines.append(f"耗时：{format_duration_hms(duration)}")
            if stdout:
                lines.append("输出尾部：")
                lines.append(stdout)
        if in_body:
            for ln in _source_block_lines(hi):
                lines.append(ln)
        else:
            lines.append(f"计算机：{host}")
        if detail:
            lines.append(f"详情：{detail}")
        body = "\n".join(lines)

        # ---- 完成阶段：任务级模板（构建修订 33 引入；38 起带「任务标识兜底」） ----
        #
        # 修订 38 起因（用户报）：任务「1」把完成模板写成 主题=`{name}`、正文=`{exit_code}`。
        # 模板**整段替换**默认内容后，退出邮件主题是裸 `1`、正文是裸 `3221225786`
        # ——收件人无从判断是哪个任务退了、成功还是失败（而「开始执行」邮件没有模板，
        # 走默认结构，所以能看出任务名）。
        #
        # 现规则（模板仍可自定义，但不得让邮件失去任务标识）：
        #   主题 ① 模板含任务名且有附加信息 → 尊重模板；
        #        ② 模板只给了任务名（无附加信息，判断不出成败）→ 用默认主题；
        #        ③ 模板不含任务名 → 前置 `任务「{name}」`；
        #        ④ 主题模板留空 → 默认主题。
        #   正文 模板不含任务名 → 前置「任务名称：/状态：」两行身份抬头；
        #        模板只给了任务名 → 用默认正文（含状态/退出码/耗时）。
        #
        # 注意：判定「是否含任务名」不能用子串包含——任务名可能极短（本例就是「1」），
        # ``"1" in "3221225786"`` 会让兜底失效，故统一走 :func:`mentions_name`。
        used_custom_subject = False
        if stage == "complete":
            subject_tpl = (task.get("notify_complete_subject") or "").strip()
            body_tpl = (task.get("notify_complete_body") or "").strip()
            if subject_tpl or body_tpl:
                mapping = {
                    "{name}": name,
                    "{id}": str(task.get("id", "") or ""),
                    "{action}": action,
                    "{time}": ts,
                    "{exit_code}": "N/A" if exit_code is None else str(exit_code),
                    "{duration}": "N/A" if duration is None else format_duration_hms(duration),
                    "{status}": status_word,
                    "{detail}": detail or "",
                    "{stdout}": stdout or "",
                    "{host}": host,
                }

                def _render(tpl: str) -> str:
                    out = tpl
                    for k, v in mapping.items():
                        out = out.replace(k, v)
                    return out

                if subject_tpl:
                    rendered_subj = _render(subject_tpl).strip()
                    if not rendered_subj:
                        core = default_core
                    elif not name:
                        core = rendered_subj
                        used_custom_subject = True
                    elif not mentions_name(rendered_subj, name):
                        core = f"任务「{name}」 {rendered_subj}"
                        used_custom_subject = True
                    elif _template_extra_info(rendered_subj, name):
                        core = rendered_subj
                        used_custom_subject = True
                    else:
                        core = default_core
                if body_tpl:
                    rendered_body = _render(body_tpl)
                    if not mentions_name(rendered_body, name):
                        # 修订 38 兜底：正文模板没带任务标识 → 前置身份抬头
                        rendered_body = (f"任务名称：{name}\n状态：{status_word}\n"
                                         + rendered_body)
                        use_body_tpl = True
                    else:
                        use_body_tpl = bool(_template_extra_info(rendered_body, name))
                    if use_body_tpl:
                        body = rendered_body
                        if in_body:
                            src = _source_block_lines(hi)
                            if src:
                                body = body + "\n" + "\n".join(src)
                        if detail:
                            body = body + "\n详情：" + detail

        if in_subject:
            subject = f"【{hi['label']}】{core}"
        elif used_custom_subject:
            # 自定义主题原样发送（不追加 [WinTask] 品牌前缀，尊重模板）
            subject = core
        else:
            subject = f"[WinTask] {core}"
        return subject, body

    # ---- 发送 ----

    def notify(self, task: dict, stage: str, success: bool = True, detail: str = ""):
        """异步发送通知：在后台线程执行，主线程/调度线程立即返回。"""
        t = threading.Thread(
            target=self._send_worker, args=(task, stage, success, detail), daemon=True)
        t.start()

    def _send_worker(self, task: dict, stage: str, success: bool, detail: str):
        cfg = self._cfg()
        try:
            if not self.enabled_globally(cfg):
                return
            if not task.get("notify_email"):
                return
            if stage == "start" and not task.get("notify_on_start", True):
                return
            if stage == "complete" and not task.get("notify_on_complete", True):
                return
            to_list = self.resolve_recipients(task, cfg)
            if not to_list:
                if self._on_log:
                    self._on_log(task, "邮件", "未发送：未配置收件人（任务与默认均为空）")
                return
            # 主机标识在「构建消息时」解析，保证与用户当前配置一致（非线程启动时）
            host_info = build_host_info(self._settings_provider())
            subject, body = self.build_message(task, stage, success, detail, host_info)
            self._send(subject, body, to_list, cfg)
            if self._on_log:
                self._on_log(task, "邮件", f"已发送（{stage}）-> {', '.join(to_list)}")
        except Exception as e:
            if self._on_log:
                self._on_log(task, "邮件", f"发送失败: {e}")

    def _send(self, subject: str, body: str, to_list: list[str], cfg: dict,
              attachment: tuple[str, str] | None = None):
        """发送邮件。attachment=(文件名, 文本内容) 时以 CSV 附件形式带上（修订 67）。"""
        host = cfg.get("smtp_host", "").strip()
        try:
            port = int(cfg.get("port", 465))
        except (TypeError, ValueError):
            port = 465
        security = cfg.get("security", self.SECURITY_SSL)
        user = (cfg.get("username") or "").strip()
        pwd = cfg.get("password") or ""
        sender = (cfg.get("sender") or "").strip()

        if attachment is not None:
            fname, content = attachment
            msg = MIMEMultipart()
            msg.attach(MIMEText(body, "plain", "utf-8"))
            part = MIMEBase("application", "octet-stream")
            part.set_payload(content.encode("utf-8-sig"))  # BOM，Excel 打开中文不乱码
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", "attachment", filename=fname)
            msg.attach(part)
        else:
            msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = ", ".join(to_list)

        with self._lock:
            if security == self.SECURITY_SSL:
                # 修订 64：传自定义 context（SECLEVEL=1），兼容弱 DH 服务器
                with smtplib.SMTP_SSL(host, port, timeout=15,
                                      context=smtp_ssl_context()) as s:
                    if user:
                        s.login(user, pwd)
                    s.sendmail(sender, to_list, msg.as_string())
            elif security == self.SECURITY_STARTTLS:
                with smtplib.SMTP(host, port, timeout=15) as s:
                    s.starttls(context=smtp_ssl_context())
                    if user:
                        s.login(user, pwd)
                    s.sendmail(sender, to_list, msg.as_string())
            else:
                with smtplib.SMTP(host, port, timeout=15) as s:
                    if user:
                        s.login(user, pwd)
                    s.sendmail(sender, to_list, msg.as_string())

    def send_report(self, subject: str, body: str, to_list: list[str],
                    attachment: tuple[str, str] | None = None) -> str | None:
        """发送每日报告（可带 CSV 附件）。返回 None=成功，字符串=失败原因（修订 67）。"""
        cfg = self._cfg()
        if not self.enabled_globally(cfg):
            return "邮件功能未开启或未配置 SMTP 主机/发件人。"
        if not to_list:
            return "未配置默认收件人。"
        try:
            self._send(subject, body, to_list, cfg, attachment=attachment)
            return None
        except Exception as e:
            return f"发送失败: {e}"

    def send_test(self, to_addr: str, on_result=None) -> str | None:
        """发送测试邮件，返回成功/失败信息字符串（供设置对话框调用）。

        - 不传 on_result：保持同步，直接返回结果字符串（兼容测试 / 非 UI 调用）。
        - 传 on_result(callable[str])：在后台线程发送，完成后由 on_result(str) 回传，
          调用方需自行保证 on_result 在 Tk 主线程执行（如 ``self.after(0, ...)``）。
          此方法立即返回 None，不会阻塞 UI 线程（P0-2：避免 SMTP timeout 最长 15s 假死）。
        """
        cfg = self._cfg()
        if not self.enabled_globally(cfg):
            msg = "邮件功能未开启或未配置 SMTP 主机/发件人。"
            if on_result:
                on_result(msg)
                return None
            return msg
        to_list = _split_addresses(to_addr)
        if not to_list:
            msg = "请先填写测试收件人。"
            if on_result:
                on_result(msg)
                return None
            return msg
        if on_result:
            # P0-2：后台线程发送，避免 UI 线程同步阻塞最长 15s。
            threading.Thread(
                target=self._send_test_worker, args=(to_addr, on_result),
                daemon=True).start()
            return None
        # 同步路径（兼容测试 / 非 UI 调用）
        return self._do_send_test(to_addr, cfg)

    def _do_send_test(self, to_addr: str, cfg: dict) -> str:
        to_list = _split_addresses(to_addr)
        # 测试邮件同样带主机标识，便于运维发一封确认多机来源识别是否生效
        host_info = build_host_info(self._settings_provider())
        subject = _prefix_subject("WinTask 测试邮件", host_info)
        body_lines = ["这是一封来自 WinTask 的测试邮件，说明 SMTP 配置可用。"]
        if host_info.get("in_body"):
            body_lines = _source_block_lines(host_info) + body_lines
        try:
            self._send(subject, "\n".join(body_lines), to_list, cfg)
            return f"测试邮件已发送至：{', '.join(to_list)}"
        except Exception as e:
            return f"测试邮件发送失败: {e}"

    def _send_test_worker(self, to_addr: str, on_result):
        cfg = self._cfg()
        try:
            msg = self._do_send_test(to_addr, cfg)
        except Exception as e:  # 兜底，_do_send_test 已吞异常
            msg = f"测试邮件发送失败: {e}"
        try:
            on_result(msg)
        except Exception:
            pass
