#!/usr/bin/env python3
"""aoa-topic.py — aoa-mq 위의 토픽 발행·구독 층 (prj3#Issue1287)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 script 는 모든 프로젝트가 공유.
  cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/05-topic-subscribe.md · 절차: ~/.claude/rules/global-scar-change-rules.md

큐를 바꾸지 않는다 — 발행된 이벤트를 구독 해석기가 받는 곳별로 펼치고, 등급에 맞는 기존 수단으로 보낸다.

  등급    순위  채널                      전달
  log      0    (없음)                    원장 기록만
  notify   1    session:prj<N>            hooks/session-send.sh (다음 턴 1회 주입 · ACK 없음)
  act      2    session:prj<N> · bot:<id> mcp/aoa-mq/aoa-mq-enqueue.sh --alert (ACK 필요한 할 일)
  dispatch 3    dispatch:prj<N>+role·by   hooks/fbot-lead.py dispatch --by <소유자> --spawn (상시 지시)
                                          거부·기동 안 됨 → hooks/fbot-inbox.py send --kind event (소유자 인박스)

Usage:
  aoa-topic.py topic-add <토픽> --owner O --publisher P --desc D --default-grade G --max-grade G
                         [--status proposed|active] [--implicit depends|origin] [--derived-from <토픽>] [--by 행위자]
  aoa-topic.py topic-set <토픽> [--status S] [--default-grade G] [--max-grade G] [--desc D] [--by 행위자]
  aoa-topic.py topic-list [--json]
  aoa-topic.py subscribe <토픽> --channel C --owner O [--grade G] [--approved-by 누가] [--role R --by <배분자 bot>]
                         [--review-days 90] [--note N]
  aoa-topic.py unsubscribe <sub-id> [--reason R]
  aoa-topic.py list [--topic T] [--json]
  aoa-topic.py subscribers <토픽> [--prj N] [--issue IssueM] [--json]       # 전달 계획만(호출 0)
  aoa-topic.py publish <토픽> [--message M] [--prj N] [--issue IssueM] [--key K] [--chain a,b] [--source S] [--once] [--grade G] [--json]
  aoa-topic.py events [--topics a,b] [--since-hours 24] [--json]           # 원장 이벤트 읽기(digest «봇 신호» 원천)
  aoa-topic.py check [--json]                                               # 관리 체계 감사 — 오류 있으면 rc 1

rc: 0 정상 · 1 check 오류 · 2 인자 · 3 거부(미등록·비활성·파생 토픽 직접 발행·사슬 상한·검증 위반) · 4 원장 없음(발행 안 함) · 5 전달 일부 실패 · 6 내부 오류
env(테스트 주입구 — 기본값이 운영 경로): AOA_TOPIC_REGISTRY · AOA_TOPIC_LEDGER · AOA_MQ_PROJECTS_DIR · AOA_TOPIC_TODAY ·
  AOA_TOPIC_SESSION_SEND · AOA_TOPIC_ENQUEUE · AOA_TOPIC_FBOT_LEAD · AOA_TOPIC_FBOT_INBOX · AOA_TOPIC_ISSUE_MAP · AOA_TOPIC_CHAIN_MAX · AOA_TOPIC_DECIDE · AOA_TOPIC_CHAIN(하위 발행의 고리 차단용 chain)
"""
import argparse
import datetime as dt
import errno
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

try:                       # POSIX — flock
    import fcntl
except ImportError:        # Windows(Git Bash·네이티브 Python)엔 fcntl 이 없다 → msvcrt 바이트 잠금 (prj3#Issue1378)
    fcntl = None
    import msvcrt

try:
    import yaml
except ImportError:  # pragma: no cover — PyYAML 없는 머신은 등록부를 못 읽는다(조용히 빈 등록부로 떨어지지 않는다)
    print("❌ aoa-topic: PyYAML 이 없다 — pip install pyyaml", file=sys.stderr)
    sys.exit(2)

CLAUDE_DIR = Path(os.environ.get("CLAUDE_DIR") or Path(__file__).resolve().parents[2])
GRADES = {"log": 0, "notify": 1, "act": 2, "dispatch": 3}
STATUSES = ("proposed", "active", "deprecated")
IMPLICITS = ("depends", "origin", "anchor")   # origin = 이벤트의 --prj 가 곧 받는 곳(prj3#Issue1292) · anchor = bind 채널(prj3#Issue1322_2)


def imps(t) -> list:
    """토픽의 암묵 채널 목록 — 값이 문자열이면 1개, 목록이면 그대로(issue.closed 는 depends 와 anchor 를 함께 쓴다)."""
    v = (t or {}).get("implicit")
    if v is None:
        return []
    return [str(x) for x in v] if isinstance(v, list) else [str(v)]
REVIEW_DAYS = 90
DELIVERED_TTL = 30 * 86400          # 같은 키 1회 전달 보장 창
EVENT_TTL = 90 * 86400              # 발행 기록 보존
ADMIN_TTL = 365 * 86400             # 등록부 쓰기 기록 보존
NS_EVENT, NS_ADMIN, NS_DELIVERED = "topic:event", "topic:admin", "topic:delivered"
ONCE_SENDING_STALE = 600     # `--once` 선점이 sending 으로 이만큼(초) 지나면 죽은 발행으로 보고 회수한다
TOPIC_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
PRJ_ID = r"\d+[a-z]?"          # 프로젝트 번호 — 접미 문자 허용(9t·42a). issue-map PRJ_TOKEN 과 같은 값
PRJ_RE = re.compile(rf"^prj({PRJ_ID})$")
CHAN_RE = re.compile(rf"^(?:session|dispatch):prj({PRJ_ID})$")
DATE_RE = re.compile(r"^\d{4}\.\d{2}\.\d{2}$")
ERROR_KINDS = {"schema", "owner-missing", "grade-over-max", "dispatch-fields", "approval-missing", "approval-self"}
REGISTRY_HEADER = ("# aoa 토픽 등록부 — aoa-topic.py 로만 쓴다(쓰기 직후 검증·위반이면 거부) · prj3#Issue1287\n"
                   "# 설계: _doc_arch/aoa-mq/05-topic-subscribe.md\n")


class Reject(Exception):
    def __init__(self, rc, msg):
        super().__init__(msg)
        self.rc = rc


# ── 경로·환경 ─────────────────────────────────────────────────────────────

def mq_dir() -> Path:
    """aoa-mq 큐 폴더 — 등록부·잠금의 기본 위치. 판정은 aoa-mq-lib·enqueue·tick·server.py 의 큐 폴더와 **같은 값**이다
    (`${AOA_MQ_DIR:-$HOME/.claude/data/aoa/mq}`). `CLAUDE_DIR` 기준이 아니다 — fpm 소비자 배치에서 CLAUDE_DIR 은 repo
    작업트리라 등록부가 작업트리 안에 생겼다(prj3#Issue1303)."""
    mq = os.environ.get("AOA_MQ_DIR")
    return Path(mq) if mq else Path.home() / ".claude" / "data" / "aoa" / "mq"


def registry_path() -> Path:
    v = os.environ.get("AOA_TOPIC_REGISTRY")
    return Path(v) if v else mq_dir() / "topics.yml"


def today() -> dt.date:
    v = os.environ.get("AOA_TOPIC_TODAY")
    return dt.datetime.strptime(v, "%Y.%m.%d").date() if v else dt.date.today()


def fmt_date(d: dt.date) -> str:
    return d.strftime("%Y.%m.%d")


def projects() -> dict:
    """{번호(문자열): 경로} — aoa-mq-lib `aoa_mq_projects_load` 와 같은 원천(AOA_MQ_PROJECTS_DIR → ~/.info/__pmBasePath.txt → 기본)."""
    d = os.environ.get("AOA_MQ_PROJECTS_DIR")
    if not d:
        base = Path.home() / ".info" / "__pmBasePath.txt"
        if base.is_file() and base.read_text().strip():
            d = os.path.expanduser(os.path.expandvars(base.read_text().strip()))
        else:
            d = str(Path.home() / "_git" / "___pm" / "projects")
    out = {}
    p = Path(d)
    if not p.is_dir():
        return out
    for f in p.iterdir():
        if f.is_file() and re.fullmatch(PRJ_ID, f.name):
            try:
                raw = f.read_text().strip()
            except OSError:
                continue
            if raw:
                out[f.name] = Path(os.path.expanduser(raw))
    return out


def prj_of_cwd(prjs: dict):
    cwd = Path.cwd().resolve()
    best = None
    for n, p in prjs.items():
        try:
            rp = p.resolve()
        except OSError:
            continue
        if cwd == rp or rp in cwd.parents:
            if best is None or len(str(rp)) > len(str(prjs[best].resolve())):
                best = n
    return best


# 번들 배치 대응 (prj3#Issue1303) — fpm 소비자 배치는 mcp/ 가 repo 루트(= CLAUDE_DIR)에 있고 hooks·skills 는
#   plugins/fpm-core 아래다. 라이브 rel 접두 → 번들 rel 접두. 스킬은 번들명이 다를 수 있어 쓰는 것만 둔다
#   (fpm-issue-map ← skills/issue-map — prj1 scripts/fpm-bundle-sync.sh `sync_skill`). aoa-mq-lib `aoa_mq_hooks_file` 과 같은 순서
BUNDLE_MAP = (("hooks/", "plugins/fpm-core/hooks/"),
              ("sh/", "plugins/fpm-core/sh/"),   # issue-tx.py — 누락 시 번들(hub) 경로의 decide 가 rc 5 (2026-11-10)
              ("skills/issue-map/", "plugins/fpm-core/skills/fpm-issue-map/"))


def resolve(rel: str) -> Path:
    """도구·원장·판정 모듈 경로 해소 단일 지점 (prj3#Issue1303) — ① CLAUDE_DIR/rel(라이브 배치) ② 번들 대응 경로.
    둘 다 없으면 ①을 돌려 호출부의 «없음» 오류 문구가 종전과 같게 한다."""
    live = CLAUDE_DIR / rel
    if live.exists():
        return live
    for src, dst in BUNDLE_MAP:
        if rel.startswith(src):
            b = CLAUDE_DIR / (dst + rel[len(src):])
            if b.exists():
                return b
    return live


def tool(env_key: str, rel: str) -> str:
    return os.environ.get(env_key) or str(resolve(rel))


def argv_for(path: str, *args) -> list:
    """.py 는 현재 인터프리터, 그 외는 실행 권한이 있으면 직접·없으면 bash."""
    if path.endswith(".py"):
        return [sys.executable, path, *args]
    return ([path] if os.access(path, os.X_OK) else ["bash", path]) + list(args)


def scrub_re() -> re.Pattern:
    """봇 신원 env 제거 규칙 — 정본은 hooks/fbot-env-scrub.sh `FBOT_SCRUB_RE` 한 곳(복제 금지 · 읽어 온다)."""
    try:
        m = re.search(r"^FBOT_SCRUB_RE='([^']+)'", resolve("hooks/fbot-env-scrub.sh").read_text(), re.M)
        if m:
            return re.compile(m.group(1))
    except OSError:
        pass
    return re.compile(r"^(FBOT_|TMUX_PANE$|CLAUDE_CODE_SESSION_ID$)")   # 정본을 못 읽을 때만 — 같은 값


def actor_default() -> str:
    if os.environ.get("FBOT_ID"):
        return "bot:" + os.environ["FBOT_ID"]
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    return f"session:{sid}" if sid else "human"


# ── 원장 (registry.db kv) ─────────────────────────────────────────────────
#   job 행은 쓰지 않는다 — worker 가 kind 무관 pending 을 선점하고, 소유자 유도식이 모르는 kind 를 lock 으로 분류하며,
#   감사기가 종결 행을 삭제 후보로 본다(codex-plan-check 2026-11-04 ②). kv 는 ns 단위라 소비자와 섞이지 않고 만료가 내장이다.

class Ledger:
    def __init__(self):
        self.con = None
        self.error = ""
        path = os.environ.get("AOA_TOPIC_LEDGER")
        try:
            if not path:
                spec = importlib.util.spec_from_file_location("fbot_state", resolve("hooks/fbot-state.py"))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                path = mod.registry_path()
            if not Path(path).is_file():
                raise FileNotFoundError(f"원장 파일 없음: {path}")
            self.con = sqlite3.connect(path, timeout=5)
            self.con.execute("SELECT 1 FROM kv LIMIT 1")
        except Exception as e:  # noqa: BLE001 — 원장 부재는 호출부가 판단(발행 거부·관리 기록 경고)
            self.con = None
            self.error = str(e)[:200]

    @property
    def ok(self):
        return self.con is not None

    def put(self, ns, key, value, ttl, by="aoa-topic"):
        now = int(time.time())
        self.con.execute("INSERT OR REPLACE INTO kv (ns, key, value, expires_at, updated_at, updated_by) VALUES (?,?,?,?,?,?)",
                         (ns, key, json.dumps(value, ensure_ascii=False), now + ttl, now, by))
        self.con.commit()

    def claim(self, ns, key, value, ttl, by="aoa-topic") -> bool:
        """원자 선점 — 만료된 같은 키를 지운 뒤 INSERT OR IGNORE. 내가 넣었으면 True(동시 발행 중 한 프로세스만 보낸다)."""
        now = int(time.time())
        self.con.execute("DELETE FROM kv WHERE ns=? AND key=? AND expires_at IS NOT NULL AND expires_at <= ?", (ns, key, now))
        cur = self.con.execute("INSERT OR IGNORE INTO kv (ns, key, value, expires_at, updated_at, updated_by) VALUES (?,?,?,?,?,?)",
                               (ns, key, json.dumps(value, ensure_ascii=False), now + ttl, now, by))
        self.con.commit()
        return cur.rowcount == 1

    def release(self, ns, key):
        self.con.execute("DELETE FROM kv WHERE ns=? AND key=?", (ns, key))
        self.con.commit()

    def get(self, ns, key):
        """(값 dict, updated_at) — 없거나 만료면 None."""
        r = self.con.execute("SELECT value, updated_at FROM kv WHERE ns=? AND key=? AND (expires_at IS NULL OR expires_at > ?)",
                             (ns, key, int(time.time()))).fetchone()
        if not r:
            return None
        try:
            return json.loads(r[0]), int(r[1] or 0)
        except ValueError:
            return {}, int(r[1] or 0)

    def has(self, ns, key) -> bool:
        now = int(time.time())
        r = self.con.execute("SELECT 1 FROM kv WHERE ns=? AND key=? AND (expires_at IS NULL OR expires_at > ?)",
                             (ns, key, now)).fetchone()
        return r is not None


def stamp_key() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


def record_admin(op, target, by, detail):
    lg = Ledger()
    if not lg.ok:
        print(f"⚠️ aoa-topic: 원장 없음 — 등록부 변경({op} {target})은 git 이력에만 남는다 ({lg.error})", file=sys.stderr)
        return
    lg.put(NS_ADMIN, stamp_key(), {"op": op, "target": target, "by": by, "at": int(time.time()), "detail": detail},
           ADMIN_TTL, by)


# ── 등록부 ────────────────────────────────────────────────────────────────

def load_registry() -> dict:
    p = registry_path()
    if not p.is_file():
        return {"version": 1, "topics": {}, "subscriptions": []}
    data = yaml.safe_load(p.read_text()) or {}
    data.setdefault("version", 1)
    data["topics"] = data.get("topics") or {}
    data["subscriptions"] = data.get("subscriptions") or []
    return data


def owner_ok(tok, prjs) -> bool:
    if tok == "human":
        return True
    if isinstance(tok, str) and tok.startswith("bot:") and len(tok) > 4:
        return True
    m = PRJ_RE.match(str(tok or ""))
    return bool(m) and m.group(1) in prjs


def grant_trusted(s: dict) -> bool:
    """dispatch 허가(구독)의 승인이 «사람이 한 것» 으로 인정되는가 — prj3#Issue1297 ③.

    `approved_by` 는 자유 문자열이라 AI 세션·봇이 `on-unlock` 줄과 허가를 함께 쓰면서 `human` 을 적으면 자기 승인이 된다.
    그래서 등록자(`registered_by`, subscribe 가 신원 env 로 기록)가 사람이거나(또는 기록이 없는 종전 구독), 승인 기록이
    사람 컨펌 ACK 참조(`mq:<id>` — `/mq-send` 의 `[컨펌] [H:방침]` 항목)일 때만 인정한다. mq id 의 실재·확정은 CLI 가 볼 수 없어
    형식만 본다(🚧 05-topic-subscribe «허가 기록자»)."""
    rb = s.get("registered_by")
    if rb in (None, "", "human"):
        return True
    return str(s.get("approved_by") or "").startswith("mq:")


def findings(reg, prjs, day=None) -> list:
    """관리 체계 감사 — 쓰기 검증과 `check` 가 같은 함수를 쓴다(판정 단일 지점). [{kind, level, target, msg}]"""
    day = day or today()
    out = []

    def add(kind, target, msg):
        out.append({"kind": kind, "level": "error" if kind in ERROR_KINDS else "warn", "target": target, "msg": msg})

    topics = reg.get("topics") or {}
    for name, t in topics.items():
        tgt = f"topic:{name}"
        if not TOPIC_RE.match(str(name)):
            add("schema", tgt, "토픽 이름은 소문자·숫자·.-_ 만")
        if not isinstance(t, dict):
            add("schema", tgt, "토픽 값이 매핑이 아니다")
            continue
        dg, mg = t.get("default_grade"), t.get("max_grade")
        if dg not in GRADES or mg not in GRADES:
            add("schema", tgt, f"등급은 {'·'.join(GRADES)} 중 하나 (default={dg} max={mg})")
        elif GRADES[dg] > GRADES[mg]:
            add("schema", tgt, f"default_grade({dg}) > max_grade({mg})")
        if t.get("status") not in STATUSES:
            add("schema", tgt, f"status 는 {'·'.join(STATUSES)} 중 하나")
        if any(x not in IMPLICITS for x in imps(t)) or (t.get("implicit") is not None and not isinstance(t.get("implicit"), (str, list))):
            add("schema", tgt, f"implicit 는 {'·'.join(IMPLICITS)} 만(여럿이면 목록)")
        if "origin" in imps(t) and dg == "dispatch":
            add("schema", tgt, "implicit origin 은 default_grade dispatch 불가 — 배분은 on-unlock 양쪽 옵트인 경로만")
        if t.get("derived_from") is not None and t.get("derived_from") not in topics:
            add("schema", tgt, f"derived_from 대상 토픽 없음: {t.get('derived_from')}")
        for k in ("publisher", "desc"):
            if not t.get(k):
                add("schema", tgt, f"{k} 누락")
        if not owner_ok(t.get("owner"), prjs):
            add("owner-missing", tgt, f"토픽 소유자 미등록·형식 오류: {t.get('owner')}")
    subs = reg.get("subscriptions") or []
    count = {}
    for s in subs:
        if not isinstance(s, dict):
            add("schema", "subscription", "구독 값이 매핑이 아니다")
            continue
        sid = s.get("id") or "?"
        tgt = f"sub:{sid}"
        t = topics.get(s.get("topic"))
        if t is None:
            add("schema", tgt, f"토픽 없음: {s.get('topic')}")
            continue
        count[s["topic"]] = count.get(s["topic"], 0) + 1
        g = s.get("grade") or t.get("default_grade")
        if g not in GRADES:
            add("schema", tgt, f"등급 오류: {g}")
            continue
        if t.get("max_grade") in GRADES and GRADES[g] > GRADES[t["max_grade"]]:
            add("grade-over-max", tgt, f"구독 등급 {g} > 토픽 상한 {t['max_grade']}")
        ch = str(s.get("channel") or "")
        want = {"log": ("log", "session:", "bot:"), "notify": ("session:",), "act": ("session:", "bot:"),
                "dispatch": ("dispatch:",)}[g]
        if not ch.startswith(want):
            add("schema", tgt, f"{g} 등급 채널은 {'·'.join(want)} — 현재 {ch or '(없음)'}")
        m = CHAN_RE.match(ch)
        if ch.startswith(("session:", "dispatch:")) and (not m or m.group(1) not in prjs):
            add("owner-missing", tgt, f"채널 prj 미등록·형식 오류: {ch}")
        if not owner_ok(s.get("owner"), prjs):
            add("owner-missing", tgt, f"구독 소유자 미등록·형식 오류: {s.get('owner')}")
        if g in ("act", "dispatch") and not s.get("approved_by"):
            add("approval-missing", tgt, f"{g} 구독은 승인 기록(--approved-by) 필수")
        if g == "dispatch" and not (s.get("role") and s.get("by")):
            add("dispatch-fields", tgt, "dispatch 구독은 role·by(배분자 bot_id) 필수")
        if g == "dispatch" and not grant_trusted(s):
            add("approval-self", tgt, f"dispatch 허가를 비인간({s.get('registered_by')})이 등록하면서 승인 기록이 사람 컨펌 참조(mq:<id>)가 아니다 "
                                      f"— approved_by={s.get('approved_by')}. 자기 승인이라 허가로 인정하지 않는다")
        rb = str(s.get("review_by") or "")
        if not DATE_RE.match(rb):
            add("schema", tgt, f"review_by 형식 YYYY.MM.DD — 현재 {rb or '(없음)'}")
        elif dt.datetime.strptime(rb, "%Y.%m.%d").date() < day:
            add("expired", tgt, f"review_by {rb} 지남 — 소유자 {s.get('owner')} 재확인 또는 unsubscribe")
        if t.get("status") == "deprecated":
            add("deprecated-subscribed", tgt, f"폐기 예정 토픽 {s['topic']} 구독 잔존")
    for name, t in topics.items():
        # log 기본 토픽은 «원장 기록만» 이 정상 용도라 구독 0건이 결함이 아니다(prj3#Issue1293 — schedule.job.succeeded 등)
        if (isinstance(t, dict) and t.get("status") == "active" and not t.get("implicit") and not t.get("derived_from")
                and t.get("default_grade") != "log" and not count.get(name)):
            add("no-subscriber", f"topic:{name}", "활성 토픽인데 구독 0건 — 발행이 아무에게도 안 간다")
    return out


def _err_ids(fs):
    return {(f["kind"], f["target"], f["msg"]) for f in fs if f["level"] == "error"}


def _lock(f):
    """배타 잠금(무한 대기) — POSIX 는 flock, Windows 는 0번 바이트 1개 msvcrt 잠금. issue-trigger.py 도 이 한 쌍을 쓴다."""
    if fcntl:
        fcntl.flock(f, fcntl.LOCK_EX)
        return
    while True:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            return
        except OSError as e:   # LK_LOCK 은 약 10초 재시도 후 EDEADLOCK 로 포기 — flock 처럼 계속 기다린다
            if e.errno not in (errno.EDEADLK, errno.EACCES):
                raise


def _unlock(f):
    if fcntl:
        fcntl.flock(f, fcntl.LOCK_UN)
        return
    f.seek(0)
    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def write_registry(mutate, op, target, by):
    """잠금 → 읽기 → 변경 → 새 오류가 생기면 거부(파일 불변) → 원자 교체 → 원장 기록."""
    p = registry_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    lock = open(str(p) + ".lock", "w")
    try:
        _lock(lock)
        prjs = projects()
        reg = load_registry()
        before = _err_ids(findings(reg, prjs))
        detail = mutate(reg)
        new = _err_ids(findings(reg, prjs)) - before
        if new:
            raise Reject(3, "등록부 검증 위반 — 쓰지 않음:\n" + "\n".join(f"  {k} {t}: {m}" for k, t, m in sorted(new)))
        tmp = p.with_name(p.name + f".tmp{os.getpid()}")
        tmp.write_text(REGISTRY_HEADER + yaml.safe_dump(reg, allow_unicode=True, sort_keys=False, width=200))
        os.replace(tmp, p)
    finally:
        _unlock(lock)
        lock.close()
    record_admin(op, target, by, detail)
    return detail


# ── 명령: 등록부 ──────────────────────────────────────────────────────────

def cmd_topic_add(a):
    def m(reg):
        if a.name in reg["topics"]:
            raise Reject(3, f"이미 있는 토픽: {a.name} — topic-set 으로 고친다")
        t = {"owner": a.owner, "publisher": a.publisher, "desc": a.desc, "default_grade": a.default_grade,
             "max_grade": a.max_grade, "status": a.status}
        if a.implicit:
            t["implicit"] = a.implicit[0] if len(a.implicit) == 1 else list(a.implicit)
        if a.derived_from:
            t["derived_from"] = a.derived_from
        reg["topics"][a.name] = t
        return t
    write_registry(m, "topic-add", a.name, a.by or actor_default())
    print(a.name)
    return 0


def cmd_topic_set(a):
    def m(reg):
        t = reg["topics"].get(a.name)
        if t is None:
            raise Reject(3, f"토픽 없음: {a.name}")
        ch = {}
        for k in ("status", "default_grade", "max_grade", "desc"):
            v = getattr(a, k)
            if v is not None:
                ch[k] = [t.get(k), v]
                t[k] = v
        if a.implicit is not None:                       # 암묵 채널 교체 — 비우려면 `--implicit none`
            new = [] if a.implicit == ["none"] else list(a.implicit)
            ch["implicit"] = [t.get("implicit"), new[0] if len(new) == 1 else (new or None)]
            if new:
                t["implicit"] = new[0] if len(new) == 1 else new
            else:
                t.pop("implicit", None)
        if not ch:
            raise Reject(2, "바꿀 값이 없다")
        return ch
    write_registry(m, "topic-set", a.name, a.by or actor_default())
    print(a.name)
    return 0


def cmd_topic_list(a):
    reg = load_registry()
    rows = [dict(name=n, **t) for n, t in reg["topics"].items()]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            print(f"{r['name']:32} {r.get('status'):10} {r.get('default_grade')}≤{r.get('max_grade')}  "
                  f"owner={r.get('owner')}  {r.get('desc')}")
    return 0


def cmd_subscribe(a):
    sid = "sub-" + time.strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:4]

    def m(reg):
        t = reg["topics"].get(a.topic)
        if t is None:
            raise Reject(3, f"토픽 없음: {a.topic}")
        s = {"id": sid, "topic": a.topic, "channel": a.channel, "grade": a.grade or t.get("default_grade"),
             "owner": a.owner, "created": fmt_date(today()),
             "review_by": fmt_date(today() + dt.timedelta(days=a.review_days))}
        for k in ("approved_by", "role", "by", "note"):
            v = getattr(a, k)
            if v:
                s[k] = v
        s["registered_by"] = actor_default()         # 허가 기록자 — 신원 env 로 판정한다(prj3#Issue1297 ③)
        reg["subscriptions"].append(s)
        return s
    write_registry(m, "subscribe", sid, actor_default())
    print(sid)
    return 0


def cmd_unsubscribe(a):
    def m(reg):
        keep = [s for s in reg["subscriptions"] if s.get("id") != a.sub_id]
        if len(keep) == len(reg["subscriptions"]):
            raise Reject(3, f"구독 없음: {a.sub_id}")
        gone = [s for s in reg["subscriptions"] if s.get("id") == a.sub_id][0]
        reg["subscriptions"] = keep
        return {"removed": gone, "reason": a.reason}
    write_registry(m, "unsubscribe", a.sub_id, actor_default())
    print(a.sub_id)
    return 0


def cmd_list(a):
    subs = [s for s in load_registry()["subscriptions"] if not a.topic or s.get("topic") == a.topic]
    if a.json:
        print(json.dumps(subs, ensure_ascii=False, indent=2))
    else:
        for s in subs:
            print(f"{s.get('id')}  {s.get('topic')} → {s.get('channel')} [{s.get('grade')}] owner={s.get('owner')} "
                  f"review_by={s.get('review_by')}")
    return 0


def cmd_check(a):
    fs = findings(load_registry(), projects())
    if a.json:
        print(json.dumps(fs, ensure_ascii=False, indent=2))
    else:
        for f in fs:
            print(f"{'❌' if f['level'] == 'error' else '⚠️'} {f['kind']:22} {f['target']}: {f['msg']}")
        if not fs:
            print("✅ 등록부 이상 없음")
    return 1 if any(f["level"] == "error" for f in fs) else 0


# ── 암묵 구독 — depends 역검색 ────────────────────────────────────────────

def _on_unlock(text: str, iid: str):
    """후행 이슈 블록의 `* on-unlock: dispatch role=<직능> by=<bot_id>` — 없으면 None."""
    m = re.search(rf"^## {re.escape(iid)}:.*?(?=^#{{1,2}} |\Z)", text, re.M | re.S)
    if not m:
        return None
    u = re.search(r"^\* on-unlock:\s*dispatch\s+(.+)$", m.group(0), re.M)
    if not u:
        return None
    kv = dict(re.findall(r"(\w+)=(\S+)", u.group(1)))
    return {"role": kv.get("role"), "by": kv.get("by")}


def _trigger_of(text: str, iid: str):
    """후행 이슈 블록의 `* trigger:` 값 — 없으면 None (prj3#Issue1297 ②)."""
    m = re.search(rf"^## {re.escape(iid)}:.*?(?=^#{{1,2}} |\Z)", text, re.M | re.S)
    if not m:
        return None
    t = re.search(r"^\* trigger:\s*(.+?)\s*$", m.group(0), re.M)
    return t.group(1) if t else None


_TRIGGER_MOD = []


def _issue_trigger():
    """issue-trigger.py(prj3#Issue1292 평가기)를 한 번만 읽는다 — 판정 로직을 여기서 다시 만들지 않는다."""
    if not _TRIGGER_MOD:
        spec = importlib.util.spec_from_file_location("issue_trigger", Path(__file__).resolve().parent / "issue-trigger.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _TRIGGER_MOD.append(mod)
    return _TRIGGER_MOD[0]


def trigger_gate(succ: dict, prjs: dict):
    """후행의 `* trigger:` 가 on-unlock 배분을 막는가 → (통과, 사유). trigger 가 없으면 통과.

    on-unlock 은 depends 만 본다 — 후행이 «선행 완료 + 날짜·표본» 같은 복합 조건이면 depends 충족만으로 배분되면 안 된다.
    토큰형 trigger 는 prj3#Issue1292 평가기가 판정해 충족일 때만 통과시키고, 사람 판정(자유 문장)·토큰 오류·미충족·평가기 오류는
    fail-closed 로 막는다. 막힌 후행은 호출부가 notify 로 강등하고, 충족 전이는 issue.unhold-ready 가 따로 알린다(prj3#Issue1297 ②)."""
    val = succ.get("trigger")
    if not val:
        return True, None
    try:
        r = _issue_trigger().judge_value(succ["prj"], val, prjs, today())
    except Exception as e:  # noqa: BLE001 — 평가기를 못 읽으면 배분하지 않는다(침묵 통과 금지)
        return False, f"trigger 평가기 오류({type(e).__name__}) — dispatch 하지 않음"
    if r is None:
        return False, "trigger 가 사람 판정(복합 조건)이라 dispatch 하지 않음 — 조건 확인 뒤 사람이 착수"
    ok, _why, errs = r
    if errs:
        return False, f"trigger 토큰 오류({'; '.join(errs)[:90]}) — dispatch 하지 않음"
    if not ok:
        return False, "trigger 미충족 — dispatch 하지 않음(충족되면 issue.unhold-ready 가 알린다)"
    return True, None


def implicit_successors(prj: str, issue: str, prjs: dict) -> list:
    """`prj<prj>#<issue>` 완료로 startable 이 된 후행 — 판정은 build_issue_map.py --json(엣지 id 단일 정의 지점) 그대로."""
    out = []
    imap = tool("AOA_TOPIC_ISSUE_MAP", "skills/issue-map/build_issue_map.py")
    cross = f"prj{prj}#{issue}"
    for n, path in sorted(prjs.items()):
        md = path / "Issue.md"
        try:
            text = md.read_text()
        except OSError:
            continue
        own = n == prj
        pat = (rf"(?<![\w#])(?:prj{prj}#)?{re.escape(issue)}(?!\w)" if own
               else rf"(?<![\w#]){re.escape(cross)}(?!\w)")
        if not re.search(r"^\* depends:.*" + pat, text, re.M):
            continue
        r = subprocess.run(argv_for(imap, "--json", "--issue", str(md)), capture_output=True, text=True,
                           cwd=str(path), timeout=120)
        if r.returncode != 0:
            raise Reject(5, f"issue-map 판정 실패 prj{n}: {r.stderr.strip()[-200:]}")
        data = json.loads(r.stdout)
        edges = {f"{cross}->"} | ({f"{issue}->"} if own else set())
        for it in data.get("issues", []):
            hit = [e for e in it.get("edge_ids", []) if any(e == x + it["id"] for x in edges)]
            if hit and it.get("startable"):
                out.append({"prj": n, "path": str(path), "successor": it["id"], "corr": hit[0],
                            "on_unlock": _on_unlock(text, it["id"]), "trigger": _trigger_of(text, it["id"]), "own": own})
    return out


# ── 전달 계획 ─────────────────────────────────────────────────────────────

def _chan_prj(ch: str):
    m = CHAN_RE.match(ch or "")
    return m.group(1) if m else None


def plan(reg, topic, ev, prjs) -> list:
    t = reg["topics"][topic]
    items = []
    base_key = ev.get("key")
    for s in reg["subscriptions"]:
        if s.get("topic") != topic:
            continue
        items.append({"topic": topic, "sub": s["id"], "grade": s.get("grade") or t["default_grade"],
                      "channel": s.get("channel"), "prj": _chan_prj(s.get("channel")), "successor": None,
                      "role": s.get("role"), "by": s.get("by"), "key": base_key,
                      "body": f"[topic:{topic}] {ev['message']}"})
    if "origin" in imps(t):
        # 이벤트가 가리키는 prj 자신이 받는다 — 보류 이슈의 재개 가능 통지처럼 «그 이슈의 주인» 이 수신자다(prj3#Issue1292).
        #   구독 선언이 없어도 배선된다(depends 와 같은 암묵 구독). 등급은 토픽 default — dispatch 는 허가 구독 없이는 못 간다
        if not (ev.get("prj_explicit") and ev.get("issue")):
            # cwd 자동 판정을 쓰지 않는다 — 등록 prj 안에서 --prj 를 빠뜨리면 엉뚱한 prj 가 수신자가 된다(plan-check 2026-11-05 ③)
            raise Reject(2, f"{topic} 은 --prj·--issue 명시가 필요하다(origin 암묵 구독 — 받는 곳이 이벤트 prj)")
        g = t.get("default_grade")
        if g == "dispatch":
            raise Reject(3, f"{topic} origin 기본 등급 dispatch 는 허용하지 않는다 — 배분은 on-unlock 양쪽 옵트인 경로만")
        if GRADES.get(g, 0) >= GRADES["notify"]:
            items.append({"topic": topic, "sub": f"implicit:origin:prj{ev['prj']}", "grade": g,
                          "channel": f"session:prj{ev['prj']}", "prj": ev["prj"], "successor": ev["issue"],
                          "key": base_key, "body": f"[topic:{topic}] {ev['message']}"})
    if "depends" in imps(t):
        if not (ev.get("prj") and ev.get("issue")):
            raise Reject(2, f"{topic} 은 --prj·--issue 가 필요하다(암묵 구독 해석)")
        derived = [(n, d) for n, d in reg["topics"].items() if d.get("derived_from") == topic and d.get("status") == "active"]
        for succ in implicit_successors(ev["prj"], ev["issue"], prjs):
            for dname, d in derived:
                body = (f"[topic:{dname}] prj{ev['prj']}#{ev['issue']} 완료 → prj{succ['prj']} {succ['successor']} 착수 가능 "
                        f"(corr {succ['corr']})")
                ou = succ["on_unlock"]
                isub = f"implicit:prj{succ['prj']}:{succ['successor']}"
                # 양쪽 옵트인 — 이슈의 on-unlock(의사) + 등록부의 dispatch 구독(허가: 그 prj·그 배분자·승인 기록).
                #   on-unlock 만으로 배분하면 Issue.md 를 고칠 수 있는 누구나 남의 봇 이름으로 배분한다(신원 제거 뒤라 사칭 가드도 비켜 감)
                grant = None
                if ou:
                    grant = next((s for s in reg["subscriptions"] if s.get("topic") == dname
                                  and (s.get("grade") or d.get("default_grade")) == "dispatch"
                                  and s.get("channel") == f"dispatch:prj{succ['prj']}" and s.get("by") == ou.get("by")
                                  and s.get("approved_by") and grant_trusted(s)), None)
                gate_ok, gate_why = trigger_gate(succ, prjs)         # prj3#Issue1297 ② — 복합 조건(trigger)은 평가기가 판정
                if ou and grant and gate_ok and GRADES.get(d.get("max_grade"), 0) >= GRADES["dispatch"]:
                    items.append({"topic": dname, "sub": isub, "grade": "dispatch", "grant": grant["id"],
                                  "channel": f"dispatch:prj{succ['prj']}", "prj": succ["prj"], "successor": succ["successor"],
                                  "role": ou.get("role") or grant.get("role"), "by": ou.get("by"), "key": f"prj{succ['prj']}:{succ['corr']}",
                                  "corr": succ["corr"], "body": body})
                elif ou or not succ["own"]:   # 같은 prj 후행은 closer 3-1 이 이미 응답에 알린다(미승인 on-unlock 은 예외 — 알려야 고친다)
                    if ou and not grant:
                        body += (f" — on-unlock 미승인: 등록부에 `subscribe {dname} --channel dispatch:prj{succ['prj']} "
                                 f"--by {ou.get('by')} --grade dispatch --approved-by …` 가 없어 배분하지 않음")
                    if gate_why:
                        body += f" — {gate_why}"
                    if GRADES.get(d.get("default_grade"), 0) >= GRADES["notify"] or ou:
                        items.append({"topic": dname, "sub": isub, "grade": "notify",
                                      "channel": f"session:prj{succ['prj']}", "prj": succ["prj"],
                                      "successor": succ["successor"], "key": f"prj{succ['prj']}:{succ['corr']}", "corr": succ["corr"],
                                      "body": body})
                for s in reg["subscriptions"]:   # 파생 토픽의 명시 구독(ex) 봇이 모든 후행 착수 이벤트를 받는다)
                    if s.get("topic") != dname:
                        continue
                    if (s.get("grade") or d.get("default_grade")) == "dispatch":
                        continue                 # dispatch 구독은 허가일 뿐 — on-unlock 없는 후행을 배분하지 않는다
                    items.append({"topic": dname, "sub": s["id"], "grade": s.get("grade") or d["default_grade"],
                                  "channel": s.get("channel"), "prj": _chan_prj(s.get("channel")),
                                  "successor": succ["successor"], "role": s.get("role"), "by": s.get("by"),
                                  "key": f"prj{succ['prj']}:{succ['corr']}", "corr": succ["corr"], "body": body,
                                  "succ_prj": succ["prj"]})
    items.extend(bind_items(topic, t, ev))      # bind 채널 — anchor·wait_on 이 곧 구독이다(prj3#Issue1322_2)
    items.extend(moot_items(topic, ev, prjs))   # 결정 = Req — 원천이 소멸하면 매달린 결정 Req 를 반려한다(prj3#Issue1322_3)
    items.extend(awake_items(topic, ev))        # 부재 — 사람이 돌아오면 due 결정 묶음 폼 1회. bind(resume) 뒤에 온다(prj3#Issue1322_5)
    return items


# ── 전달 ──────────────────────────────────────────────────────────────────

def _run(argv, env=None, timeout=120):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)


def _last_json(s: str):
    """fbot-lead 는 indent=2 다중 행 JSON 을 낸다 — 전체를 먼저 읽고, 앞에 잡음이 섞였을 때만 줄 단위로 찾는다."""
    try:
        return json.loads(s)
    except (ValueError, TypeError):
        pass
    for line in reversed((s or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                pass
    return {}


def _bind_wait_on(item) -> list:
    """대기 항목이 기다리는 이벤트 — `wait_on`, 없으면 옛 `wait_for: mq:<id>` 를 `mq.closed:<id>` 로 읽는다(읽기 호환)."""
    w = item.get("wait_on")
    if isinstance(w, list) and w:
        return [x for x in w if isinstance(x, dict) and x.get("topic")]
    wf = item.get("wait_for")
    if isinstance(wf, str) and wf.startswith("mq:") and len(wf) > 3:
        return [{"topic": "mq.closed", "key": wf[3:]}]
    return []


MOOT_TOPICS = ("issue.closed", "issue.cancelled", "issue.removed")   # 결정이 매달린 원천(이슈)이 닫히거나 사라진 이벤트
_REQ_HEAD = re.compile(r"^## Req(\d+)(?![\w])")   # 서브 Req(`Req80_1`)는 일부러 안 맞는다 — 서브 대상 줄이 부모 번호로 귀속되면 부모가 반려 후보가 된다(Issue1322_7 F3)
_MOOT_KEY = re.compile(r"^prj[0-9A-Za-z]+#Issue\d+(?:_\d+)?$")


def moot_items(topic, ev, prjs) -> list:
    """결정 = Req (prj3#Issue1322_3) — `issue.*` 원천 소멸 이벤트의 key 와 `* 대상:` 이 정확히 같은 **열린** Req 를 역조회한다.
    장부는 이벤트 prj 의 Request.md 와 총괄 소속 prj3 Request.md 둘만 본다(결정 Req 는 둘 중 한 곳에만 발급된다).
    이미 ✅·🚫 인 Req 는 대상 아님. 새 항목을 만들지 않고 기존 Req·mq 를 닫을 뿐이라 bind 와 같은 부류다."""
    key = ev.get("key")
    if topic not in MOOT_TOPICS or not key or not _MOOT_KEY.match(key):
        return []
    owners = []
    for n in (key.split("#", 1)[0][3:], "3"):
        if n in prjs and n not in owners:
            owners.append(n)
    out = []
    for n in owners:
        f = Path(prjs[n]) / "Request.md"
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        sec, num = "", None
        for ln in lines:
            if ln.startswith("# "):
                sec, num = ln, None
            elif ln.startswith("## "):
                m = _REQ_HEAD.match(ln)
                num = m.group(1) if m else None
            elif num and any(k in sec for k in ("접수", "처리중", "보류")):
                m = re.match(r"^\*\s*대상:\s*(\S+)\s*$", ln)
                if m and m.group(1) == key:
                    req = f"prj{n}#Req{num}"
                    out.append({"topic": topic, "sub": f"moot:{req}", "grade": "moot", "channel": "moot:req", "prj": None,
                                "successor": None, "key": key, "req": req, "chain": list(ev.get("chain") or []) + [topic],
                                "body": f"[moot] {req} 의 대상 {key} 가 {topic} → 결정 무의미(반려)"})
                    num = None
    return out


AWAKE_TOPIC = "human.awake"


def awake_items(topic, ev) -> list:
    """부재 해소 (prj3#Issue1322_5) — `human.awake` 의 암묵 구독자는 «due 결정 묶음 폼 1회» 다. 등록부에 적지 않는 bind·moot 와 같은 부류.
    bind 항목(wait_on human.awake resume)이 먼저 전달되도록 plan() 에서 bind 뒤에 붙인다 — resume 된 항목이 같은 폼에 실린다."""
    if topic != AWAKE_TOPIC or not ev.get("key"):
        return []
    return [{"topic": topic, "sub": "form:mq-decision", "grade": "form", "channel": "form:mq-decision", "prj": None, "successor": None,
             "key": ev["key"], "body": f"[form] {topic} {ev['key']} → due 결정 묶음 폼"}]


def bind_items(topic, t, ev) -> list:
    """bind 채널 — 이벤트와 일치하는 `queue/` 미종결 항목. 기존 항목을 resume/close 할 뿐 새 항목은 만들지 않는다(prj3#Issue1322_2).
    일치 규칙: anchor 정확 키 == 이벤트 key(토픽이 `implicit: anchor`) → close · `wait_on` 의 토픽 일치(+key 가 있으면 정확 일치) → resume."""
    qdir = mq_dir() / "queue"
    out = []
    if not qdir.is_dir():
        return out
    key = ev.get("key")
    by_anchor = "anchor" in imps(t)
    for f in sorted(qdir.glob("*.json")):
        try:
            it = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(it, dict):
            continue
        iid = it.get("id") or f.stem
        if by_anchor and key and it.get("anchor") == key:
            out.append({"topic": topic, "sub": f"bind:{iid}", "grade": "bind", "channel": "bind:mq", "prj": None, "successor": None,
                        "key": key, "mq_id": iid, "action": "close",
                        "note": f"auto:source-closed — {topic} {key} (anchor {it.get('anchor')})",
                        "body": f"[bind] {iid} 의 anchor {key} 가 {topic} → 닫음"})
            continue
        if it.get("status") != "waiting":
            continue
        for w in _bind_wait_on(it):
            if w["topic"] == topic and (not w.get("key") or w["key"] == key):
                out.append({"topic": topic, "sub": f"bind:{iid}", "grade": "bind", "channel": "bind:mq", "prj": None, "successor": None,
                            "key": key, "mq_id": iid, "action": "resume",
                            "body": f"[bind] {iid} 가 기다리던 {topic}{(':' + w['key']) if w.get('key') else ''} 도착 → resume"})
                break
    return out


def deliver(it, prjs, pub_id) -> dict:
    g, res = it["grade"], {"sub": it["sub"], "topic": it["topic"], "grade": it["grade"], "channel": it["channel"],
                           "successor": it.get("successor"), "key": it.get("key")}
    if g == "log":
        res.update(ok=True, detail="기록만")
        return res
    if g == "bind":
        # 상태를 바꾸는 코드는 progress helper 한 곳이다(여기서 큐 JSON 을 직접 쓰지 않는다)
        qf = mq_dir() / "queue" / f"{it['mq_id']}.json"
        if not qf.is_file():
            res.update(ok=True, detail="이미 종결됨(건너뜀)")
            return res
        prog = tool("AOA_TOPIC_MQ_PROGRESS", "mcp/aoa-mq/aoa-mq-progress.sh")
        if it["action"] == "close":
            argv = argv_for(prog, "close", it["mq_id"], "--status", "dismissed", "--by", "auto:source-closed", "--note", it["note"])
        else:
            argv = argv_for(prog, "resume", it["mq_id"], "--via", f"bind:{it['topic']}")
        rc, out, err = _run(argv)
        res.update(ok=rc == 0, action=it["action"], mq_id=it["mq_id"], detail=(err or out).strip()[-160:])
        return res
    if g == "form":
        # 폼 조립·송신은 awake helper 한 곳 — 여기서 큐를 읽거나 hub 를 부르지 않는다. hub 부재는 helper 가 soft 로 처리(rc 0)
        argv = argv_for(tool("AOA_TOPIC_AWAKE", "mcp/aoa-mq/aoa-mq-awake.py"), "form", "--json")
        rc, out, err = _run(argv, timeout=90)
        res.update(ok=rc == 0, action="form", detail=(out or err).strip()[-160:])
        return res
    if g == "moot":
        # 판정·장부 편집은 decide helper 한 곳 — 여기서 Request.md 를 직접 쓰지 않는다. 고리 차단용 chain 을 env 로 넘긴다
        argv = argv_for(tool("AOA_TOPIC_DECIDE", "mcp/aoa-mq/aoa-mq-decide.py"), "moot", it["req"],
                        "--because", f"{it['topic']}:{it['key']}")
        env = dict(os.environ, AOA_TOPIC_CHAIN=",".join(it.get("chain") or [])[:200])
        # chain = 이 이벤트까지(decision.moot 발행·Req 이동의 하위 발행은 helper 가 이어 붙인다)
        rc, out, err = _run(argv, env=env, timeout=180)
        res.update(ok=rc == 0, action="moot", req=it["req"], detail=(err or out).strip()[-160:])
        return res
    if g == "notify":
        path = prjs.get(it["prj"])
        rc, out, err = _run(argv_for(tool("AOA_TOPIC_SESSION_SEND", "hooks/session-send.sh"), str(path), it["body"],
                                     f"topic:{it['topic']}"))
        res.update(ok=rc == 0, detail=(err or out).strip()[-160:])
        return res
    if g == "act":
        args = ["--alert", "--message", it["body"], "--source", f"topic:{it['topic']}"]
        ch = it["channel"]
        args += ["--to-bot", ch[4:]] if ch.startswith("bot:") else ["--target", f"prj{it['prj']}"]
        rc, out, err = _run(argv_for(tool("AOA_TOPIC_ENQUEUE", "mcp/aoa-mq/aoa-mq-enqueue.sh"), *args))
        res.update(ok=rc == 0, detail=(err or out).strip()[-160:])
        return res
    # dispatch — 상시 지시: 등록 때 승인됐으므로 재승인 없이 배분한다. 가드는 fbot-lead 안에서 그대로 돈다
    path = prjs.get(it.get("succ_prj") or it["prj"])
    note = f"topic:{it['topic']} pub:{pub_id}" + (f" corr:{it['corr']}" if it.get("corr") else "")
    args = ["dispatch", "--role", it["role"], "--cwd", str(path), "--by", it["by"], "--spawn", "--note", note]
    args += (["--issue", it["successor"], "--from-graph"] if it.get("successor") else ["--topic", it["body"][:200]])
    rx = scrub_re()
    env = {k: v for k, v in os.environ.items() if not rx.match(k)}   # 봇 신원 제거 — `--by <소유자>` 가 남의 이름으로 거부되지 않게
    rc, out, err = _run(argv_for(tool("AOA_TOPIC_FBOT_LEAD", "hooks/fbot-lead.py"), *args), env=env, timeout=300)
    j = _last_json(out)
    if rc == 0 and (j.get("spawned") or {}).get("ok"):
        res.update(ok=True, detail=f"배분·기동 {j.get('job_id') or ''}".strip())
        return res
    why = (f"가드 거부 rc={rc}: {(err or out).strip()[-160:]}" if rc != 0
           else f"배분 {j.get('job_id') or '?'} 기록됨·기동 안 됨: {(j.get('spawned') or {}).get('reason') or ''}")
    body = f"{it['body']} — 상시 지시 dispatch 실패({why}). 판단 필요"
    rc2, out2, err2 = _run(argv_for(tool("AOA_TOPIC_FBOT_INBOX", "hooks/fbot-inbox.py"), "send", "--to", it["by"],
                                    "--kind", "event", "--body", body, "--corr-id", pub_id,
                                    "--prj", str(it.get("succ_prj") or it["prj"])), env=env)
    res.update(ok=rc2 == 0, fallback="inbox", detail=why[:200] + ("" if rc2 == 0 else f" · 인박스 실패: {err2.strip()[-80:]}"))
    return res


# ── 명령: 발행 ────────────────────────────────────────────────────────────

def _event(a, reg, prjs):
    t = reg["topics"].get(a.topic)
    if t is None:
        raise Reject(3, f"미등록 토픽: {a.topic} — topic-add 로 먼저 등록한다")
    if t.get("status") != "active":
        raise Reject(3, f"토픽 {a.topic} status={t.get('status')} — active 만 발행한다")
    if t.get("derived_from"):
        raise Reject(3, f"{a.topic} 은 파생 토픽 — 원천 토픽 {t['derived_from']} 발행으로만 생긴다"
                        "(직접 발행하면 dispatch 허가 구독이 후행 판정·on-unlock 없이 배분된다)")
    chain = [c for c in (a.chain or os.environ.get("AOA_TOPIC_CHAIN") or "").split(",") if c]   # env = 이벤트가 낳은 하위 발행의 고리 차단(prj3#Issue1322_3)
    cmax = int(os.environ.get("AOA_TOPIC_CHAIN_MAX") or 3)
    if len(chain) >= cmax:
        raise Reject(3, f"chain 길이 {len(chain)} ≥ 상한 {cmax} — 이벤트가 이벤트를 낳는 고리 차단")
    prj = (a.prj[3:] if a.prj.startswith("prj") else a.prj) if a.prj else prj_of_cwd(prjs)
    if prj is not None and prj not in prjs:
        raise Reject(2, f"미등록 prj: {prj}")
    if prj is None and getattr(a, "require_prj", False):
        # 수명 이벤트(issue-tx·--diff)는 «이 폴더가 등록 prj 일 때만» 의미가 있다 — 임시 폴더·테스트 fixture 가 실원장에 쓰지 않게(prj3#Issue1322_1)
        raise Reject(2, "등록 prj 밖이다(--require-prj) — 발행하지 않는다")
    msg = a.message or (f"prj{prj}#{a.issue} 완료" if a.issue else "")
    if not msg:
        raise Reject(2, "--message 가 필요하다")
    key = a.key
    if key == "@auto":                       # 수명 이벤트 관례 키 — `prj<N>#<이슈|Req>` (anchor 정확 키와 같은 모양)
        if prj is None or not a.issue:
            raise Reject(2, "--key @auto 는 등록 prj 와 --issue 가 필요하다")
        key = f"prj{prj}#{a.issue}"
    return {"topic": a.topic, "prj": prj, "prj_explicit": bool(a.prj), "issue": a.issue, "message": msg, "key": key, "chain": chain,
            "source": a.source or actor_default(), "grade_cap": getattr(a, "grade", None)}


def cmd_subscribers(a):
    reg, prjs = load_registry(), projects()
    a.message, a.key, a.chain, a.source = a.message or "(계획)", None, "", None
    items = plan(reg, a.topic, _event(a, reg, prjs), prjs)
    if a.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        for it in items:
            print(f"{it['grade']:8} {it['channel']:22} {it.get('successor') or ''} ← {it['sub']}")
    return 0


def cmd_publish(a):
    reg, prjs = load_registry(), projects()
    ev = _event(a, reg, prjs)
    lg = Ledger()
    if not lg.ok:
        raise Reject(4, f"원장 없음 — 발행 기록·같은 키 1회 보장이 불가해 전달하지 않는다 ({lg.error})")
    pub_id = "pub-" + stamp_key()
    once_key = None
    if getattr(a, "once", False):
        # 이벤트 단위 1회 — 구독이 0건인 log 토픽도 같은 (토픽, key) 는 한 번만 기록한다. issue-tx 발행과 `--diff` 안전망이
        #   같은 전이를 두 번 세지 않게 한다(prj3#Issue1322_1). 전달 선점(`dkey`)은 구독 단위라 이 보장을 못 한다
        if not ev.get("key"):
            raise Reject(2, "--once 는 --key 가 필요하다")
        once_key = f"{a.topic}|{ev['key']}|__event__"
        claimed = lg.claim(NS_DELIVERED, once_key, {"pub_id": pub_id, "state": "sending"}, DELIVERED_TTL)
        if not claimed:
            cur = lg.get(NS_DELIVERED, once_key)
            if cur and cur[0].get("state") == "sending":
                if time.time() - cur[1] < ONCE_SENDING_STALE:
                    # 다른 발행이 아직 보내는 중 — 그게 실패하면 선점이 풀린다. 성공한 중복으로 돌려보내면 호출부(--diff 스냅샷)가
                    #   "처리됨" 으로 믿고 이벤트가 유실된다. 비 0 으로 돌려 다음 실행이 다시 보게 한다
                    raise Reject(6, "같은 이벤트 발행이 진행 중이다 — 잠시 뒤 다시 시도")
                lg.release(NS_DELIVERED, once_key)      # 죽은 발행이 남긴 오래된 sending — 회수한다
                claimed = lg.claim(NS_DELIVERED, once_key, {"pub_id": pub_id, "state": "sending"}, DELIVERED_TTL)
        if not claimed:
            if a.json:
                print(json.dumps({"topic": a.topic, "key": ev["key"], "skipped": "dup-event"}, ensure_ascii=False))
            else:
                print(f"{a.topic} {ev['key']} — 이미 발행됨(중복 생략)")
            return 0
    try:
        return _publish_deliver(a, reg, prjs, ev, lg, pub_id, once_key)
    except BaseException:
        if once_key:
            lg.release(NS_DELIVERED, once_key)      # 계획·전달 중 예외 — 선점이 남아 재발행을 30일 막지 않게 푼다
        raise


def _publish_deliver(a, reg, prjs, ev, lg, pub_id, once_key):
    items = plan(reg, a.topic, ev, prjs)
    deliveries = []
    cap = ev.get("grade_cap")
    for it in items:
        if cap and GRADES.get(it["grade"], -1) > GRADES[cap]:
            # 이벤트 등급 상한(prj3#Issue1322_4) — 같은 토픽이 «회복=log·차단=notify» 처럼 사건마다 수위가 다를 때 쓴다.
            #   구독 등급이 상한보다 높으면 보내지 않고 원장 기록만 남긴다. 구독 단위 선점(dkey)은 하지 않는다 — 단 `--once` 는 이벤트 단위라 같은 키를 상한 없이 다시 내도 dup-event 로 막힌다
            deliveries.append({"sub": it["sub"], "topic": it["topic"], "grade": it["grade"], "skipped": "capped",
                               "key": it.get("key"), "ok": True})
            continue
        dkey = f"{it['topic']}|{it.get('key')}|{it['sub']}" if it.get("key") else None
        # 보내기 **전에** 선점한다 — 조회→전달→기록 사이에 다른 발행이 끼면 둘 다 보낸다(codex-diff-review ①).
        #   선점 뒤 죽으면 재전송이 아니라 누락 쪽으로 기운다 — 같은 키 1회가 계약이라 그 편을 택한다(30일 뒤 만료)
        if dkey and not lg.claim(NS_DELIVERED, dkey, {"pub_id": pub_id, "state": "sending"}, DELIVERED_TTL):
            deliveries.append({"sub": it["sub"], "topic": it["topic"], "grade": it["grade"], "skipped": "dup",
                               "key": it.get("key"), "ok": True})
            continue
        d = deliver(it, prjs, pub_id)
        deliveries.append(d)
        if dkey:
            if d.get("ok"):
                lg.put(NS_DELIVERED, dkey, {"pub_id": pub_id, "state": "sent"}, DELIVERED_TTL)
            else:
                lg.release(NS_DELIVERED, dkey)      # 실패는 다음 발행이 다시 시도할 수 있게 선점을 푼다
    rec = dict(ev, pub_id=pub_id, at=int(time.time()), deliveries=deliveries)
    lg.put(NS_EVENT, pub_id, rec, EVENT_TTL, ev["source"])
    failed = [d for d in deliveries if not d.get("ok")]
    if once_key:
        if failed:
            lg.release(NS_DELIVERED, once_key)       # 일부 전달이 실패하면 다음 발행이 다시 시도할 수 있게 푼다
        else:
            lg.put(NS_DELIVERED, once_key, {"pub_id": pub_id, "state": "sent"}, DELIVERED_TTL)
    if a.json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    else:
        sent = len([d for d in deliveries if not d.get("skipped")])
        print(f"{pub_id} {a.topic} — 전달 {sent}건 · 중복 생략 {len(deliveries) - sent}건 · 실패 {len(failed)}건")
    for d in failed:
        print(f"❌ aoa-topic: 전달 실패 {d['sub']} [{d['grade']}] {d.get('detail', '')}", file=sys.stderr)
    return 5 if failed else 0


def cmd_events(a):
    """원장에 쌓인 발행 이벤트 읽기(prj3#Issue1322_4) — log 등급 신호 토픽의 «받는 곳» 은 digest 이고 그 원천이 이 명령이다.
    원장이 없으면 rc 4 — 0건으로 위장하면 digest 가 «신호 없음» 이라고 거짓말을 한다."""
    lg = Ledger()
    if not lg.ok:
        raise Reject(4, f"원장 없음 — 이벤트를 읽을 수 없다 ({lg.error})")
    since = int(time.time()) - int(float(a.since_hours) * 3600)
    want = {t.strip() for t in (a.topics or "").split(",") if t.strip()}
    rows = lg.con.execute("SELECT key, value, updated_at FROM kv WHERE ns=? AND updated_at >= ? AND (expires_at IS NULL OR expires_at > ?)"
                          " ORDER BY updated_at DESC", (NS_EVENT, since, int(time.time()))).fetchall()
    items = []
    corrupt = 0
    for key, val, upd in rows:
        try:
            v = json.loads(val)
        except ValueError:
            corrupt += 1          # 손상 행은 «신호 없음» 으로 위장하지 않는다 — 개수를 응답에 싣는다(codex-diff-review M1)
            continue
        if not isinstance(v, dict):
            corrupt += 1
            continue
        if want and v.get("topic") not in want:
            continue
        items.append({"pub_id": key, "topic": v.get("topic"), "key": v.get("key"), "message": v.get("message"),
                      "source": v.get("source"), "at": int(v.get("at") or upd or 0),
                      "delivered": len([d for d in (v.get("deliveries") or []) if not d.get("skipped")])})
    out = {"count": len(items), "since_hours": float(a.since_hours), "corrupt": corrupt, "items": items}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for i in items:
            print(f"{time.strftime('%m-%d %H:%M', time.localtime(i['at']))} {i['topic']} {i['key'] or '-'} — {(i['message'] or '')[:100]}")
        print(f"{len(items)}건" + (f" · ⚠️ 손상 행 {corrupt}건" if corrupt else ""))
    return 0


# ── CLI ──────────────────────────────────────────────────────────────────

def _implicit_arg(v):
    parts = [x.strip() for x in str(v).split(",") if x.strip()]
    if parts == ["none"]:
        return parts
    bad = [x for x in parts if x not in IMPLICITS]
    if bad or not parts:
        raise argparse.ArgumentTypeError(f"implicit 는 {'·'.join(IMPLICITS)} (여럿이면 쉼표) 중에서 — 받음: {v}")
    return parts


def build_parser():
    ap = argparse.ArgumentParser(prog="aoa-topic.py", description="aoa-mq 토픽 발행·구독 (prj3#Issue1287)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = list(GRADES)
    p = sub.add_parser("topic-add")
    p.add_argument("name")
    p.add_argument("--owner", required=True)
    p.add_argument("--publisher", required=True)
    p.add_argument("--desc", required=True)
    p.add_argument("--default-grade", required=True, choices=g)
    p.add_argument("--max-grade", required=True, choices=g)
    p.add_argument("--status", default="proposed", choices=STATUSES)
    p.add_argument("--implicit", type=_implicit_arg, help="depends|origin|anchor — 여럿이면 쉼표(depends,anchor)")
    p.add_argument("--derived-from")
    p.add_argument("--by", help="행위자(기록용) — 기본 봇·세션 신원")
    p.set_defaults(fn=cmd_topic_add)
    p = sub.add_parser("topic-set")
    p.add_argument("name")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--default-grade", dest="default_grade", choices=g)
    p.add_argument("--max-grade", dest="max_grade", choices=g)
    p.add_argument("--desc")
    p.add_argument("--implicit", type=_implicit_arg, help="암묵 채널 교체 — depends|origin|anchor 쉼표 목록 · 비우기 none")
    p.add_argument("--by")
    p.set_defaults(fn=cmd_topic_set)
    p = sub.add_parser("topic-list")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_topic_list)
    p = sub.add_parser("subscribe")
    p.add_argument("topic")
    p.add_argument("--channel", required=True, help="session:prj<N> · bot:<id> · dispatch:prj<N> · log")
    p.add_argument("--owner", required=True, help="prj<N> · bot:<id> · human")
    p.add_argument("--grade", choices=g)
    p.add_argument("--approved-by", dest="approved_by")
    p.add_argument("--role")
    p.add_argument("--by", help="dispatch 배분자 bot_id (fbot-lead dispatch --by)")
    p.add_argument("--review-days", type=int, default=REVIEW_DAYS)
    p.add_argument("--note")
    p.set_defaults(fn=cmd_subscribe)
    p = sub.add_parser("unsubscribe")
    p.add_argument("sub_id")
    p.add_argument("--reason")
    p.set_defaults(fn=cmd_unsubscribe)
    p = sub.add_parser("list")
    p.add_argument("--topic")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_list)
    for name, fn in (("subscribers", cmd_subscribers), ("publish", cmd_publish)):
        p = sub.add_parser(name)
        p.add_argument("topic")
        p.add_argument("--message")
        p.add_argument("--prj")
        p.add_argument("--issue")
        p.add_argument("--json", action="store_true")
        if name == "publish":
            p.add_argument("--key")
            p.add_argument("--chain")
            p.add_argument("--source")
            p.add_argument("--once", action="store_true", help="같은 (토픽, --key) 는 이벤트 1건만 기록(중복 발행 생략)")
            p.add_argument("--require-prj", dest="require_prj", action="store_true",
                           help="cwd 가 등록 prj 가 아니면 발행하지 않는다(rc 2)")
            p.add_argument("--grade", choices=list(GRADES), help="이벤트 등급 상한 — 이보다 높은 구독은 보내지 않고 기록만(prj3#Issue1322_4)")
        p.set_defaults(fn=fn)
    p = sub.add_parser("events")
    p.add_argument("--topics", help="쉼표 목록 — 생략하면 전체")
    p.add_argument("--since-hours", dest="since_hours", default="24", help="최근 N시간(기본 24)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_events)
    p = sub.add_parser("check")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_check)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except Reject as e:
        print(f"❌ aoa-topic: {e}", file=sys.stderr)
        return e.rc
    except Exception as e:  # noqa: BLE001 — traceback 대신 rc 6 + 1줄(rc 1 = check 오류와 섞지 않는다)
        msg = " ⏎ ".join(x.strip() for x in str(e).splitlines() if x.strip())[:300]
        print(f"❌ aoa-topic: 내부 오류 {type(e).__name__}: {msg}", file=sys.stderr)
        return 6


if __name__ == "__main__":
    sys.exit(main())
