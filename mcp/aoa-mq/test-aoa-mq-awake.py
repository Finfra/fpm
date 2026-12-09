#!/usr/bin/env python3
"""test-aoa-mq-awake.py — 사람이 돌아오면 쌓인 결정을 한 장의 폼으로 받는다 (prj3#Issue1322_5)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «부재 — human.awake (S5)»
  폼 계약 정본: ~/_git/___pm/_doc_arch/mq-decision-bundle-form.md (prj1#Issue738_3)

무엇을 지키나
  A 발행    hooks/sleep-mode-trigger.sh — sleep off → 1회 · 유휴 임계 뒤 첫 프롬프트 → 1회 · 깨어 있는 동안(임계 안) 재발행 없음
            수면 중·헤드리스(sdk-cli) 프롬프트는 «사람이 돌아왔다» 가 아니다 · 쿨다운 안의 재발행 없음
  B 구독    human.awake 발행 → wait_on human.awake 항목 resume → due 결정 묶음을 POST /mq-decision-form 에 1회
            (Req anchor 만 · 실행 건(on_response)·waiting·pending·in_progress 제외) · 재노출 상태 무변경 · hub 부재는 soft
  C 소비    tick consume_inbox 의 `aoa-mq-decide:<mq_id>:<anchor>` 분기 — 배열 전 원소 순회 · 선택한 원소만 decide
            (`--by decide:bundle-form` + `AOA_MQ_LOCK_HELD=1`) · 미선택=보류 · 실패 원소만 `.decide-fail` · 실제 decide e2e(교착 없음)
테스트는 임시 HOME·AOA_MQ_DIR·임시 원장·임시 prj 레지스트리·로컬 스텁 hub 만 쓴다 — 실큐·실원장·실 hub 무접촉.
실행: python3 mcp/aoa-mq/test-aoa-mq-awake.py   (exit 0 = 전부 PASS)
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
AWAKE, TOPIC, DECIDE, ENQ, TICK, JUDGE = (HERE / "aoa-mq-awake.py", HERE / "aoa-topic.py", HERE / "aoa-mq-decide.py",
                                          HERE / "aoa-mq-enqueue.sh", HERE / "aoa-mq-tick.sh", HERE / "aoa-mq-judge.py")
HOOK = ROOT / "hooks" / "sleep-mode-trigger.sh"
PASS = FAIL = 0

REQ_TEMPLATE = "# Request Management\n* Req HWM: 4\n\n# 📥 접수\n\n# 🚧 처리중\n\n# ⏸️ 보류\n\n# ✅ 완료\n\n# 🚫 반려\n"
ISSUE_TEMPLATE = "# Issue Management\n* Issue HWM: 9\n\n# 🚧 진행중\n\n# ✅ 완료\n\n# 🚫 취소\n"


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


class Hub:
    """스텁 hub — POST /mq-decision-form 본문을 기록하고 설정된 응답을 돌려준다. GET /healthz 200."""

    def __init__(self):
        self.posts = []
        self.reply = {"ok": True, "count": 1, "ask_id": "abc123", "url": "/md-doc?path=%2Ftmp%2Fx.md&ask=abc123"}
        self.status = 200
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok": true}')

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n).decode("utf-8")
                try:
                    outer.posts.append((self.path, json.loads(body)))
                except ValueError:
                    outer.posts.append((self.path, body))
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(outer.reply).encode())

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()


class Env:
    def __init__(self):
        import yaml
        self.tmp = Path(tempfile.mkdtemp(prefix="aoa-mq-awake-"))
        self.home = self.tmp / "home"
        (self.home / ".info").mkdir(parents=True)
        (self.home / ".claude").mkdir()
        for sub in ("hooks", "mcp", "sh"):
            (self.home / ".claude" / sub).symlink_to(ROOT / sub)
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        (self.home / ".info" / "__pmBasePath.txt").write_text(str(self.projects) + "\n")
        self.repos = {}
        for n in ("3", "9"):
            d = self.tmp / f"repo{n}"
            d.mkdir()
            (self.projects / n).write_text(str(d) + "\n")
            (d / "Issue.md").write_text(ISSUE_TEMPLATE)
            (d / "Request.md").write_text(REQ_TEMPLATE)
            self.repos[n] = d
        self.mq = self.tmp / "mq"
        for d in ("queue", "queue_done", "handoff"):
            (self.mq / d).mkdir(parents=True)
        self.state_root = self.tmp / "sleepstate"
        self.state_root.mkdir()
        self.ledger = self.tmp / "registry.db"
        con = sqlite3.connect(self.ledger)
        con.executescript(textwrap.dedent("""
            CREATE TABLE job(id TEXT PRIMARY KEY, store TEXT, kind TEXT, status TEXT, payload TEXT, result TEXT,
                             attempts INT, owner TEXT, lease_until INT, blocked_since INT, created_at INT) STRICT;
            CREATE TABLE kv(ns TEXT, key TEXT, value TEXT, expires_at INT, updated_at INT, updated_by TEXT,
                            PRIMARY KEY(ns, key)) STRICT;
        """))
        con.commit()
        con.close()
        reg = yaml.safe_load((ROOT / "data" / "aoa" / "mq" / "topics.yml").read_text())
        reg["subscriptions"] = []
        (self.mq / "topics.yml").write_text(yaml.safe_dump(reg, allow_unicode=True, sort_keys=False))
        self.stub = self.tmp / "session-send-stub.sh"
        self.stub.write_text("#!/bin/sh\nexit 0\n")
        self.stub.chmod(0o755)
        self.inbox_log = self.tmp / "inbox-calls.log"
        self.inbox = self.tmp / "fbot-inbox-stub.sh"
        self.inbox.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.inbox_log}"\necho \'{{"ok": true}}\'\n')
        self.inbox.chmod(0o755)
        self.open_log = self.tmp / "open-calls.log"
        self.opener = self.tmp / "open-stub.sh"
        self.opener.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.open_log}"\n')
        self.opener.chmod(0o755)
        self.hub = Hub()
        self.n = 0

    def env(self, **kw):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("AOA_", "FBOT_", "CLAUDE_CODE_", "HTM_"))}
        e.update(HOME=str(self.home), AOA_MQ_DIR=str(self.mq), AOA_MQ_CWD=str(self.home / ".claude"),
                 AOA_TOPIC_LEDGER=str(self.ledger), AOA_MQ_PROJECTS_DIR=str(self.projects),
                 AOA_TOPIC_SESSION_SEND=str(self.stub), AOA_TOPIC_FBOT_INBOX=str(self.inbox),
                 ISSUE_TX_LOCK_ROOT=str(self.tmp / "locks"), SLEEP_STATE_ROOT=str(self.state_root),
                 AOA_DECISION_POLICY=str(ROOT / "data" / "decision-authority.yml"), AOA_MQ_LOCK_WAIT="5",
                 HTM_SERVER_PORT=str(self.hub.port), AOA_AWAKE_OPEN_CMD=str(self.opener), AOA_AWAKE_SYNC="1",
                 AOA_MEMORY_DIR=str(self.tmp / "no-memory"), SELECTION_POLICY=str(self.tmp / "no-selection.yml"))
        e.update(kw)
        for k in [k for k, v in e.items() if v is None]:
            del e[k]
        return e

    def sh(self, *argv, cwd=None, stdin=None, **kw):
        return subprocess.run([str(a) for a in argv], cwd=cwd or self.repos["9"], env=self.env(**kw), input=stdin,
                              capture_output=True, text=True, timeout=120)

    def hook(self, prompt, **kw):
        stdin = json.dumps({"prompt": prompt, "cwd": str(self.tmp / "work"), "session_id": "s1"})
        return self.sh("bash", HOOK, stdin=stdin, **kw)

    # ── 큐 ──
    def put(self, iid, **fields):
        it = {"id": iid, "type": "scheduled", "kind": "pre", "created_ts": "2026-10-01T10:00:00", "due_ts": "2026-10-01T10:00:00",
              "message": "[컨펌] [H:배포] 결정", "watch": None, "on_response": None, "status": "due", "ask_count": 3,
              "last_ask_ts": "2026-11-01T09:00:00", "acked": False, "ack_ts": None, "source": "test@x"}
        it.update(fields)
        (self.mq / "queue" / f"{iid}.json").write_text(json.dumps(it, ensure_ascii=False))

    def item(self, iid):
        for d in ("queue", "queue_done"):
            p = self.mq / d / f"{iid}.json"
            if p.is_file():
                return d, json.loads(p.read_text())
        return None, None

    def events(self, topic):
        con = sqlite3.connect(self.ledger)
        rows = con.execute("SELECT value FROM kv WHERE ns='topic:event'").fetchall()
        con.close()
        return [x for x in (json.loads(r[0]) for r in rows) if x["topic"] == topic]

    def reset_queue(self):
        for d in ("queue", "queue_done"):
            for f in (self.mq / d).glob("*.json"):
                f.unlink()

    def marker(self):
        return self.mq / ".last-human-prompt"

    def reset_awake_state(self):
        for f in (".last-human-prompt", ".last-awake-fired"):
            (self.mq / f).unlink(missing_ok=True)
        for f in self.state_root.glob("*"):
            f.unlink() if f.is_file() else shutil.rmtree(f)
        con = sqlite3.connect(self.ledger)
        con.execute("DELETE FROM kv WHERE ns IN ('topic:event','topic:delivered')")
        con.commit()
        con.close()
        self.hub.posts.clear()
        self.open_log.unlink(missing_ok=True)

    def req(self, prj, num, fbotreq, title="결정 테스트"):
        f = self.repos[prj] / "Request.md"
        t = f.read_text()
        blk = f"## Req{num}: {title}\n* fbotreq: {fbotreq}\n* 상태: 접수\n\n"
        f.write_text(t.replace("# 📥 접수\n\n", "# 📥 접수\n\n" + blk, 1))


def main():
    e = Env()
    try:
        now = int(time.time())

        print("A 발행 — sleep off · 유휴 뒤 첫 프롬프트")
        e.reset_awake_state()
        r = e.hook("sleep off")
        ev = e.events("human.awake")
        check("A1 sleep off → human.awake 1회", r.returncode == 0 and len(ev) == 1, (r.stderr[-300:], len(ev)))
        check("A1b 이벤트 key 는 awake: 접두 · 사유 sleep-off 가 본문에 남는다", ev and ev[0]["key"].startswith("awake:") and "sleep-off" in ev[0]["message"],
              ev and (ev[0]["key"], ev[0]["message"]))
        r = e.hook("sleep off")
        check("A2 쿨다운 안의 두 번째 sleep off → 재발행 없음", len(e.events("human.awake")) == 1, len(e.events("human.awake")))

        e.reset_awake_state()
        e.marker().write_text(str(now - 5 * 3600))
        r = e.hook("오늘 뭐 하지")
        ev = e.events("human.awake")
        check("A3 유휴(5h) 뒤 첫 프롬프트 → 1회 · 사유 idle", len(ev) == 1 and "idle" in ev[0]["message"], (r.stderr[-300:], ev))
        check("A3b 마커가 지금으로 갱신된다", e.marker().is_file() and abs(int(e.marker().read_text().strip()) - int(time.time())) < 60,
              e.marker().read_text() if e.marker().is_file() else "없음")
        r = e.hook("계속 작업")
        check("A4 깨어 있는 동안(임계 안) 다음 프롬프트 → 재발행 없음", len(e.events("human.awake")) == 1, len(e.events("human.awake")))

        e.reset_awake_state()
        e.marker().write_text(str(now - 600))
        e.hook("점심 먹고 옴")
        check("A5 임계(10분) 안 프롬프트 → 발행 없음", len(e.events("human.awake")) == 0, len(e.events("human.awake")))

        e.reset_awake_state()
        e.hook("처음 프롬프트")
        check("A6 마커 없는 첫 프롬프트 → 기준선만(발행 없음) · 마커 생성", len(e.events("human.awake")) == 0 and e.marker().is_file(),
              (len(e.events("human.awake")), e.marker().is_file()))

        e.reset_awake_state()
        e.marker().write_text(str(now - 5 * 3600))
        e.hook("sleep on")
        check("A7 `sleep on` 프롬프트는 유휴 뒤여도 발행하지 않는다(떠나는 순간)", len(e.events("human.awake")) == 0, len(e.events("human.awake")))
        e.marker().write_text(str(now - 5 * 3600))
        e.hook("수면 중에 온 프롬프트")
        check("A8 수면 중(플래그 켜짐) 유휴 프롬프트 → 발행하지 않는다", len(e.events("human.awake")) == 0, len(e.events("human.awake")))
        e.hook("sleep off")
        check("A9 수면 중 sleep off → 1회", len(e.events("human.awake")) == 1, len(e.events("human.awake")))

        e.reset_awake_state()
        e.marker().write_text(str(now - 5 * 3600))
        before = e.marker().read_text()
        e.hook("헤드리스 프롬프트", CLAUDE_CODE_ENTRYPOINT="sdk-cli")
        check("A10 헤드리스(sdk-cli) 프롬프트는 사람이 아니다 — 발행·마커 갱신 없음",
              len(e.events("human.awake")) == 0 and e.marker().read_text() == before, (len(e.events("human.awake")), e.marker().read_text()))
        e.hook("봇 프롬프트", FBOT_ID="fbot-x")
        check("A10b 핀봇 몸체(FBOT_ID) 프롬프트도 사람이 아니다", len(e.events("human.awake")) == 0 and e.marker().read_text() == before)

        e.reset_awake_state()
        e.marker().write_text(str(now - 5 * 3600))
        e.hook("sleep off")
        check("A11 유휴 뒤 첫 프롬프트가 sleep off 면 정확히 1회(이중 발행 없음)", len(e.events("human.awake")) == 1, len(e.events("human.awake")))

        for k, v in (("ECC_SKIP_OBSERVE", "1"), ("AOA_MQ_WAKE_ID", "w1")):
            e.reset_awake_state()
            e.marker().write_text(str(now - 5 * 3600))
            before = e.marker().read_text()
            e.hook("IDE 상속 백그라운드 claude -p", CLAUDE_CODE_ENTRYPOINT="claude-vscode", **{k: v})
            check(f"A12 IDE 상속 백그라운드 세션({k}) 은 사람이 아니다 — 발행·마커 갱신 없음",
                  len(e.events("human.awake")) == 0 and e.marker().read_text() == before, (len(e.events("human.awake")), e.marker().read_text()))

        # 전역 수면이 남아 있으면 프로젝트 sleep off 는 «돌아옴» 이 아니다
        e.reset_awake_state()
        e.hook("sleep on")
        (e.state_root / ".sleep-mode-active").write_text("")
        e.hook("sleep off")
        check("A13 전역 플래그가 남은 채 프로젝트 sleep off → 발행하지 않는다", len(e.events("human.awake")) == 0, len(e.events("human.awake")))
        (e.state_root / ".sleep-mode-active").unlink()
        e.hook("sleep on")
        e.hook("sleep off")
        check("A13b 전역 플래그가 없으면 같은 흐름이 1회 발행", len(e.events("human.awake")) == 1, len(e.events("human.awake")))

        # 발행 실패 → 쿨다운 선점을 되돌려 다음 시도가 막히지 않는다 · 훅이 삼키지 않고 .awake-fire.err 에 남긴다
        e.reset_awake_state()
        r = e.sh("python3", AWAKE, "fire", "--reason", "idle", AOA_TOPIC_LEDGER="/nonexistent-dir/x/registry.db")
        stamp = e.mq / ".last-awake-fired"
        check("A14 발행 실패(원장 접근 불가) → rc≠0 · 쿨다운 스탬프 복구(없음)", r.returncode != 0 and not stamp.exists() and "실패" in r.stderr,
              (r.returncode, stamp.exists(), r.stderr[-200:]))
        r = e.sh("python3", AWAKE, "fire", "--reason", "idle")
        check("A14b 복구 뒤 다음 시도는 쿨다운에 막히지 않고 발행된다", r.returncode == 0 and len(e.events("human.awake")) == 1, (r.returncode, len(e.events("human.awake"))))

        print("B 구독 — 묶음 폼 1회 · wait_on resume · 재노출 무변경")
        e.reset_awake_state()
        e.reset_queue()
        e.req("9", 5, "fbotreq-1-aaaaaaaa")
        e.req("9", 6, "fbotreq-2-bbbbbbbb")
        e.put("20261009-231757-001", anchor="prj9#Req5", title="배포 승인", ask="올릴까?",
              options=[{"label": "올린다", "recommended": True}, {"label": "다음 주로"}])
        e.put("20261010-122939-001", anchor="prj9#Req6", message="[컨펌] [H:법무] 구조 필드 없는 옛 항목 — 제목은 휴리스틱")
        e.put("20261010-211930-001", anchor="prj9#Req5", title="같은 anchor 둘째", ask="?")                       # 같은 anchor — hub 가 거른다
        e.put("20261011-000001-001", message="[컨펌] [H:방침] anchor 없는 결정")                                # Req anchor 아님 — 폼 불가
        e.put("20261011-000002-001", anchor="prj9#Issue7", message="[컨펌] [H:방침] 이슈 anchor")             # Req 아님
        e.put("20261011-000003-001", anchor="prj9#Req6", status="waiting", recheck_ts="2026-12-01T09:00:00",
              wait_from="due", wait_on=[{"topic": "release.done", "key": "x"}], message="[컨펌] 다른 이벤트 대기")
        e.put("20261011-000004-001", status="pending", due_ts="2027-01-01T09:00:00", message="[컨펌] 미래 예약")
        e.put("20261011-000005-001", status="in_progress", anchor="prj9#Req5", message="[컨펌] 착수 승인됨")
        e.put("20261011-000006-001", anchor="prj9#Req5", title="실행 필요", ask="?", on_response={"confirm": {"kind": "spawn", "cmd": "/bin/echo hi"}})
        e.put("20261011-000007-001", anchor="prj9#Req6", status="waiting", recheck_ts="2026-12-01T09:00:00", wait_from="due",
              wait_on=[{"topic": "human.awake"}], title="사람 부재 대기", ask="돌아왔다")                        # human.awake 를 기다리던 항목
        due_before = e.item("20261009-231757-001")[1]
        r = e.sh("python3", AWAKE, "fire", "--reason", "sleep-off")
        check("B0 fire rc 0", r.returncode == 0, r.stderr[-400:] + r.stdout[-300:])
        posts = [p for p in e.hub.posts if p[0].split("?")[0] == "/mq-decision-form"]
        check("B1 POST /mq-decision-form 정확히 1회", len(posts) == 1, [p[0] for p in e.hub.posts])
        body = posts[0][1] if posts else {}
        ids = sorted(d.get("id") for d in body.get("decisions", [])) if isinstance(body, dict) else []
        check("B2 schema mq-decision-bundle/1 · source human.awake", isinstance(body, dict) and body.get("schema") == "mq-decision-bundle/1"
              and body.get("source") == "human.awake", body if not isinstance(body, dict) else (body.get("schema"), body.get("source")))
        want = ["20261009-231757-001", "20261010-122939-001", "20261010-211930-001", "20261011-000007-001"]
        check("B3 카드 = due Req-anchor 결정 + 방금 resume 된 human.awake 대기 항목",
              ids == want, ids)
        d0 = next((d for d in body.get("decisions", []) if d.get("id") == "20261009-231757-001"), {}) if isinstance(body, dict) else {}
        check("B4 구조 필드를 큐 항목에서 다시 읽어 싣는다(title·ask·options·anchor·age_h)", d0.get("title") == "배포 승인" and d0.get("ask") == "올릴까?"
              and d0.get("anchor") == "prj9#Req5" and (d0.get("options") or [{}])[0].get("label") == "올린다"
              and isinstance(d0.get("age_h"), (int, float)), d0)
        d1 = next((d for d in body.get("decisions", []) if d.get("id") == "20261010-122939-001"), {}) if isinstance(body, dict) else {}
        check("B4b 구조 필드 없는 옛 항목은 message 를 싣는다", bool(d1.get("message")) and not d1.get("title"), d1)
        _, w = e.item("20261011-000007-001")
        check("B5 wait_on human.awake 항목은 resume 되어 due", w and w.get("status") == "due", w and w.get("status"))
        _, other = e.item("20261011-000003-001")
        check("B6 다른 이벤트를 기다리는 waiting 은 건드리지 않는다", other and other.get("status") == "waiting", other and other.get("status"))
        _, after = e.item("20261009-231757-001")
        check("B7 재노출 현행 유지 — due 항목의 status·ask_count·last_ask_ts·due_ts 무변경",
              all(after.get(k) == due_before.get(k) for k in ("status", "ask_count", "last_ask_ts", "due_ts")), after)
        opened = e.open_log.read_text().splitlines() if e.open_log.is_file() else []
        check("B8 delivered 없음 → 열기 1회(허브 로컬 주소 + url)", len(opened) == 1 and f"127.0.0.1:{e.hub.port}/md-doc" in opened[0], opened)

        # 사람 결정이 아닌 due(일반 리마인더·알림)는 Req anchor 가 있어도 싣지 않는다
        e.put("20261011-000010-001", anchor="prj9#Req6", message="일반 리마인더 — 사람 결정 아님", title="리마인더", ask="?")
        bj = e.sh("python3", AWAKE, "bundle", "--json")
        try:
            bd = json.loads(bj.stdout)
        except ValueError:
            bd = {}
        bids = [d.get("id") for d in (bd.get("bundle") or {}).get("decisions", [])]
        reasons = {x.get("id"): x.get("reason") for x in bd.get("excluded", [])}
        check("B8b 사람 결정이 아닌 due 항목(kinds 없음)은 폼에서 제외 — not-human-decision",
              "20261011-000010-001" not in bids and reasons.get("20261011-000010-001") == "not-human-decision", (bids, reasons))
        (e.mq / "queue" / "20261011-000010-001.json").unlink()

        # 같은 이벤트 재발행(같은 key) → 폼 2번 뜨지 않는다
        n_before = len(e.hub.posts)
        r = e.sh("python3", TOPIC, "publish", "human.awake", "--message", "again", "--key", (e.events("human.awake") or [{"key": "none"}])[0]["key"], "--once")
        check("B9 같은 key 재발행 → 폼 재송신 없음(--once)", len(e.hub.posts) == n_before, (len(e.hub.posts), n_before, r.stdout[-200:]))

        # delivered:true → 새 탭을 열지 않는다
        e.reset_awake_state()
        e.hub.reply = dict(e.hub.reply, delivered=True)
        e.sh("python3", AWAKE, "fire", "--reason", "idle")
        check("B10 hub 가 delivered:true → 열기 호출 없음", len(e.hub.posts) == 1 and not e.open_log.exists(), (len(e.hub.posts), e.open_log.exists()))
        e.hub.reply.pop("delivered")

        # 쿨다운 — 직전 발행 직후의 다른 사유 발행은 건너뛴다
        n = len(e.events("human.awake"))
        r = e.sh("python3", AWAKE, "fire", "--reason", "sleep-off")
        check("B11 쿨다운 안의 fire → 건너뜀(rc 0 · 이벤트 증가 없음)", r.returncode == 0 and len(e.events("human.awake")) == n, (r.returncode, n, len(e.events("human.awake"))))

        # hub 가 입력을 거절(HTTP 400) → rc≠0 (전달 실패가 원장에 남는다) · 쿨다운은 풀려 다음 시도 가능
        e.reset_awake_state()
        e.hub.status = 400
        e.hub.reply = {"error": "bad input"}
        r = e.sh("python3", AWAKE, "form")
        check("B12a hub 4xx → form rc 1", r.returncode == 1, (r.returncode, r.stderr[-200:]))
        r = e.sh("python3", AWAKE, "fire", "--reason", "idle")
        check("B12b hub 4xx → fire 가 실패를 돌려주고(rc≠0) 쿨다운 스탬프를 풀어 둔다",
              r.returncode != 0 and not (e.mq / ".last-awake-fired").exists(), (r.returncode, (e.mq / ".last-awake-fired").exists(), r.stderr[-200:]))
        e.hub.status = 200
        e.hub.reply = {"ok": True, "count": 1, "ask_id": "abc123", "url": "/md-doc?path=%2Ftmp%2Fx.md&ask=abc123"}

        # 0건
        e.reset_awake_state()
        e.reset_queue()
        e.put("20261011-000009-001", message="[컨펌] anchor 없음")
        r = e.sh("python3", AWAKE, "fire", "--reason", "idle")
        check("B12 폼에 실을 결정이 0건 → POST 없음 · rc 0", r.returncode == 0 and len(e.hub.posts) == 0, (r.stderr[-200:], len(e.hub.posts)))

        # hub 부재 — soft
        e.reset_awake_state()
        e.reset_queue()
        e.req("9", 5, "fbotreq-1-aaaaaaaa")
        e.put("20261009-231757-001", anchor="prj9#Req5", title="배포 승인", ask="올릴까?")
        e.put("20261011-000007-001", anchor="prj9#Req5", status="waiting", recheck_ts="2026-12-01T09:00:00", wait_from="due",
              wait_on=[{"topic": "human.awake"}], title="부재 대기", ask="?")
        r = e.sh("python3", AWAKE, "fire", "--reason", "idle", HTM_SERVER_PORT="1")
        _, w = e.item("20261011-000007-001")
        check("B13 hub 부재 → rc 0(soft) · 그래도 resume 은 됐다", r.returncode == 0 and w and w.get("status") == "due", (r.returncode, r.stderr[-200:], w and w.get("status")))

        print("C 소비 — tick consume_inbox 의 aoa-mq-decide 분기")
        decide_log = e.tmp / "decide-calls.log"
        stub = e.tmp / "decide-stub.sh"
        stub.write_text(textwrap.dedent(f"""#!/bin/bash
            printf '%s|LOCK=%s\\n' "$*" "${{AOA_MQ_LOCK_HELD:-}}" >> "{decide_log}"
            case "$*" in *prj9#Req6*) [ -n "${{STUB_FAIL_REQ6:-}}" ] && exit 5 ;; esac
            exit 0
            """))
        stub.chmod(0o755)
        inbox = e.tmp / "inbox"

        def reset_c():
            e.reset_queue()
            shutil.rmtree(inbox, ignore_errors=True)
            inbox.mkdir()
            decide_log.unlink(missing_ok=True)

        def tick(**kw):
            return e.sh("bash", TICK, "--consume-only", AOA_MQ_INBOX_DIR=str(inbox), AOA_MQ_DECIDE=str(stub), HTM_SERVER_PORT="1", **kw)

        def sig(mid, anchor):
            return f"aoa-mq-decide:{mid}:{anchor}"

        def calls():
            return decide_log.read_text().splitlines() if decide_log.is_file() else []

        reset_c()
        for i, a in ((1, "prj9#Req5"), (2, "prj9#Req6"), (3, "prj9#Req7")):
            e.put(f"20261012-00000{i}-001", anchor=a, title=f"결정{i}")
        (inbox / "1.json").write_text(json.dumps([
            {"question": sig("20261012-000001-001", "prj9#Req5"), "answers": ["done:올린다"]},
            {"question": sig("20261012-000002-001", "prj9#Req6"), "answers": ["rejected:반려", "Other: 이유는 비용"]},
            {"question": sig("20261012-000003-001", "prj9#Req7"), "answers": []}]))
        r = tick()
        c = calls()
        check("C1 원소 3개 중 선택 2개 → decide 정확히 2회(미선택은 보류=무호출)", r.returncode == 0 and len(c) == 2, (r.stderr[-300:], c))
        check("C2 `--by decide:bundle-form` · `AOA_MQ_LOCK_HELD=1` 로 호출", bool(c) and all("--by decide:bundle-form" in x and x.endswith("LOCK=1") for x in c), c)
        check("C3 done:<label> → --status done --result <label>", any(x.startswith("decide prj9#Req5") and "--status done" in x and "--result=올린다" in x for x in c), c)
        check("C4 rejected:<label> + Other → --status rejected · result 뒤에 ` · <text>`",
              any(x.startswith("decide prj9#Req6") and "--status rejected" in x and "반려 · 이유는 비용" in x for x in c), c)
        check("C5 키 없이 `--keep-mq` 를 쓰지 않는다(묶음 폼 경로는 launch 안 함)", bool(c) and all("--keep-mq" not in x for x in c), c)
        check("C6 처리 뒤 inbox 파일 삭제 · 미선택 항목은 큐에 due 그대로", not list(inbox.glob("*.json")) and e.item("20261012-000003-001")[0] == "queue"
              and e.item("20261012-000003-001")[1]["status"] == "due", (list(inbox.glob("*")), e.item("20261012-000003-001")[0]))

        reset_c()
        e.put("20261012-000001-001", anchor="prj9#Req5")
        e.put("20261012-000002-001", anchor="prj9#Req6", status="in_progress")
        e.put("20261012-000003-001", anchor="prj9#Req7")
        (inbox / "2.json").write_text(json.dumps([
            {"question": sig("20261012-000001-001", "prj9#Req5"), "answers": ["Other: 메모만"]},
            {"question": sig("20261012-000002-001", "prj9#Req6"), "answers": ["done:ok"]},                       # 이미 [진행] — due 아님
            {"question": sig("20261012-000003-001", "prj9#Req8"), "answers": ["done:ok"]},                       # anchor 불일치
            {"question": sig("20261012-999999-001", "prj9#Req9"), "answers": ["done:ok"]},                       # 큐에 없음
            {"question": "aoa-mq-decide:bad:sig", "answers": ["done:ok"]}]))
        r = tick()
        c = calls()
        check("C7 Other 만 → status done · result 는 메모", len(c) == 1 and "--status done" in c[0] and "--result=메모만" in c[0], c)
        check("C8 사전 검사 skip(due 아님·anchor 불일치·큐에 없음·형식 위반) → 해당 원소 무호출", len(c) == 1, c)
        check("C8b 전부 처리된 파일은 지워진다", not list(inbox.glob("*.json")), list(inbox.glob("*")))

        reset_c()
        e.put("20261012-000001-001", anchor="prj9#Req5")
        e.put("20261012-000002-001", anchor="prj9#Req6")
        e.put("20261012-000003-001", anchor="prj9#Req7")
        (inbox / "4.json").write_text(json.dumps([
            {"question": sig("20261012-000001-001", "prj9#Req5"), "answers": ["Other: -보류"]},   # 하이픈 시작 — argparse 플래그로 오인되면 안 된다
            {"question": sig("20261012-000002-001", "prj9#Req6"), "answers": ["done:"]},                          # 빈 레이블 — 빈 결과로 닫지 않는다
            {"question": sig("20261012-000003-001", "prj9#Req7"), "answers": ["Other:    "]}]))                    # 공백뿐
        tick()
        c = calls()
        check("C7b 하이픈으로 시작하는 답은 `--result=<텍스트>` 로 한 인자가 된다", len(c) == 1 and "--result=-보류" in c[0], c)
        check("C7c 빈 레이블·공백뿐인 답은 보류 — decide 무호출", len(c) == 1 and "Req6" not in c[0] and "Req7" not in c[0], c)
        # 실제 decide 의 argparse 가 그 형식을 받는지(스텁이 아닌 파서로)
        pr = subprocess.run([sys.executable, str(ROOT / "mcp" / "aoa-mq" / "aoa-mq-decide.py"), "decide", "prj9#Req5", "--result=-보류", "--status", "done", "--help"],
                            capture_output=True, text=True, timeout=30)
        pr2 = subprocess.run([sys.executable, str(ROOT / "mcp" / "aoa-mq" / "aoa-mq-decide.py"), "decide", "prj9#Req5", "--result", "-보류", "--status", "done", "--help"],
                             capture_output=True, text=True, timeout=30)
        check("C7d' (대조) 공백 분리 `--result -보류` 는 파서가 거절한다 — 위 단언이 공허하지 않다", pr2.returncode == 2, (pr2.returncode, pr2.stderr[-120:]))
        check("C7d `--result=-…` 형식은 실제 decide 파서가 거절하지 않는다(--help 로 파싱만)", pr.returncode == 0 and "unrecognized" not in pr.stderr and "expected one argument" not in pr.stderr, (pr.returncode, pr.stderr[-200:]))

        reset_c()
        e.put("20261012-000001-001", anchor="prj9#Req5")
        e.put("20261012-000002-001", anchor="prj9#Req6")
        e.put("20261012-000003-001", anchor="prj9#Req7")
        (inbox / "3.json").write_text(json.dumps([
            {"question": sig("20261012-000001-001", "prj9#Req5"), "answers": ["done:a"]},
            {"question": sig("20261012-000002-001", "prj9#Req6"), "answers": ["done:b"]},
            {"question": sig("20261012-000003-001", "prj9#Req7"), "answers": ["done:c"]}]))
        r = tick(STUB_FAIL_REQ6="1")
        c = calls()
        fails = list(inbox.glob("*.decide-fail"))
        check("C9 한 원소(Req6)의 실패가 나머지를 막지 않는다 — decide 3회 모두 시도", len(c) == 3, c)
        ftxt = fails[0].read_text() if fails else ""
        check("C10 실패 원소만 `.decide-fail` 로 남는다(재소비 안 됨 · 성공 원소는 없음)", len(fails) == 1 and "prj9#Req6" in ftxt
              and "prj9#Req5" not in ftxt and not list(inbox.glob("*.json")), (fails, ftxt[:200]))

        reset_c()
        e.put("20261012-000001-001", anchor="prj9#Req5")
        (inbox / "4.json").write_text(json.dumps([{"question": f"aoa-mq-ack:20261012-000001-001:dismiss:human:/mq", "answers": []}]))
        r = tick()
        check("C11 기존 aoa-mq-ack 분기는 그대로(dismiss → queue_done)", e.item("20261012-000001-001")[0] == "queue_done" and not calls(),
              (e.item("20261012-000001-001")[0], calls()))

        # ── 실제 decide e2e (스텁 아님) — 교착 없이 Req ✅ · mq confirmed
        reset_c()
        e.reset_queue()
        r = e.sh("python3", DECIDE, "open", "--prj", "9", "--fbotreq", "fbotreq-7-77777777", "--title", "e2e", "--ask", "?",
                 "--category", "법무", "--json")
        try:
            anchor = json.loads(r.stdout.strip().splitlines()[-1])["anchor"]
        except (ValueError, IndexError, KeyError):
            anchor = "prj9#Req0"
        r2 = e.sh("bash", ENQ, "--message", "[컨펌] [H:법무] e2e", "--due", "+0d", "--source", "test@x", "--title", "e2e", "--ask", "?",
                  "--anchor", anchor, "--json")
        try:
            mid = json.loads(r2.stdout.strip().splitlines()[-1])["id"]
        except (ValueError, IndexError, KeyError):
            mid = None
        if mid:   # enqueue --due +0d 는 pending — 실운영에선 tick 의 due 승격이 먼저 돈다. 묶음 폼 계약은 status == due 만 받는다
            qf = e.mq / "queue" / f"{mid}.json"
            j = json.loads(qf.read_text())
            j["status"] = "due"
            qf.write_text(json.dumps(j, ensure_ascii=False))
        (inbox / "5.json").write_text(json.dumps([{"question": sig(mid or "x", anchor), "answers": ["done:승인"]}]))
        t0 = time.time()
        r = e.sh("bash", TICK, "--consume-only", AOA_MQ_INBOX_DIR=str(inbox), HTM_SERVER_PORT="1")
        dt = time.time() - t0
        d, it = e.item(mid)
        req_txt = (e.repos["9"] / "Request.md").read_text()
        check("C12 e2e — mq confirmed · acked_by decide:bundle-form (교착 없이 완료)", d == "queue_done" and it.get("status") == "confirmed"
              and it.get("acked_by") == "decide:bundle-form" and dt < 30, (d, it and it.get("status"), it and it.get("acked_by"), round(dt, 1), r.stderr[-200:]))
        check("C13 e2e — Req ✅ 완료 섹션 · 결과 줄 `승인`", f"## Req{anchor.split('Req')[1]}" in req_txt and "승인" in req_txt
              and req_txt.index("# ✅ 완료") < req_txt.index(f"## Req{anchor.split('Req')[1]}"), req_txt[-500:])
        check("C14 e2e — 묶음 폼 경로는 launch 하지 않는다(woken_at 없음)", not (it or {}).get("woken_at"), it and it.get("woken_at"))
    finally:
        e.hub.stop()
        shutil.rmtree(e.tmp, ignore_errors=True)
    print(f"\n결과: {PASS} pass / {FAIL} fail")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
