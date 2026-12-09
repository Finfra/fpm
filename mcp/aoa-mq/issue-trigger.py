#!/usr/bin/env python3
"""issue-trigger.py — Issue.md `* trigger:` 기계 판정 토큰 평가기 → issue.unhold-ready 발행 (prj3#Issue1292)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 script 는 모든 프로젝트가 공유.
  cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/05-topic-subscribe.md «보류 재개 — issue.unhold-ready»
  문법 정본: ~/.claude/_doc_arch/rules-ondemand/issue-detail.md 규칙8 `* trigger:`

보류 이슈를 «누가 언제» 다시 시작시키는지 기계가 답하게 한다. 자유 문장 앞 토큰 1묶음만 본다:

  * trigger: [after=2026-11-17; done=Issue706,prj3#Issue1292] 사람이 읽는 설명

  after=YYYY-MM-DD|YYYY.MM.DD  오늘 ≥ 그 날짜
  done=<depends 토큰,…>        전부 완료 — 판정은 hooks/lib/issue-completion.py 그대로
  metric=…                     예약만(실행 안 함 · «미지원» 오류) — Issue.md 한 줄로 매일 잡이 명령을 돌리게 되므로
  모든 토큰 AND · 모르는 키·형식 오류·판정 불가·없는 선행(done= 오타, prj3#Issue1303) = 미충족 + 오류(fail-closed). 토큰이 없으면 손대지 않는다(사람 판정)

Usage:
  issue-trigger.py eval [--prj N] [--json]    # 판정만 — 발행·상태 기록 0
  issue-trigger.py run  [--prj N] [--json]    # 판정 + 미충족→충족 전이분 발행 + 상태 기록 (schedule 잡이 부른다)

rc: 0 정상 · 1 토큰 오류 있음(그 블록은 미충족 처리) · 2 인자 · 4 원장 없음(run 발행 안 함) · 5 발행 일부 실패(다음 실행이 재시도)
상태: registry.db kv ns `topic:trigger` 키 `prj<N>:<IssueM>` = {sig, ok, gen, pending?, at} — sig 는 토큰 해시(고치면 새 조건),
  gen 은 전이 세대(발행 키 `prj<N>:<IssueM>:<sig>:g<gen>`). 만료 365일은 매 실행 갱신된다
env: aoa-topic.py 와 같다(AOA_MQ_PROJECTS_DIR · AOA_TOPIC_LEDGER · AOA_TOPIC_TODAY …) — 발행은 aoa-topic.py publish 로만 한다
"""
import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOPIC = "issue.unhold-ready"
NS_TRIGGER = "topic:trigger"
STATE_TTL = 365 * 86400      # 매 실행 갱신 — trigger 가 살아 있는 동안 사실상 영속


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


AT = _load("aoa_topic", HERE / "aoa-topic.py")                          # projects·today·Ledger·PRJ_ID — 복제하지 않는다
# 판정 모듈도 엔진의 경로 해소 단일 지점으로 — 라이브(CLAUDE_DIR/hooks) → fpm 번들(plugins/fpm-core/hooks) (prj3#Issue1303)
IC = _load("issue_completion", AT.resolve("hooks/lib/issue-completion.py"))

HEAD_RE = re.compile(r"^#{2,3}\s+((?:Issue|Req)\d+(?:_\d+)*):")
TRIG_RE = re.compile(r"^\*\s+trigger:\s*(.*)$")
DATE_RE = re.compile(r"^(\d{4})[-.](\d{2})[-.](\d{2})$")
REF_RE = re.compile(rf"^(?:prj({AT.PRJ_ID})#)?((?:Issue|Req)\d+(?:_\d+)*)$")


SKIP_WORDS = ("취소", "참고", "결정사항", "이슈후보")
ARCHIVES = ("_doc_work/issue_OLD.md", "_doc_work/Issue_OLD.md")   # issue-map CrossResolver.ARCHIVES 와 같은 값


def skip_section(line: str) -> bool:
    """완료·취소·참고·결정사항·이슈후보 섹션은 평가하지 않는다. 완료는 issue-completion 의 «완료 포함» 규칙 그대로
    (`# ✅ 완료`·`# 🏁 완료-해결순` — 프로젝트마다 이름이 다르다)."""
    return IC.is_done_section(line) or (line.startswith("# ") and any(w in line for w in SKIP_WORDS))


MISSING = "missing"   # done_state — 선행 블록이 활성 대장·아카이브 어디에도 없다(prj3#Issue1303)


def done_state(path: Path, iid: str):
    """선행 완료 4-state — True 완료 · False 미완료 · None 판정 불가 · MISSING 없는 선행.

    활성 대장 판정(issue-completion) 뒤, **활성에 없는** 이슈는 아카이브에서 찾는다. 완료분을 `_doc_work/Issue_OLD.md` 로
    옮기는 prj(prj1·prj3)에서 선행이 아카이브되면 활성만 보는 판정은 영구 False 다(plan-check 2026-11-05 ② — ___pm Issue353 실측).
    같은 번호가 양쪽에 있으면 활성이 현재 상태다(issue-map 과 같은 규칙).
    어디에도 블록이 없으면 False 가 아니라 MISSING — `done=` 오타가 미완료로 읽혀 보류가 영원히 ⏳ 로 남는 침묵을 막는다
    (prj3#Issue1303). 판정 불가(None — 대장 접근 불가·완료 섹션 없음)가 MISSING 보다 먼저다."""
    r = IC.issue_completed_in(str(path), iid)
    if r:
        return True
    head = re.compile(r"^#{2,}\s+" + re.escape(iid) + r":", re.M)
    try:
        if head.search((path / IC.ledger_file(iid)).read_text()):
            return r
    except OSError:
        pass
    seen = False
    for rel in ARCHIVES:
        try:
            text = (path / rel).read_text()
        except OSError:
            continue
        if IC.completed_in_lines(text.split("\n"), iid):
            return True
        seen = seen or bool(head.search(text))
    return r if (r is None or seen) else MISSING


def blocks(text: str):
    """(이슈 id, 섹션, trigger 값) — 완료·취소 섹션·코드 펜스 밖 `##`·`###` 이슈 블록의 첫 `* trigger:`."""
    sec, skip, fence, cur = "", False, False, None
    for ln in text.split("\n"):
        if ln.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        if ln.startswith("# "):
            sec, skip, cur = ln[2:].strip(), skip_section(ln), None
            continue
        m = HEAD_RE.match(ln)
        if m:
            cur = None if skip else {"issue": m.group(1), "section": sec, "seen": False}
            continue
        if cur and not cur["seen"]:
            t = TRIG_RE.match(ln)
            if t:
                cur["seen"] = True
                yield cur["issue"], cur["section"], t.group(1).strip()


def parse_tokens(val: str):
    """`[k=v; …] 설명` → (토큰 문자열, [(k, v)], 오류 목록) · 토큰이 없으면 None(사람 판정 — 건드리지 않는다)."""
    # 토큰 묶음 = `[` 바로 뒤가 `키=` 이고, `](` 가 이어지지 않는 것 — md 링크(`[파일](경로)`)·`[x]` 문장은 사람 판정이다
    #   (plan-check 2026-11-05 ④ — prj60 Issue15 실례). 이 규칙이 아니면 그 trigger 가 매일 rc 1 오류를 낸다
    m = re.match(r"^\[(\s*[a-z_]+\s*=[^\]]*)\](?!\()", val)
    if not m:
        if re.match(r"^\[\s*[a-z_]+\s*=[^\]]*$", val):
            return val, [], ["토큰 묶음이 `]` 로 닫히지 않았다"]
        return None
    raw = m.group(1).strip()
    toks, errs = [], []
    for part in [p.strip() for p in raw.split(";") if p.strip()]:
        if "=" not in part:
            errs.append(f"«{part}» — `키=값` 형식이 아니다")
            continue
        k, v = (x.strip() for x in part.split("=", 1))
        toks.append((k, v))
    return raw, toks, errs


def judge(prj: str, toks, prjs: dict, day: dt.date):
    """토큰 AND 판정 → (ok, 근거 목록, 오류 목록). 오류가 하나라도 있으면 ok=False."""
    why, errs = [], []
    for k, v in toks:
        if k == "after":
            m = DATE_RE.match(v)
            if not m:
                errs.append(f"after={v} — 날짜는 YYYY-MM-DD·YYYY.MM.DD")
                continue
            try:
                d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                errs.append(f"after={v} — 없는 날짜")
                continue
            why.append((day >= d, f"after={v}"))
        elif k == "done":
            refs = [r.strip().replace("`", "") for r in v.split(",") if r.strip()]
            if not refs:
                errs.append("done= 값이 비었다")
            for r in refs:
                m = REF_RE.match(r)
                if not m:
                    errs.append(f"done={r} — depends 토큰(Issue<N>·prj<N>#Issue<N>)이 아니다")
                    continue
                tp = m.group(1) or prj
                if tp not in prjs:
                    errs.append(f"done={r} — 미등록 prj{tp}")
                    continue
                res = done_state(prjs[tp], m.group(2))
                if res is None:
                    errs.append(f"done={r} — 판정 불가(대장 없음·최상위 완료 섹션 없음)")
                    continue
                if res == MISSING:
                    errs.append(f"done={r} — 없는 선행(prj{tp} 활성 대장·아카이브 어디에도 {m.group(2)} 블록이 없다 — 번호 오타?)")
                    continue
                why.append((bool(res), f"done={r}"))
        elif k == "metric":
            errs.append("metric= 미지원 — 예약 키(명령 실행은 허가 설계 전까지 하지 않는다)")
        else:
            errs.append(f"모르는 키 «{k}» — after·done 만")
    ok = not errs and bool(why) and all(w[0] for w in why)
    return ok, [f"{'✓' if w[0] else '✗'} {w[1]}" for w in why], errs


def judge_value(prj: str, val: str, prjs: dict, day=None):
    """`* trigger:` 값 1건 판정 — 다른 판정 경로(aoa-topic on-unlock 게이트, prj3#Issue1297)가 평가기를 그대로 쓰는 문.
    토큰이 없으면 None(사람 판정), 있으면 (충족 여부, 근거 목록, 오류 목록) — 오류가 하나라도 있으면 충족이 아니다(fail-closed)."""
    p = parse_tokens(val)
    if p is None:
        return None
    _raw, toks, errs = p
    ok, why, errs2 = judge(prj, toks, prjs, day or AT.today()) if toks else (False, [], [])
    errs = errs + errs2
    return ok and not errs, why, errs


def evaluate(prjs: dict, only=None, day=None):
    day = day or AT.today()
    out = []
    for n, path in sorted(prjs.items()):
        if only is not None and n != only:
            continue
        try:
            text = (path / "Issue.md").read_text()
        except OSError:
            continue
        for iid, sec, val in blocks(text):
            p = parse_tokens(val)
            if p is None:
                continue
            raw, toks, errs = p
            ok, why, errs2 = judge(n, toks, prjs, day) if toks else (False, [], [])
            errs = errs + errs2
            out.append({"prj": n, "issue": iid, "section": sec, "tokens": raw, "free": re.sub(r"^\[[^\]]*\]", "", val).strip(), "sig": hashlib.sha1(raw.encode()).hexdigest()[:10],
                        "ok": ok and not errs, "why": why, "errors": errs})
    return out


# ── run — 전이분 발행 ─────────────────────────────────────────────────────

def _state(lg, key):
    now = int(time.time())
    r = lg.con.execute("SELECT value FROM kv WHERE ns=? AND key=? AND (expires_at IS NULL OR expires_at > ?)",
                       (NS_TRIGGER, key, now)).fetchone()
    return json.loads(r[0]) if r else None


def _publish(it, day):
    msg = (f"prj{it['prj']}#{it['issue']} trigger 충족 [{it['tokens']}]"
           + (f" — {it['free']}" if it.get("free") else "")
           + f" · 섹션 {it['section']} — 재개 검토(이동은 그 prj 몫)")
    key = f"prj{it['prj']}:{it['issue']}:{it['sig']}:g{it['gen']}"
    argv = [sys.executable, str(HERE / "aoa-topic.py"), "publish", TOPIC, "--prj", it["prj"], "--issue", it["issue"],
            "--key", key, "--source", "issue-trigger", "--message", msg]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=300)
        return r.returncode, (r.stderr or r.stdout).strip()[-200:]
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)[:200]


def run(prjs, only, day):
    lg = AT.Ledger()
    if not lg.ok:
        raise AT.Reject(4, f"원장 없음 — 전이 상태·같은 키 1회 보장이 불가해 발행하지 않는다 ({lg.error})")
    lock = open(str(AT.registry_path().parent / "issue-trigger.lock"), "w")
    try:
        AT._lock(lock)                            # Windows 는 msvcrt (prj3#Issue1378) · 07:03 슬롯과 catchup 보충이 겹쳐도 한 번에 하나
        items = evaluate(prjs, only, day)
        published, failed = [], []
        for it in items:
            if it["errors"]:
                continue
            key = f"prj{it['prj']}:{it['issue']}"
            prev = _state(lg, key) or {}
            now = int(time.time())
            if not it["ok"]:
                # 미충족 — 세대는 유지, 보류 중이던 재시도는 버린다(다시 충족되면 새 세대)
                lg.put(NS_TRIGGER, key, {"sig": it["sig"], "ok": False, "gen": prev.get("gen", 0), "at": now},
                       STATE_TTL, "issue-trigger")
                continue
            if prev.get("ok") and prev.get("sig") == it["sig"]:
                lg.put(NS_TRIGGER, key, dict(prev, at=now), STATE_TTL, "issue-trigger")   # 만료만 늦춘다
                it["state"] = "already"
                continue
            # 전이 세대 — 발행 키는 날짜가 아니라 세대다(plan-check 2026-11-05 ①). 실패 재시도는 같은 세대(이미 받은 구독자 생략),
            #   같은 날 충족→미충족→재충족은 새 세대(중복 생략으로 삼키지 않는다)
            gen = prev["gen"] if prev.get("pending") and prev.get("sig") == it["sig"] else prev.get("gen", 0) + 1
            it["gen"] = gen
            rc, detail = _publish(it, day)
            if rc == 0:
                lg.put(NS_TRIGGER, key, {"sig": it["sig"], "ok": True, "gen": gen, "at": now}, STATE_TTL, "issue-trigger")
                it["state"] = "published"
                published.append(key)
            else:                                    # 충족으로 적지 않는다 — 다음 실행이 같은 세대로 재시도
                lg.put(NS_TRIGGER, key, {"sig": it["sig"], "ok": False, "gen": gen, "pending": True, "at": now},
                       STATE_TTL, "issue-trigger")
                it["state"] = f"publish-failed rc={rc}"
                failed.append({"key": key, "rc": rc, "detail": detail})
    finally:
        AT._unlock(lock)
        lock.close()
    return items, published, failed


def main(argv=None):
    ap = argparse.ArgumentParser(prog="issue-trigger.py", description="Issue.md trigger 토큰 평가 (prj3#Issue1292)")
    ap.add_argument("cmd", choices=("eval", "run"))
    ap.add_argument("--prj")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    prjs = AT.projects()
    only = (a.prj[3:] if a.prj.startswith("prj") else a.prj) if a.prj else None
    if only is not None and only not in prjs:
        print(f"❌ issue-trigger: 미등록 prj: {only}", file=sys.stderr)
        return 2
    day = AT.today()
    try:
        if a.cmd == "eval":
            items, published, failed = evaluate(prjs, only, day), None, []
        else:
            items, published, failed = run(prjs, only, day)
    except AT.Reject as e:
        print(f"❌ issue-trigger: {e}", file=sys.stderr)
        return e.rc
    errs = [it for it in items if it["errors"]]
    if a.json:
        print(json.dumps(items if published is None else {"items": items, "published": published, "failed": failed},
                         ensure_ascii=False, indent=2))
    else:
        for it in items:
            mark = "❌" if it["errors"] else ("✅" if it["ok"] else "⏳")
            print(f"{mark} prj{it['prj']}#{it['issue']} [{it['tokens']}] {' '.join(it['why'])} {it.get('state', '')}".rstrip())
        if published is not None:
            print(f"issue-trigger run — 대상 {len(items)}건 · 발행 {len(published)}건 · 실패 {len(failed)}건 · 오류 {len(errs)}건")
    for it in errs:
        print(f"⚠️ issue-trigger: prj{it['prj']}#{it['issue']} 토큰 오류 — {'; '.join(it['errors'])}", file=sys.stderr)
    for f in failed:
        print(f"❌ issue-trigger: 발행 실패 {f['key']} rc={f['rc']} {f['detail']}", file=sys.stderr)
    return 5 if failed else (1 if errs else 0)


if __name__ == "__main__":
    sys.exit(main())
