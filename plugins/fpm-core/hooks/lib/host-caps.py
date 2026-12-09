#!/usr/bin/env python3
# host-caps.py — 호스트 능력표 읽기 함수 (파이썬 판) — prj3#Issue1372_2
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후 처리).
#   설계 SSOT(정본): ~/_git/___pm/_doc_arch/host-contract.md «호스트 능력표 파일». 표 자체: hooks/lib/host-caps.yml
# 🔒 집행: passive — 읽기 단일 지점(셸 판: host-caps.sh 와 같은 값을 돌려준다 — tdd/test-host-caps.sh 가 고정)
#
# API
#   cap(host, cell, path=None) -> (value, reason)   value ∈ native·fallback·none. reason 은 정상이면 "".
#       파일 부재·칸 부재·무효 값이면 «지금 동작» 기본값을 돌려주고 사유를 reason 에 적는다(예외를 던지지 않는다).
#   load(path=None) -> dict                          평면 `키: 값` 을 읽는다(파일 부재면 FileNotFoundError)
# CLI   host-caps.py get <host> <cell>   값을 stdout 에 · 정상 rc 0 · 폴백 rc 1(사유는 stderr) · 인자 오류 rc 64
#       host-caps.py check               능력표의 모든 칸이 값 셋 중 하나로 채워졌는지 — rc 0 / 1(빈·무효 칸 나열)
# 표 위치 — 환경 변수 HOST_CAPS_FILE(테스트용) 아니면 이 파일 옆의 host-caps.yml. 표준 라이브러리만 쓴다(세 OS).
import os
import sys

VALUES = ("native", "fallback", "none")
# «지금 동작» 기본값 — 능력표를 읽을 수 없을 때 hub·hook 이 지금까지 하던 대로 돌게 한다(셸 판과 같아야 한다)
DEFAULTS = {
    "open_project": "fallback",
    "open_file": "fallback",
    "open_doc": "fallback",
    "open_session": "fallback",
    "transport_launch": "fallback",
    "transport_supervise": "none",
    "mark": "native",
    "signal": "none",
}


def default_path():
    return os.environ.get("HOST_CAPS_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "host-caps.yml")


def load(path=None):
    table = {}
    with open(path or default_path(), encoding="utf-8", newline="") as f:
        for raw in f:
            line = raw.rstrip("\r\n")
            if "#" in line:
                line = line.split("#", 1)[0]
            line = line.strip()
            if not line or ":" not in line:
                continue
            key, val = line.split(":", 1)
            table[key.strip()] = val.strip()
    return table


def _default(cell):
    return DEFAULTS.get(cell, "fallback")


def cap(host, cell, path=None):
    p = path or default_path()
    try:
        table = load(p)
    except OSError as e:
        return _default(cell), "능력표 파일 부재·읽기 실패(%s: %s) → 지금 동작 %s" % (p, e.__class__.__name__, _default(cell))
    key = "%s.%s" % (host, cell)
    if key not in table:
        return _default(cell), "칸 부재(%s) → 지금 동작 %s" % (key, _default(cell))
    val = table[key]
    if val not in VALUES:
        return _default(cell), "값 무효(%s=%r) → 지금 동작 %s" % (key, val, _default(cell))
    return val, ""


def _check(path=None):
    table = load(path)
    hosts = [h.strip() for h in table.get("hosts", "").split(",") if h.strip()]
    cells = [c.strip() for c in table.get("cells", "").split(",") if c.strip()]
    problems = []
    if not hosts or not cells:
        problems.append("hosts·cells 목록이 비었다")
    for h in hosts:
        for c in cells:
            v = table.get("%s.%s" % (h, c))
            if v is None:
                problems.append("%s.%s 빈 칸" % (h, c))
            elif v not in VALUES:
                problems.append("%s.%s 값 무효 %r" % (h, c, v))
    return problems


def main(argv):
    if len(argv) >= 2 and argv[0] == "get" and len(argv) == 3:
        value, reason = cap(argv[1], argv[2])
        print(value)
        if reason:
            sys.stderr.write("host-caps: %s\n" % reason)
            return 1
        return 0
    if argv == ["check"]:
        try:
            problems = _check()
        except OSError as e:
            print("능력표 읽기 실패: %s" % e)
            return 1
        for p in problems:
            print(p)
        return 1 if problems else 0
    sys.stderr.write("usage: host-caps.py get <host> <cell> | check\n")
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
