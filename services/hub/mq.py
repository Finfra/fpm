"""hub aoa-mq — 큐 수집·in_progress 경과·분류 로더·/mq-doc 문서 조립·tick 구동/락·progress 래퍼·잡 큐 예약 (Issue700 U5 · 설계 hub-server-modules.md 2.2 U5).

server.py 에서 **원문 그대로** 떼어낸 모듈 수준 상수·함수다(이름 치환 5곳만 아래 «훅»·`HUB_REPO_ROOT`). server 는 같은 이름으로 재노출한다.
방향 규칙(설계 2.1 2항): hub_core·html_text 와 stdlib 만 import 한다 — server 를 import 하지 않는다.

옮기지 않은 것 — Handler 메서드(`_handle_mq_page`·`_handle_mq_doc`·`_handle_mq_ack`·`_handle_mq_progress` 와 `/mq`·`/mq-data`·`/mq-doc` 분기)는
`self`·`_ip_allowed`·`INBOX_ROOT`·`_send_md_html` 에 의존해 Handler 분리 단위에서 다룬다(mq_routes.py 는 그때). 이 모듈은 그 핸들러들이 부르는 **순수 함수·상태**만 소유한다.

패치 지점(R1·R2):
  * 값 상수 — `MQ_DIR`·`AOA_MQ_TICK`·`_MQ_CLASS_PATHS`·`_MQ_LOCK`·`AOA_MQ_ENQUEUE`·`MQ_DONE_LIMIT` 는 이 모듈이 소유한다(A 전략: 패치 대상 이전).
    테스트는 `mq.MQ_DIR = path`·`mq._MQ_CLASS_PATHS = (…)` 로 패치한다(종전 `server.X = …` 는 이동 뒤 효과가 없다 → 같은 변경에서 테스트를 고쳤다).
    server 쪽 `server.MQ_DIR` 등은 모듈 `__getattr__` 로 **현재 값 읽기 호환**만 한다 — server 본문은 `mq.MQ_DIR` 로 호출 시점에 읽는다(맨 이름 읽기 0).
    `_MQ_LOCK` 은 import 시점에 MQ_DIR 에서 유도된다(종전과 같다 — 이후 MQ_DIR 패치는 락 경로를 바꾸지 않는다).
  * 컨테이너 — `_MQ_CLASS_MOD` 는 같은 dict 객체(`server._MQ_CLASS_MOD.clear()` 유효).
  * 훅(B 전략: 호출 시점 조회) — server 에 남은 이름 4개(`_registered_project_entries`·`_load_projects_list`·`_transcript_cwd`·`_session_open_mode`)는
    `hooks.<이름>()` 으로 부른다. server 가 import 직후 `lambda *a: <server 전역>(*a)` 로 세우므로 **호출 시점에 server 의 현재 이름**을 읽는다 —
    `server._registered_project_entries = …` 같은 테스트 패치가 그대로 유효하다. 훅이 안 세워진 채 부르면 TypeError(조용한 폴백 없음).
tick 은 hub 가 주기 구동하지 않는다(prj3#Issue537 로 schedule.yml 이관). 이 모듈의 tick 은 사용자가 /mq 에서 액션을 누른 직후의 `--consume-only` 반응 경로뿐이다.
"""

import html
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import quote

from hub_core import HUB_REPO_ROOT, cwd_hash, projects, projects_lock, sessions, sessions_lock
from html_text import _tilde_home


class MqHooks:
    """server 에 남은 이름의 호출 시점 조회 훅 — server 가 import 직후 세운다(수정 금지: 테스트 패치가 이 경로로 닿는다)."""
    registered_project_entries = None   # () -> [(prj번호, 경로)]
    load_projects_list = None           # () -> [{path, …}]
    transcript_cwd = None               # (sid) -> cwd | None
    session_open_mode = None            # (sid) -> (모드, 열기 가능)


hooks = MqHooks()


# ── Issue420: aoa-mq 큐 수집 ──────────────────────────────────────────────
# 경로 knob 은 tick(mcp/aoa-mq/aoa-mq-tick.sh:33)과 **같은 것**을 쓴다. 하드코딩하면
#   prj5 레거시 큐(~/_git/___common/data/aoa/mq)를 보게 되어 화면과 실제가 갈린다.
MQ_DIR = os.environ.get("AOA_MQ_DIR") or os.path.join(
    os.path.expanduser("~"), ".claude", "data", "aoa", "mq")
MQ_DONE_LIMIT = 40          # 종결분은 최근 N 건만 — 전량이면 화면이 과거로 덮인다

def _mq_read_dir(d, limit=None):
    """큐 디렉토리의 *.json 을 dict 목록으로. 깨진 파일은 건너뛰되 개수는 센다."""
    out, broken = [], 0
    try:
        names = sorted(os.listdir(d), reverse=True)
    except OSError:
        return out, broken
    for nm in names:
        if not nm.endswith(".json"):
            continue
        if limit is not None and len(out) >= limit:
            break
        try:
            with open(os.path.join(d, nm), encoding="utf-8") as fh:
                item = json.load(fh)
        except Exception:
            broken += 1
            continue
        if isinstance(item, dict):
            item.setdefault("id", nm[:-5])
            # Issue504: mtime 을 **읽는 자리에서** 같이 싣는다. in_progress 경과의 폴백
            #   기준이고, 나중에 다시 stat 하면 그 사이 종결·정리로 파일이 사라진 건이
            #   통째로 "기준 시각 없음" 이 된다 — 감시에서 빠지는 항목을 만들지 않는 것이
            #   tick 7.7 절의 목적이므로 여기도 같은 쪽으로 붙인다.
            try:
                item["_mtime"] = int(os.path.getmtime(os.path.join(d, nm)))
            except OSError:
                item["_mtime"] = 0
            out.append(item)
    return out, broken

# Issue504 — in_progress 경과 배지. 화면 쪽 절반이고, 감시 쪽 절반은 prj3#Issue638_1
#   (`mcp/aoa-mq/aoa-mq-tick.sh` 7.7 절)이 이미 세웠다. 둘은 **같은 임계**를 봐야 한다 —
#   화면의 ⚠ 와 Discord 통지가 다른 시점에 켜지면 사람이 둘 중 무엇을 믿을지 갈린다.
#   🔴 그래서 숫자를 이쪽에 복제하지 않고 prj3 policy.yml 을 **읽는다**.
def _mq_policy(key, default=None):
    """policy.yml 의 평탄 키 1개. 파싱 규칙은 tick 의 `pol()` 과 같다.

    YAML 파서를 쓰지 않는 이유: 정본 소비자인 tick 이 grep/sed 로 읽으므로, 여기서만
    정교하게 읽으면 같은 파일을 두 문법으로 해석하게 된다(주석·인용 처리가 갈린다).
    실패는 예외로 올리지 않고 default 로 떨어진다 — 배지 하나 때문에 /mq 가 통째로
    죽는 것이 더 나쁘다.
    """
    try:
        with open(os.path.join(MQ_DIR, "policy.yml"), encoding="utf-8") as fh:
            pat = re.compile(r"^\s*%s\s*:\s*(.*)$" % re.escape(key))
            for line in fh:
                m = pat.match(line)
                if not m:
                    continue
                v = m.group(1).split("#")[0].strip()
                return v if v else default
    except Exception:
        pass
    return default


def _mq_wip_stale_hours():
    """적체 임계(시간). 정본은 prj3 policy `wip_stale_hours`, 부재·오류 시 tick 과 같은 6."""
    try:
        return max(0, int(float(_mq_policy("wip_stale_hours", "6"))))
    except (TypeError, ValueError):
        return 6


_MQ_WIP_FMTS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M")   # tick `iso2epoch` 가 받는 형식


def _mq_wip_age(item, now):
    """in_progress 경과 → (초, 기준). 규칙은 tick 7.7 절과 **같다**.

    started_at → 없거나 파싱 불가면 큐 파일 mtime 으로 떨어진다. 기준 시각 부재가 곧
    감시 면제가 되어서는 안 되기 때문이다. 둘 다 없으면 (None, "") 로 **미상을 드러낸다**
    — 화면에서 조용히 빠지면 in_progress 를 재발견할 경로가 사라진다.
    """
    at = (item.get("started_at") or "").strip()
    if at:
        for fmt in _MQ_WIP_FMTS:
            try:
                return max(0, now - int(time.mktime(time.strptime(at, fmt)))), "started_at"
            except ValueError:
                continue
    mt = item.get("_mtime") or 0
    if mt:
        return max(0, now - int(mt)), "mtime"
    return None, ""


def _mq_claimed_session(claimed_by):
    """Issue526: `session:<sid>` → {sid, cwd}. 세션 꼴이 아니면 None.

    cwd 는 hub `sessions` 레지스트리(sid 는 (cwd_hash, sid) 키의 둘째)에서 찾는다.
    없으면 cwd=None — 종료·미등록 세션이다. 추측으로 채우지 않는다(틀린 창을 여느니 못 연다).
    """
    t = str(claimed_by or "").strip()
    if not t.startswith("session:"):
        return None
    sid = t[len("session:"):].strip()
    if not sid:
        return None
    cwd = None
    with sessions_lock:
        hs = [h for (h, s) in sessions.keys() if s == sid]
    if hs:
        with projects_lock:
            for h in hs:
                c = (projects.get(h) or {}).get("cwd")
                if c:
                    cwd = c
                    break
    if cwd:
        return _claimed_with_view({"sid": sid, "cwd": cwd, "live": True}, hs)
    # 종료된 세션(session_end 로 레지스트리에서 빠짐)도 /open-session 으로 resume 된다.
    #   cwd 는 트랜스크립트에 **기록된 값**을 읽는다 — 추측이 아니다. 없으면 종전대로 None.
    return _claimed_with_view({"sid": sid, "cwd": hooks.transcript_cwd(sid), "live": False}, hs)


def _claimed_with_view(sc, hs=()):
    """Issue595: 집은 주체에 «열기 가능 여부»와 «열기 대체 URL»을 함께 싣는다.

    can_open 은 헤더 버튼·/open-session 과 같은 판정(`_session_open_mode`) — 화면이 따로
    추측하지 않는다. view_url 은 hub 세션 뷰(`/s/{h}/{sid}?token=`) — 레지스트리 밖이면
    prj3#Issue737 종료 세션 폴백(트랜스크립트)으로 열린다. 대상 cwd 가 미등록 프로젝트면 None.
    """
    sid = sc["sid"]
    sc["can_open"] = hooks.session_open_mode(sid)[1]
    sc["view_url"] = _session_view_url(sc.get("cwd"), sid, hs)
    return sc


def _session_view_url(cwd, sid, hs=()):
    """세션 뷰 URL. 레지스트리 키(h)가 있으면 그것, 없으면 cwd 의 등록 프로젝트(정확 일치 →
    가장 긴 상위 폴더). 토큰이 없으면 None — 열리지 않는 링크를 만들지 않는다."""
    cands = list(hs or ())
    if cwd:
        cands.append(cwd_hash(cwd.rstrip("/")))
    with projects_lock:
        for h in cands:
            tok = (projects.get(h) or {}).get("token")
            if tok:
                return f"/s/{h}/{sid}?token={tok}"
        if not cwd:
            return None
        best = None
        for h, p in projects.items():
            pc = (p.get("cwd") or "").rstrip("/")
            if pc and p.get("token") and (cwd == pc or cwd.startswith(pc + "/")):
                if best is None or len(pc) > len(best[1]):
                    best = (h, pc, p["token"])
    return f"/s/{best[0]}/{sid}?token={best[2]}" if best else None


# Issue624: «할 일 / 예약 / 대기» 분류 본체는 prj3 aoa-mq MCP 서버의 `_mq_class` 다
#   (jq 짝은 `aoa-mq-lib.sh` AOA_MQ_JQ_CLASS — prj3#Issue1046). 🔴 여기에 규칙을 옮겨 적지 않는다 —
#   세 번째 해석이 생기면 넛지·MCP list 와 화면의 숫자가 갈린다. 파일을 로드해 함수만 빌려 쓴다
#   (`_org_mod` 와 같은 방식, mtime 이 바뀌면 다시 로드). 못 찾으면 None → 수집이 error 로 올린다.
_MQ_CLASS_PATHS = tuple(p for p in (
    os.environ.get("AOA_MQ_SERVER_PY"),
    os.path.expanduser("~/.claude/mcp/aoa-mq/server.py"),   # candidate — 정본(prj3)
    os.path.join(HUB_REPO_ROOT, "mcp", "aoa-mq", "server.py"),   # 플러그인 루트 동거본
    os.path.normpath(os.path.join(HUB_REPO_ROOT, "..", "..", "mcp", "aoa-mq", "server.py")),   # repo 루트 mcp 유닛(plugins/fpm-core 두 단계 위) — 소비자 머신엔 ~/.claude 가 플러그인 설치본이라 위가 없다(Issue428 tick 과 같은 처방 · Issue776 fg1 실측). 정본(prj3)이 있으면 정본 우선
) if p)
_MQ_CLASS_MOD: dict = {}    # path -> (mtime, fn)
_MQ_CLASS_LOCK = threading.Lock()


def _mq_classifier():
    """prj3 `_mq_class(item, now_str)` 를 돌려준다. 어느 후보에도 없으면 None."""
    import importlib.util
    for path in _MQ_CLASS_PATHS:
        try:
            mt = os.stat(path).st_mtime
        except OSError:
            continue
        with _MQ_CLASS_LOCK:
            hit = _MQ_CLASS_MOD.get(path)
            if hit and hit[0] == mt:
                return hit[1]
            try:
                spec = importlib.util.spec_from_file_location("aoa_mq_server", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)     # 최상위는 상수 정의뿐 — main() 은 __main__ 가드 안
            except Exception:
                continue
            fn = getattr(mod, "_mq_class", None)
            if not callable(fn):
                continue
            _MQ_CLASS_MOD[path] = (mt, fn)
            return fn
    return None


def _mq_collect():
    """미종결 + 최근 종결분. 수집 실패는 숨기지 않고 error 로 올린다(조용한 0 금지).

    Issue506 — 진행 3종(`claimed_by`·`progress`·`result` + 짝 시각, prj3#Issue643)은
    **해석하지 않고 그대로 통과**한다. `_mq_read_dir` 가 큐 JSON 전체를 싣고 여기서
    키를 고르지 않으므로 별도 배선이 없다 — 이것이 계약이다. 🔴 여기에 화이트리스트를
    세우면 prj3 가 필드를 하나 더할 때마다 화면이 조용히 그것을 떨어뜨린다(정본은 큐
    파일이고 hub 는 렌더만 한다). 회귀는 test_mq_progress_issue506.py 가 지킨다.
    """
    q, qb = _mq_read_dir(os.path.join(MQ_DIR, "queue"))
    d, db = _mq_read_dir(os.path.join(MQ_DIR, "queue_done"), MQ_DONE_LIMIT)
    for it in q:
        it["_bucket"] = "queue"
    for it in d:
        it["_bucket"] = "done"
    err = None
    if not os.path.isdir(MQ_DIR):
        err = "큐 디렉토리 없음: %s (AOA_MQ_DIR 확인)" % MQ_DIR
    elif qb or db:
        err = "JSON 파싱 실패 %d건 (queue %d · done %d)" % (qb + db, qb, db)
    # Issue504: 경과는 **서버가 계산해 실어 보낸다**. 클라이언트가 started_at 을 다시
    #   파싱하면 tick 과 세 번째 해석이 생기고, 브라우저 시계가 틀린 만큼 화면이 틀린다.
    now = int(time.time())
    stale_h = _mq_wip_stale_hours()
    for it in q:
        if (it.get("status") or "") != "in_progress":
            continue
        age, basis = _mq_wip_age(it, now)
        it["_wip_age_sec"] = age
        it["_wip_basis"] = basis
    # Issue526: 집은 주체가 세션이면 그 세션의 cwd 를 덧붙인다 — 화면이 /open-session 으로
    #   바로 넘어가게. 원 필드(`claimed_by`)는 건드리지 않는다(위 docstring 계약).
    #   cwd 가 null 이면 hub 레지스트리에 없는 세션(종료·미등록)이라는 뜻이다.
    for it in q + d:
        sc = _mq_claimed_session(it.get("claimed_by"))
        if sc:
            it["_claimed_session"] = sc
    # prj3#Issue1060_1: 항목의 주제 prj(`subject_prj` — prj3 enqueue 가 본문 머리에서 뽑는다)를
    #   «prjN · 폴더명» 표시값으로 붙인다. 총괄 [컨펌] 은 source 가 `봇@.claude` 라 «프로젝트» 열이
    #   `.claude` 로만 보였다(2026-10-10). 원 필드는 건드리지 않는다(위 docstring 계약). 매핑이 없으면 번호만.
    names = None
    for it in q + d:
        sp = it.get("subject_prj")
        if not isinstance(sp, str) or not sp.startswith("prj"):
            continue
        if names is None:
            names = {pid: os.path.basename(path) for pid, path in hooks.registered_project_entries()}
        nm = names.get(sp[3:])
        it["_subject_label"] = "%s · %s" % (sp, nm) if nm else sp
    # Issue704: 미종결분의 «받는 곳» — prj3 `aoa_mq_subscribers` 를 bash 1회로 돌린 토큰 목록을 붙인다.
    #   판정은 prj3 lib 한 곳이다(hub 가 target·to_bot·policy 를 다시 해석하지 않는다). 실패면 필드가 없다.
    subs = _mq_subscribers_batch(q)
    for it in q:
        if it.get("id") in subs:
            it["_subs"] = subs[it["id"]]
    # Issue624: 미종결분만 분류한다 — 종결분은 «할 일» 이 아니다. 시각 형식은 prj3 t_list 와 같다.
    counts = {"action": None, "reserved": None, "wait": None}
    cls = _mq_classifier()
    if cls is None:
        err = "; ".join(x for x in (err, "분류 함수 없음: prj3 aoa-mq server.py `_mq_class` (AOA_MQ_SERVER_PY 확인)") if x)
    else:
        counts = {"action": 0, "reserved": 0, "wait": 0}
        now_str = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))
        for it in q:
            c = cls(it, now_str)
            it["_class"] = c
            counts[c] = counts.get(c, 0) + 1
    # Issue738_1: 판정 결과를 항목에 붙인다 — state·wait_kind·wait_on 은 prj3 판정 함수 값 그대로(재해석 없음).
    #   원 필드(anchor·wait_on 등)는 위 pass-through 계약대로 건드리지 않는다. 판정을 못 읽으면 judge_error 로 알리고
    #   항목에는 _judge 를 붙이지 않는다(ok 는 그대로 — 큐 수집 자체는 성공했다).
    judge_error, human_waiting, auto_n = "", None, None
    jw = mq_judge_waiting()
    if jw is not None:
        jmap = {i.get("id"): i for i in jw["items"] if isinstance(i, dict)}
        for it in q:
            ji = jmap.get(it.get("id"))
            if ji:
                it["_judge"] = {"state": ji.get("state"), "wait_kind": ji.get("wait_kind"),
                                "wait_on": ji.get("wait_on") or [], "kinds": ji.get("kinds") or []}
        human_waiting = jw.get("human_waiting")
    ja = mq_judge_auto_closed()
    if ja is not None:
        amap = {i.get("id"): i for i in ja["items"] if isinstance(i, dict)}
        for it in d:
            ai = amap.get(it.get("id"))
            if ai:
                it["_auto_closed"] = ai.get("note") or "auto:source-closed"
        auto_n = ja.get("count", len(ja["items"]))
    if jw is None or ja is None:
        judge_error = mq_judge_error() or "판정 함수를 읽지 못했다"
    return {
        "ok": err is None, "error": err, "mq_dir": _tilde_home(MQ_DIR),   # Issue616_6 — 표시용
        "judge_error": judge_error, "human_waiting": human_waiting, "auto_closed_count": auto_n,   # Issue738_1
        "items": q + d, "open_count": len(q), "done_count": len(d),
        "action_count": counts["action"], "reserved_count": counts["reserved"], "wait_count": counts["wait"],
        "wip_stale_hours": stale_h,      # 임계 정본은 prj3 policy — 화면은 받아 쓰기만 한다
        "ts": now,
    }


# ── Issue565: /mq-doc 문서 뷰 ────────────────────────────────────────────────
# 큐 표의 내용 열은 `esc()` 가 개행까지 뭉개 한 덩어리 산문이 된다. 문서 뷰는 mq 1건을
#   `..show` 와 같은 md-doc 셸로 연다. md 는 큐 JSON 을 **읽는 자리에서** 조립하고 파일을
#   만들지 않는다 — htm 폴더에 mq 사본을 쌓으면 정본이 둘이 된다(정본은 큐 파일, Issue506).
#   ⚠️ 휴리스틱은 **보이는 구조만** 드러낸다: 번호(`N)`)·원문자(`①`)·선두 태그(`[..]`)·문장 끝.
#      뜻을 해석해 재배열하지 않는다 — 원문은 📋 «내용 복사» 로 언제든 얻는다.
_MQ_DOC_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_MQ_TAGS_RE = re.compile(r"^\s*((?:\[[^\[\]\n]{1,30}\]\s*)+)")
_MQ_ENUM_RE = re.compile(r"^(\d{1,2})[.)]\s+(.*)$")
_MQ_ENUM_INLINE_RE = re.compile(r"(?:^|(?<=\s))(\d{1,2})\)\s")
_MQ_SENT_RE = re.compile(r"(?<=[^\d\s.]\.)\s+")      # `v1.2 ` 의 숫자 뒤 점은 문장 끝이 아니다
_MQ_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_MQ_MD_ESC_RE = re.compile(r"([\\`*_<>\[\]~|#])")
# 경로·이슈·mq id 3종만 링크 후보다. 경로의 선두 경계는 /mq 화면 `PATH_RE`(resultHtml)와 같다 —
#   상대경로 가운데(`mcp/aoa-mq/…`)를 절대경로로 집지 않는다. hub 문서 판정도 `HUB_DOC_RE` 와 같다.
_MQ_INLINE_RE = re.compile(
    r"(?P<path>(?:^|(?<=[\s(\[]))(?:~|/)[^\s\"'<>()\[\]]*/[^\s\"'<>()\[\]]+)"
    # 경계는 `\b` 가 아니라 ASCII 로 판정한다 — 한글도 `\w` 라 `Issue556을` 에서 `\b` 가 서지 않는다
    r"|(?P<iss>(?<![A-Za-z0-9_])prj(?P<ip>\d+(?:[a-z]\d*)?)(?P<sep>#| )Issue(?P<ii>\d+(?:_\d+)*)(?![\dA-Za-z_]))"
    r"|(?P<mq>(?<![\d-])\d{8}-\d{6}-\d{3}(?![\d-]))")
_MQ_HUB_DOC_RE = re.compile(r"^/.+/_doc_work/(?:htm|z_done/htm)/hub_htm_[^/]+\.md$")


def _mq_find_item(mid):
    """id → (item, 파일 경로). 형식 밖이면 ValueError, 없으면 (None, None).

    `_mq_collect` 는 종결분을 최근 40건만 싣지만 문서 뷰는 그 한도와 무관하게 `<id>.json` 을
    직접 연다 — 본문 속 링크로 들어온 옛 id 도 열려야 한다. id 는 파일명 조각이 되므로
    `/`·`.` 없는 형식만 받는다(경로 탈출 차단). 깨진 JSON 은 RuntimeError — 조용히 404 로
    뭉개면 "없다" 와 "읽지 못했다" 가 한 모양이 된다."""
    mid = str(mid or "")
    if not _MQ_DOC_ID_RE.match(mid):
        raise ValueError("invalid mq id")
    for sub, bucket in (("queue", "queue"), ("queue_done", "done")):
        fp = os.path.join(MQ_DIR, sub, mid + ".json")
        try:
            with open(fp, encoding="utf-8") as fh:
                item = json.load(fh)
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as e:
            raise RuntimeError("mq 파일을 읽지 못함: %s (%s)" % (fp, e))
        if not isinstance(item, dict):
            raise RuntimeError("mq 파일 형식 오류(객체 아님): %s" % fp)
        item.setdefault("id", mid)
        item["_bucket"] = bucket
        return item, fp
    return None, None


def _mq_md_esc(t):
    return _MQ_MD_ESC_RE.sub(r"\\\1", str(t))


def _mq_md_inline(text, self_id=""):
    """평문 한 조각 → md. 저작 내용은 마크업이 되지 않게 이스케이프하고, 경로는 code,
    `prjN#IssueM` 은 /issue, 다른 mq id 는 /mq-doc 링크로 세운다(자기 id 는 글자 그대로)."""
    t = str(text or "").replace("\n", " ")
    out, last = [], 0
    for m in _MQ_INLINE_RE.finditer(t):
        s = m.start()
        if m.group("path"):
            p = m.group("path").rstrip(".,;:!?)]")      # 문장부호가 경로 꼬리에 붙어 온다
            out.append(_mq_md_esc(t[last:s]))
            if _MQ_HUB_DOC_RE.match(p):
                out.append("[%s](/md-doc?path=%s)" % (_mq_md_esc(os.path.basename(p)),
                                                      quote(p, safe="")))
            elif "`" in p:
                out.append(_mq_md_esc(p))
            else:
                out.append("`%s`" % p)
            last = s + len(p)
        elif m.group("iss"):
            out.append(_mq_md_esc(t[last:s]))
            out.append("[%s](/issue?prj=%s&id=%s)" % (m.group("iss"), m.group("ip"), m.group("ii")))
            last = m.end()
        else:
            mid = m.group("mq")
            out.append(_mq_md_esc(t[last:s]))
            out.append(mid if mid == self_id else "[%s](/mq-doc?id=%s)" % (mid, mid))
            last = m.end()
    out.append(_mq_md_esc(t[last:]))
    md = "".join(out)
    # 블록 머리의 `1. `·`- `·`+ ` 는 목록으로 먹힌다 — 글자로 남긴다
    return re.sub(r"^(\d+)([.)])(\s)", r"\1\\\2\3", re.sub(r"^([-+])(\s)", r"\\\1\2", md))


def _mq_tags(text):
    """선두 `[태그] [태그]` → (태그 목록, 나머지)."""
    m = _MQ_TAGS_RE.match(text)
    if not m:
        return [], text
    return re.findall(r"\[([^\[\]\n]{1,30})\]", m.group(1)), text[m.end():].strip()


def _mq_chips(tags):
    return "".join("`%s` " % t.replace("`", "") for t in tags)


def _mq_split_inline_enum(line):
    """한 줄 안의 `1) … 2) …` (1부터 연번 2개 이상)만 쪼갠다. 앞부분이 있으면 첫 조각."""
    cuts, want = [], 1
    for m in _MQ_ENUM_INLINE_RE.finditer(line):
        if int(m.group(1)) == want:
            cuts.append(m.start())
            want += 1
    if len(cuts) < 2:
        return [line]
    head = line[:cuts[0]].strip()
    return ([head] if head else []) + [line[a:b].strip() for a, b in zip(cuts, cuts[1:] + [len(line)])]


def _mq_split_circled(text):
    """`머리 — ① … ② …` → (머리, [① …, ② …]). 원문자 2개 이상일 때만."""
    idx = [i for i, ch in enumerate(text) if ch in _MQ_CIRCLED]
    if len(idx) < 2:
        return text, []
    head = text[:idx[0]].rstrip().rstrip("—–:-").rstrip()
    return head, [text[a:b].strip() for a, b in zip(idx, idx[1:] + [len(text)])]


def _mq_message_md(msg, self_id=""):
    """본문 → (제목, md 조각). 제목은 첫 줄의 ` — ` 앞(선두 태그 제외)이고 헤더 h1 이 된다."""
    text = str(msg or "").replace("\r\n", "\n").strip()
    if not text:
        return "", ""
    lines = [ln.rstrip() for ln in text.split("\n")]
    parts = _mq_split_inline_enum(lines[0].strip())
    first, rest = parts[0], parts[1:] + lines[1:]
    if _MQ_ENUM_RE.match(first):              # 첫 줄부터 번호 항목 — 제목으로 뗄 머리가 없다
        first, rest = "", [first] + rest
    tags, headline = _mq_tags(first)
    title, lead = headline, ""
    if " — " in headline:
        a, b = headline.split(" — ", 1)
        if a.strip() and len(a) <= 90:
            title, lead = a.strip(), b.strip()
    if not lead and len(title) > 90:
        sents = _MQ_SENT_RE.split(title)
        if len(sents) > 1 and len(sents[0]) <= 90:
            title, lead = sents[0], " ".join(sents[1:])
        else:
            title, lead = title[:60].rstrip() + "…", headline
    out = []
    if tags:
        out += [_mq_chips(tags).rstrip(), ""]
    if lead:
        sents = [s for s in _MQ_SENT_RE.split(lead) if s.strip()]
        if len(sents) >= 2:
            out += ["- " + _mq_md_inline(s, self_id) for s in sents]
        else:
            out.append(_mq_md_inline(lead, self_id))
        out.append("")
    # 이미 md 구조(펜스·표·헤딩·인용)를 가진 본문은 손대지 않는다 — 쪼개면 오히려 깨진다
    if any(ln.lstrip().startswith(("```", "|", "#", ">")) for ln in rest):
        out += ["\n".join(rest), ""]
        return title, "\n".join(out)
    items = []
    for ln in rest:
        items += [p for p in _mq_split_inline_enum(ln.strip()) if p]
    if items:
        n_enum = sum(1 for p in items if _MQ_ENUM_RE.match(p))
        out += ["## 항목 (%d)" % n_enum if n_enum >= 2 else "## 상세", ""]
        for p in items:
            m = _MQ_ENUM_RE.match(p)
            if m:
                prefix, body = m.group(1) + ". ", m.group(2)
            else:
                mb = re.match(r"^[-*•·]\s+(.*)$", p)
                prefix, body = "- ", (mb.group(1) if mb else p)
            head, subs = _mq_split_circled(body)
            if not head and subs:
                head = subs.pop(0)
            tg, head = _mq_tags(head)
            out.append(prefix + _mq_chips(tg) + _mq_md_inline(head, self_id))
            out += ["    - " + _mq_md_inline(s, self_id) for s in subs]
        out.append("")
    return title, "\n".join(out)


def _mq_ts(v):
    return str(v or "").replace("T", " ").strip()


# Issue568 — «공은 누구에게 있나»(prj3#Issue770 aoa-mq.md). 🙋 = in_progress + 남은 needs_human ·
#   ⏳ = waiting · 🔨 = 그 밖의 in_progress. /mq 화면 JS `ballOf()` 와 같은 규칙이다(두 곳 — 서버 md 와
#   클라이언트 표 — 이 같은 말을 해야 한다. 규칙을 바꾸면 둘을 함께 고친다).
_MQ_BALL = {"human": "🙋 내 차례", "wait": "⏳ 대기", "wip": "🔨 작업 중"}


def _mq_ball(item):
    st = str((item or {}).get("status") or "")
    if st == "waiting":
        return "wait"
    if st == "in_progress":
        return "human" if (item.get("needs_human") or []) else "wip"
    return ""


def _mq_item_md(item, target=None, subs=None):
    """mq 1건 → md 문서(frontmatter title + 요약·항목·진행·정보). `/mq-doc` 이 셸에 싣는다.
    Issue568 — `target` 은 prj3 `aoa-mq-progress.sh target <id> --json` 결과(판정 단일 지점).
    호출자가 넘기지 않으면 대상 prj 행을 세우지 않는다(여기서 추측하지 않는다).
    Issue704 — `subs` 는 prj3 `aoa_mq_subscribers` 토큰 목록(`_mq_subscribers_batch`). 없으면 «받는 곳» 행이 없다."""
    mid = str(item.get("id") or "")
    title, body = _mq_message_md(item.get("message"), mid)
    title = "📮 " + (title or ("mq " + mid))
    out = ["---", "title: " + title.replace("\n", " "), "---", "", body.rstrip(), ""]
    prog = [("집은 주체", "claimed_by", "claimed_ts"), ("진행", "progress", "progress_ts"),
            ("결과", "result", "result_ts")]
    lines = []
    for label, k, kt in prog:
        v = str(item.get(k) or "").strip()
        if not v:
            continue       # Issue506 규약 — 없는 기록은 줄 자체를 세우지 않는다
        ts = " (%s)" % _mq_ts(item.get(kt)) if item.get(kt) else ""
        vl = [x for x in v.split("\n") if x.strip()]
        head = ("`%s`" % vl[0].replace("`", "")) if k == "claimed_by" else _mq_md_inline(vl[0], mid)
        lines.append("- **%s**%s — %s" % (label, ts, head))
        lines += ["    - " + _mq_md_inline(x, mid) for x in vl[1:]]
    if lines:
        out += ["## 진행", ""] + lines + [""]
    # Issue568 — 사람 몫 체크리스트(남은 것 · 해소 이력). 둘 다 없으면 절 자체를 세우지 않는다
    need = [str(x) for x in (item.get("needs_human") or [])]
    done = [x for x in (item.get("needs_human_done") or []) if isinstance(x, dict)]
    if need or done:
        out += ["## 🙋 사람 몫", ""]
        out += ["- [ ] " + _mq_md_inline(x, mid) for x in need]
        out += ["- [x] %s — %s (%s)" % (_mq_md_inline(str(d.get("item") or ""), mid), _mq_md_esc(d.get("by") or ""),
                                       _mq_md_esc(_mq_ts(d.get("ts")))) for d in done]
        out += [""]
    st = "`%s`" % str(item.get("status") or "-").replace("`", "")     # code span 은 이스케이프를 풀지 않는다
    if _mq_ball(item):
        st = _MQ_BALL[_mq_ball(item)] + " · " + st
    if item.get("type"):
        st += " · " + _mq_md_esc(item["type"])
    if item.get("kind"):
        st += " (%s)" % _mq_md_esc(item["kind"])
    asks = str(item.get("ask_count") or 0)
    if item.get("last_ask_ts"):
        asks += " · 마지막 " + _mq_ts(item["last_ask_ts"])
    info = [("ID", "`%s`" % mid), ("상태", st),
            ("버킷", "종결" if item.get("_bucket") == "done" else "미종결"),
            ("마감", _mq_md_esc(_mq_ts(item.get("due_ts")))),
            ("등록", _mq_md_esc(_mq_ts(item.get("created_ts")))),
            ("출처", _mq_md_esc(item.get("source") or "")),
            ("질의", asks),
            ("잡", _mq_md_esc(item.get("job") or "")),
            ("감시", _mq_md_esc(json.dumps(item["watch"], ensure_ascii=False)
                                if isinstance(item.get("watch"), (dict, list)) else (item.get("watch") or ""))),
            ("확인", _mq_md_esc(_mq_ts(item.get("ack_ts")))),
            # Issue568 — 대기·승인·대상 prj. 필드가 없으면 행이 없다(Issue506 규약)
            ("대기 조건", _mq_md_esc(item.get("wait_for") or "")),
            ("재확인", _mq_md_esc(_mq_ts(item.get("recheck_ts")))),
            ("승인", _mq_md_esc(" · ".join(x for x in (str(item.get("approved_by") or ""),
                                                    _mq_ts(item.get("approved_ts"))) if x))),
            ("대상 prj", _mq_md_esc(("%s · %s (판정: %s%s)" % (target.get("target") or "-", target.get("cwd") or "-",
                                                             target.get("via") or "-",
                                                             "" if target.get("resolved", True) else " · 미해결"))
                                    if isinstance(target, dict) and (target.get("target") or target.get("cwd")) else "")),
            ("받는 곳", _mq_md_esc(_mq_subs_label(subs or [])))]     # Issue704
    out += ["## 정보", "", "| 항목 | 값 |", "| :--- | :--- |"]
    out += ["| %s | %s |" % (k, v.replace("\n", " ")) for k, v in info if v]
    out += ["", "---", "", "[📮 큐 목록](/mq)", ""]
    return "\n".join(out)


def _mq_source_cwd(source):
    """출처 `계정@프로젝트 (역할)` → 등록 프로젝트 경로(헤더 📁 배지). 못 찾으면 "" — 추측하지 않는다."""
    t = str(source or "")
    if "@" not in t:
        return ""
    name = re.split(r"[\s(]", t.split("@", 1)[1].strip(), maxsplit=1)[0]
    if not name:
        return ""
    for r in (hooks.load_projects_list() or []):
        p = os.path.expanduser(r.get("path") or "").rstrip("/")
        if p and os.path.basename(p) == name:
            return p
    return ""


AOA_MQ_ENQUEUE = os.environ.get("AOA_MQ_ENQUEUE") or os.path.join(
    os.path.expanduser("~"), ".claude", "mcp", "aoa-mq", "aoa-mq-enqueue.sh")


def _mq_enqueue_job(name, due, arg=""):
    """잡 탭 「⏰ 큐 예약」 — aoa-mq-enqueue.sh --job. 존재 검증은 helper 가 한다."""
    if not os.path.isfile(AOA_MQ_ENQUEUE):
        return False, "aoa-mq-enqueue.sh 없음: %s" % AOA_MQ_ENQUEUE
    args = ["/bin/bash", AOA_MQ_ENQUEUE, "--job", name, "--due", due, "--source", "hub-ui@mq"]
    if arg:
        args += ["--arg", arg]
    try:
        pr = subprocess.run(args, capture_output=True, text=True, timeout=20)
    except Exception as e:
        return False, "호출 실패: %s" % e
    if pr.returncode != 0:
        return False, (pr.stderr or pr.stdout or "exit %d" % pr.returncode).strip()
    return True, (pr.stdout or "").strip()


def _resolve_aoa_mq_tick() -> str:
    """aoa-mq tick 스크립트 경로 — **자기 위치 기준을 먼저** 본다 (Issue428).

    종전엔 `~/.claude/mcp/...` 하나만 봤다. jm4 는 `~/.claude` 가 곧 prj3 repo 라
    파일이 있어 드러나지 않았지만, **소비자 머신의 `~/.claude` 는 플러그인 설치본**이라
    그 경로가 없다 — fg1 실측(2026-08-30)에서 hub 의 tick 타이머가 통째로 미기동했고,
    예약 큐가 자동으로 돈 적이 한 번도 없었다. tick 을 수동 실행할 때만 동작해서
    *"큐가 좀 늦네"* 로 보였다.
      (prj3#Issue460 이 훅 헬퍼에 쓴 처방과 같다 — 배포된 코드는 **자기가 놓인 자리**를
       기준으로 짝을 찾아야 한다. 홈 절대경로는 개발 머신에서만 맞는 가정이다.)

    우선순위: env(AOA_MQ_TICK) → repo 동거본 → 홈(~/.claude) → 빈 문자열(미기동).
    """
    env = os.environ.get("AOA_MQ_TICK")
    if env:
        return env
    for c in (os.path.join(HUB_REPO_ROOT, "mcp", "aoa-mq", "aoa-mq-tick.sh"),
              os.path.expanduser("~/.claude/mcp/aoa-mq/aoa-mq-tick.sh"),  # candidate
              # repo 루트 mcp 유닛 — HUB_REPO_ROOT 는 plugins/fpm-core 라 두 단계 위가 repo 루트다. 정본(~/.claude)이 없는
              # 소비자 clone(fg1 실측, Issue776)에서만 닿는 마지막 후보 — 정본이 있으면 위가 먼저다
              os.path.normpath(os.path.join(HUB_REPO_ROOT, "..", "..", "mcp", "aoa-mq", "aoa-mq-tick.sh"))):
        if os.path.isfile(c):
            return c
    return os.path.expanduser("~/.claude/mcp/aoa-mq/aoa-mq-tick.sh")  # candidate(최종 폴백)


AOA_MQ_TICK = _resolve_aoa_mq_tick()


# ── Issue568 — prj3 aoa-mq-progress.sh 얇은 래퍼 (대기·재개·사람 몫·대상·즉시 기동) ──
#   🔴 hub 는 큐 JSON 을 고치지 않는다. 전이·판정(승인 여부·쿨다운·HR 게이트·대상 prj)은 전부 helper
#      몫이다(prj3#Issue770 — 판정 단일 지점 `aoa-mq-lib.sh`). 여기는 인자를 검증해 부르고 결과를 싣는다.
def _mq_progress_helper() -> str:
    """helper 경로 — env(AOA_MQ_PROGRESS) → tick 과 같은 자리(형제 파일). 없으면 "" (호출자가 사유를 낸다)."""
    env = os.environ.get("AOA_MQ_PROGRESS")
    if env:
        return env
    c = os.path.join(os.path.dirname(AOA_MQ_TICK or ""), "aoa-mq-progress.sh") if AOA_MQ_TICK else ""
    return c if c and os.path.isfile(c) else ""


# ── Issue738_1 — prj3 판정 함수(aoa-mq-judge.py) 어댑터 ──────────────────────────────
#   «사람 결정 대기» 판정은 prj3 한 곳이다(prj3#Issue1322_2 · 설계 `_doc_arch/aoa-mq/06-event-lifecycle.md` «판정 함수»).
#   🔴 hub 는 그 정의를 다시 짜지 않는다 — due·waiting 을 파이썬으로 가르면 세션 주입·digest 와 숫자가 다시 갈린다
#      (fbot-map «나래 17» 이 이슈를 지워도 안 줄던 원인). 여기는 CLI JSON 을 읽어 화면에 싣는 얇은 층이다.
#   경로는 tick 과 같은 방식 — env(AOA_MQ_JUDGE) → tick 의 형제 파일(repo 동거본 → 홈). 없으면 "" → None(사유는 호출자가 낸다).
def _mq_judge_script() -> str:
    env = os.environ.get("AOA_MQ_JUDGE")
    if env:
        return env
    c = os.path.join(os.path.dirname(AOA_MQ_TICK or ""), "aoa-mq-judge.py") if AOA_MQ_TICK else ""
    return c if c and os.path.isfile(c) else ""


_MQ_JUDGE_TTL = 3.0           # 초 — /fbot-map·/mq 가 같은 큐를 연달아 읽는다(폴링). python 기동 비용을 한 번으로
_MQ_JUDGE_TIMEOUT = 6
_mq_judge_cache = {}          # (sub, MQ_DIR) -> (ts, parsed|None) — 테스트가 clear() 한다
_mq_judge_err = {}            # sub -> 마지막 실패 사유(화면에 «판정 불가» 로 알린다)


def _mq_judge_json(sub, extra=(), run=subprocess.run):
    """`aoa-mq-judge.py <sub> --json` 결과(dict) | None. 실패 사유는 `_mq_judge_err[sub]` — 조용한 0 으로 위장하지 않는다."""
    key = (sub, MQ_DIR)
    hit = _mq_judge_cache.get(key)
    now = time.time()
    if hit and now - hit[0] < _MQ_JUDGE_TTL:
        return hit[1]
    script = _mq_judge_script()
    parsed, err = None, ""
    if not script or not os.path.isfile(script):
        err = "판정 함수 없음: aoa-mq-judge.py (AOA_MQ_JUDGE 로 지정)"
    else:
        try:
            env = dict(os.environ)
            env["AOA_MQ_DIR"] = MQ_DIR
            r = run([sys.executable or "python3", script, sub, "--json", *extra], capture_output=True, text=True,
                    timeout=_MQ_JUDGE_TIMEOUT, env=env)
            if r.returncode != 0:
                err = "판정 함수 실패(rc=%d): %s" % (r.returncode, (r.stderr or r.stdout or "").strip()[:200])
            else:
                parsed = json.loads(r.stdout)
                if not isinstance(parsed, dict):
                    parsed, err = None, "판정 함수 출력이 JSON 객체가 아니다"
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            err = "판정 함수 호출 실패: %s" % e
    if parsed is None:
        _mq_judge_err[sub] = err
    else:
        _mq_judge_err.pop(sub, None)
    _mq_judge_cache[key] = (now, parsed)
    return parsed


def mq_judge_waiting():
    """`waiting-human --json` — 계약은 06 문서 «판정 함수»(필드명 변경은 prj3 와 합의). 실패는 None."""
    j = _mq_judge_json("waiting-human")
    return j if j is not None and isinstance(j.get("items"), list) else None


def mq_judge_auto_closed(days=7):
    """`auto-closed --json` — bind 채널이 자동 정리한 항목(acked_by auto:source-closed). 실패는 None."""
    j = _mq_judge_json("auto-closed", ("--days", str(int(days))))
    return j if j is not None and isinstance(j.get("items"), list) else None


def mq_judge_error():
    return _mq_judge_err.get("waiting-human") or _mq_judge_err.get("auto-closed") or ""


_MQ_RECHECK_RE = re.compile(r"^(\+\d{1,3}[dh]|\d{4}-\d{2}-\d{2})$")
_MQ_BY_HUMAN = "human:/mq"


def _mq_progress_cmd(helper, body):
    """/mq-progress 본문 → helper 명령 (순수 함수). → (cmd, None) | (None, 오류문).
    허용 op 는 사람이 /mq 에서 누르는 셋뿐 — resume(⏳→원래 상태) · wait(🔨→⏳) · need-done(🙋 항목 승인)."""
    if not isinstance(body, dict):
        return None, "본문은 JSON 객체여야 한다"
    op = str(body.get("op") or "")
    mid = str(body.get("id") or "")
    if not _MQ_DOC_ID_RE.match(mid):
        return None, "id 형식 오류"
    if op == "resume":
        return ["/bin/bash", helper, "resume", mid, "--via", _MQ_BY_HUMAN], None
    if op == "wait":
        why = str(body.get("for") or "").strip()
        if not why or len(why) > 300 or "\n" in why:
            return None, "대기 조건(for) 필요 — 한 줄 300자 이내"
        cmd = ["/bin/bash", helper, "wait", mid, "--for", why]
        rc = str(body.get("recheck") or "").strip()
        if rc:
            if not _MQ_RECHECK_RE.match(rc):
                return None, "재확인(recheck) 형식 오류 — +Nd·+Nh·YYYY-MM-DD"
            cmd += ["--recheck", rc]
        return cmd, None
    if op == "need-done":
        # 번호가 아니라 **화면에 보인 항목 문자열**로 해소한다 — helper --index 는 1 기반이고, 목록이
        #   그 사이 바뀌면 번호는 다른 항목을 가리킨다(엉뚱한 사람 몫이 승인된다). helper 는 정확 일치로 찾는다
        item = body.get("text")
        if not isinstance(item, str) or not item.strip() or len(item) > 500 or "\n" in item:
            return None, "승인할 항목(text) 필요 — 한 줄 500자 이내"
        return ["/bin/bash", helper, "need-done", mid, "--text", item, "--by", _MQ_BY_HUMAN], None
    return None, "허용되지 않은 op: %s (resume·wait·need-done)" % op


def _mq_first_line(t):
    return next((x.strip() for x in str(t or "").splitlines() if x.strip()), "")


def _mq_launch_after_start(mid, consumed, helper=None, run=subprocess.run):
    """Issue568 — [진행] 접수가 **소비된 뒤에만** 대상 prj 즉시 기동(`launch <id>`).
    소비 전에는 승인 전이(approved_ts)가 아직 없어 launch 가 거부하므로 부르지 않는다 — 다음 tick 의
    7.8 무인 기동이 같은 lib 로 이어받는다. rc 3(판정·잠금·쿨다운·게이트 거부)은 stderr 첫 줄이 사유다."""
    if not consumed:
        return {"launched": False, "reason": "tick 미소비 — 승인 전이 전이라 기동을 미뤘다(다음 tick 7.8 이 기동 판정)"}
    if helper is None:
        helper = _mq_progress_helper()
    if not helper:
        return {"launched": False, "reason": "aoa-mq-progress.sh helper 없음 — 기동 불가(AOA_MQ_PROGRESS 로 지정)"}
    try:
        r = run(["/bin/bash", helper, "launch", mid], capture_output=True, text=True, timeout=20)
    except Exception as e:
        return {"launched": False, "reason": "launch 실행 실패: %s" % e}
    if r.returncode == 0:
        return {"launched": True, "rc": 0, "detail": _mq_first_line(
            "\n".join(reversed(str(r.stdout or "").splitlines())))}
    why = _mq_first_line(r.stderr) or _mq_first_line(r.stdout)
    if r.returncode == 3:
        return {"launched": False, "rc": 3, "reason": why or "거부(사유 미기재)"}
    return {"launched": False, "rc": r.returncode, "reason": "launch 오류 rc=%d: %s" % (r.returncode, why)}


# ── Issue738_2 — [컨펌] 결정 버튼(승인·선택지·거부) → prj3 `aoa-mq-decide.py decide` ─────────────────────
#   [진행] 은 결정이 아니라 착수 기록(approved_ts)이라, 눌러도 Req 가 접수에 남고 몸체가 같은 결정을 다시 물었다.
#   🔴 hub 는 Req·fbotreq·mq 를 직접 고치지 않는다 — helper 한 번(Req ✅|🚫 · fbotreq 회신 · mq close · decision.made)이 소유한다.
#   순서가 계약이다: `launch` 는 종결 항목을 거부하므로 실행 건은 «--keep-mq 로 결정 기록 → start 승인 → launch» 이고,
#   mq 는 몸체가 끝날 때 닫는다. 거부·선택지(실행 아님)는 decide 가 mq 까지 같이 닫는다 — 실행은 하지 않는다.
MQ_DECIDE_ANCHOR_RE = re.compile(r"^prj[0-9A-Za-z]+#Req\d+$")
_MQ_DECIDE_RESULT_MAX = 300
_MQ_DECIDE_TIMEOUT = 120      # decide 는 장부 락·회신·발행을 하므로 ack(8s)보다 길게


def _mq_decide_script() -> str:
    env = os.environ.get("AOA_MQ_DECIDE")
    if env:
        return env
    c = os.path.join(os.path.dirname(AOA_MQ_TICK or ""), "aoa-mq-decide.py") if AOA_MQ_TICK else ""
    return c if c and os.path.isfile(c) else ""


def _mq_decide_err(code, msg):
    return code, {"ok": False, "error": msg}


def mq_decide_apply(mid, status, result, want_launch, ack_start, run=subprocess.run, anchor=None):
    """POST /mq-decide 본체 → (http 코드, 응답 dict).

    mid·status(done|rejected)·result 를 검증하고, 큐 항목이 «사람 차례의 [컨펌]+Req anchor» 일 때만 decide 를 부른다.
    want_launch 는 status=done 일 때만 의미가 있다(거부는 무조건 무실행). ack_start(mid) → 소비 여부(bool) — server 가 tick inbox 접수를 맡는다."""
    mid = str(mid or "")
    if not _MQ_DEC_ID_RE.match(mid):
        return _mq_decide_err(400, "id 형식 오류")
    if status not in ("done", "rejected"):
        return _mq_decide_err(400, "status 는 done|rejected")
    result = " ".join(str(result or "").split())[:_MQ_DECIDE_RESULT_MAX]
    if not result:
        return _mq_decide_err(400, "result(결정 내용)가 비었다")
    try:
        with open(os.path.join(MQ_DIR, "queue", mid + ".json"), encoding="utf-8") as fh:
            it = json.load(fh)
    except (OSError, ValueError):
        return _mq_decide_err(404, "큐에 없는 항목(이미 종결됐거나 id 오류): " + mid)
    if not isinstance(it, dict):
        return _mq_decide_err(404, "큐 항목 형식 오류: " + mid)
    iq = str(it.get("anchor") or "")
    if "[컨펌]" not in str(it.get("message") or ""):
        return _mq_decide_err(409, "[컨펌] 항목이 아니다 — 결정 버튼 대상 아님")
    if not MQ_DECIDE_ANCHOR_RE.match(iq):
        return _mq_decide_err(409, "결정 Req(anchor prj<N>#Req<M>)가 없는 레거시 항목이다 — 완료/연기/취소로 처리")
    if anchor and str(anchor) != iq:
        return _mq_decide_err(409, "anchor 불일치(화면이 낡았다 — 새로고침): 화면 %s ≠ 큐 %s" % (anchor, iq))
    st = str(it.get("status") or "")
    if st not in ("due", "pending", "in_progress"):
        return _mq_decide_err(409, "사람 차례가 아니다(status=%s)" % st)
    script = _mq_decide_script()
    if not script:
        return _mq_decide_err(503, "aoa-mq-decide.py 없음 — AOA_MQ_DECIDE 로 지정")
    launch = bool(want_launch) and status == "done"
    argv = [sys.executable or "python3", script, "decide", iq, "--result", result, "--by", "human:/mq", "--json"]
    if status == "rejected":
        argv += ["--status", "rejected"]
    if launch:
        argv += ["--keep-mq"]
    env = dict(os.environ)
    env["AOA_MQ_DIR"] = MQ_DIR
    try:
        r = run(argv, capture_output=True, text=True, timeout=_MQ_DECIDE_TIMEOUT, env=env)
    except Exception as e:
        return _mq_decide_err(502, "decide 실행 실패: %s" % e)
    if r.returncode not in (0, 5):          # 5 = 결정은 기록됐고 부수 단계(회신·발행)만 경고
        why = _mq_first_line(r.stderr) or _mq_first_line(r.stdout) or "사유 미기재"
        return _mq_decide_err(502, "decide 실패(rc=%d): %s" % (r.returncode, why))
    warns = [x.strip() for x in str(r.stderr or "").splitlines() if x.strip()] if r.returncode == 5 else []
    res = {"ok": True, "anchor": iq, "status": status, "warnings": warns, "launch": None}
    if launch:
        consumed = True if (st == "in_progress" and it.get("approved_ts")) else bool(ack_start(mid))
        res["launch"] = _mq_launch_after_start(mid, consumed, run=run)
    return 200, res


# ── Issue704 — mq 항목의 «받는 곳»(prj3 aoa_mq_subscribers) ─────────────────────
#   mq 항목에 subscribers 필드는 저장되지 않는다(prj3 설계 05-subscribe «mq 항목 쪽»). 판정 함수는
#   `aoa-mq-lib.sh` 의 `aoa_mq_subscribers <target> <to_bot> <message> <source>` → `MQ_SUBS` 하나다.
#   항목마다 bash 를 띄우면 /mq-data 가 항목 수만큼 느려진다 — lib 을 한 번 source 하고 NUL 구분
#   레코드를 루프로 돌린다(lib 판정 함수는 외부 프로세스를 띄우지 않는다 — bash 3.2 호환).
_MQ_SUBS_SH = (
    '. "$1" || exit 3\n'
    'while IFS=$\'\\037\' read -r -d "" id t b m s; do\n'
    '  aoa_mq_subscribers "$t" "$b" "$m" "$s"; printf \'%s\\t%s\\n\' "$id" "$MQ_SUBS"\n'
    'done\n')
_MQ_SUBS_LABEL = {"discord": "Discord", "session:default": "기본 세션", "mq-alert": "mq 알림"}


def _mq_lib_path() -> str:
    """lib 경로 — env(AOA_MQ_LIB) → helper(aoa-mq-progress.sh)의 형제 파일. 없으면 ""."""
    env = os.environ.get("AOA_MQ_LIB")
    if env:
        return env if os.path.isfile(env) else ""
    h = _mq_progress_helper()
    c = os.path.join(os.path.dirname(h), "aoa-mq-lib.sh") if h else ""
    return c if c and os.path.isfile(c) else ""


def _bash_bin(isfile=None, which=None, env=None):
    """bash 실행 파일 — FPM_BASH → /bin/bash → PATH 의 bash. Windows(Git Bash)에는 /bin/bash 가 없다(Issue763).
    System32 의 bash.exe 는 WSL 스텁이라 건너뛴다. 아무것도 없으면 /bin/bash(실패는 호출측이 {} 로 받는다)."""
    isfile = isfile or os.path.isfile
    which = which or shutil.which
    env = os.environ if env is None else env
    if env.get("FPM_BASH"):
        return env["FPM_BASH"]
    if isfile("/bin/bash"):
        return "/bin/bash"
    w = which("bash") or ""
    if w and "system32" not in w.replace("\\", "/").lower():
        return w
    return "/bin/bash"


def _mq_subscribers_batch(items):
    """항목 목록 → {id: [토큰…]}. lib 이 없거나 실패하면 {} — 추측해 채우지 않는다(행이 안 선다)."""
    recs = []
    for it in items or []:
        mid = str(it.get("id") or "")
        if not _MQ_DOC_ID_RE.match(mid):
            continue
        f = [mid] + [re.sub(r"[\x00\x1f\n\t\r]", " ", str(it.get(k) or ""))
                     for k in ("target", "to_bot", "message", "source")]
        recs.append("\x1f".join(f) + "\x00")
    lib = _mq_lib_path()
    if not recs or not lib:
        return {}
    try:
        r = subprocess.run([_bash_bin(), "-c", _MQ_SUBS_SH, "mq-subs", lib], input="".join(recs),
                           capture_output=True, text=True, timeout=5)
    except Exception:
        return {}
    if r.returncode != 0:
        return {}
    out = {}
    for line in (r.stdout or "").splitlines():
        mid, _, toks = line.partition("\t")
        if mid:
            out[mid] = toks.split()
    return out


def _mq_subs_label(tokens):
    """토큰 → 사람말 («prj3 세션 · 봇 naru · Discord»). 모르는 토큰은 원문 그대로."""
    out = []
    for t in tokens or []:
        t = str(t)
        if t in _MQ_SUBS_LABEL:
            out.append(_MQ_SUBS_LABEL[t])
        elif t.startswith("session:"):
            out.append(t[len("session:"):] + " 세션")
        elif t.startswith("bot:"):
            out.append("봇 " + t[len("bot:"):])
        else:
            out.append(t)
    return " · ".join(out)


# ── Issue703 — /mq 일괄 처리 (체크박스 → 항목별 inbox 1파일 · consume 1회) ───────────────
#   단건 /mq-ack(Issue420) 의 inbox 계약을 **그대로** 쓴다 — 항목마다 같은 형식의 파일 1개. tick 계약 변경 0.
#   단건을 N번 부르면 요청마다 `--consume-only` 가 돌아(1회 ~1.6s) 20건이면 30초다 — 파일을 다 쓴 뒤 한 번만 태운다.
#   ▶ 진행(start)은 즉시 기동(Issue568)이 붙어 일괄 대상에서 뺀다.
_MQ_BATCH_ACTIONS = ("ack", "confirm", "dismiss", "snooze")
_MQ_BATCH_MAX = 200


def _mq_ack_batch_plan(items):
    """화면 payload [{id, action, days?}] → (inbox 시그니처 목록, None) | (None, 오류문). 순수 함수."""
    if not isinstance(items, list) or not items:
        return None, "items 는 비어 있지 않은 목록이다"
    if len(items) > _MQ_BATCH_MAX:
        return None, "한 번에 %d건까지다(요청 %d건)" % (_MQ_BATCH_MAX, len(items))
    out, seen = [], set()
    for x in items:
        if not isinstance(x, dict):
            return None, "항목은 {id, action} 객체다: %r" % (x,)
        mid, act = str(x.get("id") or ""), str(x.get("action") or "")
        if not _MQ_DOC_ID_RE.match(mid):
            return None, "id 형식 오류: %r" % mid
        if mid in seen:
            return None, "같은 id 가 두 번 있다: %s" % mid
        seen.add(mid)
        if act not in _MQ_BATCH_ACTIONS:
            return None, "일괄 처리할 수 없는 action: %r (%s)" % (act, "·".join(_MQ_BATCH_ACTIONS))
        q = "aoa-mq-ack:%s:%s" % (mid, act)
        if act == "snooze":
            d = x.get("days")
            if isinstance(d, bool) or not isinstance(d, int) or not 1 <= d <= 365:
                return None, "snooze 일수는 1~365 정수다: %r" % (d,)
            q += ":%d" % d
        out.append(q)
    return out, None


def _mq_ack_batch(items, inbox):
    """일괄 접수 — 검증 → 항목별 inbox 파일 → consume 1회. 응답 dict(서버가 그대로 싣는다).

    소비 판정은 단건과 같다 — **내가 쓴 파일이 사라졌는가**(`_mq_run_tick_consume` docstring). 남은 파일의 id 는
    `pending` 으로 돌려준다(다음 tick 이 소비). 큐 파일은 여기서 고치지 않는다(상태 전이 소유는 tick).
    """
    qs, err = _mq_ack_batch_plan(items)
    if err:
        return {"ok": False, "error": err}
    try:
        os.makedirs(inbox, exist_ok=True)
    except OSError as e:
        return {"ok": False, "error": "inbox 생성 실패: %s" % e}
    base = int(time.time() * 1000)
    files = []
    for i, q in enumerate(qs):
        mid, act = q.split(":")[1], q.split(":")[2]
        fp = os.path.join(inbox, "%d-%03d-%s.json" % (base, i, mid))
        try:
            with open(fp, "w", encoding="utf-8") as fh:
                json.dump([{"question": q, "answers": [act]}], fh, ensure_ascii=False)
        except OSError as e:
            return {"ok": False, "error": "inbox 기록 실패(%d/%d 접수 후): %s" % (len(files), len(qs), e),
                    "written": len(files), "pending": [m for m, _ in files]}
        files.append((mid, fp))
    _, lock_note, tick_pid = _mq_run_tick_consume(files[-1][1], timeout=max(8, min(30, 2 + len(files) // 4)))
    pending = [m for m, fp in files if os.path.exists(fp)]
    lock = {} if not pending else _mq_lock_state(tick_pid)
    return {"ok": True, "written": len(files), "consumed": not pending, "pending": pending,
            "lock": lock, "lock_note": lock_note}


def _mq_target(mid, helper=None):
    """대상 prj·cwd — helper `target <id> --json` 그대로. 실패는 None(문서 뷰는 행을 생략한다)."""
    helper = _mq_progress_helper() if helper is None else helper
    if not helper:
        return None
    try:
        r = subprocess.run(["/bin/bash", helper, "target", mid, "--json"], capture_output=True, text=True, timeout=5)
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None
_MQ_LOCK = os.path.join(MQ_DIR, ".tick.lock")


def _mq_tick_alive(exclude_pid=None):
    """Issue502: 살아 있는 tick 프로세스가 있는지 본다. `exclude_pid` 는 세지 않는다.

    `exclude_pid` 가 필요한 이유: 이 판정을 부르는 쪽은 **방금 자기가 tick 을 태운**
    hub 다. 그 자식이 프로세스 테이블에서 걷히기 전에 `pgrep` 이 돌면 자기 자식을
    "살아 있는 tick" 으로 세어 고아 락을 영영 못 걷는다 — 실측에서 `age_sec: 0` 인
    락에 `alive: true` 가 나왔고, 그때 살아 있던 tick 은 자기 자식 하나였다.

    확인에 실패하면 **살아 있다고 답한다** — 모르는 상태에서 "죽었다" 고 단정하면
    돌고 있는 tick 의 락을 걷어내 상태 전이가 둘로 갈린다. 안전측은 그대로 두는 쪽이다.
    """
    try:
        r = subprocess.run(["/usr/bin/pgrep", "-f", "aoa-mq-tick"],
                           capture_output=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return True
    pids = set()
    for tok in (r.stdout or b"").split():
        try:
            pids.add(int(tok))
        except ValueError:
            continue
    pids.discard(os.getpid())
    if exclude_pid:
        pids.discard(int(exclude_pid))
    return bool(pids)


def _mq_lock_state(exclude_pid=None):
    """Issue502: 락이 **살아 있는 tick 의 것인지 죽은 tick 이 남긴 것인지** 구분한다.

    종전에는 이 구분이 어디에도 없었다. tick 은 락의 나이만 보고(30분) 판정했고 hub 는
    아예 보지 않았다. 그래서 "0분짜리 락" 을 붙잡고 진행 중이라 답하는 동안 실제로는
    그 프로세스가 존재하지 않는 상태가 30분까지 이어졌다(2026-09-19 실측).
    """
    if not os.path.isdir(_MQ_LOCK):
        return {"held": False}
    try:
        age = int(time.time() - os.stat(_MQ_LOCK).st_mtime)
    except OSError:
        age = -1
    return {"held": True, "age_sec": age, "alive": _mq_tick_alive(exclude_pid)}


def _mq_reap_orphan_lock(exclude_pid=None):
    """Issue502: 보유 프로세스가 죽은 락(고아)을 걷어낸다.

    락은 tick 소유다 — hub 가 평소에 손댈 물건이 아니다(상태 전이를 finalize() 단일
    지점에 둔 것과 같은 이유다). 예외는 **고아일 때 하나**다. 살아 있는 tick 이 없는데
    락만 남아 있으면 그것은 잠금이 아니라 잔여물이고, 방치하면 LOCK_STALE_MINS(30분)
    동안 이 클릭도 다음 클릭도 정규 tick 도 전부 튕긴다.

    두 개의 가드가 이 예외를 좁힌다: ① 살아 있는 tick 이 하나라도 있으면 손대지
    않는다(정규 tick 이 방금 잡았을 수 있고, 확인에 실패해도 살아 있다고 본다)
    ② `rm -rf` 가 아니라 `os.rmdir` 을 쓴다 — 락은 빈 디렉토리라, 비어 있지 않다면
    그건 락이 아니므로 지우면 안 된다.
    """
    if not os.path.isdir(_MQ_LOCK):
        return ""
    if _mq_tick_alive(exclude_pid):
        return "락 보유 tick 이 살아 있어 두었다"
    try:
        os.rmdir(_MQ_LOCK)
        return "고아 락 제거됨 — 보유 프로세스가 이미 죽어 있었다"
    except OSError as e:
        return "고아 락 제거 실패: %s" % e


def _mq_run_tick_consume(inbox_file, timeout=8):
    """Issue502: tick 을 태우고 **접수 파일이 실제로 소비됐는지**로 판정한다.

    ⚠️ 종료코드로 판정하면 안 된다. tick 은 락을 잡지 못하면 `log "lock 보유 tick
    진행 중" ; exit 0` 으로 끝난다 — **아무것도 안 하고 0 을 돌려준다.** 종전 코드는
    `consumed = (returncode == 0)` 이라 이 경우를 "상태 전이 완료" 로 읽었고, UI 는
    목록을 다시 불러온 뒤 "처리됨" 토스트를 띄웠다. 화면은 그대로인데 처리됐다는
    말만 나오니 사용자에게는 버튼이 먹지 않는 것으로 보인다(2026-09-19 실측).

    소비의 유일한 증거는 **내가 쓴 inbox 파일이 사라졌는가** 다 — tick 은 액션을
    처리한 뒤에만 그 파일을 지운다. 다른 tick 이 먼저 집어갔어도 소비는 소비다.

    아래 kill 절차에서 **SIGTERM 을 먼저** 주는 이유는 이어지는 설명과 같다.

    종전 `subprocess.run(timeout=8)` 은 타임아웃에서 곧바로 **SIGKILL** 을 보냈다.
    tick 의 락 해제는 `trap 'rmdir "$LOCK"' EXIT` 하나뿐이라 SIGKILL 에서는 돌지 못하고
    `.tick.lock` 이 고아로 남는다. 그 뒤 LOCK_STALE_MINS(30분) 동안 정규 tick 까지 전부
    튕겨 **큐 전체가 멈춘다** — 사용자에게는 "눌러도 아무 일이 없고 버튼은 계속 살아
    있다" 로 보인다(2026-09-19 실측: 12:33 kill → 12:36 수동 개입까지 클릭 4건 무효).

    SIGTERM 을 먼저 주는 것은 tick 쪽이 TERM trap 을 달면(prj3 소관) 그것만으로 락이
    정리되기 때문이다. 아직 없더라도 이 순서가 나빠질 일은 없다.
    """
    try:
        p = subprocess.Popen(["/bin/bash", AOA_MQ_TICK, "--consume-only"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as e:
        return False, "tick 기동 실패: %s" % e, None
    try:
        p.communicate(timeout=timeout)
        return (not os.path.exists(inbox_file)), "", p.pid
    except subprocess.TimeoutExpired:
        pass
    p.terminate()                      # SIGTERM — EXIT trap 이 돌 수 있는 유일한 기회
    try:
        p.communicate(timeout=2)
    except subprocess.TimeoutExpired:
        p.kill()
        try:
            p.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            pass
    return (not os.path.exists(inbox_file)), _mq_reap_orphan_lock(p.pid), p.pid
# ⚠️ 주기 구동은 prj3#Issue537 로 schedule.yml 에 이관됐다(hooks/schedule.sh).
#    이 상수가 남은 것은 아래 `--consume-only` 경로 때문이다 — 사용자가 /mq 에서
#    액션을 누른 **직후** 상태 전이를 즉시 반영하는 반응 경로이며 시간 구동이 아니다.



# ── Issue738_4 — 결정 묶음 폼 렌더러 (계약 _doc_arch/mq-decision-bundle-form.md «폼 렌더 (hub)») ──
#   생산자(prj3 human.awake)는 JSON 만 보내고 렌더는 여기 한 곳이다(렌더러가 둘로 갈린 prj3#Issue493 재발 방지).
#   입력은 표시용 스냅샷이고 상태의 진실은 큐다 — 렌더 때 queue/<id>.json 과 대조한다.

def queue_owner_cwd():
    """큐 소유 cwd — 단일 해석 지점. tick 의 `CWD=${AOA_MQ_CWD:-$HOME/.claude}` 와 같은 규칙이다.

    env `AOA_MQ_CWD` 가 있으면 그 값, 없으면 `MQ_DIR`(…/data/aoa/mq) 세 단계 위(기본 ~/.claude).
    `/mq-ack`·`/mq-ack-batch`·`/mq-decision-form` 이 모두 이 함수로 inbox cwd 를 정한다 —
    인라인 식이 갈라지면 폼의 답이 tick inbox 에 떨어지지 않는다(env 는 호출 시점에 읽는다)."""
    env = os.environ.get("AOA_MQ_CWD")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.abspath(os.path.join(MQ_DIR, "..", "..", ".."))


MQ_DECISION_SCHEMA = "mq-decision-bundle/1"
MQ_DECISION_SID = "aoa-mq"                  # /answer?sid= — tick inbox 하위 폴더이자 ask-pending 의 sid
MQ_DECISION_MAX_CARDS = 30                  # tick render_max_items 기본값과 같은 수
MQ_DECISION_MAX_INPUT = 200                 # 입력 목록 상한(_MQ_BATCH_MAX 와 같은 급) — 넘으면 schema 위반
MQ_DECISION_DOC_NAME = "hub_htm_a_mq-decisions.md"   # 고정 파일명 — 회차마다 새 파일을 내지 않는다
_MQ_DEC_ID_RE = re.compile(r"^\d{8}-\d{6}-\d{3}$")
_MQ_DEC_ANCHOR_RE = re.compile(r"^prj\d+#Req\d+$")
# 폼 JS 템플릿 — 정본(~/.claude/hooks, prj3 소유) → 번들 사본 순. 테스트는 이 튜플을 패치한다.
_MQ_FORM_TEMPLATES = (os.path.expanduser("~/.claude/hooks/fpm-ask-form-template.js"),
                      os.path.join(HUB_REPO_ROOT, "hooks", "fpm-ask-form-template.js"))


def _mq_form_template():
    for c in _MQ_FORM_TEMPLATES:
        try:
            with open(c, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            continue
    raise RuntimeError("폼 JS 템플릿을 찾지 못함: " + " · ".join(_MQ_FORM_TEMPLATES))


def _mq_decision_validate(body):
    """입력 JSON → (decisions 정규화 목록, None) | (None, 오류문). 순수 함수 — 400 사유를 한 줄로 낸다."""
    if not isinstance(body, dict):
        return None, "본문은 JSON 객체다"
    if body.get("schema") != MQ_DECISION_SCHEMA:
        return None, "schema 는 %s 이다: %r" % (MQ_DECISION_SCHEMA, body.get("schema"))
    src = body.get("source")
    if not isinstance(src, str) or not src.strip():
        return None, "source 는 비어 있지 않은 문자열이다"
    ds = body.get("decisions")
    if not isinstance(ds, list) or not ds:
        return None, "decisions 는 1개 이상의 목록이다"
    if len(ds) > MQ_DECISION_MAX_INPUT:
        return None, "decisions 는 %d건까지다(요청 %d건)" % (MQ_DECISION_MAX_INPUT, len(ds))
    out = []
    for i, d in enumerate(ds):
        where = "decisions[%d]" % i
        if not isinstance(d, dict):
            return None, where + " 는 객체다"
        mid, anchor = d.get("id"), d.get("anchor")
        if not isinstance(mid, str) or not _MQ_DEC_ID_RE.match(mid):
            return None, "%s.id 형식 오류(YYYYMMDD-HHMMSS-NNN): %r" % (where, mid)
        if not isinstance(anchor, str) or not anchor.strip():
            return None, where + ".anchor 는 비어 있지 않은 문자열이다"
        title, ask_t, msg = d.get("title"), d.get("ask"), d.get("message")
        for key, val, lim in (("title", title, 64), ("ask", ask_t, 140)):
            if val is not None and (not isinstance(val, str) or not 1 <= len(val.strip()) <= lim):
                return None, "%s.%s 는 1~%d자 문자열이다" % (where, key, lim)
        if msg is not None and not isinstance(msg, str):
            return None, where + ".message 는 문자열이다"
        if not (title or "").strip() and not (msg or "").strip():
            return None, where + ": title 이 없으면 message 가 필요하다"
        opts = d.get("options", [])
        if opts is None:
            opts = []
        if not isinstance(opts, list) or len(opts) > 4:
            return None, where + ".options 는 0~4개 목록이다"
        norm_opts, rec = [], 0
        for o in opts:
            if not isinstance(o, dict) or not isinstance(o.get("label"), str) or not o["label"].strip():
                return None, where + ".options[] 는 {label: 비지 않은 문자열, recommended?} 이다"
            r = bool(o.get("recommended"))
            rec += r
            norm_opts.append({"label": o["label"].strip(), "recommended": r})
        if rec > 1:
            return None, where + ".options 의 recommended 는 최대 1개다"
        age = d.get("age_h")
        if age is not None and (isinstance(age, bool) or not isinstance(age, (int, float))):
            return None, where + ".age_h 는 숫자다"
        out.append({"id": mid, "anchor": anchor.strip(), "title": (title or "").strip(), "ask": (ask_t or "").strip(),
                    "message": msg or "", "options": norm_opts, "age_h": float(age) if age is not None else 0.0})
    return out, None


def _mq_decision_plan(decisions, queue_dir=None):
    """검증된 결정 목록 → (cards, excluded). 큐 대조·같은 anchor 1장·age 정렬·상한.

    제외 사유: anchor-not-req · not-found · not-due · anchor-mismatch · same-anchor · over-cap.
    카드 제목이 비면 `/mq` 와 같은 휴리스틱(`_mq_message_md`)으로 message 에서 뽑는다."""
    qdir = queue_dir or os.path.join(MQ_DIR, "queue")
    cards, excluded = [], []
    for d in decisions:
        if not _MQ_DEC_ANCHOR_RE.match(d["anchor"]):
            excluded.append({"id": d["id"], "reason": "anchor-not-req"})
            continue
        try:
            with open(os.path.join(qdir, d["id"] + ".json"), encoding="utf-8") as fh:
                item = json.load(fh)
        except FileNotFoundError:
            excluded.append({"id": d["id"], "reason": "not-found"})
            continue
        except (OSError, ValueError):
            excluded.append({"id": d["id"], "reason": "not-found", "detail": "큐 파일을 읽지 못함"})
            continue
        if not isinstance(item, dict) or item.get("status") != "due":
            excluded.append({"id": d["id"], "reason": "not-due"})
            continue
        if (item.get("anchor") or "") != d["anchor"]:
            excluded.append({"id": d["id"], "reason": "anchor-mismatch"})
            continue
        cards.append(dict(d))
    # 같은 anchor 는 카드 1장 — decide 가 anchor 의 열린 mq 를 전부 닫는다. 가장 오래된(age_h 큰, 동률이면 id 작은) 1건
    cards.sort(key=lambda c: (-c["age_h"], c["id"]))
    seen, kept = set(), []
    for c in cards:
        if c["anchor"] in seen:
            excluded.append({"id": c["id"], "reason": "same-anchor"})
            continue
        seen.add(c["anchor"])
        kept.append(c)
    for c in kept[MQ_DECISION_MAX_CARDS:]:
        excluded.append({"id": c["id"], "reason": "over-cap"})
    kept = kept[:MQ_DECISION_MAX_CARDS]
    for c in kept:
        if not c["title"]:
            t, _ = _mq_message_md(c["message"])
            c["title"] = (t or c["message"].strip().split("\n")[0])[:64].strip() or c["id"]
        if not c["ask"]:
            c["ask"] = "이 결정을 어떻게 할까?"
    return kept, excluded


def _mq_age_text(age_h):
    if age_h < 1:
        return "%d분" % max(0, int(age_h * 60))
    if age_h < 48:
        return "%d시간" % int(age_h)
    return "%d일" % int(age_h // 24)


def _mq_decision_card_html(i, c):
    e = lambda t: html.escape(str(t), quote=True)    # noqa: E731
    sig = "aoa-mq-decide:%s:%s" % (c["id"], c["anchor"])
    opts = c["options"] or [{"label": "승인", "recommended": False}]
    rows = []
    for o in opts:
        rows.append('<label><input type="radio" name="d%d" value="done:%s"> %s%s</label>' % (
            i, e(o["label"]), e(o["label"]), " (권장)" if o["recommended"] else ""))
    rows.append('<label><input type="radio" name="d%d" value="rejected:반려"> 반려</label>' % i)
    rows.append('<label><input type="radio" name="d%d" value="__other__"> 기타 '
                '<input type="text" class="q-other"></label>' % i)
    return ('<fieldset class="q-card" data-question="%s">\n<legend>%s</legend>\n<p>%s</p>\n'
            '<p class="q-meta">%s · %s 대기 · %s</p>\n%s\n</fieldset>' % (
                e(sig), e(c["title"]), e(c["ask"]), e(c["anchor"]), e(_mq_age_text(c["age_h"])), e(c["id"]),
                "\n".join(rows)))


def _mq_decision_form_html(cards, answer_url, owner_cwd, template=None):
    """카드 조각 + 전송 버튼 + 안내 1줄 + 폼 JS. md 셸 CSP 조건(인라인 핸들러 금지 · 속성 없는 <script>)을 지킨다."""
    tpl = _mq_form_template() if template is None else template
    js = (tpl.replace("{ANSWER_URL}", answer_url)
          .replace("{LOOPBACK_BASE}", "")
          .replace("{OPEN_PROJECT_URL}", "/open-project")
          .replace("{PROJECT_CWD_JSON}", json.dumps(owner_cwd)))
    js = js.replace("</script", "<\\/script")
    cards_html = "\n".join(_mq_decision_card_html(i, c) for i, c in enumerate(cards))
    return ('<form id="qa-form">\n%s\n'
            '<p class="q-note">아무것도 고르지 않은 카드는 보류(항목은 그대로 남음)입니다. '
            '전송하면 다음 tick(주기 5분 · 도는 중인 tick 이 있으면 그 뒤)이 결정을 기록 — 결과는 <a href="/mq">/mq</a></p>\n'
            '<button type="button" id="submit-btn">전송</button>\n<div id="status"></div>\n</form>\n'
            '<script>\n%s\n</script>' % (cards_html, js))


def _mq_decision_doc_md(cards, excluded, source):
    """a 문서 본문 — 결정별 제목·질문·anchor·대기 시간 표 + /mq 링크(폼은 이 문서 위 모달로 얹힌다)."""
    cell = lambda t: str(t).replace("|", "\\|").replace("\n", " ")    # noqa: E731
    lines = ["---", "title: 결정 대기 %d건" % len(cards), "sid: " + MQ_DECISION_SID, "---", "",
             "# 결정 대기 %d건" % len(cards), "",
             "사람이 자리를 비운 사이 쌓인 `[컨펌]` 결정이다(출처: %s). 이 문서 위의 폼에서 고르면 다음 tick 이 기록한다 — "
             "결과는 [/mq](/mq)." % cell(source), "",
             "| # | 제목 | 질문 | anchor | 대기 | mq id |", "| :-- | :-- | :-- | :-- | :-- | :-- |"]
    for i, c in enumerate(cards, 1):
        lines.append("| %d | %s | %s | `%s` | %s | `%s` |" % (
            i, cell(c["title"]), cell(c["ask"]), c["anchor"], _mq_age_text(c["age_h"]), c["id"]))
    notes = {"same-anchor": "같은 anchor 의 다른 항목 — 이 결정으로 함께 닫힘"}
    ex = [e for e in excluded if e["reason"] in notes]
    if ex:
        lines += ["", "## 함께 닫히는 항목", ""]
        lines += ["- `%s` — %s" % (e["id"], notes[e["reason"]]) for e in ex]
    return "\n".join(lines) + "\n"
