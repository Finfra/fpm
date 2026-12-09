#!/usr/bin/env python3
"""test-aoa-mq-bind.py — mq 항목이 원천 수명에 매달린다 (prj3#Issue1322_2)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md

무엇을 지키나
  A 스키마  enqueue --anchor(형식 검증만) · --wait-on(→ waiting+event) · --recheck
  B 원천 소멸 → close  anchor 정확 키 == 이벤트 key 이면 dismissed · auto:source-closed · 근거 note (queue_done 보존)
  C 대기 이벤트 → resume  wait_on 일치만 resume · 키 불일치 무시 · 옛 wait_for mq:<id> 읽기 호환
  D 중복 방지  같은 이벤트 재발행은 항목을 두 번 건드리지 않는다(topic:delivered 선점)
  E mq.closed  progress close / MCP ack 가 종결을 이벤트로 남긴다(옛 wait_for mq: 대체)
  F 판정 함수  waiting-human --json — due 만 센다(waiting·pending 제외) · wait_kind 파생 · 계약 필드
  H digest  «사람 결정 대기» 절이 판정 함수 숫자를 옮기고 «자동 정리» 절이 bind 가 닫은 항목을 보인다
  G 격리 가드  AOA_MQ_DIR 만 임시이고 원장이 실물이면 mq.closed 를 발행하지 않는다(테스트가 실원장을 안 더럽힌다)
테스트는 임시 HOME·AOA_MQ_DIR·임시 원장·임시 prj 레지스트리만 쓴다 — 실큐·실원장 무접촉(prj3#Issue1305·1316 교훈).
실행: python3 mcp/aoa-mq/test-aoa-mq-bind.py   (exit 0 = 전부 PASS)
"""
import importlib.util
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
ENQ, PROG, TOPIC, JUDGE, SRV = (HERE / "aoa-mq-enqueue.sh", HERE / "aoa-mq-progress.sh", HERE / "aoa-topic.py",
                                HERE / "aoa-mq-judge.py", HERE / "server.py")
PASS = FAIL = 0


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
        self.tmp = Path(tempfile.mkdtemp(prefix="aoa-mq-bind-"))
        self.home = self.tmp / "home"
        (self.home / ".info").mkdir(parents=True)
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        (self.home / ".info" / "__pmBasePath.txt").write_text(str(self.projects) + "\n")
        self.repo = self.tmp / "repo9"
        self.repo.mkdir()
        (self.projects / "9").write_text(str(self.repo) + "\n")
        (self.repo / "Issue.md").write_text("# Issue Management\n* Issue HWM: 9\n\n# 🚧 진행중\n\n# ✅ 완료\n\n# 🚫 취소\n")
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

    def env(self, **kw):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("AOA_", "FBOT_", "CLAUDE_CODE_"))}
        e.update(HOME=str(self.home), AOA_MQ_DIR=str(self.mq), AOA_TOPIC_LEDGER=str(self.ledger),
                 AOA_MQ_PROJECTS_DIR=str(self.projects), AOA_TOPIC_SESSION_SEND=str(self.stub),
                 AOA_DECISION_POLICY=str(ROOT / "data" / "decision-authority.yml"), AOA_MQ_LOCK_WAIT="5")
        e.update(kw)
        for k in [k for k, v in e.items() if v is None]:
            del e[k]
        return e

    def sh(self, *argv, cwd=None, **kw):
        return subprocess.run([str(a) for a in argv], cwd=cwd or self.repo, env=self.env(**kw),
                              capture_output=True, text=True, timeout=120)

    def enq(self, message, *extra, **kw):
        r = self.sh("bash", ENQ, "--message", message, "--due", "+3d", "--source", "test", "--json", *extra, **kw)
        try:
            return r, json.loads(r.stdout.strip().splitlines()[-1])["id"]
        except (ValueError, IndexError, KeyError):
            return r, None

    def pub(self, topic, issue=None, key=None, **kw):
        args = ["python3", TOPIC, "publish", topic, "--source", "test", "--message", f"{topic} {key or issue}"]
        if issue:
            args += ["--issue", issue]
        if key:
            args += ["--key", key]
        return self.sh(*args, **kw)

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


CONFIRM = "[컨펌] [H:배포] 테스트 결정"


def main():
    e = Env()
    try:
        print("A 스키마")
        r, a1 = e.enq(CONFIRM + " A1", "--anchor", "prj9#Issue5")
        _, it = e.item(a1)
        check("A1 --anchor 저장 (confirm)", r.returncode == 0 and it and it.get("anchor") == "prj9#Issue5", r.stderr[-200:])
        r, _bad = e.enq("형식 오류", "--anchor", "이슈5")
        check("A2 anchor 형식 오류 거부", r.returncode != 0 and "anchor" in r.stderr, r.stderr[-200:])
        r, a_req = e.enq("req 앵커", "--anchor", "prj9#Req3")
        r2, a_fb = e.enq("fbotreq 앵커", "--anchor", "fbotreq-20261108-0001")
        check("A3 Req·fbotreq 앵커 허용", a_req and a_fb, r.stderr[-120:] + r2.stderr[-120:])
        r, a_none = e.enq("anchor 없음(필수화 금지)")
        _, it = e.item(a_none)
        check("A4 anchor 없는 항목도 등록된다", r.returncode == 0 and it and "anchor" not in it)
        r, w1 = e.enq("대기 항목", "--wait-on", "issue.closed:prj9#Issue7", "--recheck", "+5d")
        _, it = e.item(w1)
        check("A5 --wait-on → waiting · wait_from pending · wait_on 배열 · recheck_ts",
              it and it.get("status") == "waiting" and it.get("wait_from") == "pending"
              and it.get("wait_on") == [{"topic": "issue.closed", "key": "prj9#Issue7"}] and it.get("recheck_ts"),
              json.dumps(it, ensure_ascii=False)[:300])
        r, w2 = e.enq("키 없는 대기", "--wait-on", "release.done:fCap-1,dispatch.done")
        _, it = e.item(w2)
        check("A6 여러 조건(OR) · key 생략 허용", it and it.get("wait_on") == [{"topic": "release.done", "key": "fCap-1"}, {"topic": "dispatch.done"}],
              json.dumps((it or {}).get("wait_on")))
        r, _x = e.enq("미등록 토픽", "--wait-on", "no.such.topic:k")
        check("A7 미등록 토픽 대기 거부", r.returncode != 0 and "토픽" in r.stderr, r.stderr[-160:])

        print("B 원천 소멸 → close")
        r, b_sc = e.enq("일반 항목 B", "--anchor", "prj9#Issue6")
        r = e.pub("issue.cancelled", issue="Issue5", key="@auto")
        d, it = e.item(a1)
        check("B1 취소 → 매달린 [컨펌] 이 queue_done 으로", d == "queue_done" and it.get("status") == "dismissed", f"{d} {r.stderr[-200:]}")
        check("B2 acked_by·dismissed_by = auto:source-closed",
              it and it.get("acked_by") == "auto:source-closed" and it.get("dismissed_by") == "auto:source-closed")
        check("B3 ack_note 에 근거(토픽·key·anchor)", it and "auto:source-closed" in it.get("ack_note", "") and "issue.cancelled" in it["ack_note"]
              and "prj9#Issue5" in it["ack_note"], (it or {}).get("ack_note"))
        d6, _ = e.item(b_sc)
        check("B4 다른 anchor 는 안 닫힘", d6 == "queue", d6)
        d0, _ = e.item(a_none)
        check("B5 anchor 없는 항목은 안 닫힘", d0 == "queue")
        e.pub("issue.closed", issue="Issue6", key="@auto")
        d6, it = e.item(b_sc)
        check("B6 종결(issue.closed)도 anchor 를 닫는다", d6 == "queue_done" and it.get("status") == "dismissed", d6)
        r, b_req = e.enq("Req 앵커 B", "--anchor", "prj9#Req4")
        e.pub("req.rejected", issue="Req4", key="@auto")
        d, _ = e.item(b_req)
        check("B7 req.rejected → Req anchor close", d == "queue_done")
        r, b_rm = e.enq("삭제 앵커", "--anchor", "prj9#Issue8")
        e.pub("issue.removed", issue="Issue8", key="@auto")
        d, _ = e.item(b_rm)
        check("B8 issue.removed → anchor close", d == "queue_done")

        print("C 대기 이벤트 → resume")
        e.pub("issue.closed", issue="Issue" + "99", key="@auto")
        d, it = e.item(w1)
        check("C1 key 불일치 이벤트는 무시", d == "queue" and it.get("status") == "waiting", (it or {}).get("status"))
        e.pub("issue.closed", issue="Issue7", key="@auto")
        d, it = e.item(w1)
        check("C2 wait_on 일치 → resume (원래 상태 pending 복귀)", d == "queue" and it.get("status") == "pending"
              and "wait_on" not in it and "recheck_ts" not in it, json.dumps(it, ensure_ascii=False)[:300])
        check("C3 last_wait.via = bind:토픽", ((it or {}).get("last_wait") or {}).get("via") == "bind:issue.closed", json.dumps((it or {}).get("last_wait")))
        e.pub("release.done", key="fCap-1")
        d, it = e.item(w2)
        check("C4 key 없는 조건 포함 OR — release.done:fCap-1 일치로 resume", it and it.get("status") == "pending")
        r, w3 = e.enq("대기 + 앵커", "--wait-on", "release.done:fCap-2", "--anchor", "prj9#Issue11")
        e.pub("issue.cancelled", issue="Issue11", key="@auto")
        d, _ = e.item(w3)
        check("C5 대기 중이어도 anchor 소멸이면 close", d == "queue_done", d)
        r, w4 = e.enq("옛 wait_for", "--wait-on", "dispatch.done")
        wr = e.sh("bash", PROG, "wait", a_none, "--for", f"mq:{w4}")
        e.sh("bash", PROG, "close", w4, "--status", "dismissed", "--by", "test", "--note", "t")
        d, it = e.item(a_none)
        check("C6 옛 wait_for mq:<id> — 선행 close 의 mq.closed 로 resume", it and it.get("status") == "pending", f"{wr.stderr[-120:]} {(it or {}).get('status')}")

        print("D 중복 방지")
        r, d1 = e.enq("중복 확인", "--anchor", "prj9#Issue20")
        e.pub("issue.cancelled", issue="Issue20", key="@auto")
        _, it1 = e.item(d1)
        r = e.pub("issue.cancelled", issue="Issue20", key="@auto")
        _, it2 = e.item(d1)
        check("D1 같은 이벤트 재발행은 항목을 다시 건드리지 않는다", it1 == it2 and r.returncode == 0, r.stderr[-120:])

        print("E mq.closed")
        evs = e.events("mq.closed")
        ids = [x.get("key") for x in evs]
        check("E1 progress close → mq.closed 발행", w4 in ids, str(ids))
        r, e2 = e.enq("ack 대상")
        r = e.sh("python3", "-c", textwrap.dedent(f"""
            import importlib.util, json
            spec = importlib.util.spec_from_file_location("srv", "{SRV}"); m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            print(m.t_ack({{"id": "{e2}", "status": "dismissed", "note": "t"}}))
        """))
        ids = [x.get("key") for x in e.events("mq.closed")]
        check("E2 MCP ack → mq.closed 발행", e2 in ids, f"{r.stdout[-120:]} {r.stderr[-160:]} {ids}")

        print("F 판정 함수")
        # 격리: 큐를 비우고 상태별 1건씩 직접 구성
        for p in (e.mq / "queue").glob("*.json"):
            p.unlink()
        now = "2026-11-08T12:00:00"

        def put(iid, **kw):
            base = {"id": iid, "type": "scheduled", "kind": "pre", "created_ts": "2026-11-01T09:00:00", "ask_count": 3,
                    "message": kw.pop("message", f"msg {iid}"), "source": "t", "due_ts": "2026-11-02T09:00:00", "status": "pending"}
            base.update(kw)
            (e.mq / "queue" / f"{iid}.json").write_text(json.dumps(base, ensure_ascii=False))
        put("f-confirm-due", message=CONFIRM + " F", anchor="prj3#Req80")
        put("f-human-due", message="[사람] 해야 할 일")
        put("f-needs-due", needs_human=["decide:x"])
        put("f-plain-due", message="일반 예약")
        put("f-pending-future", message=CONFIRM + " 미래", due_ts="2999-01-01T09:00:00")
        put("f-wait-event", message=CONFIRM + " 대기E", status="waiting", wait_from="pending",
            wait_on=[{"topic": "release.done"}], recheck_ts="2999-01-01T09:00:00")
        put("f-wait-time", message=CONFIRM + " 대기T", status="waiting", wait_from="pending",
            wait_for="외부 확인", recheck_ts="2999-01-01T09:00:00")
        put("f-wait-legacy-mq", message="레거시", status="waiting", wait_from="pending", wait_for="mq:abc", recheck_ts="2999-01-01T09:00:00")
        put("f-inprog", message=CONFIRM + " 진행", status="in_progress")
        r = e.sh("python3", JUDGE, "waiting-human", "--json")
        try:
            j = json.loads(r.stdout)
        except ValueError:
            j = {}
        check("F1 JSON 계약 필드", set(j) >= {"human_waiting", "by_state", "items"} and
              set(j.get("by_state", {})) >= {"due", "waiting_event", "waiting_time", "pending", "in_progress", "done_unacked"}, r.stdout[:300] + r.stderr[-200:])
        check("F2 human_waiting = due 인 [컨펌]·[사람]·needs_human 만 (3)", j.get("human_waiting") == 3, str(j.get("human_waiting")))
        bs = j.get("by_state", {})
        check("F3 by_state 분해", bs.get("due") == 4 and bs.get("waiting_event") == 2 and bs.get("waiting_time") == 1
              and bs.get("pending") == 1 and bs.get("in_progress") == 1, json.dumps(bs))
        items = {x["id"]: x for x in j.get("items", [])}
        check("F4 항목 필드 계약", set(items.get("f-confirm-due", {})) >= {"id", "state", "wait_kind", "kinds", "anchor", "wait_on", "age_h", "ask_count", "message"},
              json.dumps(items.get("f-confirm-due"), ensure_ascii=False)[:300])
        check("F5 kinds 판정", items["f-confirm-due"]["kinds"] == ["confirm"] and items["f-human-due"]["kinds"] == ["human"]
              and items["f-needs-due"]["kinds"] == ["needs_human"], json.dumps({k: v["kinds"] for k, v in items.items()}))
        check("F6 wait_kind 파생 — wait_on 있음=event · 없음=time · 옛 wait_for mq:=event",
              items["f-wait-event"]["wait_kind"] == "event" and items["f-wait-time"]["wait_kind"] == "time"
              and items["f-wait-legacy-mq"]["wait_kind"] == "event" and items["f-confirm-due"]["wait_kind"] is None,
              json.dumps({k: v["wait_kind"] for k, v in items.items()}))
        check("F7 옛 wait_for mq:<id> → wait_on 읽기 호환", items["f-wait-legacy-mq"]["wait_on"] == [{"topic": "mq.closed", "key": "abc"}],
              json.dumps(items["f-wait-legacy-mq"]["wait_on"]))
        check("F8 waiting 은 human_waiting 에 안 센다", items["f-wait-event"]["state"] == "waiting" and "f-wait-event" in items)

        print("H digest")
        dg = e.sh("bash", HERE / "aoa-mq-digest.sh")
        md = (e.mq / "Aoa-mq-list.md").read_text() if (e.mq / "Aoa-mq-list.md").is_file() else ""
        check("H1 «사람 결정 대기» 절 = 판정 함수 숫자", "## 사람 결정 대기" in md and "사람 결정 대기 3건" in md, f"rc={dg.returncode} {dg.stderr[-160:]} {md[:200]}")
        check("H2 «자동 정리» 절에 bind 가 닫은 항목", "## 자동 정리" in md and a1 in md and "issue.cancelled" in md, md[-600:])
        import re as _re
        _m = _re.search(r"## 자동 정리 \((\d+)건 · 최근 7일\)", md)
        check("H3 자동 정리 건수 ≥ 5 (B1·B6·B7·B8·C5·D)", bool(_m) and int(_m.group(1)) >= 5, _m.group(0) if _m else "절 없음")

        print("I 리뷰 반영 — 락 소유권 · 병합 · 동시 resume/anchor")
        # I1 release 는 남의 PID 락을 지우지 않는다 — 일찍 풀고 나간 close 의 EXIT trap 이 그새 락을 잡은 프로세스의 락을 지우던 결함(high)
        lock = e.mq / ".tick.lock"
        lock.mkdir()
        (e.mq / ".tick.lock.pid").write_text("1")  # 남의 PID(init) — 이 셸이 아님
        rel = e.sh("bash", "-c", f'MQ_DIR="{e.mq}"; . "{HERE}/aoa-mq-lock.sh"; aoa_mq_lock_release')
        check("I1 release 는 pid 파일이 남의 것이면 락 디렉토리를 지우지 않는다", rel.returncode == 0 and lock.is_dir()
              and (e.mq / ".tick.lock.pid").read_text() == "1", f"{rel.stderr[-120:]} dir={lock.is_dir()}")
        lock.rmdir()
        (e.mq / ".tick.lock.pid").unlink()
        r, i_cl = e.enq("락 소유권 대상", "--anchor", "prj9#Issue1")
        lock_probe = e.sh("bash", "-c", f'MQ_DIR="{e.mq}"; . "{HERE}/aoa-mq-lock.sh"; aoa_mq_lock_acquire 5; '
                                       f'echo held > "{e.tmp}/held"; aoa_mq_lock_release; '
                                       f'mkdir "{e.mq}/.tick.lock" && printf 1 > "{e.mq}/.tick.lock.pid"; exit 0')
        check("I1b close 이후 EXIT trap 이 다른 소유자의 락을 남긴다(지우지 않는다)", (e.mq / ".tick.lock").is_dir(), lock_probe.stderr[-160:])
        (e.mq / ".tick.lock").rmdir()
        (e.mq / ".tick.lock.pid").unlink()

        # I2 병합 — 기존 항목에 합쳐질 때 수명 필드를 조용히 버리지 않는다
        r, m1 = e.enq("병합 대상 I2", "--key", "i2-key")
        r2, m1b = e.enq("병합 대상 I2 재적재", "--key", "i2-key", "--anchor", "prj9#Issue4")
        _, it = e.item(m1)
        check("I2 병합 시 없던 anchor 는 기록된다", r2.returncode == 0 and it and it.get("anchor") == "prj9#Issue4" and len(it.get("merged", [])) == 1,
              f"{r2.stderr[-160:]} {json.dumps(it, ensure_ascii=False)[:200]}")
        r3, _ = e.enq("병합 충돌", "--key", "i2-key", "--anchor", "prj9#Issue2")
        _, it = e.item(m1)
        check("I2b 병합 대상에 다른 anchor 가 있으면 거부(덮지 않는다)", r3.returncode != 0 and it.get("anchor") == "prj9#Issue4", r3.stderr[-160:])
        r4, _ = e.enq("병합 대기", "--key", "i2-key", "--wait-on", "issue.closed:prj9#Issue3", "--recheck", "+2d")
        _, it = e.item(m1)
        check("I2c 병합 경로의 --wait-on 은 조용히 버리지 않고 거부", r4.returncode != 0 and it.get("status") != "waiting", r4.stderr[-160:])

        # I3 resume — 이미 풀린 항목에 두 번째 resume 은 상태를 바꾸지 않고 실패한다(락 안 재검사)
        r, i3 = e.enq("이중 resume", "--wait-on", "issue.closed:prj9#Issue2", "--recheck", "+5d")
        a = e.sh("bash", PROG, "resume", i3, "--via", "bind:one")
        _, mid = e.item(i3)
        b = e.sh("bash", PROG, "resume", i3, "--via", "bind:two")
        _, aft = e.item(i3)
        check("I3 두 번째 resume 은 거부되고 첫 결과(pending 복귀)를 유지", a.returncode == 0 and b.returncode != 0
              and mid.get("status") == "pending" and aft.get("status") == "pending" and aft["last_wait"]["via"] == "bind:one",
              f"{mid.get('status')} {aft.get('status')} {b.stderr[-100:]}")

        # I4 anchor — 서로 다른 값이 경합해도 먼저 기록된 값이 이긴다(동시 실행)
        r, i4 = e.enq("anchor 경합")
        import concurrent.futures as _cf
        with _cf.ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(e.sh, "bash", PROG, "anchor", i4, "--to", f"prj9#Issue{n}", "--by", f"w{n}") for n in (1, 2, 3, 4)]
            rcs = [f.result().returncode for f in futs]
        _, it = e.item(i4)
        check("I4 동시 anchor 4개 — 정확히 1개만 성공하고 기록값은 그 하나", rcs.count(0) == 1 and it.get("anchor") in {f"prj9#Issue{n}" for n in (1, 2, 3, 4)},
              f"rcs={rcs} anchor={it.get('anchor')}")

        print("G 격리 가드")
        r, g1 = e.enq("가드 대상")
        n0 = len(e.events("mq.closed"))
        e.sh("bash", PROG, "close", g1, "--status", "dismissed", "--by", "test", AOA_TOPIC_LEDGER=None)
        check("G1 AOA_MQ_DIR 임시 + 원장 미지정 → mq.closed 발행 안 함", len(e.events("mq.closed")) == n0 and e.item(g1)[0] == "queue_done",
              f"{len(e.events('mq.closed'))} vs {n0}")
    finally:
        shutil.rmtree(e.tmp, ignore_errors=True)
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
