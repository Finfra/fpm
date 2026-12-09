#!/usr/bin/env python3
"""test-diff-events.py — `build_issue_map.py --diff` 이슈맵 이벤트 계약 (prj3#Issue1322_1)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq/06-event-lifecycle.md «이슈맵 이벤트»

무엇을 지키나 — 직전 스냅샷(원장 kv `topic:issuemap`/<prj>)과 현재 Issue.md 를 대조해 전이를 이벤트로 낸다.
  A 첫 실행은 기준선만 저장(이벤트 0) · 변화 없는 재실행도 0
  B 이슈 삭제 → issue.removed 1회, 재실행 0회
  C archive 이동(`_doc_work/issue_OLD.md`·`_doc_work/Issue_OLD.md` 둘 다)은 removed 가 아니다
  D 선행 🚫·삭제 → 후행에 issue.predecessor-gone (이슈 상태는 건드리지 않는다)
  E 부모 이슈의 서브가 전부 ✅ → stage.done 1회 · 단계 맵 그룹도 같다
  F dry-run(--publish 없음)은 후보만 — 원장 이벤트·스냅샷 무변경
  G 발행 실패 시 스냅샷을 올리지 않는다(다음 실행이 다시 시도) · rc 1
  H --baseline-md: 원장 없이 지정 파일을 기준선으로 후보만 낸다(실데이터 dry-run 용)
  L cross-prj — 다른 prj 선행(`depends: prjN#IssueM`)이 🚫·삭제 → 후행 prj 에 predecessor-gone 1회(키 `prj후행#iid<-prj선행#iid`) ·
    재실행 0회 · 후행이 선행 prj 보다 먼저 도는 순서에서도 같은 sweep 안에서 도달(2패스) · 같은 prj depends 회귀 불변 · 이름 표기(`___pm#`) 무시
  K 빈 장부(섹션만·`## Issue` 헤더 0개)는 정상 — 빈 기준선 저장 rc 0 · 빈 기준선은 기준선이 아니다(첫 이슈가 생겨도 이벤트 폭주 0)
    · 이슈 있던 스냅샷이 0건이 되면 rc 1 가드 유지 · 헤더는 있는데 파싱 0건(형식 이탈)은 rc 3(기준선 없을 때) / rc 1(이슈 있던 스냅샷)
테스트는 임시 HOME·`AOA_MQ_DIR`·임시 원장·임시 prj 레지스트리만 쓴다 — 실원장 무접촉.
실행: python3 skills/issue-map/tests/test-diff-events.py   (exit 0 = 전부 PASS)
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
TOOL = HERE.parent / "build_issue_map.py"
SWEEP = HERE.parents[2] / "sh" / "issue-map-diff-sweep.py"
REAL_REGISTRY = HERE.parents[2] / "data" / "aoa" / "mq" / "topics.yml"
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


def issue_md(blocks: dict) -> str:
    """{섹션: [(id, 제목, [추가 줄…])]} → Issue.md."""
    out = ["# Issue Management", "* Issue HWM: 99", ""]
    for sec in ("🚧 진행중", "📕 중요", "📙 일반", "📗 선택", "✅ 완료", "⏸️ 보류", "🚫 취소"):
        out += [f"# {sec}", ""]
        for iid, title, extra in blocks.get(sec, []):
            out += [f"## {iid}: {title}", "* 목적: x"] + extra + [""]
    return "\n".join(out) + "\n"


class Env:
    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="issue-map-diff-"))
        self.home = self.tmp / "home"
        (self.home / ".info").mkdir(parents=True)
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        (self.home / ".info" / "__pmBasePath.txt").write_text(str(self.projects) + "\n")
        self.repo = self.tmp / "repo9"
        (self.repo / "_doc_work").mkdir(parents=True)
        (self.projects / "9").write_text(str(self.repo) + "\n")
        self.mq = self.tmp / "mq"
        self.mq.mkdir()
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
        # notify 전달(origin 암묵 구독)이 실 세션에 닿지 않게 스텁 — 호출 기록만 남긴다
        self.stub = self.tmp / "session-send-stub.sh"
        self.calls = self.tmp / "session-send.calls"
        self.stub.write_text(f'#!/bin/sh\necho "$@" >> "{self.calls}"\nexit 0\n')
        self.stub.chmod(0o755)
        import yaml
        reg = yaml.safe_load(REAL_REGISTRY.read_text())
        reg["subscriptions"] = []
        self.reg_path = self.mq / "topics.yml"
        self.reg_path.write_text(yaml.safe_dump(reg, allow_unicode=True, sort_keys=False))

    def env(self, **kw):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("AOA_", "FBOT_", "CLAUDE_CODE_"))}
        e.update(HOME=str(self.home), AOA_MQ_DIR=str(self.mq), AOA_TOPIC_LEDGER=str(self.ledger),
                 AOA_MQ_PROJECTS_DIR=str(self.projects), AOA_TOPIC_SESSION_SEND=str(self.stub))
        e.update(kw)
        return e

    def write(self, text):
        (self.repo / "Issue.md").write_text(text)

    def add_repo(self, n):
        """다른 prj(번호 n) 를 레지스트리에 더한다 — cross-prj 시나리오용. 반환 = 그 repo 경로."""
        r = self.tmp / f"repo{n}"
        (r / "_doc_work").mkdir(parents=True)
        (self.projects / str(n)).write_text(str(r) + "\n")
        return r

    def sweep(self):
        """일일 안전망 — 등록 prj 전체를 순회(sh/issue-map-diff-sweep.py). 엔진/레지스트리/원장은 격리 env."""
        return subprocess.run([sys.executable, str(SWEEP)], cwd=self.tmp, env=self.env(), capture_output=True, text=True, timeout=300)

    def diff(self, *args, **kw):
        r = subprocess.run([sys.executable, str(TOOL), "--diff", "--no-cross", *args], cwd=self.repo, env=self.env(**kw),
                           capture_output=True, text=True, timeout=120)
        try:
            j = json.loads(r.stdout)
        except ValueError:
            j = None
        return r, j

    def events(self, topic=None):
        con = sqlite3.connect(self.ledger)
        rows = con.execute("SELECT value FROM kv WHERE ns='topic:event'").fetchall()
        con.close()
        ev = [json.loads(r[0]) for r in rows]
        return [x for x in ev if topic is None or x["topic"] == topic]

    def snapshot_rows(self):
        con = sqlite3.connect(self.ledger)
        rows = con.execute("SELECT key, value FROM kv WHERE ns='topic:issuemap'").fetchall()
        con.close()
        return rows


def keys(j, topic):
    return sorted(e["key"] for e in (j or {}).get("events", []) if e["topic"] == topic)


def main():
    e = Env()
    try:
        base = {
            "🚧 진행중": [("Issue1", "첫째", []), ("Issue2", "둘째", [])],
            "📙 일반": [("Issue3", "셋째", []), ("Issue4", "선행", []), ("Issue5", "후행", ["* depends: Issue4"]),
                       ("Issue10", "부모", []), ("Issue10_1", "서브1", []), ("Issue10_2", "서브2", [])],
        }
        e.write(issue_md(base))

        print("A 기준선")
        r, j = e.diff("--publish")
        check("A1 첫 실행 rc 0 · baseline true · 이벤트 0", r.returncode == 0 and j and j.get("baseline") is True and j["events"] == [],
              f"rc={r.returncode} {r.stderr[-200:]} {r.stdout[:200]}")
        check("A2 스냅샷 1행 저장", len(e.snapshot_rows()) == 1, str(e.snapshot_rows())[:200])
        r, j = e.diff("--publish")
        check("A3 변화 없음 → 이벤트 0", r.returncode == 0 and j and j["events"] == [] and j.get("baseline") is False, r.stdout[:200])

        print("B 삭제 → issue.removed")
        b2 = {k: [x for x in v if x[0] != "Issue2"] for k, v in base.items()}
        e.write(issue_md(b2))
        r, j = e.diff("--publish")
        check("B1 issue.removed prj9#Issue2", keys(j, "issue.removed") == ["prj9#Issue2"], r.stdout[:300] + r.stderr[-200:])
        check("B2 원장 이벤트 1건", len(e.events("issue.removed")) == 1)
        r, j = e.diff("--publish")
        check("B3 재실행 0회", j and j["events"] == [] and len(e.events("issue.removed")) == 1, r.stdout[:200])

        print("C archive 이동은 removed 가 아니다")
        b3 = {k: [x for x in v if x[0] not in ("Issue2", "Issue3")] for k, v in base.items()}
        (e.repo / "_doc_work" / "issue_OLD.md").write_text(issue_md({"✅ 완료": [("Issue3", "셋째", [])]}))
        e.write(issue_md(b3))
        r, j = e.diff("--publish")
        check("C1 issue_OLD.md 로 옮긴 Issue3 → removed 없음", j and keys(j, "issue.removed") == [], r.stdout[:300])
        # 대문자 파일명 변형(Issue_OLD.md)
        b4 = {k: [x for x in v if x[0] not in ("Issue2", "Issue3", "Issue1")] for k, v in base.items()}
        (e.repo / "_doc_work" / "Issue_OLD.md").write_text(issue_md({"✅ 완료": [("Issue1", "첫째", [])]}))
        e.write(issue_md(b4))
        r, j = e.diff("--publish")
        check("C2 Issue_OLD.md 로 옮긴 Issue1 → removed 없음", j and keys(j, "issue.removed") == [], r.stdout[:300])

        print("D 선행 🚫 → predecessor-gone (후행 상태 불변)")
        b5 = {k: [x for x in v if x[0] not in ("Issue2", "Issue3", "Issue1", "Issue4")] for k, v in base.items()}
        b5["🚫 취소"] = [("Issue4", "선행", [])]
        e.write(issue_md(b5))
        r, j = e.diff("--publish")
        check("D1 issue.cancelled prj9#Issue4", keys(j, "issue.cancelled") == ["prj9#Issue4"], r.stdout[:400])
        check("D2 issue.predecessor-gone prj9#Issue5<-Issue4", keys(j, "issue.predecessor-gone") == ["prj9#Issue5<-Issue4"], r.stdout[:400])
        check("D3 후행 Issue5 는 Issue.md 에서 그대로", "## Issue5: 후행" in (e.repo / "Issue.md").read_text())
        calls = e.calls.read_text() if e.calls.exists() else ""
        check("D3b notify 는 후행 prj 세션으로 1회 (스텁 기록)", len(calls.strip().splitlines()) == 1 and str(e.repo) in calls, calls[:300])
        # 선행 삭제도 같다
        b6 = {k: [x for x in v if x[0] not in ("Issue2", "Issue3", "Issue1", "Issue4", "Issue5")] for k, v in b5.items()}
        b6["📙 일반"] = b6["📙 일반"] + [("Issue6", "후행2", ["* depends: Issue10"])]
        e.write(issue_md(b6))
        e.diff("--publish")
        b7 = {k: [x for x in v if x[0] != "Issue10"] for k, v in b6.items()}
        b7["📙 일반"] = [x for x in b7["📙 일반"] if x[0] not in ("Issue10_1", "Issue10_2")]
        e.write(issue_md(b7))
        r, j = e.diff("--publish")
        check("D4 선행 삭제 → removed + predecessor-gone prj9#Issue6<-Issue10",
              "prj9#Issue10" in keys(j, "issue.removed") and keys(j, "issue.predecessor-gone") == ["prj9#Issue6<-Issue10"], r.stdout[:500])

        print("E stage.done")
        e2 = Env()
        try:
            st0 = {"📙 일반": [("Issue10", "부모", []), ("Issue10_1", "서브1", []), ("Issue10_2", "서브2", []),
                              ("Issue20", "단계A1", []), ("Issue21", "단계A2", [])]}
            e2.write(issue_md(st0))
            (e2.repo / "data").mkdir()
            (e2.repo / "data" / "issue_stage_map.json").write_text(json.dumps({"A": ["Issue20", "Issue21"]}))
            e2.diff("--publish")
            st1 = {"📙 일반": [("Issue10", "부모", []), ("Issue10_2", "서브2", []), ("Issue20", "단계A1", []), ("Issue21", "단계A2", [])],
                   "✅ 완료": [("Issue10_1", "서브1", [])]}
            e2.write(issue_md(st1))
            r, j = e2.diff("--publish")
            check("E1 서브 일부만 ✅ → stage.done 없음", keys(j, "stage.done") == [], r.stdout[:300])
            st2 = {"📙 일반": [("Issue10", "부모", []), ("Issue20", "단계A1", []), ("Issue21", "단계A2", [])],
                   "✅ 완료": [("Issue10_1", "서브1", []), ("Issue10_2", "서브2", [])]}
            e2.write(issue_md(st2))
            r, j = e2.diff("--publish")
            check("E2 서브 전부 ✅ → stage.done prj9#Issue10", keys(j, "stage.done") == ["prj9#Issue10"], r.stdout[:300])
            r, j = e2.diff("--publish")
            check("E3 재실행 0회", keys(j, "stage.done") == [] and len(e2.events("stage.done")) == 1)
            st3 = {"📙 일반": [("Issue10", "부모", [])],
                   "✅ 완료": [("Issue10_1", "서브1", []), ("Issue10_2", "서브2", []), ("Issue20", "단계A1", []), ("Issue21", "단계A2", [])]}
            e2.write(issue_md(st3))
            r, j = e2.diff("--publish")
            check("E4 단계 맵 그룹 전부 ✅ → stage.done prj9#stage:A", keys(j, "stage.done") == ["prj9#stage:A"], r.stdout[:300])
        finally:
            shutil.rmtree(e2.tmp, ignore_errors=True)

        print("F dry-run")
        e3 = Env()
        try:
            e3.write(issue_md(base))
            e3.diff("--publish")
            snap0 = e3.snapshot_rows()
            e3.write(issue_md({k: [x for x in v if x[0] != "Issue2"] for k, v in base.items()}))
            r, j = e3.diff()
            check("F1 후보 표시 (issue.removed prj9#Issue2)", keys(j, "issue.removed") == ["prj9#Issue2"] and j.get("dry_run") is True, r.stdout[:300])
            check("F2 원장 이벤트 0 · 스냅샷 불변", e3.events() == [] and e3.snapshot_rows() == snap0)
            r, j = e3.diff()
            check("F3 dry-run 은 반복해도 같은 후보", keys(j, "issue.removed") == ["prj9#Issue2"])

            print("G 발행 실패 → 스냅샷 유지")
            import yaml
            reg = yaml.safe_load(e3.reg_path.read_text())
            del reg["topics"]["issue.removed"]
            e3.reg_path.write_text(yaml.safe_dump(reg, allow_unicode=True, sort_keys=False))
            r, j = e3.diff("--publish")
            check("G1 rc 1", r.returncode == 1, f"rc={r.returncode} {r.stderr[-200:]}")
            check("G2 스냅샷 불변", e3.snapshot_rows() == snap0)

            print("H --baseline-md")
            base_file = e3.tmp / "baseline.md"
            base_file.write_text(issue_md(base))
            r, j = e3.diff("--baseline-md", str(base_file), AOA_TOPIC_LEDGER=str(e3.tmp / "없음.db"))
            check("H1 원장 없이 후보 산출", r.returncode == 0 and j and keys(j, "issue.removed") == ["prj9#Issue2"], r.stdout[:200] + r.stderr[-200:])
        finally:
            shutil.rmtree(e3.tmp, ignore_errors=True)
        print("I 안전 가드 — 파싱 0건 · 대량 삭제")
        e4 = Env()
        try:
            many = {"📙 일반": [(f"Issue{n}", "t", []) for n in range(1, 13)]}
            e4.write(issue_md(many))
            e4.diff("--publish")
            snap0 = e4.snapshot_rows()
            (e4.repo / "Issue.md").write_text("깨진 파일\n")
            r, j = e4.diff("--publish")
            check("I1 파싱 0건 → rc≠0 · 스냅샷 불변 · 이벤트 0", r.returncode != 0 and e4.snapshot_rows() == snap0 and e4.events() == [],
                  f"rc={r.returncode} {r.stderr[-200:]}")
            e4.write(issue_md({"📙 일반": [("Issue1", "t", [])]}))
            r, j = e4.diff("--publish")
            check("I2 12건 중 11건 삭제(대량) → rc≠0 · 이벤트 0 · 스냅샷 불변", r.returncode != 0 and e4.events() == [] and e4.snapshot_rows() == snap0,
                  f"rc={r.returncode} {r.stderr[-200:]}")
            e4.write(issue_md({"📙 일반": [(f"Issue{n}", "t", []) for n in range(1, 11)]}))
            r, j = e4.diff("--publish")
            check("I3 12건 중 2건 삭제(소량)는 정상 발행", r.returncode == 0 and keys(j, "issue.removed") == ["prj9#Issue11", "prj9#Issue12"],
                  f"rc={r.returncode} {r.stdout[:200]}")
        finally:
            shutil.rmtree(e4.tmp, ignore_errors=True)
        print("J 제목 끝 ✅ 로 완료한 서브이슈")
        e5 = Env()
        try:
            e5.write(issue_md({"📙 일반": [("Issue10", "부모", []), ("Issue10_1", "서브1", []), ("Issue10_2", "서브2", [])]}))
            e5.diff("--publish")
            e5.write(issue_md({"📙 일반": [("Issue10", "부모", []), ("Issue10_1", "서브1 ✅", []), ("Issue10_2", "서브2", [])]}))
            r, j = e5.diff("--publish")
            check("J1 제목 ✅ 서브 → issue.closed", keys(j, "issue.closed") == ["prj9#Issue10_1"], r.stdout[:300])
            e5.write(issue_md({"📙 일반": [("Issue10", "부모", []), ("Issue10_1", "서브1 ✅", []), ("Issue10_2", "서브2 ✅", [])]}))
            r, j = e5.diff("--publish")
            check("J2 서브 전부 제목 ✅ → stage.done prj9#Issue10", keys(j, "stage.done") == ["prj9#Issue10"], r.stdout[:300])
            e5.write(issue_md({"📙 일반": [("Issue10", "부모", [])]}))
            r, j = e5.diff("--publish")
            check("J3 완료 표시된 서브가 사라져도 removed 아님", keys(j, "issue.removed") == [], r.stdout[:300])
        finally:
            shutil.rmtree(e5.tmp, ignore_errors=True)
        print("L cross-prj predecessor-gone (prj3#Issue1333)")
        e8 = Env()
        try:
            r3 = e8.add_repo(3)               # 후행 prj3 — 선행 prj9 보다 번호가 작아 sweep 이 먼저 돈다(2패스 필요)
            e8.write(issue_md({"📙 일반": [("Issue4", "선행", []), ("Issue5", "다른 선행", []), ("Issue2", "무관", [])]}))
            (r3 / "Issue.md").write_text(issue_md({"📙 일반": [
                ("Issue7", "후행A", ["* depends: prj9#Issue4"]),
                ("Issue8", "후행B", ["* depends: prj9#Issue5, Issue7"]),
                ("Issue9", "이름 표기", ["* depends: ___pm#Issue4"]),
                ("Issue10", "무관 선행", ["* depends: prj9#Issue2"])]}))

            def gone_keys():
                return sorted(x["key"] for x in e8.events("issue.predecessor-gone"))
            s0 = e8.sweep()
            check("L1 첫 sweep rc 0 · 기준선만(이벤트 0)", s0.returncode == 0 and e8.events() == [], f"rc={s0.returncode} {s0.stdout[-300:]}{s0.stderr[-200:]}")
            # 선행 prj9: Issue4 → 🚫, Issue5 삭제
            e8.write(issue_md({"📙 일반": [("Issue2", "무관", [])], "🚫 취소": [("Issue4", "선행", [])]}))
            s1 = e8.sweep()
            check("L2 sweep rc 0", s1.returncode == 0, f"rc={s1.returncode} {s1.stdout[-300:]}{s1.stderr[-200:]}")
            check("L3 후행 prj3 에 predecessor-gone 2건(취소·삭제) — 키 prj3#iid<-prj9#iid",
                  gone_keys() == ["prj3#Issue7<-prj9#Issue4", "prj3#Issue8<-prj9#Issue5"], str(gone_keys()))
            check("L4 이름 표기(___pm#)·무관 선행(Issue2)은 이벤트 없음", all("Issue9" not in k and "Issue10" not in k for k in gone_keys()))
            check("L5 후행 Issue.md 는 그대로(상태 불변)", "## Issue7: 후행A" in (r3 / "Issue.md").read_text()
                  and "## Issue8: 후행B" in (r3 / "Issue.md").read_text())
            calls = e8.calls.read_text() if e8.calls.exists() else ""
            check("L6 notify 는 후행 prj3 세션으로 간다(선행 prj9 아님)", str(r3) in calls, calls[:300])
            s2 = e8.sweep()
            check("L7 재실행 0회", s2.returncode == 0 and len(gone_keys()) == 2, f"{gone_keys()} {s2.stdout[-200:]}")
            # 후행 쪽 같은 prj depends 회귀: prj3 Issue7 삭제 → Issue8 의 로컬 선행 Issue7 gone
            (r3 / "Issue.md").write_text(issue_md({"📙 일반": [("Issue8", "후행B", ["* depends: prj9#Issue5, Issue7"]),
                                                             ("Issue9", "이름 표기", ["* depends: ___pm#Issue4"]),
                                                             ("Issue10", "무관 선행", ["* depends: prj9#Issue2"])]}))
            e8.sweep()
            check("L8 같은 prj depends 회귀 불변 — prj3#Issue8<-Issue7 1회", "prj3#Issue8<-Issue7" in gone_keys() and len(gone_keys()) == 3, str(gone_keys()))
            # dry-run: 후행 prj 에서 단독 --diff — 원장 무변경
            n_ev = len(e8.events())
            r = subprocess.run([sys.executable, str(TOOL), "--diff", "--no-cross"], cwd=r3, env=e8.env(), capture_output=True, text=True, timeout=120)
            check("L9 dry-run 은 원장 무변경", r.returncode == 0 and len(e8.events()) == n_ev, f"rc={r.returncode} {r.stderr[-200:]}")
        finally:
            shutil.rmtree(e8.tmp, ignore_errors=True)
        print("K 빈 장부 · 형식 이탈 장부 (prj3#Issue1322_7 F1)")
        SUB1 = "Issue1" + "_1"          # 리터럴로 쓰면 커밋 태그 검사가 실재 이슈로 오인한다
        e6 = Env()
        try:
            e6.write(issue_md({}))
            r, j = e6.diff()
            check("K1 빈 장부 dry-run(기준선 없음) → rc 0 · baseline", r.returncode == 0 and j and j["baseline"] is True,
                  f"rc={r.returncode} {r.stdout[:120]}{r.stderr[-160:]}")
            r, j = e6.diff("--publish")
            snap = e6.snapshot_rows()
            check("K2 빈 장부 --publish → rc 0 · 빈 기준선 저장 · 이벤트 0",
                  r.returncode == 0 and j and j["baseline"] is True and len(snap) == 1 and json.loads(snap[0][1])["issues"] == {}
                  and e6.events() == [], f"rc={r.returncode} {r.stderr[-160:]} snap={snap}")
            r, j = e6.diff("--publish")
            check("K3 빈 장부 재실행 → rc 0 · 이벤트 0", r.returncode == 0 and e6.events() == [], f"rc={r.returncode} {r.stderr[-160:]}")
            e6.write(issue_md({"✅ 완료": [("Issue1", "부모", []), (SUB1, "서브", [])], "📙 일반": [("Issue2", "t", [])]}))
            r, j = e6.diff("--publish")
            check("K4 빈 기준선 뒤 첫 이슈들 → 기준선으로 취급(이벤트 0 · stage.done 폭주 없음) · 스냅샷 갱신",
                  r.returncode == 0 and j and j["baseline"] is True and e6.events() == []
                  and set(json.loads(e6.snapshot_rows()[0][1])["issues"]) == {"Issue1", SUB1, "Issue2"},
                  f"rc={r.returncode} {r.stdout[:200]}{r.stderr[-160:]}")
            snap1 = e6.snapshot_rows()
            e6.write(issue_md({}))
            r, j = e6.diff("--publish")
            check("K5 이슈 있던 스냅샷이 빈 장부가 되면 rc 1 · 스냅샷 불변 · 이벤트 0",
                  r.returncode == 1 and e6.snapshot_rows() == snap1 and e6.events() == [], f"rc={r.returncode} {r.stderr[-160:]}")
        finally:
            shutil.rmtree(e6.tmp, ignore_errors=True)
        e7 = Env()
        try:
            # prj42a 형 — 섹션 헤더가 `##` 라 `## Issue2:` 가 어느 섹션에도 안 든다(헤더는 있는데 파싱 0건)
            bad = "# Issue Management\n\n## ✅ 완료\n\n## Issue2: 갤러리 ✅\n* 목적: x\n\n## Issue1: 라이선스 ✅\n* 목적: y\n"
            e7.write(bad)
            r, j = e7.diff("--publish")
            check("K6 형식 이탈 장부(헤더 있고 파싱 0건)·기준선 없음 → rc 3 · 스냅샷 없음",
                  r.returncode == 3 and e7.snapshot_rows() == [] and "형식" in r.stderr, f"rc={r.returncode} {r.stderr[-200:]}")
            e7.write(issue_md({"📙 일반": [("Issue1", "t", [])]}))
            e7.diff("--publish")
            snap2 = e7.snapshot_rows()
            e7.write(bad)
            r, j = e7.diff("--publish")
            check("K7 같은 장부가 이슈 있던 스냅샷 뒤 형식 이탈 → rc 1 · 스냅샷 불변",
                  r.returncode == 1 and e7.snapshot_rows() == snap2, f"rc={r.returncode} {r.stderr[-200:]}")
        finally:
            shutil.rmtree(e7.tmp, ignore_errors=True)
    finally:
        shutil.rmtree(e.tmp, ignore_errors=True)
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
