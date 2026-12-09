"""hub schedule — prj3 schedule.sh 호출 래퍼(status/catalog/user/dispatch/suggest)·잡 로그(/sched-log) md 조립 (Issue700 U6 · 설계 hub-server-modules.md 2.2 U6).

server.py 에서 **원문 그대로** 떼어낸 모듈 수준 상수·함수다(이름 치환 1곳: `_load_projects_list()` → `hooks.load_projects_list()`). server 는 같은 이름으로 재노출한다.
방향 규칙(설계 2.1 2항): html_text 와 stdlib 만 import 한다 — server 를 import 하지 않는다.
파일명이 `hub_schedule.py` 인 이유: `schedule` 은 PyPI 패키지명과 겹쳐(설치돼 있으면 sys.path 순서에 따라 import 가 갈린다) 설계 문서의 후보명 `schedule.py` 를 쓰지 않았다.

옮기지 않은 것 — Handler 메서드(`_handle_schedule_write`·`_handle_sched_log`·`_handle_sched_result` 와 `/schedule-data`·`/sched-log`·`/sched-result`·`/job-catalog`·`/schedule-write`·`/job-suggest` 분기)는
`self`·`_ip_allowed`·`_read_json_body`·`_send_md_html` 에 의존하고 테스트가 `Handler._handle_sched_log` 를 직접 호출한다 — Handler 분리 단위에서 다룬다.
잡 큐 예약 `_mq_enqueue_job`·`AOA_MQ_ENQUEUE` 는 aoa-mq 호출이라 U5(mq.py)에 있다 — 핸들러가 두 모듈의 함수를 각각 부른다.

패치 지점(R1·R2):
  * 값 상수 — `SCHEDULE_SH`(+ `_SCHED_LOG_TAIL_LINES/BYTES`·`_SCHED_RUN_SCAN_BYTES`)는 이 모듈이 소유한다(A 전략: 패치 대상 이전). 패치는 `hub_schedule.SCHEDULE_SH = path`.
    server 쪽 `server.SCHEDULE_SH` 등은 모듈 `__getattr__` 로 **현재 값 읽기 호환**만 한다 — server 본문(Handler `_handle_sched_log`)은 `hub_schedule.SCHEDULE_SH` 를 호출 시점에 읽는다.
  * `_schedule_collect` — 이 모듈 안에는 호출자가 없다(`_sched_log_md` 는 data 를 인자로 받는다). 호출자는 server 의 Handler 뿐이라 `server._schedule_collect = …` 패치가 그대로 유효하다(B).
  * 훅(B 전략) — `_schedule_catalog` 의 `_load_projects_list` 는 `hooks.load_projects_list()` 로 호출 시점에 server 이름을 읽는다(server 가 import 직후 lambda 로 세움).
"""

import json
import os
import re
import subprocess
import time

from html_text import _tilde_home


class ScheduleHooks:
    """server 에 남은 이름의 호출 시점 조회 훅 — server 가 import 직후 세운다(수정 금지: 테스트 패치가 이 경로로 닿는다)."""
    load_projects_list = None           # () -> [{id, name, path, …}]
    data_dir = None                     # () -> hub 상태 폴더 (Issue725 — 스냅샷 위치. 없으면 hub_core.hub_data_dir())


hooks = ScheduleHooks()


# prj3#Issue570: schedule.yml 선언을 화면에 세운다.
#   🔴 YAML 을 여기서 파싱하지 않는다 — schedule-core.py 가 check·write·dispatch 의
#      판정 근거이고, hub 가 따로 읽으면 두 벌로 갈린다. `status --json` 을 불러
#      **렌더만** 한다(prj1 → prj3 단방향).
SCHEDULE_SH = os.environ.get("SCHEDULE_SH") or os.path.join(
    os.path.expanduser("~"), ".claude", "hooks", "schedule.sh")


def _schedule_collect(runs=30):
    """schedule.sh status --json 을 그대로 통과시킨다. 실패는 숨기지 않는다."""
    err = None
    if not os.path.isfile(SCHEDULE_SH):
        err = "schedule.sh 없음: %s (SCHEDULE_SH 로 지정 가능)" % SCHEDULE_SH
    else:
        try:
            pr = subprocess.run(["/bin/bash", SCHEDULE_SH, "status", "--json",
                                 "--runs", str(runs)],
                                capture_output=True, text=True, timeout=8)
            if pr.returncode != 0:
                tail = (pr.stderr or pr.stdout).strip().splitlines()
                err = "status --json 실패(exit %d): %s" % (
                    pr.returncode, tail[-1] if tail else "출력 없음")
            else:
                try:
                    return json.loads(pr.stdout)
                except Exception as e:
                    err = "JSON 파싱 실패: %s" % e
        except subprocess.TimeoutExpired:
            err = "status --json 타임아웃(8초)"
        except Exception as e:
            err = "호출 실패: %s" % e
    return {"ok": False, "error": err, "ts": int(time.time()),
            "events": [], "jobs": [], "bindings": [], "runs": []}


# prj3#Issue579: 스케줄 **쓰기**. 읽기(Issue570)와 같은 원칙 — hub 는 YAML 을 열지 않는다.
#   🔴 여기서 파일을 직접 고치면 이름 충돌·고아 판정·원자성이 CLI 와 갈려 두 벌이 된다.
#      `schedule.sh user …` 를 부르고 rc·stderr 를 **그대로 화면에 올린다**(조용한 성공 금지).
_SCHED_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def _schedule_sh(args, timeout=25):
    """schedule.sh <args> — 리스트 인자·셸 미경유. (ok, 출력|사유)."""
    if not os.path.isfile(SCHEDULE_SH):
        return False, "schedule.sh 없음: %s (SCHEDULE_SH 로 지정 가능)" % SCHEDULE_SH
    try:
        pr = subprocess.run(["/bin/bash", SCHEDULE_SH] + args,
                            capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "schedule.sh %s 타임아웃(%d초)" % (args[0] if args else "", timeout)
    except Exception as e:
        return False, "호출 실패: %s" % e
    if pr.returncode != 0:
        return False, ((pr.stderr or "").strip() or (pr.stdout or "").strip()
                       or "exit %d (출력 없음)" % pr.returncode)
    return True, (pr.stdout or "").strip()


# Issue580: 잡 로그 뷰(`/sched-log`) — 스케줄·잡 탭의 📄 가 여기로 온다.
#   원장은 시각·rc·소요만 남기고 **무엇이 나왔는지**는 `<로그폴더>/<라벨>.out·.err` 에 있다.
#   🔴 경로는 서버가 조립한다 — 클라이언트는 잡 라벨(+스텝 번호)만 넘기고, 폴더는
#      `status --json` 의 잡 `log` 필드(없으면 prj3 기본 폴더)다. 사용자 경로 입력면이 없다.
#   ⚠️ 로그는 `>>` 누적이다. Issue581: prj3#Issue780 이 회차 경계(시작 `── <ISO> <이벤트> <잡> pid=<pid> ──`
#      · 끝 `── rc=<rc> <dur>s ──`)를 남기므로 `run=<pid>` 가 오면 **그 pid 구간만** 자른다(`.1` 회전본 포함).
#      경계가 없는 옛 회차는 종전대로 끝부분을 보이고 «회차 구분 불가» 와 그 위치를 말한다 — 거짓 절단 금지.
_SCHED_LOG_TAIL_LINES = 200
_SCHED_LOG_TAIL_BYTES = 256 * 1024
# prj3 schedule-core.py `_LOG_NOISE` 와 같은 거르기 — `bash -lc` 로그인 셸이 뱉는 잡음
_SCHED_LOG_NOISE = ("tput:", ".bashrc:", "fpm: alias", "iterm2_shell_integration")


def _sched_log_label(s):
    """`<잡>` 또는 `<잡>#<N>`(다단계 잡의 스텝 라벨) → (잡, N|None). 형식 밖은 None."""
    base, sep, n = str(s or "").partition("#")
    if not _SCHED_NAME_RE.match(base):
        return None
    if not sep:
        return base, None
    if not re.fullmatch(r"[1-9][0-9]?", n):
        return None
    return base, int(n)


def _sched_log_default_dir():
    # SCHEDULE_SH = <prj3>/hooks/schedule.sh → <prj3>/data/schedule/log (schedule-run.sh LOG_DEFAULT)
    return os.path.join(os.path.dirname(os.path.dirname(SCHEDULE_SH)), "data", "schedule", "log")


def _sched_log_read(fp):
    """끝부분만 읽는다 → (줄 목록, 앞을 잘랐는가, 크기, mtime)."""
    st = os.stat(fp)
    with open(fp, "rb") as fh:
        cut = st.st_size > _SCHED_LOG_TAIL_BYTES
        if cut:
            fh.seek(-_SCHED_LOG_TAIL_BYTES, os.SEEK_END)
        raw = fh.read()
    lines = raw.decode("utf-8", "replace").splitlines()
    if cut and lines:
        lines = lines[1:]                      # seek 지점의 잘린 첫 줄
    if len(lines) > _SCHED_LOG_TAIL_LINES:
        lines, cut = lines[-_SCHED_LOG_TAIL_LINES:], True
    return lines, cut, st.st_size, st.st_mtime


# Issue581 — prj3#Issue780 소비 계약. 시작·끝 경계 정규식(형식이 바뀌면 여기 한 곳만 고친다)
_SCHED_RUN_START_RE = re.compile(r"^── (\S+) (\S+) (\S+) pid=(\d+) ──$")
_SCHED_RUN_END_RE = re.compile(r"^── rc=(\S+) (\d+)s ──$")
_SCHED_RUN_SCAN_BYTES = 8 * 1024 * 1024       # 과거 회차를 찾으려면 끝부분(256K)보다 멀리 본다


def _sched_log_run_slice(lines, pid):
    """pid 회차 구간 → (줄 목록, 끝 경계 있음) | None. 시작 경계의 pid 가 **정확히** 같아야 한다.
    끝 경계가 없으면(강제 종료·실행 중) 다음 회차 시작 전까지. 같은 pid 가 여럿이면 가장 최근 것."""
    pid = str(pid)
    starts = [i for i, ln in enumerate(lines)
              if (m := _SCHED_RUN_START_RE.match(ln)) and m.group(4) == pid]
    if not starts:
        return None
    i = starts[-1]
    for j in range(i + 1, len(lines)):
        if _SCHED_RUN_END_RE.match(lines[j]):
            return lines[i:j + 1], True
        if _SCHED_RUN_START_RE.match(lines[j]):
            return lines[i:j], False
    return lines[i:], False


def _sched_log_read_scan(fp):
    """회차 탐색용 — 끝에서 최대 _SCHED_RUN_SCAN_BYTES 까지 읽는다."""
    with open(fp, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        if size > _SCHED_RUN_SCAN_BYTES:
            fh.seek(-_SCHED_RUN_SCAN_BYTES, os.SEEK_END)
        lines = fh.read().decode("utf-8", "replace").splitlines()
    return lines[1:] if size > _SCHED_RUN_SCAN_BYTES and lines else lines


def _sched_log_find_run(fp, pid):
    """현재 로그 → 회전본(`.1`) 순으로 pid 회차를 찾는다 → (구간, 끝 경계, 찾은 파일) | None."""
    for cand in (fp, fp + ".1"):
        if os.path.isfile(cand):
            r = _sched_log_run_slice(_sched_log_read_scan(cand), pid)
            if r:
                return r[0], r[1], cand
    return None


def _fmt_bytes(n):
    return "%dB" % n if n < 1024 else "%.1fK" % (n / 1024) if n < 1024 * 1024 else "%.1fM" % (n / 1048576)


def _sched_log_fence(lines):
    """로그 안의 ``` 가 펜스를 닫지 못하게 — 가장 긴 백틱 연속보다 1 길게."""
    longest = max([len(m) for ln in lines for m in re.findall(r"`+", ln)] or [0])
    return "`" * max(3, longest + 1)


def _sched_log_section(label, kind, fp, run=None):
    """→ (md 줄 목록, run 회차를 경계로 잘랐는가). run 이 있고 경계를 찾으면 그 구간만 보인다(Issue581)."""
    name = os.path.basename(fp)
    hit = _sched_log_find_run(fp, run) if run else None
    if hit:
        lines, ended, src = hit
        head = "### %s — `%s` · 이 회차(pid=%s)" % (kind, os.path.basename(src), run)
        out = [head, ""]
        if src != fp:
            out += ["_회전된 이전 로그 `%s` 에서 찾았다_" % os.path.basename(src), ""]
        if not ended:
            out += ["_끝 경계 없음 — 실행 중이거나 강제 종료된 회차다(다음 회차 시작 전까지 보인다)_", ""]
        return out + _sched_log_body(lines), True
    if not os.path.isfile(fp):
        return ["### %s — `%s`" % (kind, name), "", "_비어 있음 — 파일이 없다_", ""], False
    lines, cut, size, mtime = _sched_log_read(fp)
    body = [x for x in lines if not any(k in x for k in _SCHED_LOG_NOISE)]
    noise = [x for x in lines if any(k in x for k in _SCHED_LOG_NOISE)]
    head = "### %s — `%s` · %s · 수정 %s" % (
        kind, name, _fmt_bytes(size), time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mtime)))
    out = [head, ""]
    if cut:
        out += ["_누적 로그의 끝 %d줄만 보인다 — 전체는 `%s`_" % (len(lines), fp), ""]
    if os.path.isfile(fp + ".1"):
        out += ["_회전된 이전 로그 `%s.1` 도 있다_" % name, ""]
    return out + _sched_log_body(lines), False


def _sched_log_body(lines):
    """로그 줄 → 코드펜스 본문 + 잡음 접힘(로그인 셸 잡음은 지우지 않고 접는다)."""
    body = [x for x in lines if not any(k in x for k in _SCHED_LOG_NOISE)]
    noise = [x for x in lines if any(k in x for k in _SCHED_LOG_NOISE)]
    out = []
    if body:
        f = _sched_log_fence(body)
        out += [f + "text"] + body + [f, ""]
    elif not noise:
        out += ["_비어 있음_", ""]
    if noise:
        f = _sched_log_fence(noise)
        # 잡음은 지우지 않고 접는다 — 드물게 진짜 원인이 섞여 있을 수 있다
        out += ["<details><summary>잡음 %d줄 (로그인 셸 — 접힘)</summary>" % len(noise), "",
                f + "text"] + noise + [f, "", "</details>", ""]
    return out


def _sched_log_md(label, data, run=None):
    """잡 로그 뷰 md → (md, 대표 파일 경로). 잡이 선언에 없으면 None."""
    parsed = _sched_log_label(label)
    if not parsed:
        return None
    base, step = parsed
    job = next((j for j in (data.get("jobs") or []) if j.get("name") == base), None)
    if job is None:
        return None
    steps = job.get("steps") or []
    if step is not None and step > len(steps):
        return None
    d = os.path.expanduser(str(job.get("log"))) if job.get("log") else _sched_log_default_dir()
    # 라벨 규약(prj3 schedule-core `_run_binding`) — 단일 스텝 = 잡 이름, 다단계 = `<잡>#<N>`
    if step is not None:
        labels = ["%s#%d" % (base, step)]
    elif len(steps) > 1:
        labels = ["%s#%d" % (base, n) for n in range(1, len(steps) + 1)
                  if steps[n - 1].get("kind") != "job"]      # job 스텝은 그 잡 자신의 로그에 남는다
    else:
        labels = [base]
    shown = "%s#%d" % (base, step) if step is not None else base

    md = ["---", "title: 잡 로그 — %s" % shown, "---", "",
          "# 📄 %s 실행 로그" % shown, ""]
    if job.get("desc"):
        md += ["> %s" % job["desc"], ""]
    md += ["| 항목 | 값 |", "| :-- | :-- |",
           "| 로그 폴더 | `%s` |" % _tilde_home(d),
           "| 스텝 | %d |" % len(steps), ""]

    # 회차 — 원장(최신이 앞)에서 그 pid 를 찾는다. 자르지는 않는다
    runs = [r for r in (data.get("runs") or []) if r.get("job") == shown]
    # runs 는 전 잡 공용 최근 N건이라 5분 주기 시스템 잡에 밀려 창 밖으로 나간다(실측 daily-digest).
    #   잡의 `last` 는 그 잡의 최신 행이므로 창에 없으면 맨 앞에 세운다 — 「최근」 칸 링크가 여기서 온다
    last = job.get("last")
    if (step is None and last and last.get("job") == shown
            and (not runs or str(last.get("ts", "")) > str(runs[0].get("ts", "")))):
        runs.insert(0, last)
    # Issue581 — 섹션을 먼저 만든다(경계로 잘랐는지가 안내를 정한다)
    sections, sliced, any_file, first = [], False, False, None
    for lb in labels:
        out_fp, err_fp = os.path.join(d, lb + ".out"), os.path.join(d, lb + ".err")
        first = first or out_fp
        any_file = any_file or os.path.isfile(out_fp) or os.path.isfile(err_fp)
        sections += (["## 스텝 %s" % lb, ""] if len(labels) > 1 else ["## 출력", ""])
        for kind, fp in (("stdout", out_fp), ("stderr", err_fp)):
            sec, ok = _sched_log_section(lb, kind, fp, run)
            sections += sec
            sliced = sliced or ok
    has_marks = any(_SCHED_RUN_START_RE.match(ln) for lb in labels for ext in (".out", ".err")
                    if os.path.isfile(os.path.join(d, lb + ext))
                    for ln in _sched_log_read(os.path.join(d, lb + ext))[0])

    if run and sliced:
        hit = next((i for i, r in enumerate(runs)
                    if re.search(r"\bpid=%s\b" % re.escape(run), str(r.get("detail") or ""))), None)
        if hit is not None:
            r = runs[hit]
            md += ["## 이 회차", "", "| 시각 | 이벤트 | rc | 상세 |", "| :-- | :-- | :-- | :-- |",
                   "| %s | %s | rc=%s | %s |" % (str(r.get("ts", "")).replace("T", " "), r.get("event", ""),
                                               r.get("rc", ""), r.get("detail", "")), ""]
        md += ["> ✂️ 로그의 회차 경계로 잘랐다(`pid=%s`) — 아래는 **이 회차의 출력만**이다" % run, ""]
    elif run:
        hit = next((i for i, r in enumerate(runs)
                    if re.search(r"\bpid=%s\b" % re.escape(run), str(r.get("detail") or ""))), None)
        if hit is None:
            md += ["> ⚠️ **회차 구분 불가** — `pid=%s` 를 최근 원장 %d건에서 찾지 못했다. 아래는 누적 로그 끝부분이다" % (run, len(runs)), ""]
        else:
            r = runs[hit]
            md += ["## 이 회차", "", "| 시각 | 이벤트 | rc | 상세 |", "| :-- | :-- | :-- | :-- |",
                   "| %s | %s | rc=%s | %s |" % (str(r.get("ts", "")).replace("T", " "), r.get("event", ""),
                                               r.get("rc", ""), r.get("detail", "")), ""]
            if hit == 0:
                md += ["> ℹ️ **회차 구분 불가** — 이 회차가 마지막 실행이라 아래 끝부분에 그 출력이 들어 있다. "
                       "다만 로그가 누적(`>>`)이고 회차 경계 표식이 없어 **어디서부터가 이 회차인지는 가를 수 없다**", ""]
            else:
                md += ["> ⚠️ **회차 구분 불가** — 이 회차 뒤로 %d회 더 실행됐다. 아래 끝부분은 **이후 회차의 출력**이고, "
                       "이 회차만 잘라 볼 근거(경계 표식)가 로그에 없다" % hit, ""]
    elif has_marks:
        md += ["> ℹ️ 누적 로그의 끝부분이다 — 회차 하나만 보려면 「최근 실행」 행의 📄(`run=<pid>`)를 연다", ""]
    else:
        md += ["> ℹ️ **회차 구분 불가** — 누적 로그의 끝부분이다. 회차 경계 표식이 없어 회차별로 자르지 않는다", ""]

    # Issue616_7: 로그 속 `— rc=0 279s —` 줄은 한 회차의 끝 표식인데 설명이 없어 로그 내용으로 읽혔다
    md += ["> 📌 로그 중간의 `— rc=0 279s —` 같은 줄은 **회차 구분선**이다 — 한 번의 실행이 끝났다는 표식으로, "
           "`rc` 는 종료 코드(0=성공)·뒤 숫자는 소요 초.", ""]
    md += sections
    if not any_file:
        md += ["> ⚠️ **로그 파일 없음** — 아직 실행되지 않았거나 로그 폴더가 다르다(`%s`)" % _tilde_home(d), ""]
    return "\n".join(md), first


# prj3#Issue691: 잡 탭 — 카탈로그(스텝 후보)·프롬프트 제안. 수집·검증은 prj3 가 한다
def _schedule_catalog():
    ok, out = _schedule_sh(["catalog", "--json"], timeout=15)
    if not ok:
        return {"ok": False, "error": out}
    try:
        d = json.loads(out)
    except Exception as e:
        return {"ok": False, "error": "JSON 파싱 실패: %s" % e}
    # scar 스텝 cwd 드롭다운 — 등록 프로젝트(번호·이름·경로). 선언에는 전개된 경로를 저장한다
    d["projects"] = [{"id": r.get("id"), "name": r.get("name"),
                      "path": os.path.expanduser(r.get("path") or "")}
                     for r in (hooks.load_projects_list() or []) if r.get("path")]
    d["ok"] = True
    return d


def _schedule_suggest(prompt):
    ok, out = _schedule_sh(["job", "suggest", "--prompt", prompt, "--json"], timeout=90)
    if not ok:
        return {"ok": False, "error": out}
    try:
        return json.loads(out)
    except Exception as e:
        return {"ok": False, "error": "JSON 파싱 실패: %s" % e}


def _schedule_user_cmd(args, timeout=25):
    """schedule.sh 를 리스트 인자로 부른다 — **셸을 경유하지 않는다**.

    잡의 `run` 은 사용자가 준 임의의 명령 문자열이다. 셸을 끼우면 그 문자열이
    hub 프로세스 권한으로 즉시 해석된다. 리스트 인자로 넘기면 schedule.sh 는
    그것을 **저장할 값**으로만 다루고, 실행은 launchd 시점에 래퍼가 한다.
    """
    if not os.path.isfile(SCHEDULE_SH):
        return False, "schedule.sh 없음: %s (SCHEDULE_SH 로 지정 가능)" % SCHEDULE_SH
    try:
        pr = subprocess.run(["/bin/bash", SCHEDULE_SH, "user"] + args,
                            capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "schedule.sh user 타임아웃(%d초)" % timeout
    except Exception as e:
        return False, "호출 실패: %s" % e
    out = (pr.stdout or "").strip()
    err = (pr.stderr or "").strip()
    if pr.returncode != 0:
        # 사유는 prj3 가 이미 사람이 읽을 한 줄로 준다 — 가공하지 않고 그대로 올린다
        return False, (err or out or "exit %d (출력 없음)" % pr.returncode)
    return True, out


def _job_subscribe_args(action, body):
    """Issue704: 잡 폼 payload 의 `subscribe` → prj3 `user job-add|job-edit --subscribe-json` 인자.

    → (인자 목록, None) | (None, 오류문). 키가 없으면(None 포함) 인자를 싣지 않는다 — 손대지 않은
    폼 저장이 선언을 지우지 않게. 값은 `"none"`(명시적 무통지) · `""`(선언 지움 — 수정에서만) ·
    비어 있지 않은 이벤트 매핑. 이벤트·채널 해석과 검증은 prj3 `_sub_parse` 가 한다(판정 단일 지점) —
    여기는 형태만 거른다.
    """
    v = (body or {}).get("subscribe")
    if v is None:
        return [], None
    if isinstance(v, str):
        if v == "none":
            return ["--subscribe-json", "none"], None
        if v == "":
            return (["--subscribe-json", ""] if action == "job-edit" else []), None
        return None, "subscribe 는 \"none\"·\"\"(지움)·이벤트 매핑 중 하나다: %r" % v
    if isinstance(v, dict) and v:
        return ["--subscribe-json", json.dumps(v, ensure_ascii=False)], None
    return None, "subscribe 는 비어 있지 않은 이벤트 매핑이어야 한다: %r" % (v,)


def _schedule_dispatch_job(name, timeout=120, arg=""):
    """지금 실행 — 선언된 잡을 지목한다(Issue540 의 dispatch --job).

    prj3#Issue691: 사람이 누른 ▶ 는 멈춤을 뚫는다(`--force`). 결과는 `--json` 1줄로 받아
    스텝 단위까지 말한다 — 래퍼가 종료코드 계약(0/10/11/12)을 갖게 되면서 가능해졌다.
    """
    if not os.path.isfile(SCHEDULE_SH):
        return False, "schedule.sh 없음: %s" % SCHEDULE_SH
    try:
        # Issue540: 스케줄 행 메뉴의 ▶ 는 그 시각의 인자(morning 등)를 싣는다
        pr = subprocess.run(["/bin/bash", SCHEDULE_SH, "dispatch", "--job", name,
                             "--event", "hub-ui", "--force", "--json"]
                            + (["--arg", arg] if arg else []),
                            capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "실행이 %d초를 넘겼다 — 잡은 계속 돌고 있을 수 있다" % timeout
    except Exception as e:
        return False, "호출 실패: %s" % e
    if pr.returncode != 0:
        return False, ((pr.stderr or "").strip() or "exit %d" % pr.returncode)
    try:
        r = json.loads((pr.stdout or "").strip().splitlines()[-1])
    except Exception:
        return True, (pr.stdout or "").strip() or "실행 완료"
    steps = r.get("steps") or []
    bad = [st for st in steps if st.get("result") not in ("ok", "skip")]
    msg = "%s → %s (스텝 %d%s)" % (name, r.get("result"), len(steps),
                                  (" · #%d %s" % (bad[0]["n"], bad[0]["result"])) if bad else "")
    # prj3#Issue698: 실패 **사유**를 함께 올린다 — «failed» 한 단어로는 원인이 풀렸는지 알 수 없다
    tail = (bad[0].get("tail") or []) if bad else []
    if tail:
        msg += "\n" + "\n".join("  " + x for x in tail)
    return r.get("result") == "ok", msg


# ── Issue725: ☁️ Cloud 루틴(claude.ai `/schedule`) 읽기 전용 구획 ─────────────────────────────────
# 단계 0 실측(2026-11-04): hub(Python)는 `/v1/code/triggers` 를 직접 못 부른다 — OAuth 토큰은 Claude 프로세스 안에서만
#   붙고 밖으로 나오지 않는다(`RemoteTrigger` 도구). hub 가 자격증명을 뒤지지 않는다 →
#   Claude 세션이 `RemoteTrigger list` 결과를 이 모듈의 `ingest` 로 스냅샷 파일에 떠 두고, hub 는 **읽어서 렌더만** 한다.
# 🔴 읽기 전용 — 이 아래 코드는 네트워크·subprocess·mq 를 쓰지 않는다. 루틴 발화(`run`/`/fire`)·생성·편집 경로 없음(정본은 claude.ai).
#    통지(log/notify/act)는 prj3 S2 이후 몫 — 여기서 mq 항목·알림을 만들지 않는다.
CLOUD_STALE_SECS = 24 * 3600
_CLOUD_ROUTINES_FILE = "cloud-routines.json"
_CLOUD_HOWTO = ("갱신: Claude 세션에서 `RemoteTrigger list` 를 실행해 원본 JSON 을 "
                "`python3 services/hub/hub_schedule.py ingest` 표준입력으로 넘긴다")
_CLOUD_STATUS_PREFIX = "ROUTINE_RUN_STATUS_"
_CLOUD_FAIL_PREFIX = "ROUTINE_RUN_FAILURE_REASON_"


def _cloud_routines_path():
    """스냅샷 경로 — env `CLOUD_ROUTINES_SNAPSHOT` > hub 상태 폴더(hub_data_dir, Issue714 단일 판정)."""
    env = os.environ.get("CLOUD_ROUTINES_SNAPSHOT", "").strip()
    if env:
        return env
    ddir = hooks.data_dir() if getattr(hooks, "data_dir", None) else None
    if not ddir:
        # 독립 실행(ingest CLI)용 폴백 — hub_core 는 server 를 import 하지 않는 말단이다.
        # ⚠️ 이름 import 가 아니라 **이 파일의 위치(심볼릭 링크 미해석)** 로 불러온다: python 은 sys.path[0] 를 realpath 로 풀어
        #    `services/hub` 심볼릭 링크로 기동한 운영 hub 와 다른 폴더(plugins/fpm-core/data/hub)를 고르게 된다.
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_hub_core_for_cloud", os.path.join(os.path.dirname(os.path.abspath(__file__)), "hub_core.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ddir = mod.hub_data_dir()
    return os.path.join(ddir, _CLOUD_ROUTINES_FILE)


def _cloud_strip(v, prefix):
    s = str(v or "")
    return s[len(prefix):] if s.startswith(prefix) else s


def _cloud_kinds(t):
    """트리거 종류 — 응답에 종류 필드가 없어 존재하는 단서에서 유도한다(검증 필요: github 는 실계정 사례 없음)."""
    kinds = []
    if t.get("cron_expression"):
        kinds.append("schedule")
    if t.get("run_once_at"):
        kinds.append("once")
    if t.get("api_token_hint"):
        kinds.append("api")
    if t.get("webhook_triggers") or t.get("github_triggers"):
        kinds.append("github")
    return kinds


def _cloud_routines_normalize(raw, now=None):
    """`RemoteTrigger list` 원본(`{data:[…]}` 또는 목록) → 스냅샷 dict. 필요한 키만 — 계정 uuid·프롬프트 전문은 버린다.
    형태가 틀리면 ValueError."""
    items = raw.get("data") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("`data` 목록이 없다 — RemoteTrigger list 원본이 아니다")
    now = time.time() if now is None else now
    out = []
    for t in items:
        if not isinstance(t, dict) or not t.get("id"):
            raise ValueError("루틴 항목에 id 가 없다")
        enabled = bool(t.get("enabled"))
        lr = t.get("last_run") if isinstance(t.get("last_run"), dict) else None
        last = None
        if lr:
            fr = _cloud_strip(lr.get("failure_reason"), _CLOUD_FAIL_PREFIX)
            last = {"status": _cloud_strip(lr.get("status"), _CLOUD_STATUS_PREFIX).lower() or "unknown",
                    "fired_at": lr.get("fired_at"), "finished_at": lr.get("finished_at"),
                    "failure_reason": None if fr in ("", "UNSPECIFIED") else fr}
        sess = t.get("persistent_session_id") or (lr or {}).get("session_id")
        out.append({
            "id": str(t["id"]), "name": str(t.get("name") or t["id"]), "enabled": enabled,
            "kinds": _cloud_kinds(t), "cron": t.get("cron_expression") or None,
            "run_once_at": t.get("run_once_at") or None,
            # 꺼진·종료된 루틴의 next_run_at 은 서버가 남긴 잔값 — 예정처럼 보이면 거짓이라 숨긴다
            "next_run_at": (t.get("next_run_at") or None) if enabled else None,
            "ended_reason": t.get("ended_reason") or None,
            "last_fired_at": t.get("last_fired_at") or None, "last_run": last,
            "url": "https://claude.ai/code/routines/%s" % t["id"],
            "session_url": ("https://claude.ai/code/%s" % sess) if sess else None,
        })
    return {"version": 1, "source": "RemoteTrigger list", "captured_ts": int(now),
            "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "truncated": bool(raw.get("has_more")) if isinstance(raw, dict) else False,
            "routines": out}


def _cloud_routines_ingest(text, now=None, path=None):
    """원본 텍스트 → 정규화 → 원자적 저장. → (ok, 메시지). 거부되면 기존 스냅샷은 그대로다.
    도구 출력 머리글(`HTTP 200`)은 첫 `{`/`[` 앞이라 건너뛴다."""
    text = text or ""
    i = min([k for k in (text.find("{"), text.find("[")) if k >= 0] or [-1])
    if i < 0:
        return False, "JSON 이 없다 — RemoteTrigger list 원본을 넘겨야 한다"
    try:
        raw, _ = json.JSONDecoder().raw_decode(text[i:])
        snap = _cloud_routines_normalize(raw, now=now)
    except (ValueError, TypeError) as e:
        return False, "스냅샷 거부: %s" % e
    fp = path or _cloud_routines_path()
    try:
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        import tempfile
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(fp), prefix=".cloud-routines.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(snap, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, fp)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    except OSError as e:
        return False, "저장 실패: %s" % e
    return True, "루틴 %d건 저장 (%s) → %s" % (len(snap["routines"]), snap["captured_at"], _tilde_home(fp))


def _cloud_routines_collect(now=None):
    """스냅샷을 읽어 화면용으로 낸다. 실패는 숨기지 않는다 — state: ok · stale(낡음, 목록은 보임) · missing · corrupt."""
    now = time.time() if now is None else now
    fp = _cloud_routines_path()
    base = {"ok": False, "state": "missing", "error": None, "captured_at": None, "captured_ts": None,
            "age_secs": None, "stale_after_secs": CLOUD_STALE_SECS, "truncated": False, "routines": [],
            "path": _tilde_home(fp)}
    if not os.path.isfile(fp):
        base["error"] = "스냅샷 없음: %s — hub 는 claude.ai 를 직접 부르지 못한다. %s" % (_tilde_home(fp), _CLOUD_HOWTO)
        return base
    try:
        with open(fp, encoding="utf-8") as fh:
            d = json.load(fh)
    except (ValueError, OSError) as e:
        base.update(state="corrupt", error="스냅샷 손상(JSON 읽기 실패): %s — %s" % (e, _CLOUD_HOWTO))
        return base
    if not (isinstance(d, dict) and isinstance(d.get("routines"), list) and isinstance(d.get("captured_ts"), int)):
        base.update(state="corrupt", error="스냅샷 손상(구조 이상: routines·captured_ts) — %s" % _CLOUD_HOWTO)
        return base
    age = max(0, int(now - d["captured_ts"]))
    base.update(ok=True, state="ok", captured_at=d.get("captured_at"), captured_ts=d["captured_ts"], age_secs=age,
                truncated=bool(d.get("truncated")), routines=d["routines"])
    if age > CLOUD_STALE_SECS:
        base.update(state="stale", error="스냅샷이 낡았다(%d시간 전) — %s" % (age // 3600, _CLOUD_HOWTO))
    return base


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "ingest":
        raw_text = open(sys.argv[2], encoding="utf-8").read() if len(sys.argv) > 2 else sys.stdin.read()
        ok_, msg_ = _cloud_routines_ingest(raw_text)
        print(("✅ " if ok_ else "❌ ") + msg_, file=sys.stdout if ok_ else sys.stderr)
        sys.exit(0 if ok_ else 1)
    print("usage: hub_schedule.py ingest [RemoteTrigger-list.json]   (없으면 표준입력)", file=sys.stderr)
    sys.exit(2)
