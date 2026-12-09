#!/usr/bin/env python3
# hub-patch-check.py — hub 추출 3단 검증 도구 (Issue696 · 설계 hub-server-modules.md 3.3 ①e · 3.4)
#
# 세 가지를 한다(서브모드).
#
#  1) 기본(패치 지점 점검) — services/hub/test_*.py 가 `server.<이름> = …` · `server.<이름>.clear()` 등으로
#     바꾸는 이름마다 «server 에 존재하는가» 와 «그 이름을 읽는 함수가 정말 server 의 그 이름을 읽는가» 를 판정한다.
#     왜: 함수를 다른 모듈로 옮기면 그 함수는 자기 모듈의 이름을 읽는다. 테스트는 여전히 server.X 를 바꾸지만
#     아무 효과가 없어 «통과하는데 검증이 빠진» 거짓 green 이 된다(R1, 가장 나쁜 실패).
#       - 재바인딩(`server.N = …`): 읽는 함수가 server.py 에 있어야 효과가 있다. 다른 모듈의 함수가 N 을 읽으면 위반
#       - 변경(`server.N.clear()`·`server.N[k] = …`·`.update(…)`): 같은 객체를 공유하면 읽는 모듈이 달라도 된다.
#         단 읽는 모듈이 N 을 자기 것(다른 정의 출처)으로 해석하면 위반
#       - `server.Handler.X = …`: Handler 에 X 가 있어야 한다
#       - 모듈 객체(`server.subprocess.Popen = …`): 전역 모듈 속성이라 어디서나 효과 — 존재만 본다
#     --baseline <json> 을 주면 «기준선에 없던 신규 위반» 만 실패로 센다.
#     면제(Issue767): 재바인딩 위반은 테스트 파일이 `# hub-patch-ok: <이름> — <사유>` 를 적으면 그 파일·그 이름에 한해 면제된다 —
#       다른 모듈의 읽기가 «같은 테스트가 호출자를 패치해» 가려지는 경우용. 사유 필수, server 에 없는 이름의 결함은 면제 불가.
#
#  2) --const-snapshot <out.json> / --const-check <base.json> — 상수 이동 동일성(U0-a)
#     server 모듈을 import 해 40줄 이상 문자열 전역의 sha256 을 낸다. 추출 뒤 같은 이름이 server 네임스페이스에서
#     같은 바이트로 보여야 한다(import 시점 `.replace` 치환 결과 포함).
#
#  3) --check-moved-self <module.py> — 함수 이동 검사(옵션만. U0-a 는 이동 함수가 없다)
#     모듈 최상위 함수 안에 `self` 인자 없는 `self.` 참조 잔존을 찾는다(self → h 치환 누락, R9).
#
# 사용:
#   python3 scripts/hub-patch-check.py [--hub-dir DIR] [--out report.json] [--baseline base.json]
#   python3 scripts/hub-patch-check.py --const-snapshot out.json | --const-check base.json
#   python3 scripts/hub-patch-check.py --check-moved-self services/hub/<module>.py
# exit: 0 위반 없음 · 1 위반 있음 · 2 입력 오류
import argparse
import ast
import glob
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_HUB = os.path.join(HERE, "..", "plugins", "fpm-core", "services", "hub")
MUTATORS = frozenset(("clear", "update", "append", "extend", "add", "pop", "setdefault", "remove",
                      "discard", "insert", "popitem"))
SERVER_MOD = "server"
# Issue767: 테스트가 `# hub-patch-ok: <이름> — <사유>` 로 «다른 모듈의 읽기가 호출자 패치로 가려진다» 를 선언한 재바인딩은
# 위반으로 세지 않는다. 사유(비어 있지 않은 한 줄)가 필수이고, 선언한 파일의 재바인딩에만, 그 이름에만 적용한다.
WAIVER_RE = re.compile(r"^\s*#\s*hub-patch-ok:\s*([A-Za-z_]\w*)\s*[—–:-]+\s*\S", re.M)


# ---------- 모듈 정의 색인 ----------
class ModIndex:
    """hub 디렉토리의 비테스트 .py 모듈별 최상위 바인딩·import 출처·함수별 전역 읽기."""

    def __init__(self, hub_dir):
        self.hub = os.path.abspath(hub_dir)
        self.mods = {}
        for p in sorted(glob.glob(os.path.join(self.hub, "*.py"))):
            base = os.path.basename(p)[:-3]
            if base.startswith("test_"):
                continue
            with open(p, encoding="utf-8") as f:
                src = f.read()
            try:
                tree = ast.parse(src, filename=p)
            except SyntaxError as e:  # noqa: PERF203
                print(f"파싱 실패 {p}: {e}", file=sys.stderr)
                continue
            self.mods[base] = self._index(tree)

    @staticmethod
    def _index(tree):
        defs = {}        # 이름 -> 'def'|'class'|'assign'
        imports = {}     # 이름 -> (원 모듈, 원 이름|None)  (`import x` 는 이름 None)
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs[n.name] = "def"
            elif isinstance(n, ast.ClassDef):
                defs[n.name] = "class"
            elif isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                tg = n.targets if isinstance(n, ast.Assign) else [n.target]
                for t in tg:
                    for x in ast.walk(t):
                        if isinstance(x, ast.Name):
                            defs.setdefault(x.id, "assign")
            elif isinstance(n, ast.ImportFrom) and n.module:
                for a in n.names:
                    imports[a.asname or a.name] = (n.module.split(".")[0], a.name)
            elif isinstance(n, ast.Import):
                for a in n.names:
                    imports[(a.asname or a.name).split(".")[0]] = (a.name.split(".")[0], None)
            elif isinstance(n, (ast.If, ast.Try, ast.With)):
                # 조건부 import·정의도 최상위 바인딩으로 취급(깊이 1)
                for x in ast.walk(n):
                    if isinstance(x, ast.ImportFrom) and x.module:
                        for a in x.names:
                            imports.setdefault(a.asname or a.name, (x.module.split(".")[0], a.name))
                    elif isinstance(x, ast.Import):
                        for a in x.names:
                            imports.setdefault((a.asname or a.name).split(".")[0], (a.name.split(".")[0], None))
                    elif isinstance(x, (ast.FunctionDef, ast.ClassDef)):
                        defs.setdefault(x.name, "def")
                    elif isinstance(x, ast.Assign):
                        for t in x.targets:
                            if isinstance(t, ast.Name):
                                defs.setdefault(t.id, "assign")
        return {"defs": defs, "imports": imports, "tree": tree}

    def origin(self, mod, name, _seen=None):
        """(정의 모듈, 이름, 종류). import 체인을 hub 안에서 따라간다. 밖이면 (원 모듈, 이름, 'external')."""
        _seen = _seen or set()
        key = (mod, name)
        if key in _seen:
            return (mod, name, "cycle")
        _seen.add(key)
        m = self.mods.get(mod)
        if m is None:
            return (mod, name, "external")
        if name in m["defs"]:
            return (mod, name, m["defs"][name])
        if name in m["imports"]:
            src_mod, src_name = m["imports"][name]
            if src_name is None:
                return (src_mod, None, "module")
            if src_mod in self.mods:
                return self.origin(src_mod, src_name, _seen)
            return (src_mod, src_name, "external")
        return (mod, name, "missing")

    def readers(self, name):
        """name 을 «전역으로» 읽는 함수가 있는 모듈 -> [함수명]. 모듈 속성 접근(server.N)은 server 읽기로 센다."""
        out = {}
        for mod, m in self.mods.items():
            for fn in ast.walk(m["tree"]):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                    continue
                if _reads_global(fn, name):
                    fname = getattr(fn, "name", "<lambda>")
                    out.setdefault(mod, []).append(fname)
        return out

    def attr_readers(self, name):
        """다른 모듈이 `server.N` 으로 읽는 경우(모듈 속성) — 효과 있음."""
        out = []
        for mod, m in self.mods.items():
            if mod == SERVER_MOD:
                continue
            for n in ast.walk(m["tree"]):
                if (isinstance(n, ast.Attribute) and n.attr == name and isinstance(n.value, ast.Name)
                        and n.value.id == SERVER_MOD):
                    out.append(mod)
                    break
        return out


def _local_names(fn):
    """함수 안에서 지역으로 묶이는 이름(인자·대입 대상, global 선언은 제외)."""
    if isinstance(fn, ast.Lambda):
        return {a.arg for a in fn.args.args + fn.args.kwonlyargs}
    loc = {a.arg for a in fn.args.args + fn.args.kwonlyargs + fn.args.posonlyargs}
    if fn.args.vararg:
        loc.add(fn.args.vararg.arg)
    if fn.args.kwarg:
        loc.add(fn.args.kwarg.arg)
    glob_decl = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Global):
            glob_decl.update(n.names)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            loc.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not fn:
            loc.add(n.name)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            loc.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                loc.add((a.asname or a.name).split(".")[0])
    return loc - glob_decl


def _reads_global(fn, name):
    if name in _local_names(fn):
        return False
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load):
            return True
    return False


# ---------- 테스트 패치 수집 ----------
def collect_patches(hub_dir):
    """test_*.py 에서 server.<chain> 패치 -> {이름: {'kinds': set, 'files': set, 'chains': set}}."""
    pat = {}

    def rec(name, kind, fn, chain):
        e = pat.setdefault(name, {"kinds": set(), "files": set(), "chains": set(),
                                  "rebind_files": set(), "waived_files": set()})
        e["kinds"].add(kind)
        e["files"].add(fn)
        e["chains"].add(chain)
        if kind == "rebind":
            e["rebind_files"].add(fn)

    for p in sorted(glob.glob(os.path.join(hub_dir, "test_*.py"))):
        fn = os.path.basename(p)
        try:
            with open(p, encoding="utf-8") as f:
                src = f.read()
            tree = ast.parse(src, filename=p)
        except SyntaxError:
            continue
        waived = {m.group(1) for m in WAIVER_RE.finditer(src)}
        for n in ast.walk(tree):
            # server.A[.B…] = …  /  server.A[k] = …
            targets = []
            if isinstance(n, ast.Assign):
                targets = n.targets
            elif isinstance(n, (ast.AugAssign, ast.AnnAssign)):
                targets = [n.target]
            for t in targets:
                sub = False
                if isinstance(t, ast.Subscript):
                    t, sub = t.value, True
                chain = _server_chain(t)
                if chain:
                    rec(chain[0], _assign_kind(chain, sub), fn, ".".join(chain))
            # server.A.clear() 등
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in MUTATORS:
                chain = _server_chain(n.func.value)
                if chain:
                    rec(chain[0], "mutate", fn, ".".join(chain))
            if isinstance(n, ast.Delete):
                for t in n.targets:
                    if isinstance(t, ast.Subscript):
                        chain = _server_chain(t.value)
                        if chain:
                            rec(chain[0], "mutate", fn, ".".join(chain))
        for nm in waived:
            if nm in pat and fn in pat[nm]["rebind_files"]:
                pat[nm]["waived_files"].add(fn)
    return pat


def _server_chain(node):
    """`server.A.B` -> ['A','B'] (루트가 이름 server 일 때만)."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name) and node.id == SERVER_MOD and parts:
        return list(reversed(parts))
    return None


def _assign_kind(chain, sub):
    if sub:
        return "mutate"
    if len(chain) == 1:
        return "rebind"
    if chain[0] == "Handler":
        return "handler-attr"
    return "obj-attr"      # server.subprocess.Popen = … 처럼 한 단계 더 안쪽 속성


# ---------- 판정 ----------
def check(hub_dir):
    idx = ModIndex(hub_dir)
    if SERVER_MOD not in idx.mods:
        raise SystemExit("server.py 없음")
    patches = collect_patches(hub_dir)
    viol, rows = [], []
    handler_attrs = _handler_attrs(idx.mods[SERVER_MOD]["tree"])
    for name in sorted(patches):
        e = patches[name]
        org = idx.origin(SERVER_MOD, name)
        row = {"name": name, "kinds": sorted(e["kinds"]), "files": len(e["files"]),
               "origin": [org[0], org[1], org[2]]}
        problems = []
        if org[2] == "missing":
            problems.append("server 에 존재하지 않음")
        else:
            if "handler-attr" in e["kinds"]:
                for ch in e["chains"]:
                    parts = ch.split(".")
                    if parts[0] == "Handler" and len(parts) > 1 and parts[1] not in handler_attrs:
                        problems.append(f"Handler.{parts[1]} 없음")
            if org[2] in ("module", "external"):
                pass   # 모듈 객체·외부 심볼 — 전역 효과, 존재만 본다
            else:
                readers = idx.readers(name)
                attr_rd = idx.attr_readers(name)
                row["readers"] = {m: len(fs) for m, fs in sorted(readers.items())}
                for mod, fns in sorted(readers.items()):
                    if mod == SERVER_MOD:
                        continue
                    mo = idx.origin(mod, name)
                    same_obj = (mo[0], mo[1]) == (org[0], org[1])
                    if "rebind" in e["kinds"]:
                        # 재바인딩은 모듈 전역 바인딩을 바꾼다 — 다른 모듈의 전역 읽기에는 닿지 않는다
                        if e["rebind_files"] <= e["waived_files"]:
                            row["waived"] = sorted(e["waived_files"])   # 모든 재바인딩 파일이 면제를 선언
                            continue
                        problems.append(f"재바인딩 패치가 {mod} 의 읽기({', '.join(sorted(set(fns))[:3])})에 닿지 않음")
                    elif not same_obj:
                        problems.append(f"{mod} 가 {name} 을 다른 출처({mo[0]})로 해석")
                if attr_rd:
                    row["attr_readers"] = attr_rd
        if problems:
            row["problems"] = problems
            for pr in problems:
                viol.append({"name": name, "problem": pr})
        rows.append(row)
    return {"patched": rows, "violations": viol, "n_names": len(rows)}


def _handler_attrs(tree):
    out = set()
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and n.name == "Handler":
            for b in n.body:
                if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out.add(b.name)
                elif isinstance(b, ast.Assign):
                    for t in b.targets:
                        if isinstance(t, ast.Name):
                            out.add(t.id)
    return out


# ---------- 상수 동일성 ----------
def const_snapshot(hub_dir, min_lines=40):
    # pyc 캐시 금지 — 같은 초·같은 크기로 고친 모듈의 낡은 pyc 를 읽어 거짓 일치가 나는 것을 막고, hub 폴더를 더럽히지 않는다
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.abspath(hub_dir))
    os.environ.setdefault("FPM_TMP_ROOT", os.path.join(os.environ.get("TMPDIR", "/tmp"), "hub-patch-check"))
    import importlib
    srv = importlib.import_module(SERVER_MOD)
    out = {}
    for k, v in sorted(vars(srv).items()):
        if isinstance(v, str) and v.count("\n") + 1 >= min_lines and not k.startswith("__"):
            out[k] = {"sha256": hashlib.sha256(v.encode("utf-8")).hexdigest(),
                      "lines": v.count("\n") + 1, "bytes": len(v.encode("utf-8"))}
    return out


def const_compare(base, cur):
    bad = []
    for k, b in sorted(base.items()):
        c = cur.get(k)
        if c is None:
            bad.append(f"{k}: server 네임스페이스에서 사라짐 (또는 40줄 미만으로 바뀜)")
        elif c["sha256"] != b["sha256"]:
            bad.append(f"{k}: sha256 불일치 (lines {b['lines']}->{c['lines']}, bytes {b['bytes']}->{c['bytes']})")
    return bad


# ---------- 이동 함수 self 잔존 ----------
def moved_self(path):
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    bad = []
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = {a.arg for a in fn.args.args + fn.args.kwonlyargs + fn.args.posonlyargs}
        if "self" in params:
            continue
        for n in ast.walk(fn):
            if isinstance(n, ast.Name) and n.id == "self":
                bad.append(f"{os.path.basename(path)}:{n.lineno} {fn.name}(): self 참조 잔존")
                break
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description="hub 추출 3단 검증 도구")
    ap.add_argument("--hub-dir", default=DEFAULT_HUB)
    ap.add_argument("--out", help="패치 점검 보고 JSON 저장")
    ap.add_argument("--baseline", help="이전 보고 JSON — 기준선에 없던 신규 위반만 실패로 센다")
    ap.add_argument("--const-snapshot", metavar="OUT_JSON")
    ap.add_argument("--const-check", metavar="BASE_JSON")
    ap.add_argument("--check-moved-self", metavar="MODULE_PY", nargs="+")
    a = ap.parse_args(argv)
    hub = os.path.abspath(a.hub_dir)
    if not os.path.isdir(hub):
        print(f"hub 디렉토리 없음: {hub}", file=sys.stderr)
        return 2

    if a.const_snapshot:
        snap = const_snapshot(hub)
        with open(a.const_snapshot, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=1, sort_keys=True)
        print(f"상수 스냅샷 {len(snap)}종 저장: {a.const_snapshot}")
        return 0
    if a.const_check:
        try:
            with open(a.const_check, encoding="utf-8") as f:
                base = json.load(f)
        except (OSError, ValueError) as e:
            print(f"기준 스냅샷 읽기 실패: {e}", file=sys.stderr)
            return 2
        bad = const_compare(base, const_snapshot(hub))
        if bad:
            print(f"상수 동일성 위반 {len(bad)}건")
            for b in bad:
                print("  " + b)
            return 1
        print(f"상수 동일성 일치 ({len(base)}종 sha256 동일)")
        return 0
    if a.check_moved_self:
        bad = []
        for p in a.check_moved_self:
            bad += moved_self(p)
        if bad:
            print(f"이동 함수 self 잔존 {len(bad)}건")
            for b in bad:
                print("  " + b)
            return 1
        print("이동 함수 self 잔존 0")
        return 0

    rep = check(hub)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1, sort_keys=True)
    viol = rep["violations"]
    if a.baseline:
        try:
            with open(a.baseline, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError) as e:
            print(f"기준선 읽기 실패: {e}", file=sys.stderr)
            return 2
        seen = {(v["name"], v["problem"]) for v in old.get("violations", [])}
        viol = [v for v in viol if (v["name"], v["problem"]) not in seen]
    print(f"패치 대상 이름 {rep['n_names']}종, 위반 {len(rep['violations'])}건"
          + (f" (신규 {len(viol)}건)" if a.baseline else ""))
    for v in viol:
        print(f"  VIOLATION {v['name']}: {v['problem']}")
    return 1 if viol else 0


if __name__ == "__main__":
    sys.exit(main())
