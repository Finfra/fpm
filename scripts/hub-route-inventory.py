#!/usr/bin/env python3
# hub-route-inventory.py — hub server.py 라우트 인벤토리 스냅샷·비교 (Issue696 · 설계 hub-server-modules.md 3.3 ①d)
#
# 왜: server.py 를 라우트 군집 단위로 쪼갤 때 «분기 상대 순서·경로 패턴·호출 핸들러 이름» 이
#   전후 동일해야 한다(디스패치는 if 체인이라 먼저 맞는 분기가 이긴다). 눈으로 대조하면 빠진다.
#   그래서 ast 로 do_GET/do_POST 의 분기를 뽑아 정렬된 JSON 으로 남기고 전후를 기계 비교한다.
#
# 수집: class Handler 의 do_GET·do_POST 본문(소스 순서)에서
#   - 최상위 `if`(게이트 포함)와, 경로 분기 안에 중첩된 경로 `if`(startswith·endswith·== 하위 분기)
#   - 각 분기의 {조건식 소스, 조건 속 경로 리터럴, 호출 이름(self.X·bare X)} — 줄 번호는 넣지 않는다(이동에 무관해야 함)
#   - 분기 안 인라인 처리(`/healthz` 등)도 «호출 이름» 이 그대로 남아 U0-b 함수화 전후 diff 가 드러난다
#
# 사용:
#   python3 scripts/hub-route-inventory.py [--server <server.py>] [--out <snapshot.json>]   스냅샷 출력(기본 stdout)
#   python3 scripts/hub-route-inventory.py --diff <old.json> [--server <server.py>]           현재와 비교, 차이 있으면 rc 1
# exit: 0 일치/출력 · 1 차이 있음 · 2 입력 오류
import argparse
import ast
import json
import os
import sys

DEFAULT_SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                              "plugins", "fpm-core", "services", "hub", "server.py")
METHODS = ("do_GET", "do_POST", "do_OPTIONS")
# 응답 조립용 잡음 — 핸들러 이름이 아니라 «어떻게 쓰는가» 라서 비교에서 뺀다
NOISE = frozenset((
    "send_response", "send_header", "end_headers", "write", "open", "str", "len", "int", "bool",
    "isinstance", "dict", "list", "set", "tuple", "sorted", "min", "max", "print", "getattr",
    "hasattr", "bytes", "range", "enumerate", "zip", "any", "all", "float", "repr",
))


def _unparse(node):
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001
        return "<unparse 실패>"


def _is_route_test(test):
    """경로를 보는 조건인가 — parsed.path / _FBOT_REVIEW_ROUTE 류."""
    src = _unparse(test)
    return "parsed.path" in src or "_ROUTE" in src or ".path." in src and "startswith" in src


def _strings(test):
    out = []
    for n in ast.walk(test):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.append(n.value)
    return sorted(set(out))


def _calls(body):
    names = set()
    for stmt in body:
        for n in ast.walk(stmt):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "self":
                nm = f.attr
            elif isinstance(f, ast.Name):
                nm = f.id
            else:
                continue
            if nm not in NOISE:
                names.add(nm)
    return sorted(names)


def _walk_ifs(stmts, depth, out):
    """소스 순서로 If 분기 수집. elif 는 orelse 속 If 로 이어진다. 비경로 If 는 내려가지 않는다."""
    for st in stmts:
        if not isinstance(st, ast.If):
            continue
        cur = st
        while True:
            route = _is_route_test(cur.test)
            if depth == 0 or route:
                out.append({
                    "depth": depth,
                    "cond": _unparse(cur.test),
                    "literals": _strings(cur.test),
                    "calls": _calls(cur.body),
                    "route": route,
                })
            if route:
                _walk_ifs(cur.body, depth + 1, out)
            # elif 체인
            if len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
                cur = cur.orelse[0]
                continue
            if cur.orelse:
                _walk_ifs(cur.orelse, depth, out)
            break


def build(server_path):
    with open(server_path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=server_path)
    handler = None
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and n.name == "Handler":
            handler = n
            break
    if handler is None:
        raise SystemExit("class Handler 를 찾지 못함")
    inv = {}
    for fn in handler.body:
        if isinstance(fn, ast.FunctionDef) and fn.name in METHODS:
            rows = []
            _walk_ifs(fn.body, 0, rows)
            for i, r in enumerate(rows):
                r["order"] = i
            inv[fn.name] = rows
    # 요약: 메서드별 경로 리터럴 전체(정렬) — 사람이 읽는 용
    summary = {m: sorted({s for r in rows for s in r["literals"]}) for m, rows in inv.items()}
    return {"routes": inv, "summary": summary,
            "counts": {m: len(rows) for m, rows in inv.items()}}


def diff(old, new):
    out = []
    for m in sorted(set(old["routes"]) | set(new["routes"])):
        a, b = old["routes"].get(m, []), new["routes"].get(m, [])
        if len(a) != len(b):
            out.append(f"{m}: 분기 수 {len(a)} -> {len(b)}")
        for i in range(max(len(a), len(b))):
            ra = a[i] if i < len(a) else None
            rb = b[i] if i < len(b) else None
            if ra != rb:
                out.append(f"{m}[{i}]: {json.dumps(ra, ensure_ascii=False)} -> {json.dumps(rb, ensure_ascii=False)}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="hub server.py 라우트 인벤토리")
    ap.add_argument("--server", default=DEFAULT_SERVER)
    ap.add_argument("--out", help="스냅샷 저장 경로(기본 stdout)")
    ap.add_argument("--diff", metavar="OLD_JSON", help="이전 스냅샷과 비교")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.server):
        print(f"server.py 없음: {a.server}", file=sys.stderr)
        return 2
    cur = build(a.server)
    if a.diff:
        try:
            with open(a.diff, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError) as e:
            print(f"스냅샷 읽기 실패: {e}", file=sys.stderr)
            return 2
        d = diff(old, cur)
        if d:
            print(f"라우트 인벤토리 차이 {len(d)}건")
            for ln in d:
                print("  " + ln)
            return 1
        print("라우트 인벤토리 일치 (diff 0) " + json.dumps(cur["counts"], sort_keys=True))
        return 0
    text = json.dumps(cur, ensure_ascii=False, indent=1, sort_keys=True)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"스냅샷 저장: {a.out} {json.dumps(cur['counts'], sort_keys=True)}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
