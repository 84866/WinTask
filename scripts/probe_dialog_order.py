"""确认重构后编辑弹窗的纵向顺序：时间字段 < 下次运行band < 提醒开关 < 底栏。"""
import os, sys, time, tkinter as tk
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import task_scheduler as ts
from theme import UI

task = {"id": 2301, "name": "备份数据库", "action": "启动", "path": "D:\\b\\run.bat",
        "enabled": True, "repeat": "interval", "every_n": 1, "every_unit": "days",
        "time": "15:40", "warning": True}

root = tk.Tk()
root.geometry("1x1+400+300")
dlg = ts.TaskEditDialog(root, task=task, palette=dict(UI))
dlg.deiconify()
root.update_idletasks()
try:
    dlg.wait_visibility(dlg)
except Exception:
    pass
for _ in range(6):
    root.update_idletasks(); root.update(); time.sleep(0.05)
root.update()

def ry(w):
    try:
        return w.winfo_rooty()
    except Exception:
        return None

order = {
    "时间字段(time_field)": ry(getattr(dlg, "time_field", None)),
    "下次运行band(next_band)": ry(getattr(dlg, "next_band", None)),
    "提醒开关(warning_sw)": ry(getattr(dlg, "warning_sw", None)),
    "底栏(footer)": ry(getattr(dlg, "footer", None)),
}
for k, v in order.items():
    print(f"{k:28s} root_y={v}")

# 断言顺序：时间 < 下次运行 < 提醒 < 底栏
vals = [v for v in order.values() if v is not None]
ok = vals == sorted(vals)
print("ORDER_OK =", ok, "(时间 < 下次运行 < 提醒 < 底栏)")
dlg.destroy(); root.destroy()
