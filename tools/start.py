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
    if input("为本人或室友创建独立访问码？[Y/n] ").strip().lower() != "n":
        campus = input("校区 [西土城] ").strip() or "西土城"
        building = input("楼栋（与学校页面一致） ").strip()
        number = input("房间号 ").strip()
        name = input("站内昵称 [同学] ").strip() or "同学"
        subprocess.run(
            base
            + [
                "invite",
                "--campus",
                campus,
                "--building",
                building,
                "--number",
                number,
                "--name",
                name,
            ],
            check=True,
        )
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
