#!/usr/bin/env python3
"""test-aoa-mq-decide.py — 사람 결정은 Req 로 남고 한 번에 닫힌다 (prj3#Issue1322_3)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «결정 = Req»

무엇을 지키나
  A open        결정 Req 발급 — 대상 prj Request.md 우선 · 없으면 prj3 Request.md + `* 대상:` · 둘 다 없으면 새 파일을 만들지 않고 거부
  B decide      1회 호출 → Req ✅(결과 기록) · fbotreq 회신 · mq confirmed · decision.made 발행 · 재호출 멱등 · rejected → 🚫/dismissed
  C keep-mq     [진행] ≠ 결정 — 결정 기록 뒤 mq 를 열어 두면 launch 가 통과하고, 닫은 뒤에는 launch 가 종결 항목을 거부한다
  D moot        원천 이슈 🚫·✅·삭제 → `* 대상:` 일치 Req 역조회 → decision.moot → Req 🚫(moot) → mq dismissed · fbotreq 반려 · 무관 Req 무영향
    D9 서브 Req(`## Req80_1`)의 `* 대상:` 은 부모 Req80 을 moot 후보로 만들지 않는다 · 부모 자신의 대상은 그대로 후보 (Issue1322_7 F3)
  E anchor 필수  confirm_struct=require 에서 [컨펌] 은 --anchor(또는 사유 명시 --no-anchor) 없이 거부 · auto 에서는 수용
  F close 가드  progress close 의 confirmed 는 decide:* 행위자에게만 허용(자동 정리가 사람 응답을 위조하지 못한다)
테스트는 임시 HOME·AOA_MQ_DIR·임시 원장·임시 prj 레지스트리만 쓴다 — 실큐·실원장·실 Request.md 무접촉.
실행: python3 mcp/aoa-mq/test-aoa-mq-decide.py   (exit 0 = 전부 PASS)
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
ENQ, PROG, TOPIC, DECIDE = (HERE / "aoa-mq-enqueue.sh", HERE / "aoa-mq-progress.sh", HERE / "aoa-topic.py",
                            HERE / "aoa-mq-decide.py")
ISSUE_TX = ROOT / "sh" / "issue-tx.py"
PASS = FAIL = 0

REQ_TEMPLATE = """# Request Management
* Req HWM: {hwm}

# 📥 접수

# 🚧 처리중

# ⏸️ 보류

# ✅ 완료

# 🚫 반려
"""
ISSUE_TEMPLATE = "# Issue Management\n* Issue HWM: 9\n\n# 🚧 진행중\n\n# ✅ 완료\n\n# 🚫 취소\n"


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


class Env:
    def __init__(self):
        import yaml
        self.tmp = Path(tempfile.mkdtemp(prefix="aoa-mq-decide-"))
        self.home = self.tmp / "home"
        (self.home / ".info").mkdir(parents=True)
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        (self.home / ".info" / "__pmBasePath.txt").write_text(str(self.projects) + "\n")
        self.repos = {}
        for n, with_req in (("3", True), ("9", True), ("8", False)):
            d = self.tmp / f"repo{n}"
            d.mkdir()
            (self.projects / n).write_text(str(d) + "\n")
            (d / "Issue.md").write_text(ISSUE_TEMPLATE)
            if with_req:
                (d / "Request.md").write_text(REQ_TEMPLATE.format(hwm=4 if n == "9" else 70))
            self.repos[n] = d
        self.mq = self.tmp / "mq"
        for d in ("queue", "queue_done", "handoff"):
            (self.mq / d).mkdir(parents=True)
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
        self.stub.write_text('#!/bin/sh\nexit 0\n')
        self.stub.chmod(0o755)
        # fbot-inbox 스텁 — 호출 인자를 기록한다(실원장 무접촉)
        self.inbox_log = self.tmp / "inbox-calls.log"
        self.inbox = self.tmp / "fbot-inbox-stub.sh"
        self.inbox.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.inbox_log}"\necho \'{{"ok": true}}\'\n')
        self.inbox.chmod(0o755)

    def env(self, **kw):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("AOA_", "FBOT_", "CLAUDE_CODE_"))}
        e.update(HOME=str(self.home), AOA_MQ_DIR=str(self.mq), AOA_TOPIC_LEDGER=str(self.ledger),
                 AOA_MQ_PROJECTS_DIR=str(self.projects), AOA_TOPIC_SESSION_SEND=str(self.stub),
                 AOA_TOPIC_FBOT_INBOX=str(self.inbox), ISSUE_TX_LOCK_ROOT=str(self.tmp / "locks"),
                 AOA_DECISION_POLICY=str(ROOT / "data" / "decision-authority.yml"), AOA_MQ_LOCK_WAIT="5")
        e.update(kw)
        for k in [k for k, v in e.items() if v is None]:
            del e[k]
        return e

    def sh(self, *argv, cwd=None, **kw):
        return subprocess.run([str(a) for a in argv], cwd=cwd or self.repos["9"], env=self.env(**kw),
                              capture_output=True, text=True, timeout=120)

    def policy(self, text):
        (self.mq / "policy.yml").write_text(text)

    def open_req(self, prj, target, fbotreq, title="결정 테스트", ask="진행할까?", cat="법무", cwd=None):
        args = ["python3", DECIDE, "open", "--prj", prj, "--fbotreq", fbotreq, "--title", title, "--ask", ask,
                "--category", cat, "--json"]
        if target:
            args += ["--target", target]
        r = self.sh(*args, cwd=cwd)
        try:
            return r, json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return r, {}

    def enq_confirm(self, anchor, msg="[컨펌] [H:법무] 결정 테스트", *extra):
        r = self.sh("bash", ENQ, "--message", msg, "--due", "+0d", "--source", "test@x", "--title", "제목", "--ask", "묻는다",
                    "--anchor", anchor, "--json", *extra)
        try:
            return r, json.loads(r.stdout.strip().splitlines()[-1])["id"]
        except (ValueError, IndexError, KeyError):
            return r, None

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

    def req_text(self, prj):
        return (self.repos[prj] / "Request.md").read_text()

    def req_section(self, prj, num):
        """Req<num> 블록이 든 섹션 헤더 이름."""
        sec = None
        for ln in self.req_text(prj).splitlines():
            if ln.startswith("# "):
                sec = ln
            if ln.startswith(f"## Req{num}:") or ln.startswith(f"## Req{num} "):
                return sec
        return None

    def req_block(self, prj, num):
        out, on = [], False
        for ln in self.req_text(prj).splitlines():
            if ln.startswith("## "):
                on = ln.startswith(f"## Req{num}:") or ln.startswith(f"## Req{num} ")
            elif ln.startswith("# "):
                on = False
            if on:
                out.append(ln)
        return "\n".join(out)

    def inbox_calls(self):
        return self.inbox_log.read_text().splitlines() if self.inbox_log.is_file() else []


def main():
    e = Env()
    try:
        print("A open — 결정 Req 발급")
        r, o = e.open_req("9", "prj9#Issue5", "fbotreq-1-aaaaaaaa")
        a1 = o.get("anchor")
        check("A1 대상 prj Request.md 에 발급 (anchor = prj9#Req<N>)", r.returncode == 0 and a1 == "prj9#Req5", r.stderr[-200:] + r.stdout[-200:])
        blk = e.req_block("9", 5)
        check("A2 `* 대상:`·`* fbotreq:` 필드 저장", "* 대상: prj9#Issue5" in blk and "* fbotreq: fbotreq-1-aaaaaaaa" in blk, blk[:400])
        check("A3 접수 섹션에 놓임", e.req_section("9", 5) and "접수" in e.req_section("9", 5), e.req_section("9", 5))
        r, o = e.open_req("8", "prj8#Issue3", "fbotreq-2-bbbbbbbb")
        a2 = o.get("anchor")
        check("A4 Request.md 없는 prj → prj3 Request.md 에 발급 + 대상 필드", r.returncode == 0 and a2 == "prj3#Req71"
              and "* 대상: prj8#Issue3" in e.req_block("3", 71), (r.stderr[-200:], a2))
        check("A5 Request.md 없는 prj 에 새 파일을 만들지 않는다", not (e.repos["8"] / "Request.md").exists())
        # 둘 다 없는 경우 — prj3 의 Request.md 를 치워 본다
        keep = e.repos["3"] / "Request.md"
        saved = keep.read_text()
        keep.unlink()
        r, o = e.open_req("8", "prj8#Issue4", "fbotreq-3-cccccccc")
        check("A6 대상·prj3 모두 Request.md 없음 → 거부(rc≠0) · 새 파일 없음", r.returncode != 0 and not keep.exists()
              and not (e.repos["8"] / "Request.md").exists(), r.stderr[-200:])
        keep.write_text(saved)
        r, o = e.open_req("9", None, "fbotreq-4-dddddddd")
        check("A7 대상 이슈 미상이면 `* 대상:` 줄 없이 발급", r.returncode == 0 and "* 대상:" not in e.req_block("9", o.get("anchor", "x#Req0").split("Req")[-1]),
              e.req_block("9", 6))

        print("B decide — 한 번에 세 곳")
        r, m1 = e.enq_confirm(a1)
        check("B0 anchor 걸린 [컨펌] 등록", m1 is not None, r.stderr[-200:])
        r = e.sh("python3", DECIDE, "decide", a1, "--result", "승인 — 진행한다", "--status", "done", "--json")
        check("B1 decide rc 0", r.returncode == 0, r.stderr[-300:] + r.stdout[-200:])
        check("B2 Req ✅ 완료 섹션 · 결과 줄 기록", "완료" in (e.req_section("9", 5) or "") and "승인 — 진행한다" in e.req_block("9", 5),
              (e.req_section("9", 5), e.req_block("9", 5)[:300]))
        check("B2b 헤더 끝 ✅ 표지", e.req_block("9", 5).splitlines()[0].rstrip().endswith("✅"), e.req_block("9", 5).splitlines()[:1])
        calls = e.inbox_calls()
        check("B3 fbotreq 회신(reply --id <fbotreq> --status done)", any("reply" in c and "fbotreq-1-aaaaaaaa" in c and "--status done" in c for c in calls), calls)
        d, it = e.item(m1)
        check("B4 mq → queue_done confirmed (acked_by decide:*)", d == "queue_done" and it.get("status") == "confirmed"
              and str(it.get("acked_by", "")).startswith("decide:"), (d, (it or {}).get("status"), (it or {}).get("acked_by")))
        check("B5 decision.made 발행 (key = Req anchor)", any(x.get("key") == a1 for x in e.events("decision.made")), e.events("decision.made"))
        n_calls = len(e.inbox_calls())
        r = e.sh("python3", DECIDE, "decide", a1, "--result", "중복", "--status", "done", "--json")
        check("B6 재호출 멱등 — rc 0 · 회신 재발송 없음 · Req 결과 한 번만", r.returncode == 0 and len(e.inbox_calls()) == n_calls
              and e.req_block("9", 5).count("승인 — 진행한다") == 1 and "중복" not in e.req_block("9", 5), (r.stderr[-200:], e.inbox_calls()))
        r = e.sh("python3", DECIDE, "decide", "prj9#Req999", "--result", "x")
        check("B7 없는 Req → rc≠0", r.returncode != 0, r.stdout[-100:])
        # rejected
        r, o = e.open_req("9", "prj9#Issue6", "fbotreq-5-eeeeeeee")
        a3 = o["anchor"]
        r, m3 = e.enq_confirm(a3)
        r = e.sh("python3", DECIDE, "decide", a3, "--result", "반대 — 하지 않는다", "--status", "rejected", "--json")
        d, it = e.item(m3)
        check("B8 rejected → Req 🚫 반려 · mq dismissed · 회신 rejected",
              r.returncode == 0 and "반려" in (e.req_section("9", a3.split("Req")[1]) or "") and d == "queue_done"
              and it.get("status") == "dismissed" and any("fbotreq-5-eeeeeeee" in c and "--status rejected" in c for c in e.inbox_calls()),
              (r.stderr[-200:], e.req_section("9", a3.split("Req")[1]), d, (it or {}).get("status")))

        print("C [진행] ≠ 결정 — 순서: 결정 기록 → launch → mq close")
        r, o = e.open_req("9", "prj9#Issue7", "fbotreq-6-ffffffff")
        a4 = o["anchor"]
        r, m4 = e.enq_confirm(a4)
        # hub [진행] 흉내 — in_progress + approved_ts (승인 기록). 이것이 결정의 종결은 아니다
        qf = e.mq / "queue" / f"{m4}.json"
        it = json.loads(qf.read_text())
        it.update(status="in_progress", approved_ts="2026-11-08T10:00:00", target="prj9")
        qf.write_text(json.dumps(it, ensure_ascii=False))
        d, _ = e.item(m4)
        check("C1 [진행](in_progress) 만으로는 Req·mq 가 종결되지 않는다", d == "queue" and "접수" in (e.req_section("9", a4.split("Req")[1]) or ""),
              (d, e.req_section("9", a4.split("Req")[1])))
        r = e.sh("python3", DECIDE, "decide", a4, "--result", "승인 후 실행", "--keep-mq", "--json")
        d, it = e.item(m4)
        check("C2 --keep-mq — Req ✅ · 회신 · mq 는 열려 있다(in_progress 유지)", r.returncode == 0 and d == "queue" and it.get("status") == "in_progress"
              and "완료" in (e.req_section("9", a4.split("Req")[1]) or ""), (r.stderr[-200:], d, (it or {}).get("status")))
        lr = e.sh("bash", PROG, "launch", m4, "--dry-run", cwd=e.repos["9"])
        check("C3 결정 기록 뒤에도 launch(dry) 통과 — 승인 후 실행 경로", lr.returncode == 0 and "dry-run" in lr.stdout, (lr.stdout + lr.stderr)[-300:])
        r = e.sh("python3", DECIDE, "decide", a4, "--result", "몸체 종료", "--json")
        d, it = e.item(m4)
        check("C4 몸체 종료 때 재호출 — mq 만 닫힌다(Req 결과 불변)", r.returncode == 0 and d == "queue_done" and it.get("status") == "confirmed"
              and "몸체 종료" not in e.req_block("9", a4.split("Req")[1]), (r.stderr[-200:], d))
        lr = e.sh("bash", PROG, "launch", m4, "--dry-run", cwd=e.repos["9"])
        check("C5 종결 항목 launch 는 거부(무실행)", lr.returncode != 0 and "종결" in (lr.stdout + lr.stderr), (lr.stdout + lr.stderr)[-200:])

        print("D moot — 원천 소멸 → Req 반려 → mq dismissed")
        r, o = e.open_req("9", "prj9#Issue20", "fbotreq-7-11111111")
        d1 = o["anchor"]
        r, md1 = e.enq_confirm(d1)
        r, o = e.open_req("9", "prj9#Issue21", "fbotreq-8-22222222")
        d2 = o["anchor"]
        r, md2 = e.enq_confirm(d2)
        r, o = e.open_req("8", "prj8#Issue30", "fbotreq-9-33333333")
        d3 = o["anchor"]
        r, md3 = e.enq_confirm(d3)
        calls0 = len(e.inbox_calls())
        r = e.sh("python3", TOPIC, "publish", "issue.cancelled", "--issue", "Issue20", "--key", "@auto", "--source", "test", "--message", "취소 Issue20")
        d, it = e.item(md1)
        n1 = d1.split("Req")[1]
        check("D1 issue.cancelled → Req 🚫 반려(moot 결과)", "반려" in (e.req_section("9", n1) or "") and "moot" in e.req_block("9", n1),
              (r.stderr[-200:], e.req_section("9", n1), e.req_block("9", n1)[:300]))
        check("D2 mq dismissed (queue_done)", d == "queue_done" and it.get("status") == "dismissed", (d, (it or {}).get("status")))
        check("D3 decision.moot 발행 (key = Req)", any(x.get("key") == d1 for x in e.events("decision.moot")), e.events("decision.moot"))
        check("D4 fbotreq 회신 rejected(moot)", any("fbotreq-7-11111111" in c and "--status rejected" in c for c in e.inbox_calls()[calls0:]),
              e.inbox_calls()[calls0:])
        dd2, _ = e.item(md2)
        check("D5 다른 대상 Req·mq 는 무영향", dd2 == "queue" and "접수" in (e.req_section("9", d2.split("Req")[1]) or ""))
        e.sh("python3", TOPIC, "publish", "issue.closed", "--issue", "Issue21", "--key", "@auto", "--source", "test", "--message", "종결 Issue21")
        dd2, it2 = e.item(md2)
        check("D6 issue.closed 도 대상 Req 를 moot 처리", dd2 == "queue_done" and "반려" in (e.req_section("9", d2.split("Req")[1]) or ""),
              (dd2, e.req_section("9", d2.split("Req")[1])))
        # prj3 에 발급된 Req(대상 prj8#Issue30) — 이벤트는 prj8 의 것이고 Req 는 prj3 장부에 있다
        e.sh("python3", TOPIC, "publish", "issue.cancelled", "--prj", "8", "--issue", "Issue30", "--key", "@auto", "--source", "test", "--message", "취소 Issue30",
             cwd=e.repos["8"])
        dd3, _ = e.item(md3)
        check("D7 prj3 장부(대상 필드 Req)도 역조회된다", dd3 == "queue_done" and "반려" in (e.req_section("3", d3.split("Req")[1]) or ""),
              (dd3, e.req_section("3", d3.split("Req")[1])))
        # 이미 ✅ 인 Req 는 건드리지 않는다
        n_events = len(e.events("decision.moot"))
        e.sh("python3", TOPIC, "publish", "issue.removed", "--issue", "Issue5", "--key", "@auto", "--source", "test", "--message", "삭제 Issue5")
        check("D8 이미 결정된(✅) Req 는 moot 대상 아님", len(e.events("decision.moot")) == n_events and "완료" in (e.req_section("9", "5") or ""))

        # 서브 Req 의 대상 줄이 부모 번호로 귀속돼 부모가 반려 후보가 되던 결함(Issue1322_7 F3) — 순수 함수로 격리 검증(실큐·원장 무접촉)
        import importlib.util
        spec = importlib.util.spec_from_file_location("aoa_topic_under_test", TOPIC)
        eng = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(eng)
        sub_repo = e.tmp / "subrepo"
        sub_repo.mkdir()
        (sub_repo / "Request.md").write_text(
            "# 📥 접수\n\n## Req80: 부모\n* 대상: prj9#Issue1\n\n## Req80_1: 손으로 쓴 서브\n* 대상: prj9#Issue77\n\n# ✅ 완료\n")
        fake = {"9": str(sub_repo)}
        got_sub = [x["req"] for x in eng.moot_items("issue.cancelled", {"key": "prj9#Issue77"}, fake)]
        got_parent = [x["req"] for x in eng.moot_items("issue.cancelled", {"key": "prj9#Issue1"}, fake)]
        check("D9 서브 Req 대상(Issue77) 소멸 → 부모 Req80 은 후보 아님", got_sub == [], got_sub)
        check("D9b 부모 Req80 자신의 대상(Issue1) 소멸 → 부모만 후보(불변)", got_parent == ["prj9#Req80"], got_parent)

        # D10 — moot 뒤 mq close 만 실패해도 재호출로 복구된다(Issue1332) — close 실패는 AOA_DECIDE_PROGRESS 스텁으로 주입(실 progress 무접촉)
        r, o = e.open_req("9", "prj9#Issue40", "fbotreq-10-44444444")
        d10 = o["anchor"]
        n10 = d10.split("Req")[1]
        r, md10 = e.enq_confirm(d10)
        failer = e.tmp / "progress-fail-stub.sh"
        failer.write_text("#!/bin/sh\necho 'stub close 실패' >&2\nexit 1\n")
        failer.chmod(0o755)
        noop = e.tmp / "progress-noop-stub.sh"          # bind 채널(발행 시점 자동 close)을 무력화 — 발행은 rc 0 인데 mq 는 열려 있는 상황
        noop.write_text("#!/bin/sh\nexit 0\n")
        noop.chmod(0o755)
        r = e.sh("python3", DECIDE, "moot", d10, "--because", "Issue40 취소", "--json", AOA_DECIDE_PROGRESS=str(failer),
                 AOA_TOPIC_MQ_PROGRESS=str(noop))
        d, it = e.item(md10)
        check("D10a moot 중 close 실패 → rc 5 · Req 는 이미 🚫(moot) · mq 는 queue 에 남음",
              r.returncode == 5 and "반려" in (e.req_section("9", n10) or "") and d == "queue", (r.returncode, r.stderr[-200:], d))
        blk_before, n_moot, n_calls = e.req_block("9", n10), len(e.events("decision.moot")), len(e.inbox_calls())
        r = e.sh("python3", DECIDE, "moot", d10, "--because", "Issue40 취소", "--json")
        d, it = e.item(md10)
        check("D10b 재호출 → mq 만 dismissed(acked_by auto:moot) · rc 0", r.returncode == 0 and d == "queue_done"
              and (it or {}).get("status") == "dismissed" and str((it or {}).get("acked_by", "")).startswith("auto:moot"),
              (r.returncode, r.stderr[-200:], d, (it or {}).get("status"), (it or {}).get("acked_by")))
        check("D10c 재호출은 Req 블록 불변 · decision.moot 재발행 없음 · fbotreq 재회신 없음",
              e.req_block("9", n10) == blk_before and len(e.events("decision.moot")) == n_moot and len(e.inbox_calls()) == n_calls,
              (e.req_block("9", n10) == blk_before, len(e.events("decision.moot")), n_moot, len(e.inbox_calls()), n_calls))
        r = e.sh("python3", DECIDE, "moot", d10, "--because", "Issue40 취소", "--json")
        check("D10d 세 번째 호출은 할 일 없음 — rc 0 · skipped", r.returncode == 0 and "skipped" in r.stdout, r.stdout[-200:])
        # 사람 결정(decide rejected)으로 종결된 Req 의 열린 mq 는 moot 재호출이 닫지 않는다 — moot 표지가 없으므로
        r, o = e.open_req("9", "prj9#Issue41", "fbotreq-11-55555555")
        d11 = o["anchor"]
        r, md11 = e.enq_confirm(d11)
        e.sh("python3", DECIDE, "decide", d11, "--result", "반대", "--status", "rejected", "--keep-mq", "--json")
        r = e.sh("python3", DECIDE, "moot", d11, "--because", "Issue41 취소", "--json")
        d, it = e.item(md11)
        check("D10e 사람이 반려한 Req(moot 표지 없음)에 moot 재호출 → mq 불변", r.returncode == 0 and d == "queue" and "skipped" in r.stdout,
              (r.returncode, d, r.stdout[-200:]))

        print("E anchor 필수화 (confirm_struct=require)")
        e.policy("confirm_struct: require\n")
        r = e.sh("bash", ENQ, "--message", "[컨펌] [H:법무] 앵커 없음", "--due", "+0d", "--source", "t@x", "--title", "제목", "--ask", "묻는다", "--json")
        check("E1 require + anchor 없는 [컨펌] 거부 (사유에 anchor)", r.returncode != 0 and "anchor" in r.stderr, r.stderr[-200:])
        r = e.sh("bash", ENQ, "--message", "[컨펌] [H:법무] 앵커 있음", "--due", "+0d", "--source", "t@x", "--title", "제목", "--ask", "묻는다",
                 "--anchor", "prj9#Req5", "--json")
        check("E2 require + anchor 있으면 수용", r.returncode == 0, r.stderr[-200:])
        r = e.sh("bash", ENQ, "--message", "[컨펌] [H:방침] 원천 없음", "--due", "+0d", "--source", "t@x", "--title", "제목", "--ask", "묻는다",
                 "--no-anchor", "방침 추천 — 원천 이슈 없음", "--json")
        try:
            nid = json.loads(r.stdout.strip().splitlines()[-1])["id"]
        except (ValueError, IndexError, KeyError):
            nid = None
        _, nit = e.item(nid)
        check("E3 --no-anchor <사유> 는 사유가 기록되며 수용", r.returncode == 0 and nit and "원천 이슈 없음" in str(nit.get("anchor_none", "")), r.stderr[-200:])
        r = e.sh("bash", ENQ, "--message", "[컨펌] [H:방침] 사유 없음", "--due", "+0d", "--source", "t@x", "--title", "제목", "--ask", "묻는다",
                 "--no-anchor", "", "--json")
        check("E4 빈 사유 --no-anchor 거부", r.returncode != 0, r.stderr[-200:])
        r = e.sh("bash", ENQ, "--message", "일반 리마인더", "--due", "+3d", "--source", "t@x", "--json")
        check("E5 [컨펌] 이 아닌 항목은 anchor 불필요", r.returncode == 0, r.stderr[-200:])
        r = e.sh("bash", ENQ, "--message", "[컨펌] [H:법무] 둘 다", "--due", "+0d", "--source", "t@x", "--title", "제목", "--ask", "묻는다",
                 "--anchor", "prj9#Req5", "--no-anchor", "사유", "--json")
        check("E6 --anchor 와 --no-anchor 동시 지정 거부", r.returncode != 0, r.stderr[-200:])
        e.policy("confirm_struct: auto\n")
        r = e.sh("bash", ENQ, "--message", "[컨펌] [H:법무] auto 모드", "--due", "+0d", "--source", "t@x", "--json")
        check("E7 auto 모드는 종전대로 anchor 없이 수용", r.returncode == 0, r.stderr[-200:])

        print("F close 가드 — confirmed 는 decide:* 만")
        r, mf = e.enq_confirm("prj9#Req5", "[컨펌] [H:법무] F 가드")
        r1 = e.sh("bash", PROG, "close", mf, "--status", "confirmed", "--by", "auto:source-closed", "--note", "위조")
        d, _ = e.item(mf)
        check("F1 auto 행위자의 confirmed 거부 (큐에 남음)", r1.returncode != 0 and d == "queue", (r1.stderr[-200:], d))
        r2 = e.sh("bash", PROG, "close", mf, "--status", "confirmed", "--by", "decide:test", "--note", "사람 결정")
        d, it = e.item(mf)
        check("F2 decide:* 행위자의 confirmed 허용", r2.returncode == 0 and d == "queue_done" and it.get("status") == "confirmed", (r2.stderr[-200:], d))

        print("G 동시성·재호출·단계 복구 (codex 리뷰 반영)")
        fail_inbox = e.tmp / "fbot-inbox-fail.sh"
        fail_inbox.write_text('#!/bin/sh\nexit 1\n')
        fail_inbox.chmod(0o755)
        fail_prog = e.tmp / "progress-fail.sh"
        fail_prog.write_text('#!/bin/sh\nexit 1\n')
        fail_prog.chmod(0o755)

        # G1 — 동시 decide(done) vs decide(rejected): 전이는 한 번, 결과 줄 1개, 블록 1개
        r, o = e.open_req("9", "prj9#Issue60", "fbotreq-60-aaaaaaaa")
        a60 = o["anchor"]; n60 = int(a60.split("Req")[1])
        e.inbox_log.write_text("")
        procs = [subprocess.Popen(["python3", str(DECIDE), "decide", a60, "--result", f"동시{i}", "--status", st, "--json"],
                                  env=e.env(), cwd=e.repos["9"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for i, st in enumerate(("done", "rejected"))]
        outs = [p_.communicate(timeout=120) for p_ in procs]
        blk = e.req_block("9", n60)
        check("G1 동시 decide — 결과 줄 1개·블록 1개·종결 섹션 1곳", blk.count("* 결과") == 1 and e.req_text("9").count(f"## Req{n60}:") == 1
              and e.req_section("9", n60) in ("# ✅ 완료", "# 🚫 반려"), (blk[-300:], e.req_section("9", n60)))
        check("G1b 동시 decide — fbotreq 회신 1회", len([c for c in e.inbox_calls() if "reply" in c]) == 1, e.inbox_calls())

        # G2 — 종결 뒤 반대 상태 재호출 거부 + mq 상태가 저장 상태를 따른다
        r, o = e.open_req("9", "prj9#Issue61", "fbotreq-61-bbbbbbbb")
        a61 = o["anchor"]
        r, mq61 = e.enq_confirm(a61, "[컨펌] [H:법무] G2")
        r1 = e.sh("python3", DECIDE, "decide", a61, "--result", "반려", "--status", "rejected", "--keep-mq", "--json")
        r2 = e.sh("python3", DECIDE, "decide", a61, "--result", "뒤집기", "--status", "done", "--json")
        check("G2 종결된 Req 를 반대 상태로 재결정 거부(rc 2)", r1.returncode == 0 and r2.returncode == 2, (r1.stderr[-150:], r2.stderr[-150:]))
        r3 = e.sh("python3", DECIDE, "decide", a61, "--result", "재호출", "--json")        # 상태 미지정 재호출 — 저장 상태(반려)를 따른다
        d, it = e.item(mq61)
        check("G2b 상태 미지정 재호출은 저장 상태로 mq dismissed", r3.returncode == 0 and d == "queue_done" and it.get("status") == "dismissed", (r3.stderr[-150:], d, it and it.get("status")))

        # G3 — 회신 실패 → rc 5, 재호출이 회신 재시도 + decision.made 발행
        r, o = e.open_req("9", "prj9#Issue62", "fbotreq-62-cccccccc")
        a62 = o["anchor"]
        r1 = e.sh("python3", DECIDE, "decide", a62, "--result", "승인", "--json", AOA_TOPIC_FBOT_INBOX=str(fail_inbox))
        e.inbox_log.write_text("")
        r2 = e.sh("python3", DECIDE, "decide", a62, "--result", "승인", "--json")
        check("G3 회신 실패는 rc 5 로 드러나고 재호출이 회신을 재시도한다", r1.returncode == 5 and r2.returncode == 0
              and len([c for c in e.inbox_calls() if "fbotreq-62-cccccccc" in c]) == 1, (r1.returncode, r2.returncode, e.inbox_calls()))
        check("G3b decision.made 는 재호출까지 포함해 1건", len([ev for ev in e.events("decision.made") if ev.get("key") == a62]) == 1,
              [ev.get("key") for ev in e.events("decision.made")])

        # G4 — mq close 실패 시 수명 이벤트 보류, 재호출이 confirmed 로 복구
        r, o = e.open_req("9", "prj9#Issue63", "fbotreq-63-dddddddd")
        a63 = o["anchor"]
        r, mq63 = e.enq_confirm(a63, "[컨펌] [H:법무] G4")
        r1 = e.sh("python3", DECIDE, "decide", a63, "--result", "승인", "--json", AOA_DECIDE_PROGRESS=str(fail_prog))
        evs = [ev for ev in e.events("req.closed") if "Req" + a63.split("Req")[1] in json.dumps(ev, ensure_ascii=False)]
        check("G4 close 실패 → rc 5 · req.closed 보류", r1.returncode == 5 and not evs, (r1.returncode, evs))
        r2 = e.sh("python3", DECIDE, "decide", a63, "--result", "승인", "--json")
        d, it = e.item(mq63)
        check("G4b 재호출이 mq 를 confirmed 로 복구", r2.returncode == 0 and d == "queue_done" and it.get("status") == "confirmed", (r2.stderr[-150:], d, it and it.get("status")))

        # G5 — --same-mq 연결 요청도 결정 회신을 받는다 (link)
        r, o = e.open_req("9", "prj9#Issue64", "fbotreq-64-eeeeeeee")
        a64 = o["anchor"]
        rl = e.sh("python3", DECIDE, "link", a64, "--fbotreq", "fbotreq-65-ffffffff", "--json")
        e.inbox_log.write_text("")
        e.sh("python3", DECIDE, "decide", a64, "--result", "승인", "--json")
        calls = e.inbox_calls()
        check("G5 link 한 요청에도 회신 (두 fbotreq 모두)", rl.returncode == 0 and any("fbotreq-64-eeeeeeee" in c for c in calls)
              and any("fbotreq-65-ffffffff" in c for c in calls), (rl.stderr[-150:], calls))
        rl2 = e.sh("python3", DECIDE, "link", a64, "--fbotreq", "fbotreq-66-99999999", "--json")
        check("G5b 종결된 Req 에는 link 거부", rl2.returncode == 3, rl2.stderr[-150:])

        # H — 회신 body 강화 + 선택지형 질문에 단어만 온 결과의 경고 (prj3#Issue1404)
        r, o = e.open_req("9", "prj9#Issue70", "fbotreq-70-aaaaaaaa", title="발행 방식", ask="발행 방식 택일 — 1) 즉시 2) 주말 묶음", cat="브랜드")
        a70 = o["anchor"]
        r, mq70 = e.enq_confirm(a70, "[컨펌] [H:브랜드] H1")
        e.inbox_log.write_text("")
        rh = e.sh("python3", DECIDE, "decide", a70, "--result", "승인", "--json")
        call = next((c for c in e.inbox_calls() if "fbotreq-70-aaaaaaaa" in c), "")
        check("H1 회신 body 에 anchor 가 실린다(«승인» 한 단어 금지)", a70 in call and "--body" in call, call)
        check("H2 회신 body 에 mq id·결정 대상 요지(질문 머리)가 실린다", mq70 in call and "택일" in call, call)
        check("H3 사람 결정 표지 — reply 에 --decision-anchor <Req> · --decision-mq <id>",
              f"--decision-anchor {a70}" in call and f"--decision-mq {mq70}" in call, call)
        check("H4 선택지형 질문 + 단어 하나 → stderr 경고(차단 없음 rc 0) · 결과 줄 표지",
              rh.returncode == 0 and "선택지" in rh.stderr and "선택지" in e.req_block("9", a70.split("Req")[1]), (rh.returncode, rh.stderr[-200:]))
        r, o = e.open_req("9", "prj9#Issue71", "fbotreq-71-bbbbbbbb", title="발행 방식", ask="발행 방식 택일 — 1) 즉시 2) 주말 묶음", cat="브랜드")
        a71 = o["anchor"]
        e.inbox_log.write_text("")
        rh2 = e.sh("python3", DECIDE, "decide", a71, "--result", "1) 즉시 발행", "--json")
        check("H5 선택지를 구체로 적은 결과는 경고 없음", rh2.returncode == 0 and "선택지" not in rh2.stderr, rh2.stderr[-200:])
        r, o = e.open_req("9", "prj9#Issue72", "fbotreq-72-cccccccc", title="예산 집행", ask="예산 3백만원 집행 승인?", cat="비용")
        a72 = o["anchor"]
        rh3 = e.sh("python3", DECIDE, "decide", a72, "--result", "승인", "--json")
        check("H6 예/아니오 질문에 «승인» 은 정상 — 경고 없음", rh3.returncode == 0 and "선택지" not in rh3.stderr, rh3.stderr[-200:])
        r, o = e.open_req("9", "prj9#Issue73", "fbotreq-73-dddddddd", title="긴 결과", ask="질문", cat="법무")
        a73 = o["anchor"]
        e.inbox_log.write_text("")
        e.sh("python3", DECIDE, "decide", a73, "--result", "가" * 700, "--json")
        call73 = next((c for c in e.inbox_calls() if "fbotreq-73-dddddddd" in c), "")
        body73 = call73.split("--body ", 1)[-1].split(" --no-spawn")[0]
        check("H7 긴 결과여도 body 는 400자 안 · anchor 머리는 보존", len(body73) <= 400 and a73 in body73, (len(body73), body73[:80]))
    finally:
        shutil.rmtree(e.tmp, ignore_errors=True)
    print(f"\n{PASS} pass · {FAIL} fail")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
