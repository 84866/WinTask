# -*- coding: utf-8 -*-
"""修订 64（V1.0.59）回归：SMTP TLS context 兼容弱 DH + 域名不符证书。

根因：mail.keystock.com.cn:465 用 1024 位弱 DH（OpenSSL 3.x 默认 SECLEVEL=2
拒绝）+ 证书是 *.gw.com.cn 与域名不符（hostname 核对失败）。
修复：smtp_ssl_context() 设 SECLEVEL=1 + check_hostname=False，
但保留 verify_mode=CERT_REQUIRED（仍验证证书链）。

本测试不连外网、不启动 EXE：纯函数 + 源码守卫。真实握手验证靠人工/可选网络测试。
"""
import inspect
import ssl

import notifier as nt
import task_scheduler as ts


def test_version_bumped():
    assert ts.APP_VERSION.startswith("V1.0.")
    assert ts.APP_VERSION_DISPLAY == ts.APP_VERSION.replace("V", "v")


def test_context_exists_and_callable():
    ctx = nt.smtp_ssl_context()
    assert ctx is not None


def test_context_hostname_check_disabled():
    """域名不符的网关证书需要关 hostname 核对。"""
    ctx = nt.smtp_ssl_context()
    assert ctx.check_hostname is False


def test_context_still_verifies_certificate_chain():
    """关键：只关 hostname，证书链仍要验证（不能 CERT_NONE）。"""
    ctx = nt.smtp_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED, "verify_mode 必须是 CERT_REQUIRED"


def test_context_lowers_seclevel():
    """SECLEVEL=1 才能接受弱 DH；检查实际生效的 cipher 描述。"""
    ctx = nt.smtp_ssl_context()
    # create_default_context 的 cipher 里若有 SECLEVEL 标记，应为 1
    ciphers = ctx.get_ciphers()
    assert ciphers, "context 应有可用 cipher"
    # 函数源码里必须显式设 SECLEVEL=1（守卫，兼容老 OpenSSL 静默跳过）
    src = inspect.getsource(nt.smtp_ssl_context)
    assert "@SECLEVEL=1" in src
    assert "set_ciphers" in src


def test_both_smtp_branches_pass_context():
    """SSL 与 STARTTLS 两个分支都必须传 context，不能只用默认。"""
    src = inspect.getsource(nt.EmailNotifier._send)
    assert "smtplib.SMTP_SSL(host, port, timeout=15,\n                                      context=smtp_ssl_context())" in src
    assert "s.starttls(context=smtp_ssl_context())" in src
    assert "ssl.create_default_context()" not in src, "STARTTLS 不应再用默认 context"


def test_source_documents_why():
    """注释要写清为何降级（弱 DH + 域名不符），便于后人理解。"""
    src = inspect.getsource(nt.smtp_ssl_context)
    assert "DH" in src and "SECLEVEL" in src
    assert "CERT_REQUIRED" in src or "证书链" in src
