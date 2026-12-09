#!/usr/bin/env python3
"""aoa-mq-decide.py — 사람 결정은 Req 로 남고 한 번에 닫힌다 (prj3#Issue1322_3)

⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «결정 = Req»

왜: 결정이 hub·채팅·폼 어디서 내려지든 장부(Request.md) 한 곳에 남기고, fbotreq 회신·mq close 를 한 번에 한다.
  손으로 Req 만 닫고 mq 를 두면 다시 매달린 결정이 생기고, mq 만 닫으면 장부가 비어 있다.

사용법
  aoa-mq-decide.py open --prj N --fbotreq ID --title T --ask A --category C [--target prjN#IssueM] [--json]
      결정 Req 발급 — 대상 prj Request.md 에, 없으면 prj3 Request.md 에 `* 대상:` 으로. 둘 다 없으면 거부(새 파일을 만들지 않는다 — prj3#Issue1261)
  aoa-mq-decide.py decide <prjN#ReqM> --result <text> [--status done|rejected] [--keep-mq] [--by X] [--json]
      Req ✅|🚫 → fbotreq 회신 → mq close(confirmed|dismissed) → decision.made 발행. 재호출은 멱등(열려 있는 mq 만 닫는다).
      --keep-mq: mq 를 열어 둔다 — 순서가 «결정 기록 → launch → 몸체 종료 때 mq close» 인 실행 건용(launch 는 종결 항목을 거부한다)
  aoa-mq-decide.py moot <prjN#ReqM> --because <토픽:key> [--json]
      원천 소멸(aoa-topic 이 부른다) — decision.moot 발행 → Req 🚫 반려(moot) → fbotreq 반려 → mq dismissed

환경(테스트 격리): AOA_MQ_DIR · AOA_MQ_PROJECTS_DIR · AOA_TOPIC_LEDGER · AOA_TOPIC_FBOT_INBOX · AOA_DECIDE_ISSUE_TX · AOA_DECIDE_PROGRESS
exit: 0 성공 · 2 인자·형식 · 3 장부·대상 없음 · 5 일부 단계 실패
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ANCHOR_RE = re.compile(r"^prj([0-9A-Za-z]+)#Req(\d+)$")
OPEN_SECTIONS = ("접수", "처리중", "보류")


class Fail(Exception):
    def __init__(self, rc, msg):
        super().__init__(msg)
        self.rc, self.msg = rc, msg


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_TOPIC = None


def topic_mod():
    global _TOPIC
    if _TOPIC is None:
        _TOPIC = _load("aoa_topic_for_decide", HERE / "aoa-topic.py")
    return _TOPIC


def issue_tx_path() -> str:
    return os.environ.get("AOA_DECIDE_ISSUE_TX") or str(topic_mod().resolve("sh/issue-tx.py"))


def norm_prj(p) -> str:
    p = str(p or "").strip()
    return p[3:] if p.startswith("prj") else p


def req_file(prj: str) -> Path:
    d = topic_mod().projects().get(norm_prj(prj))
    if d is None:
        raise Fail(3, f"등록되지 않은 prj: {prj}")
    return d / "Request.md"


def today() -> str:
    return time.strftime("%Y-%m-%d")


def run(argv, env=None, timeout=120):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)


# ── Request.md 블록 편집 — issue-tx 의 락·파서를 그대로 쓴다 ─────────────────────

def _tx():
    return _load("issue_tx_for_decide", issue_tx_path())


def read_block(path: Path, num: int):
    """(섹션 헤더 | None, 블록 줄 목록) — 블록이 없으면 (None, None)."""
    tx = _tx()
    tx.set_ledger(str(path))
    lines = tx.read_lines(str(path))
    bs = tx.blocks(lines)
    if num not in bs:
        return None, None
    s, e = bs[num]
    sec = None
    for title, hs, _he in tx.sections(lines):
        if hs < s:
            sec = title
    return sec, [ln.rstrip("\n") for ln in lines[s:e]]


def edit_block(path: Path, num: int, fn) -> None:
    """블록 한 개를 락 안에서 고친다. fn(줄목록) → 새 줄목록(개행 없음)."""
    tx = _tx()
    tx.set_ledger(str(path))
    lock = tx.acquire(str(path))
    try:
        lines = tx.read_lines(str(path))
        bs = tx.blocks(lines)
        if num not in bs:
            raise Fail(3, f"Req{num} 블록 없음: {path}")
        s, e = bs[num]
        body = [ln.rstrip("\n") for ln in lines[s:e]]
        trail = []
        while body and body[-1].strip() == "":       # 블록 끝 빈 줄은 보존
            trail.append(body.pop())
        new = fn(body)
        lines[s:e] = [ln + "\n" for ln in new + trail[::-1]]
        tmp = str(path) + ".decide.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(lines))
        os.replace(tmp, str(path))
    finally:
        tx.release(lock)


def field(block, name):
    for ln in block or []:
        m = re.match(r"^\*\s*" + re.escape(name) + r":\s*(.*)$", ln)
        if m:
            return m.group(1).strip()
    return None


def field_all(block, name):
    return [m.group(1).strip() for ln in block or [] for m in [re.match(r"^\*\s*" + re.escape(name) + r":\s*(.*)$", ln)] if m]


def stored_status(block, section):
    """종결된 Req 의 저장 상태 — 헤더 표지가 정본(없으면 섹션). 'done'|'rejected'|None(열림)."""
    head = (block[0] if block else "")
    if head.rstrip().endswith("✅"):
        return "done"
    if head.rstrip().endswith("🚫"):
        return "rejected"
    if section and "완료" in section:
        return "done"
    if section and "반려" in section:
        return "rejected"
    return None


def is_open(section) -> bool:
    return bool(section) and any(k in section for k in OPEN_SECTIONS)


def move(path: Path, num: int, to: str, env=None, quiet=False):
    """Req 이동. quiet 면 수명 이벤트(req.closed|rejected)를 내지 않는다 — bind 가 mq 를 decide 보다 먼저 dismissed 로 닫는 경쟁을 막는다(호출자가 mq close 뒤에 직접 발행)."""
    if quiet:
        env = dict(env if env is not None else os.environ, ISSUE_TX_NO_LIFECYCLE="1")
    rc, out, err = run([sys.executable, issue_tx_path(), "--file", str(path), "move", f"Req{num}", "--to", to], env=env)
    if rc != 0:
        raise Fail(5, f"Req{num} → {to} 이동 실패(rc {rc}): {(err or out).strip()[-200:]}")


# ── 부수 단계 ─────────────────────────────────────────────────────────────

def reply_fbotreq(fbotreq, status, body, anchor="", mqs=()) -> str | None:
    """인박스 요청 회신. 실패는 경고 문자열로 돌려준다(Req 가 정본이라 결정 자체를 되돌리지 않는다).
    `anchor` 가 있으면 사람 결정 표지(`--decision-anchor`·`--decision-mq`)를 단다 — 상신 팀장의 brief 가 적용 표지 전까지 반복 표시한다(prj3#Issue1404)."""
    if not fbotreq or not fbotreq.startswith("fbotreq-"):
        return None
    tm = topic_mod()
    rx = tm.scrub_re()
    env = {k: v for k, v in os.environ.items() if not rx.match(k)}     # 봇 신원 제거 — 요청 소유자 명의로 닫는다
    argv = tm.argv_for(tm.tool("AOA_TOPIC_FBOT_INBOX", "hooks/fbot-inbox.py"),
                       "reply", "--id", fbotreq, "--status", status, "--body", body[:400], "--no-spawn")
    if anchor:
        argv += ["--decision-anchor", anchor]
        if mqs:
            argv += ["--decision-mq", ",".join(mqs)]
    rc, out, err = run(argv, env=env, timeout=120)
    if rc != 0:
        return f"fbotreq {fbotreq} 회신 실패(rc {rc}): {(err or out).strip()[-160:]}"
    return None


# ── 회신 body·단어만 결과 경고 (prj3#Issue1404) ──────────────────────────────

REPLY_BODY_MAX = 400          # reply_fbotreq 의 body 상한 — 머리(anchor)·꼬리(mq·질문)를 먼저 잡고 결과가 남은 몫을 쓴다
BARE_WORD_RE = re.compile(r"^(승인|확인|동의|수락|진행|반려|거부|거절|ok|okay|yes|no|done|approve[d]?|reject(ed)?|go|lgtm)[\s.!]*$", re.I)
# 선택지형 질문 — 어느 하나를 고르거나 항목별로 답해야 하는 문구. 예/아니오 질문에 «승인» 은 정상이라 여기 안 걸린다
CHOICE_RE = re.compile(r"택일|[ABC]\s*/\s*[ABC]\b|[ABC]안|\b[1-3]\s*[/)]\s*[2-4]|[①②③④⑤]|\bvs\b|둘 중|셋 중|중 하나|어느|옵션|\d\s*항목|항목\s*\d|범위|골라|선택", re.I)


def ask_gist(block) -> str:
    """결정 Req 의 «무엇을 묻는가» — `* 결정:`(없으면 `* 요청:`)에서 H 분류 꼬리표를 뗀 한 줄."""
    raw = field(block, "결정") or field(block, "요청") or ""
    return " ".join(re.sub(r"^\[H:[^\]]*\]\s*", "", raw).split())


def choice_bare_note(ask: str, result: str) -> str | None:
    """선택지형 질문(`ask`)에 단어 하나(승인·done …)만 결과로 왔으면 경고 문구, 아니면 None — 차단하지 않는다.
    실측 2026-12-05: hub 폼 «승인» 6건 중 4건이 택일·범위 질문이라 팀장이 무엇을 할지 몰라 사람에게 다시 물어야 했다."""
    if ask and CHOICE_RE.search(ask) and BARE_WORD_RE.match((result or "").strip()):
        return (f"선택지형 질문('{ask[:60]}')에 단어 하나('{result.strip()}')만 결과로 왔다 — 팀장이 무엇을 택했는지 알 수 없다. "
                "택한 선택지를 적어 재기록(`--result`)하거나 사람에게 구체화를 되묻는다(차단 아님)")
    return None


def reply_body(anchor, status, result, mqs, ask) -> str:
    """fbotreq 회신 body — «승인» 한 단어 대신 anchor·mq id·결정 대상 요지를 함께 싣는다(≤400자).
    `[사람 결정 <Req>] 승인|반려: <결과> | mq <id,…> | 질문: <요지>` — 결과가 길면 결과를 줄인다(머리·꼬리 보존)."""
    head = f"[사람 결정 {anchor}] {'승인' if status == 'done' else '반려'}: "
    tail = (f" | mq {','.join(mqs)}" if mqs else "") + (f" | 질문: {ask[:110]}" if ask else "")
    room = max(40, REPLY_BODY_MAX - len(head) - len(tail))
    res = " ".join((result or "").split())
    if len(res) > room:
        res = res[:room - 1] + "…"
    return (head + res + tail)[:REPLY_BODY_MAX]


def open_mq_items(anchor):
    qdir = Path(os.environ.get("AOA_MQ_DIR") or (Path.home() / ".claude" / "data" / "aoa" / "mq")) / "queue"
    out = []
    if not qdir.is_dir():
        return out
    for f in sorted(qdir.glob("*.json")):
        try:
            it = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(it, dict) and it.get("anchor") == anchor:
            out.append(it.get("id") or f.stem)
    return out


def close_mq(anchor, status, by, note) -> list:
    prog = os.environ.get("AOA_DECIDE_PROGRESS") or str(HERE / "aoa-mq-progress.sh")
    done = []
    for mid in open_mq_items(anchor):
        rc, out, err = run(["bash", prog, "close", mid, "--status", status, "--by", by, "--note", note[:300]])
        done.append({"id": mid, "ok": rc == 0, "detail": (err or out).strip()[-120:]})
    return done


def publish(topic, anchor, prj, message, chain=""):
    argv = [sys.executable, str(HERE / "aoa-topic.py"), "publish", topic, "--key", anchor, "--once", "--source", "aoa-mq-decide",
            "--message", message[:300]]
    if prj:
        argv += ["--prj", f"prj{prj}"]
    if chain:
        argv += ["--chain", chain]
    rc, out, err = run(argv)
    return rc, (err or out).strip()[-200:]


def publish_lifecycle(prj, num, status):
    """Req 종결 수명 이벤트 — mq close 뒤에 낸다(그 전에 내면 bind 가 mq 를 dismissed 로 먼저 닫는다). --once 라 멱등."""
    topic = "req.closed" if status == "done" else "req.rejected"
    argv = [sys.executable, str(HERE / "aoa-topic.py"), "publish", topic, "--prj", f"prj{prj}", "--issue", f"Req{num}", "--key", "@auto",
            "--once", "--source", "aoa-mq-decide", "--message", f"prj{prj}#Req{num} 결정 종결({status})"]
    rc, out, err = run(argv)
    return rc, (err or out).strip()[-200:]


def actor() -> str:
    who = os.environ.get("FBOT_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "human"
    return f"decide:{who}"


def emit(args, obj):
    if getattr(args, "json", False):
        print(json.dumps(obj, ensure_ascii=False))
    else:
        print(" · ".join(f"{k}={v}" for k, v in obj.items() if v not in (None, [], "")))


# ── 명령 ─────────────────────────────────────────────────────────────────

def cmd_open(a):
    prj = norm_prj(a.prj)
    f = req_file(prj)
    fallback = False
    if not f.is_file():
        fallback = True
        f = req_file("3")
        if not f.is_file():
            raise Fail(3, f"결정 Req 를 둘 장부가 없다 — prj{prj}·prj3 모두 Request.md 가 없다. 새 Request.md 는 만들지 않는다(생성은 사용자 허락, prj3#Issue1261)")
    target = (a.target or "").strip()
    if target and not re.fullmatch(r"prj[0-9A-Za-z]+#(Issue\d+(_\d+)?|Req\d+)", target):
        raise Fail(2, f"--target 형식 오류: '{target}' (prj<N>#Issue<M> · prj<N>#Req<M>)")
    title = " ".join((a.title or "").split())[:80]
    if not title:
        raise Fail(2, "--title 이 비었다")
    rc, out, err = run([sys.executable, issue_tx_path(), "--file", str(f), "alloc", "--title", f"[결정] {title}",
                        "--source", a.fbotreq or "aoa-mq-decide"])
    nums = re.findall(r"\b(\d+)\b", (out or "").strip().splitlines()[-1] if (out or "").strip() else "")
    if rc != 0 or not nums:
        raise Fail(5, f"Req 발급 실패(rc {rc}): {(err or out).strip()[-200:]}")
    num = int(nums[-1])
    cat = (a.category or "").strip()
    extra = []
    if target:
        extra.append(f"* 대상: {target}")
    if a.fbotreq:
        extra.append(f"* fbotreq: {a.fbotreq}")
    extra.append(f"* 결정: {'[H:' + cat + '] ' if cat else ''}{' '.join((a.ask or '').split())[:300]}")
    extra.append(f"* 닫는 법: `python3 ~/.claude/mcp/aoa-mq/aoa-mq-decide.py decide prj{{owner}}#Req{num} --result <결정> [--status done|rejected]`")

    owner = None
    for n, d in topic_mod().projects().items():
        if d / "Request.md" == f:
            owner = n
            break
    if owner is None:
        raise Fail(5, f"장부 소유 prj 를 찾지 못했다: {f}")
    extra[-1] = extra[-1].replace("{owner}", owner)

    def fn(body):
        out_lines = []
        replaced = False
        for ln in body:
            if not replaced and re.match(r"^\*\s*요청:", ln):
                out_lines.append(f"* 요청: {' '.join((a.ask or title).split())[:300]}")
                out_lines.extend(extra)
                replaced = True
            else:
                out_lines.append(ln)
        if not replaced:
            out_lines.extend(extra)
        return out_lines
    edit_block(f, num, fn)
    anchor = f"prj{owner}#Req{num}"
    emit(a, {"anchor": anchor, "file": str(f), "fallback": fallback, "target": target})
    return 0


def claim_req(f, num, status, result, how):
    """열림→종결 전이를 장부 락 안에서 한 번만 획득한다 — 헤더 표지+결과 줄을 같은 락에서 쓴다.
    반환 True=이 호출이 전이를 얻음 · False=이미 누가 얻었다(동시 decide·moot 포함). 섹션 이동은 호출자가 이어서 한다."""
    done = status == "done"
    tx = _tx()
    tx.set_ledger(str(f))
    lock = tx.acquire(str(f))
    try:
        lines = tx.read_lines(str(f))
        bs = tx.blocks(lines)
        if num not in bs:
            raise Fail(3, f"Req{num} 블록 없음: {f}")
        s_, e_ = bs[num]
        sec = None
        for title, hs, _he in tx.sections(lines):
            if hs < s_:
                sec = title
        body = [ln.rstrip("\n") for ln in lines[s_:e_]]
        if stored_status(body, sec) is not None or not is_open(sec):
            return False
        trail = []
        while body and body[-1].strip() == "":
            trail.append(body.pop())
        if body:
            body[0] = body[0].rstrip() + (f" (완료: {today()}, commit: 없음 — {how}) ✅" if done else f" (반려: {today()}, {how}) 🚫")
        body.append(f"* 결과 ({today()}, {how}): {' '.join(result.split())[:600]}")
        lines[s_:e_] = [ln + "\n" for ln in body + trail[::-1]]
        tmp = str(f) + ".decide.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(lines))
        os.replace(tmp, str(f))
        return True
    finally:
        tx.release(lock)


def finish_move(f, num, status):
    """표지가 붙었는데 아직 열림 섹션에 있으면 종결 섹션으로 옮긴다(재호출 복구 겸용). 동시 호출이 먼저 옮겼으면 조용히 통과."""
    sec, _ = read_block(f, num)
    if not is_open(sec):
        return
    try:
        move(f, num, "✅ 완료" if status == "done" else "🚫 반려", quiet=True)
    except Fail:
        sec2, _ = read_block(f, num)
        if is_open(sec2):
            raise


def mark_step(f, num, name, on=True) -> bool:
    """단계 표지 `* <name>: <날짜>` 를 락 안에서 켠다(on) 또는 지운다. 켤 때 이미 있으면 False — 단계의 단일 소유권."""
    got = {"v": False}

    def fn(body):
        has = field(body, name) is not None
        if on:
            if has:
                return body
            got["v"] = True
            return list(body) + [f"* {name}: {today()}"]
        return [ln for ln in body if not re.match(r"^\*\s*" + re.escape(name) + r":", ln)]
    edit_block(f, num, fn)
    return got["v"]


def cmd_decide(a):
    m = ANCHOR_RE.match(a.anchor)
    if not m:
        raise Fail(2, f"anchor 형식 오류: '{a.anchor}' (prj<N>#Req<M>)")
    prj, num = m.group(1), int(m.group(2))
    f = req_file(prj)
    if not f.is_file():
        raise Fail(3, f"장부 없음: {f}")
    sec, block = read_block(f, num)
    if block is None:
        raise Fail(3, f"{a.anchor} 블록이 {f} 에 없다")
    warns, steps, notes = [], [], []
    ask = ask_gist(block)
    bare = choice_bare_note(ask, a.result)
    if bare:                                                                     # prj3#Issue1404 — 경고(차단 없음) + 결과 줄 표지. 재호출도 같은 결과가 되도록 매번 같은 규칙으로 붙인다
        notes.append(bare)
        a.result = f"{a.result} (⚠ 선택지 미특정 — 단어만 기록됨)"
    prev = stored_status(block, sec)
    if prev and a.status and a.status != prev:
        raise Fail(2, f"{a.anchor} 는 이미 {'완료' if prev == 'done' else '반려'}로 종결됐다 — 다른 상태({a.status})로 다시 결정할 수 없다")
    status = prev or a.status or "done"
    first = False
    if prev is None:
        first = claim_req(f, num, status, a.result, "사람 결정")                 # ① 결정 기록 — 락 안 원자 전이
        if first:
            steps.append("req")
        else:                                                                    # 동시 호출이 먼저 얻었다 — 그 호출의 상태를 따른다
            sec, block = read_block(f, num)
            status = stored_status(block, sec) or status
    finish_move(f, num, status)                                                  # 표지 뒤 이동 실패의 재호출 복구
    sec, block = read_block(f, num)
    mooted = ", moot)" in (block[0] if block else "")
    fbotreqs = [x for x in field_all(block, "fbotreq") if x.startswith("fbotreq-")]
    if not a.no_reply and not mooted and fbotreqs and mark_step(f, num, "회신완료"):  # ② fbotreq 회신 — 표지를 먼저 잡아 한 호출만, 실패하면 풀어 재호출이 재시도
        mqs = open_mq_items(a.anchor)                                            # 회신은 mq close(③) 앞이라 아직 queue 에 있다
        rbody = reply_body(a.anchor, status, a.result, mqs, ask)
        fails = [w for w in (reply_fbotreq(x, status, rbody, anchor=a.anchor, mqs=mqs) for x in fbotreqs) if w]
        warns += fails
        if fails:
            mark_step(f, num, "회신완료", on=False)
        else:
            steps.append("reply")
    closed = []
    if not a.keep_mq:                                                            # ③ mq close — 마지막(launch 가 종결 항목을 거부한다)
        closed = close_mq(a.anchor, "confirmed" if status == "done" else "dismissed", a.by or actor(), f"decide {status}: {a.result}")
        bad = [c for c in closed if not c["ok"]]
        warns += [f"mq {c['id']} close 실패: {c['detail']}" for c in bad]
        if not bad:                                                              # Req 종결 수명 이벤트는 mq 가 모두 닫힌 뒤에만(실패 시 bind 가 dismissed 로 덮는다)
            rc, detail = publish_lifecycle(prj, num, status)
            if rc not in (0, 6):
                warns.append(f"수명 이벤트 발행 실패(rc {rc}): {detail}")
    pub = None
    if not a.no_reply and not mooted:                                            # ④ 사건 기록 — --once 라 멱등, 실패한 발행은 재호출에서 재시도
        rc, detail = publish("decision.made", a.anchor, prj, f"{a.anchor} 결정({status}): {a.result}")
        pub = rc in (0, 6)
        if rc not in (0, 6):
            warns.append(f"decision.made 발행 실패(rc {rc}): {detail}")
    for w in warns + notes:
        print(f"⚠️ aoa-mq-decide: {w}", file=sys.stderr)
    emit(a, {"anchor": a.anchor, "status": status, "transitioned": first, "steps": steps, "mq_closed": [c["id"] for c in closed if c["ok"]],
             "published": pub, "warnings": warns, "notes": notes})
    return 5 if warns else 0


def cmd_link(a):
    """같은 결정에 다른 인박스 요청(--same-mq)을 잇는다 — decide·moot 가 모든 `* fbotreq:` 에 회신한다. 이미 종결이면 거부."""
    m = ANCHOR_RE.match(a.anchor)
    if not m:
        raise Fail(2, f"anchor 형식 오류: '{a.anchor}'")
    prj, num = m.group(1), int(m.group(2))
    f = req_file(prj)
    sec, block = read_block(f, num) if f.is_file() else (None, None)
    if block is None:
        raise Fail(3, f"{a.anchor} 블록이 없다")
    if not is_open(sec):
        raise Fail(3, f"{a.anchor} 는 이미 종결됐다 — 새 결정으로 상신한다")

    def fn(body):
        if a.fbotreq in field_all(body, "fbotreq"):
            return body
        new, put = [], False
        for ln in body:
            new.append(ln)
            if not put and re.match(r"^\*\s*fbotreq:", ln):
                new.append(f"* fbotreq: {a.fbotreq}")
                put = True
        return new if put else new + [f"* fbotreq: {a.fbotreq}"]
    edit_block(f, num, fn)
    emit(a, {"anchor": a.anchor, "linked": a.fbotreq})
    return 0


def cmd_moot(a):
    m = ANCHOR_RE.match(a.anchor)
    if not m:
        raise Fail(2, f"anchor 형식 오류: '{a.anchor}' (prj<N>#Req<M>)")
    prj, num = m.group(1), int(m.group(2))
    f = req_file(prj)
    sec, block = read_block(f, num) if f.is_file() else (None, None)
    if block is None:
        raise Fail(3, f"{a.anchor} 블록이 없다")
    if not is_open(sec):
        # 재호출 복구(Issue1332) — moot 로 종결됐는데 mq close 가 실패해 항목이 열려 있으면 close 만 다시 한다(cmd_decide 의 복구와 대칭).
        # moot 표지(헤더 ", moot)") 가 있을 때만 — 사람이 결정(decide)한 Req 의 mq 는 건드리지 않는다. 사건 발행·fbotreq 회신은 이미 끝났으니 반복하지 않는다.
        if ", moot)" in (block[0] if block else "") and open_mq_items(a.anchor):
            closed = close_mq(a.anchor, "dismissed", "auto:moot", f"auto:moot — {a.because} (재호출 복구)")
            warns = [f"mq {c['id']} close 실패: {c['detail']}" for c in closed if not c["ok"]]
            for w in warns:
                print(f"⚠️ aoa-mq-decide: {w}", file=sys.stderr)
            emit(a, {"anchor": a.anchor, "recovered": True, "mq_closed": [c["id"] for c in closed if c["ok"]], "warnings": warns})
            return 5 if warns else 0
        emit(a, {"anchor": a.anchor, "skipped": "이미 결정됨", "section": sec})
        return 0
    chain = os.environ.get("AOA_TOPIC_CHAIN", "")
    rc, detail = publish("decision.moot", a.anchor, prj, f"{a.anchor} 원천 소멸(moot): {a.because}", chain=chain)
    if rc != 0:
        raise Fail(5, f"decision.moot 발행 실패(rc {rc}) — 고리 차단 등: {detail}")
    why = f"moot — 원천 {a.because} 소멸로 결정이 무의미해졌다"
    if not claim_req(f, num, "rejected", why, "moot"):                           # 락 안 원자 전이 — 동시 decide 가 먼저 얻었으면 건드리지 않는다
        emit(a, {"anchor": a.anchor, "skipped": "이미 결정됨(동시 전이)"})
        return 0
    nxt = ",".join(x for x in (chain, "decision.moot") if x)
    move(f, num, "🚫 반려", env=dict(os.environ, AOA_TOPIC_CHAIN=nxt))
    warns = []
    for fr in [x for x in field_all(block, "fbotreq") if x.startswith("fbotreq-")]:
        w = reply_fbotreq(fr, "rejected", why)
        if w:
            warns.append(w)
    closed = close_mq(a.anchor, "dismissed", "auto:moot", f"auto:moot — {a.because}")
    warns += [f"mq {c['id']} close 실패: {c['detail']}" for c in closed if not c["ok"]]
    for w in warns:
        print(f"⚠️ aoa-mq-decide: {w}", file=sys.stderr)
    emit(a, {"anchor": a.anchor, "mooted": True, "mq_closed": [c["id"] for c in closed if c["ok"]], "warnings": warns})
    return 5 if any("close 실패" in w for w in warns) else 0


def build_parser():
    p = argparse.ArgumentParser(prog="aoa-mq-decide.py", description="사람 결정 = Req (prj3#Issue1322_3)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("open", help="결정 Req 발급")
    s.add_argument("--prj", required=True)
    s.add_argument("--fbotreq", default="")
    s.add_argument("--title", required=True)
    s.add_argument("--ask", default="")
    s.add_argument("--category", default="")
    s.add_argument("--target", default="")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_open)
    s = sub.add_parser("decide", help="결정 기록 — Req ✅|🚫 · fbotreq 회신 · mq close · decision.made")
    s.add_argument("anchor")
    s.add_argument("--result", required=True)
    s.add_argument("--status", choices=("done", "rejected"), default=None)
    s.add_argument("--keep-mq", action="store_true")
    s.add_argument("--no-reply", action="store_true", help="fbotreq 회신을 건너뛴다(상신 실패 철회용 — 요청은 아직 응답 전이다)")
    s.add_argument("--by", default="")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_decide)
    s = sub.add_parser("link", help="같은 결정에 다른 인박스 요청을 잇는다(--same-mq)")
    s.add_argument("anchor")
    s.add_argument("--fbotreq", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_link)
    s = sub.add_parser("moot", help="원천 소멸 — Req 🚫(moot) · mq dismissed (aoa-topic 이 부른다)")
    s.add_argument("anchor")
    s.add_argument("--because", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_moot)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except Fail as e:
        print(f"❌ aoa-mq-decide: {e.msg}", file=sys.stderr)
        return e.rc
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 — traceback 대신 1줄 + rc 5
        print(f"❌ aoa-mq-decide: 내부 오류 {type(e).__name__}: {e}", file=sys.stderr)
        return 5


if __name__ == "__main__":
    sys.exit(main())
