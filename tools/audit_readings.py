"""Offline audit of one meter's observations, using Python 3.9+ only."""

import csv
import sys
from collections import Counter
from datetime import datetime
from statistics import median

FIELDS = ["checked_at", "meter_at", "action", "quota_left", "status", "session"]
ACTIONS = {"read", "refresh"}
STATES = {"ok", "reauth", "limited", "timeout", "error"}


def timestamp(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is not None:
        raise ValueError("use local Beijing time without offsets")
    return t


def hours(delta):
    return delta.total_seconds() / 3600


def audit(rows):
    counts = Counter()
    prev = latest = None
    ages, gaps = [], []
    sessions = {}
    ended = set()
    for number, row in enumerate(rows, 2):
        try:
            now = timestamp(row["checked_at"])
            src = timestamp(row["meter_at"]) if row["meter_at"] else None
            quota = int(row["quota_left"]) if row["quota_left"] else None
            action, status, session = row["action"], row["status"], row["session"]
            if action not in ACTIONS or status not in STATES:
                raise ValueError("invalid action or status")
            if prev and now <= prev[0]:
                raise ValueError("checks must be strictly increasing")
            if quota is not None and quota < 0:
                raise ValueError("invalid quota")
            if not session or session in ended or len(session) > 12:
                raise ValueError(
                    "use a short local session label, change it after reauthentication"
                )
            if src and (src > now or status != "ok"):
                raise ValueError("meter_at must be blank on failure and never in the future")
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError(f"line {number}: {exc}") from exc
        counts[status] += 1
        if status == "reauth":
            ended.add(session)
        if status == "ok":
            first, _ = sessions.get(session, (now, now))
            sessions[session] = first, now
            if not src:
                counts["unknown"] += 1
            else:
                ages.append(hours(now - src))
                if latest is None or src > latest:
                    if latest is not None:
                        gaps.append(hours(src - latest))
                        counts["advanced_" + action] += 1
                    latest = src
                    counts["distinct"] += 1
                elif latest == src:
                    counts["repeat"] += 1
                else:
                    counts["backward"] += 1
        if prev and now.date() == prev[0].date() and quota is not None and prev[1] is not None:
            counts["pairs_" + action] += 1
            counts["drop_" + action] += max(0, prev[1] - quota)
            counts["rise"] += int(prev[1] < quota)
        prev = now, quota
    if not prev:
        raise ValueError("no observations")
    spans = [hours(last - first) for first, last in sessions.values()]
    print("结果", {key: counts[key] for key in sorted(STATES)})
    print(
        "有效递增读数（含首条）",
        counts["distinct"],
        "重复",
        counts["repeat"],
        "时间倒退",
        counts["backward"],
        "时间未知",
        counts["unknown"],
    )
    for key in sorted(ACTIONS):
        print(
            key,
            "看到时间推进",
            counts["advanced_" + key],
            "同日可比较额度次数",
            counts["pairs_" + key],
            "相邻观测额度下降合计",
            counts["drop_" + key],
        )
    print("同日额度回升次数", counts["rise"])
    if ages:
        print(f"成功读取时的数据年龄（小时） 中位 {median(ages):.2f}，最大 {max(ages):.2f}")
    if gaps:
        print(f"已观察到的更新时间间隔（小时） 中位 {median(gaps):.2f}，最大 {max(gaps):.2f}")
    if spans:
        print(f"同一授权下首末成功跨度最大 {max(spans):.2f} 小时")
    print("以上仅为观测值。间隔可能漏采，额度可能由室友使用，成功跨度不等于授权有效期。")
    return counts


def main(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != FIELDS:
            raise ValueError("expected header " + ",".join(FIELDS))
        audit(reader)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python tools/audit_readings.py observations.csv")
    try:
        main(sys.argv[1])
    except (OSError, ValueError, csv.Error) as err:
        sys.exit(str(err))
