import argparse
import logging
from pathlib import Path

import uvicorn
from pydantic import ValidationError

from . import accounts, delivery, display
from .app import create
from .config import config
from .db import Problem, connect, init, now
from .models import Email


def main():
    cli = argparse.ArgumentParser(description="BUPTPower · 宿舍电量监控")
    sub = cli.add_subparsers(dest="command", required=True)
    run = sub.add_parser("serve", help="运行网站与后台任务")
    run.add_argument("--host", default="127.0.0.1")
    run.add_argument("--port", type=int, default=8765)
    screen = sub.add_parser("allow-view", help="核验后让指定浏览器只读查看当前宿舍七天")
    screen.add_argument("ref")
    screen.add_argument("--verified", required=True, action="store_true")
    sub.add_parser("clear-views", help="取消此站点全部试用浏览器的读数访问")
    link = sub.add_parser("link-email", help="为已核验的旧账号绑定登录邮箱")
    link.add_argument("user_id", type=int)
    link.add_argument("--verified", required=True, action="store_true")
    sub.add_parser("pending", help="列出待核验申请")
    sub.add_parser("members", help="按编号列出已核准的住宿关系")
    for cmd in ("approve", "reject"):
        op = sub.add_parser(cmd, help="批准/拒绝申请")
        op.add_argument("receipt")
        if cmd == "approve":
            op.add_argument(
                "--verified", action="store_true", required=True, help="确认已核实在住资格"
            )
    revoke = sub.add_parser("revoke", help="撤销成员及其查电授权、会话与订阅")
    revoke.add_argument("user_id", type=int)
    revoke.add_argument("--confirm", required=True, action="store_true")
    sub.add_parser("tick", help="执行一次维护与通知投递")
    backup = sub.add_parser("backup", help="在线备份 SQLite，密钥需另行保管")
    backup.add_argument("destination", type=Path)
    args = cli.parse_args()
    c = config()
    init(c)
    if args.command == "serve":
        print(f"BUPTPower [{c.mode}] {c.origin}", flush=True)
        uvicorn.run(
            create(c),
            host=args.host,
            port=args.port,
            access_log=False,
            proxy_headers=False,
            server_header=False,
        )
    elif args.command == "tick":
        delivery.tick(c)
    elif args.command == "backup":
        import sqlite3

        if args.destination.exists():
            cli.error("目标已存在，请使用新文件名。")
        dest = sqlite3.connect(args.destination)
        try:
            with connect(c) as db:
                db.backup(dest)
        finally:
            dest.close()
    else:
        with connect(c, True) as db:
            t = now()
            accounts.expire(db, c, t)
            if args.command == "allow-view":
                display.approve(db, c, args.ref, t)
                print("已确认该浏览器，授权七天内只读")
            if args.command == "clear-views":
                db.execute("DELETE FROM room_displays")
                print("已取消浏览器只读权限")
            if args.command == "link-email":
                address = Email(email=input("已确认归属的登录邮箱 ")).email
                accounts.link_mailbox(db, c, args.user_id, address)
                print(f"已为成员 #{args.user_id} 关联邮箱，下次登录需邮箱验证")
            if args.command == "pending":
                for row in db.execute(
                    "SELECT receipt,campus,building,number,created FROM requests"
                ):
                    print(*row)
            if args.command == "approve":
                uid = accounts.approve(db, c, args.receipt, t)
                print(f"已核准成员 #{uid}")
            if args.command == "reject":
                count = db.execute(
                    "DELETE FROM requests WHERE receipt=?", (args.receipt.upper(),)
                ).rowcount
                print(f"已拒绝 {count} 项申请")
            if args.command == "members":
                for row in db.execute("""SELECT u.id,u.nickname,r.campus,r.building,r.number,
                           datetime(u.expires,'unixepoch','+8 hours') FROM users u JOIN rooms r ON u.room=r.id"""):
                    print(*row)
            if args.command == "revoke":
                accounts.leave(db, args.user_id)
                db.execute("DELETE FROM users WHERE id=?", (args.user_id,))
                print(f"已撤销 #{args.user_id}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        main()
    except (Problem, ValidationError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
