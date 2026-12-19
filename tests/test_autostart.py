"""开机自启功能测试：用假的 winreg 模拟注册表，验证 set/get 一致性与跨平台降级。

不触碰真实注册表，可在任意平台安全运行。
"""
import task_scheduler as ts


class _FakeKey:
    def __init__(self, reg, key):
        self.reg = reg
        self.key = key

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    HKEY_CURRENT_USER = 1
    KEY_SET_VALUE = 2
    KEY_QUERY_VALUE = 4
    REG_SZ = 3

    def __init__(self):
        self.store = {}

    def OpenKey(self, key, sub_key=None, reserved=0, access=0):
        return _FakeKey(self, key)

    def SetValueEx(self, key, name, reserved, typ, value):
        key.reg.store[(key.key, name)] = value

    def QueryValueEx(self, key, name):
        k = (key.key, name)
        if k in key.reg.store:
            return key.reg.store[k], 1
        raise FileNotFoundError()

    def DeleteValue(self, key, name):
        key.reg.store.pop((key.key, name), None)


def test_autostart_set_and_get(monkeypatch):
    fake = FakeWinreg()
    monkeypatch.setattr(ts, "winreg", fake)
    assert ts.get_autostart() is False
    assert ts.set_autostart(True) is True
    assert ts.get_autostart() is True
    # 已存在时关闭：删除注册表项
    assert ts.set_autostart(False) is True
    assert ts.get_autostart() is False


def test_autostart_disable_when_absent_is_safe(monkeypatch):
    """关闭一个本就不存在的项不应抛错。"""
    fake = FakeWinreg()
    monkeypatch.setattr(ts, "winreg", fake)
    assert ts.set_autostart(False) is True
    assert ts.get_autostart() is False


def test_autostart_nonwindows_degrades(monkeypatch):
    """非 Windows 平台（winreg 不可用）下静默降级，不写注册表。"""
    monkeypatch.setattr(ts, "winreg", None)
    assert ts.set_autostart(True) is False
    assert ts.get_autostart() is False
