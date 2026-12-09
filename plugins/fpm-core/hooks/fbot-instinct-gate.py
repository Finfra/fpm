#!/usr/bin/env python3
"""fbot-instinct-gate.py — instinct 승격 초안의 결정 티어(opus) 경로 (prj3#Issue853)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
   설계 SSOT: ~/.claude/_doc_arch/homunculus-registry.md «학습 3단 모델 티어» · «산출 방식 — .md.draft»

왜 — 학습 3단 티어(Issue850: 관찰 haiku · 정리 sonnet · 결정 opus)의 «결정» 이 매뉴얼 축(총괄 apply/reject)에만
배선돼 있었다. instinct 축은 promote-instinct.py 가 `commands/*.md.draft` 를 내놓은 뒤 사람이 `mv` 하는 것이 전부라
초안이 쌓이기만 했다(Issue398 — «confidence 는 커맨드 적합성을 재지 않는다» 가 사람 판정의 근거). 그 판정을
총괄(opus)이 **먼저** 하고 사람에게는 권고만 간다.

    propose    tick(주 1회) — promote-instinct 실행 → 초안이 있으면 총괄 인박스에 **묶음 1건**(kind=instinct-promote).
               초안 0 이면 no-op. 미처리 요청이 있으면 재발신하지 않는다(주간 재등록 소음 — fbot-manual-review propose 선례)
    reject     총괄 본인(FBOT_ID == --by · 상비 총괄)만. `.promote-rejected` 에 id+사유(사람이 지우던 자리 — 삭제만으로는 의사가
               남지 않는다, promote-instinct.py docstring) + 초안 삭제 + C 결정 레코드(fbot_event type=decision ref=instinct:<id>)
    recommend  총괄 본인만. mq `[컨펌] [H:방침]` **묶음 1건**(활성화 명령 포함) + 인박스 요청 종결 + C 결정 레코드

🔴 봇이 `mv` 해 `commands/*.md` 를 만드는 경로는 **코드에 없다** — 활성화는 글로벌 SCAR 변경(이슈 등록 절차)이라 사람이 한다.
   결정 권한표(decision-authority.md): 총괄은 C(권고·반려)까지, 활성화는 H(방침). 매뉴얼 축의 write_canonical 승인 레코드 원칙과 대칭.
신원·결정자 판정은 fbot-manual-review.py 의 단일 지점을 **빌려 쓴다**(chief_bot · _ident) — 복제하지 않는다.
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

# prj3#Issue1196 — 안내 문구 속 hooks 경로 해석 단일 지점(lib/hooks-dir.py). `~/.claude/hooks` 하드코딩은 플러그인 전용 설치에서 깨진다
import importlib.util as _ilh
_hdsp = _ilh.spec_from_file_location("hooks_dir", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", "hooks-dir.py"))
_hdmod = _ilh.module_from_spec(_hdsp)
_hdsp.loader.exec_module(_hdmod)
HOOKS_GUIDE = _hdmod.guide_dir()

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
COMMANDS_DIR = os.environ.get("FBOT_COMMANDS_DIR") or os.path.join(HOME, ".claude", "commands")
MEMORY_DIR = os.environ.get("FBOT_INSTINCT_MEMORY_DIR") or os.path.join(HOME, ".claude", "projects", "-Users-nowage--claude", "memory")
REJECTED_FILE = os.path.join(COMMANDS_DIR, ".promote-rejected")
PROMOTE_PY = os.path.normpath(os.path.join(HERE, "..", "skills", "continuous-learning-v2", "scripts", "promote-instinct.py"))
DRAFT_SUFFIX = ".md.draft"
REQ_KIND = "instinct-promote"
CONFIRM_MARK = "instinct 승격 권고"   # mq `[컨펌]` 본문 매칭 토큰 — 중복 상신 차단


def _rv():
    """fbot-manual-review.py — 결정자·신원 판정 단일 지점(chief_bot · _ident · connect · REGISTRY_DB · MQ_ENQUEUE · INBOX_PY)."""
    spec = importlib.util.spec_from_file_location("_fbot_manual_review_for_instinct", os.path.join(HERE, "fbot-manual-review.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RV = _rv()
FbotError = RV.FbotError
die = RV.die


def _draft(iid):
    return os.path.join(COMMANDS_DIR, iid + DRAFT_SUFFIX)


def list_drafts():
    return sorted(os.path.basename(p)[:-len(DRAFT_SUFFIX)] for p in glob.glob(os.path.join(COMMANDS_DIR, "*" + DRAFT_SUFFIX)))


def draft_hints(ids):
    """초안별 «Jev 판정(참고)» 줄 모음(prj3#Issue863_12) — promote-instinct 가 초안 주석에 남긴 줄을 그대로 옮긴다. 없으면 ""."""
    out = []
    for iid in ids:
        try:
            for line in open(os.path.join(COMMANDS_DIR, iid + DRAFT_SUFFIX), encoding="utf-8"):
                if "Jev 판정" in line:
                    out.append("%s — %s" % (iid, line.split(":", 1)[-1].strip()))
                    break
        except OSError:
            continue
    return ("\n참고 Jev 판정(shadow — 결정은 총괄): " + " / ".join(out)) if out else ""


def run_promote():
    p = subprocess.run([sys.executable, PROMOTE_PY, "--memory-dir", MEMORY_DIR, "--out-dir", COMMANDS_DIR],
                       capture_output=True, text=True)
    if p.returncode != 0:
        die("promote-instinct 실패 rc=%d: %s" % (p.returncode, (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def pending_request(owner=None):
    """총괄 인박스의 미처리(open·result NULL) instinct-promote 요청 id. 없으면 None."""
    c = RV.connect(RV.REGISTRY_DB)
    try:
        row = c.execute("SELECT id FROM job WHERE kind='fbot_request' AND status='open' AND result IS NULL"
                        " AND json_extract(payload,'$.kind')=?" + (" AND owner=?" if owner else "")
                        + " ORDER BY created_at LIMIT 1", ((REQ_KIND,) + ((owner,) if owner else ()))).fetchone()
    finally:
        c.close()
    return row[0] if row else None


def send_request(to, text):
    """인박스 적재 — fbot-inbox 경유(직접 INSERT 금지). 시스템 발신(tick)이라 from 은 비운다."""
    p = subprocess.run([sys.executable, RV.INBOX_PY, "send", "--to", to, "--kind", REQ_KIND,
                        "--from-bot", "", "--from-session", "", "--body", text], capture_output=True, text=True)
    if p.returncode != 0:
        die("인박스 적재 실패(to=%s): %s" % (to, (p.stderr or p.stdout).strip()[-300:]))
    try:
        return json.loads(p.stdout or "{}").get("id") or "?"
    except ValueError:
        return (p.stdout or "").strip()[-80:]


def close_request(rid, verdict, by):
    p = subprocess.run([sys.executable, RV.INBOX_PY, "reply", "--id", rid, "--status", "done", "--by", by,
                        "--body", verdict[:200]], capture_output=True, text=True)
    if p.returncode != 0:
        print("⚠️ 요청 %s 종결 실패: %s" % (rid, (p.stderr or p.stdout).strip()[-200:]), file=sys.stderr)


def mq_confirm(message, bot, title, ask, options):
    """mq `[컨펌] [H:방침]` — helper 호출만(큐 직접 Write 금지). fbot-manual-review._mq_confirm 과 같은 귀속 규약.
    title(≤64)·ask(≤140)·options 는 결정 카드 구조 필드 — policy confirm_struct: require 면 helper 가 없으면 거부한다
    (prj3#Issue1267 — 상신 경로 전수 정비)."""
    cmd = [RV.MQ_ENQUEUE, "--message", message, "--due", "+0d",
           "--title", title, "--ask", ask, "--options", json.dumps(options, ensure_ascii=False),
           "--no-anchor", "instinct 승격 방침 — 원천 이슈·Req 없음(초안 파일이 주인)",   # prj3#Issue1322_3 — confirm_struct=require 의 anchor 필수화
           "--source", "%s@%s" % (bot, os.path.basename(os.getcwd()) or "fbot"), "--from-bot", bot]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        die("mq [컨펌] 등록 실패%s: %s" % (" — H 등급 게이트 거부" if p.returncode == 5 else "",
                                         (p.stderr or p.stdout).strip()[-300:]))
    m = re.search(r"enqueued:\s*(\S+?\.json)", p.stdout or "")
    return os.path.splitext(os.path.basename(m.group(1)))[0] if m else (p.stdout or "").strip()[-80:]


def pending_confirm(ids):
    """같은 초안 묶음의 `[컨펌]` 이 큐(미종결)에 이미 있으면 그 id."""
    q = os.path.join(RV.MQ_DIR, "queue")
    if not os.path.isdir(q):
        return None
    for f in sorted(glob.glob(os.path.join(q, "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        msg = d.get("message") or ""
        if CONFIRM_MARK in msg and all(i in msg for i in ids):
            return d.get("id") or os.path.basename(f)
    return None


def verify_chief(by, verb):
    """결정자 자격 — ① 호출 세션 = 본인(FBOT_ID) ② 상비 총괄. 둘 다 fbot-manual-review 의 판정을 빌린다."""
    err = RV._ident().impersonation_error(by, verb)
    if err:
        die(err + ". instinct 승격 결정은 총괄 몸체에서만 — 사람은 초안을 직접 본다(mv/삭제)")
    if RV.chief_bot() != by:
        die("instinct 승격 %s 은 상비 총괄만 — %s 은 자격 없음(role·parent·재직 확인)" % (verb, by))


def record_decision(by, ids, verdict, reason):
    """C 등급 전결 기록 — fbot_event type=decision (fbot-state.py decide 와 같은 모양). ref=instinct:<ids>."""
    c = RV.connect(RV.REGISTRY_DB)
    now = int(time.time())
    eid = "fbotev-%d-%s" % (now, os.urandom(4).hex())
    try:
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT INTO job(id, store, kind, status, payload, result, attempts, owner, "
                  "lease_until, blocked_since, created_at) VALUES(?,?,?,?,?,NULL,0,?,NULL,NULL,?)",
                  (eid, "fbot", "fbot_event", "done",
                   json.dumps({"type": "decision",
                               "detail": ("[C] instinct 승격 %s → %s: %s" % (",".join(ids), verdict, reason))[:300],
                               "ref": "instinct:%s" % ",".join(ids)}, ensure_ascii=False), by, now))
        c.commit()
    finally:
        c.close()
    return eid


# ── 명령 ───────────────────────────────────────────────────────────────────────

def cmd_propose(args):
    if not args.no_run:
        run_promote()
    drafts = list_drafts()
    if not drafts:
        print("instinct 승격 초안 없음 — 요청하지 않는다(빈 요청 금지).")
        return 0
    chief = RV.chief_bot()
    already = pending_request(owner=chief)
    if already:
        print("스킵 — 총괄 인박스에 미처리 요청이 있다: %s (초안 %d건)" % (already, len(drafts)))
        return 0
    body = ("instinct 승격 초안 검토 요청(prj3#Issue853, 결정 티어): %s. 각 초안(%s/<id>%s)이 **절차**(X 할 때 Y 하라)인지 "
            "**사실 기록**인지, 기존 commands 와 중복인지, 위험이 있는지 판정한다. 반려는 "
            f"`python3 {HOOKS_GUIDE}/fbot-instinct-gate.py reject --id <id> --by <나> --reason \"…\"`(.promote-rejected 기록·초안 삭제), "
            "권고는 `… recommend --ids <id,…> --by <나>`(mq [컨펌] [H:방침] — 활성화는 사람). 봇은 mv 하지 않는다."
            % (", ".join(drafts), COMMANDS_DIR, DRAFT_SUFFIX)) + draft_hints(drafts)
    if args.dry_run:
        print("[dry-run] 총괄 인박스 ← %s" % body)
        return 0
    rid = send_request(chief, body)
    print("* 총괄 %s 인박스 ← %s (초안 %d건: %s)" % (chief, rid, len(drafts), ", ".join(drafts)))
    return 0


def cmd_reject(args):
    iid, by, reason = args.id.strip(), (args.by or "").strip(), (args.reason or "").strip()
    if not reason:
        die("--reason 필수 — 무엇을 왜 반려했는지가 폐기 목록의 전부다")
    verify_chief(by, "반려")
    d = _draft(iid)
    if not os.path.exists(d):
        die("초안 없음: %s" % d)
    stamp = datetime.now().strftime("%Y-%m-%d")
    with open(REJECTED_FILE, "a", encoding="utf-8") as f:
        f.write("%s   # %s — %s %s (Issue853 총괄 반려)\n" % (iid, reason.replace("\n", " ")[:160], by, stamp))
    os.remove(d)
    eid = record_decision(by, [iid], "반려", reason)
    if not list_drafts():
        rid = pending_request(owner=by)
        if rid:
            close_request(rid, "반려로 전건 처리: %s" % iid, by)
    print("✅ 반려 %s — .promote-rejected 기록 · 초안 삭제 · 결정 %s (memory 원본은 그대로)" % (iid, eid))
    return 0


def cmd_recommend(args):
    by = (args.by or "").strip()
    ids = [x.strip() for x in (args.ids or "").split(",") if x.strip()]
    if not ids:
        die("--ids 필수(쉼표 구분)")
    verify_chief(by, "권고")
    missing = [i for i in ids if not os.path.exists(_draft(i))]
    if missing:
        die("초안 없음: %s" % ", ".join(missing))
    dup = pending_confirm(ids)
    if dup:
        print("스킵 — 같은 묶음의 [컨펌] 이 큐에 있다: %s" % dup)
        return 0
    mv = " · ".join("mv ~/.claude/commands/%s%s ~/.claude/commands/%s.md" % (i, DRAFT_SUFFIX, i) for i in ids)
    message = ("[컨펌] [H:방침] %s — 총괄 %s 검토: 절차형·중복 없음·위험 없음으로 판정한 초안 %d건: %s. "
               "활성화는 사람(글로벌 SCAR 변경 — 이슈 등록 후): %s. 반려하려면 `fbot-instinct-gate.py reject --id <id> --reason …` "
               "또는 초안 삭제 + .promote-rejected 기록. (prj3#Issue853)" % (CONFIRM_MARK, by, len(ids), ", ".join(ids), mv))
    title = ("instinct 승격 권고 — 초안 %s" % ", ".join(ids))[:64]          # ≤64 (helper 가 1~64 검사)
    ask = ("instinct 승격 초안 %d건의 활성화(글로벌 SCAR 변경)를 사람이 승인할까?" % len(ids))[:140]
    mid = mq_confirm(message, by, title=title, ask=ask,
                     options=[{"label": "승인(활성화는 사람이 mv)", "recommended": True}, {"label": "반려(reject)"}])
    eid = record_decision(by, ids, "권고", "mq %s" % mid)
    rid = pending_request(owner=by)
    if rid:
        close_request(rid, "권고 상신 mq %s: %s" % (mid, ",".join(ids)), by)
    print("✅ 권고 %s → mq %s · 결정 %s · 초안은 남는다(활성화는 사람)" % (", ".join(ids), mid, eid))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="instinct 승격 초안 결정 티어 — 총괄(opus) 검토 (prj3#Issue853)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose", help="promote-instinct 실행 → 초안 묶음을 총괄 인박스로 (tick 주 1회)")
    p.add_argument("--dry-run", action="store_true"); p.add_argument("--no-run", action="store_true", help="promote-instinct 실행 생략")
    p.set_defaults(fn=cmd_propose)
    p = sub.add_parser("reject", help="총괄 반려 — .promote-rejected 기록 + 초안 삭제 (C)")
    p.add_argument("--id", required=True); p.add_argument("--by", required=True); p.add_argument("--reason", default="")
    p.set_defaults(fn=cmd_reject)
    p = sub.add_parser("recommend", help="총괄 권고 — mq [컨펌] [H:방침] 묶음 1건 (활성화는 사람)")
    p.add_argument("--ids", required=True); p.add_argument("--by", required=True)
    p.set_defaults(fn=cmd_recommend)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except FbotError as e:
        print("❌ %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
