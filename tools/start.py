"""Interactive Windows launcher. Does not change the user's .env."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
base = [sys.executable, "-m", "buptpower"]
print("BUPTPower · 1 自部署版   2 演示版   3 使用 .env 配置")
choice = input("选择启动方式 [1] ").strip() or "1"
if choice == "1":
    os.environ.update(BP_MODE="local", BP_ORIGIN="http://127.0.0.1:8766")
    base += ["serve", "--port", "8766"]
elif choice == "2":
    os.environ.update(BP_MODE="demo", BP_ORIGIN="http://127.0.0.1:8765")
    base += ["serve"]
elif choice == "3":
    base += ["serve"]
else:
    raise SystemExit("无效的启动方式")
print("保持此窗口运行。在浏览器中打开下方地址，按 Ctrl+C 停止。")
raise SystemExit(subprocess.call(base))
