#!/usr/bin/env python3
"""aoa-mq MCP 서버 — enqueue / list / ack / progress (prj3 감사 F3-2, M2 · 진행 3종 Issue643 · 대기·사람 몫 Issue770)

⚠️ 글로벌 SCAR 변경 가드 (prj3 Issue46): 본 서버는 여러 프로젝트가 공유한다.
  설계 SSOT: ~/.claude/_doc_arch/aoa-mq.md
  절차: ~/.claude/rules/global-scar-change-rules.md

왜 (감사 v1.0.3 문제 2·3·9 삼중 공용):
  종전 큐 접근은 **폴링**이었다 — tick 이 1시간 게이트로 돌며 사람이 대시보드를 열어야
  움직였다. MCP 로 올리면 Claude 가 **tool call 로 직접** 큐를 읽고 쓴다.
  ◆P3 가 요구한 "누가 큐를 확인시키나" 는 F3-1(session-inbox 디스패처 편입)이
  이미 풀었으므로, 본 승격은 그 위에 얹힌다.

설계 원칙
  * **의존성 0** — MCP 는 JSON-RPC 2.0 over stdio 다. SDK 없이 표준 라이브러리로 구현한다.
    prj5 에 node_modules·venv 를 새로 들이지 않는다.
  * **enqueue 는 기존 helper 를 호출한다** — 원자적 쓰기(.tmp→mv)·id 발급·스키마가
    aoa-mq-enqueue.sh 에 있다. 여기서 재구현하면 두 경로가 갈라진다(2원 구조 금지).
  * **연기(snoozed)는 helper `--reschedule` 에 위임한다** (Issue770 원인 ⑤) — 종전엔 여기서 `now+N일` 을
    직접 계산해 원래 시각이 사라지고 `status=snoozed` 로 남아 **tick 이 다시 보지 않는** 상태가 됐다
    (tick 은 pending 만 due 로 올린다). tick 의 snooze 는 Issue63 에서 이미 위임으로 고쳐져 두 경로가
    갈라져 있었다 — due_ts 를 바꾸는 경로를 하나로 모으면 시각 보존·status=pending 이 공짜로 따라온다.
  * **ack 만 직접 조작한다** — tick 의 finalize 는 대화형 폼 경로라 재사용할 수 없다.
    같은 상태 전이(queue → queue_done, status/acked 기록)를 원자적으로 수행한다.
    ⚠️ **ack 는 handoff 스냅샷을 만들지 않는다** — handoff 는 *"응답은 받았으나 tick 이 실행할 수
    없는 일"* 의 우편함이고, 세션이 직접 ack 한 건은 그 세션이 이미 처리한 것이다. 여기서
    스냅샷을 만들면 적체 감시·stale 승격이 **끝난 일을 다시 일로 띄운다**. 결과 되짚기는
    `queue_done/<id>.json` 의 `result`·`progress` 가 답한다 (Issue643).
"""

import json
import os
import re
import subprocess
import sys
import datetime
import shutil

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))

# 경로 계약 (prj3#Issue450) — prj5(___common) 를 전제하지 않는다.
#   ① `AOA_MQ_DIR` env 최우선 = **정식 설정**. 설치 환경이 데이터 위치를 지정한다
#   ② env 부재 시 제품 중립 기본 `~/.claude/data/aoa/mq` — Claude Code 가 도는 모든 머신에 있다
# helper 는 이 서버와 **같은 폴더에 배포**된다(prj3 라이브·prj1 번들 양쪽 동일 배치).
#   과거 `___common/.claude/agents/` 절대경로를 물고 있었고 그 실체가 사라져 enqueue 도구가
#   상시 "helper 없음" 을 반환하고 있었다 — `__file__` 기준이면 repo 위치와 무관하게 맞는다.
MQ = os.environ.get("AOA_MQ_DIR") or os.path.join(HOME, ".claude", "data", "aoa", "mq")
QUEUE = os.path.join(MQ, "queue")
QDONE = os.path.join(MQ, "queue_done")
ENQUEUE = os.path.join(HERE, "aoa-mq-enqueue.sh")
PROGRESS = os.path.join(HERE, "aoa-mq-progress.sh")   # 진행 3종 기록 단일 지점 (Issue643)

TOOLS = [
    {
        "name": "aoa_mq_enqueue",
        "description": (
            "aoa-mq 큐에 메시지를 등록한다. 예약 리마인드(due)·완료 감시(watch)·즉시 알림(alert) 중 "
            "하나를 반드시 지정한다. 사람만 정할 수 있는 결정(H 등급 — 배포·스토어·공개·비용·계정·법무·브랜드·"
            "파괴·보안·방침)은 message 머리에 '[컨펌] [H:<분류>]' 를 붙이고 due='+0d' 로 등록하면 ACK 전까지 "
            "반복 질의된다. 태그 없는 [컨펌] 은 거부된다(rc 5) — H 가 아니면 mq 에 올리지 말고 결정한다"
            "(C 총괄·L 팀장 전결, ~/.claude/_doc_arch/decision-authority.md). job 을 주면 due 시각에 선언된 스케줄 잡을 실행하고 "
            "결과를 기록한다(message 생략 가능, kind=post 고정). 같은 키·같은 이슈의 미종결 항목이 있으면 병합되고, "
            "결정된 [컨펌] 재상신은 rc 7로 거부되며 reask 로만 다시 올릴 수 있다. "
            "[컨펌] 은 title(≤64)·ask(≤140)·options(0~4, recommended ≤1)를 함께 준다. policy confirm_struct: require 면 "
            "title·ask 없는 [컨펌] 은 거부된다(rc 1) — hub 결정 카드가 이 구조 필드를 쓴다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "메시지 본문 (job 을 주면 생략 가능)"},
                "job": {"type": "string", "description": "지목할 스케줄 잡 이름(schedule.sh 선언). due 와 함께"},
                "job_arg": {"type": "string", "description": "잡의 {arg} 에 넘길 값"},
                "due": {"type": "string", "description": "'+7d' 또는 ISO 날짜. 예약 리마인드"},
                "watch": {"type": "string", "description": "fpm-board topic — 완료 감시"},
                "alert": {"type": "boolean", "description": "true 면 즉시 통지(ACK 전까지 반복)"},
                "kind": {"type": "string", "enum": ["pre", "post"], "description": "기본 pre"},
                "source": {"type": "string", "description": "발신 표기. 생략 시 helper 가 자동 기입"},
                "target": {"type": "string", "description": (
                    "이 항목을 수행할 프로젝트 prj<N>(Issue770). 넛지 범위(그 prj 세션만 본문 주입)·기동 cwd 의 1순위 근거. "
                    "생략하면 message 첫 prjN → source 프로젝트 순으로 판정한다")},
                "key": {"type": "string", "description": "중복 판정 명시 키"},
                "group": {"type": "string", "description": "같은 기한끼리 묶을 명시 그룹"},
                "reask": {"type": "boolean", "description": "최근 결정된 [컨펌] 을 조건 변경으로 다시 상신"},
                "decision_count": {"type": "integer", "description": "[컨펌] 결정 묶음 안의 결정 수(1 이상). 총괄 결정 묶음은 기재 의무 — 미지정은 1건으로 읽는다 (prj3#Issue1186)"},
                "title": {"type": "string", "maxLength": 64, "description": "[컨펌] 결정 카드 제목(≤64자, prj3#Issue1211). ask 와 짝 — 주면 hub 가 message 휴리스틱 대신 쓴다"},
                "ask": {"type": "string", "maxLength": 140, "description": "[컨펌] 결정 카드 질문 한 줄(≤140자). title 과 짝"},
                "options": {"type": "array", "maxItems": 4, "description": "[컨펌] 선택지 0~4개. recommended 는 최대 1개. title·ask 와 함께만",
                            "items": {"type": "object", "required": ["label"], "properties": {
                                "label": {"type": "string", "minLength": 1},
                                "recommended": {"type": "boolean"}}}},
                "anchor": {"type": "string", "description": "수명 주인(prj3#Issue1322_2) — 정확 키 prj<N>#Issue<M> · prj<N>#Req<M> · fbotreq-<…>. 원천이 종결·취소·삭제되면 bind 채널이 이 항목을 dismissed(auto:source-closed)로 닫는다. confirm_struct=require 면 [컨펌] 은 필수(prj3#Issue1322_3) — 결정 Req 키(python3 mcp/aoa-mq/aoa-mq-decide.py open 이 발급). 결정은 decide helper 로 기록"},
                "no_anchor": {"type": "string", "description": "[컨펌] 의 원천 이슈·Req 가 정말 없을 때 사유 한 줄(prj3#Issue1322_3) — anchor 와 동시 지정 불가. 항목에 anchor_none 으로 남는다"},
                "wait_on": {"type": "string", "description": "풀리는 이벤트(OR) 'topic[:key],…' — 오면 bind 채널이 resume. due 와 함께만. 토픽은 등록부에 있어야 한다"},
                "recheck": {"type": "string", "description": "wait_on 의 재확인 시각 +Nd·+Nh·YYYY-MM-DD·ISO (이벤트가 안 올 때 안전망, 기본 +3d)"},
            },
            "required": [],
        },
    },
    {
        "name": "aoa_mq_list",
        "description": "미종결 큐를 조회한다. 폴링 대신 이걸 쓴다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "상태 필터(pending·done_unacked 등). 생략 시 전체"},
                "limit": {"type": "integer", "description": "최대 건수. 기본 20"},
            },
        },
    },
    {
        "name": "aoa_mq_ack",
        "description": (
            "큐 항목을 종결한다(ACK). confirmed=승인·처리됨, dismissed=폐기, snoozed=연기. "
            "snoozed 는 종결이 아니다 — due 를 N일 미루고(원래 시각 보존) pending 으로 되돌린다(tick 과 같은 --reschedule 경로). "
            "조건을 기다리는 것이면 snoozed 대신 aoa_mq_progress 의 wait_for 를 쓴다. 나머지는 queue_done 으로 이동한다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "큐 항목 id (list 로 확인)"},
                "status": {"type": "string", "enum": ["confirmed", "dismissed", "snoozed"]},
                "note": {"type": "string", "description": "처리 사유 1줄(선택). snoozed 면 progress 에 «연기(+Nd): 사유» 로 남는다"},
                "result": {"type": "string", "description": (
                    "무엇을 했는지 결과 요약·산출물 경로(선택이나 confirmed 면 사실상 필수). "
                    "종결 후 되짚을 수 있는 유일한 기록이다 — 비우면 '했다' 만 남고 '무엇을' 이 사라진다"
                )},
                "snooze_days": {"type": "integer", "description": "snoozed 일 때 미룰 일수. 기본 1"},
                "by": {"type": "string", "description": (
                    "ACK 주체(선택) — `human:<채널>`·`session:<sid>`·`bot:<id>`. 미지정 시 FBOT_ID 가 있으면 bot:<id>, "
                    "아니면 session:<CLAUDE_SESSION_ID|mcp>. acked_by(dismissed 면 dismissed_by 도)에 남는다 (prj3#Issue1184)"
                )},
            },
            "required": ["id", "status"],
        },
    },
    {
        "name": "aoa_mq_progress",
        "description": (
            "진행 중인 큐 항목에 **진행 상황을 남긴다**(Issue643). 사용자가 /mq 에서 [진행] 을 누른 뒤 "
            "무슨 일이 일어나는지 볼 수 있는 유일한 경로다. progress 는 갱신형 1줄 메모이고, "
            "**착수했으나 할 수 없는 경우의 사유도 여기 적는다** — 다음 사람이 같은 조사를 반복하지 않는다. "
            "claimed_by 는 집은 주체 표식으로 잠금이 아니다(다른 주체가 적혀 있어도 착수를 막지 않는다). "
            "Issue770: 사람의 결정·행동이 필요하면 산문으로 적고 턴을 끝내지 말고 needs_human 에 올린다"
            "(decide:결정 / act:사람 행동). 외부 조건을 기다려야 하면 wait_for(+recheck)로 ⏳ 대기 전환한다 — "
            "대기 항목은 적체 통지·자동 기동·세션 넛지에서 빠지고 recheck 시각에 다시 묻는다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "큐 항목 id"},
                "progress": {"type": "string", "description": "진행 메모 1줄(갱신형). 진행 불가 사유도 여기"},
                "result": {"type": "string", "description": "결과 요약·산출물 경로. 종결 전에 남길 때만 — 종결과 함께면 aoa_mq_ack 의 result 를 쓴다"},
                "claimed_by": {"type": "string", "description": "집은 주체(세션 sid·bot_id). 보통 세션 넛지가 자동 기록하므로 인계할 때만 지정"},
                "force": {"type": "boolean", "description": "claimed_by 인계 — 이미 다른 주체가 적혀 있을 때만 필요"},
                "wait_for": {"type": "string", "description": (
                    "⏳ 대기 전환 — 풀려야 할 조건 1줄. 선행 mq 항목이면 'mq:<id>'(그 항목이 종결되면 자동 재개)")},
                "recheck": {"type": "string", "description": "wait_for 의 재확인 시각: +Nd · +Nh · YYYY-MM-DD · ISO. 생략 시 3일 뒤"},
                "resume": {"type": "boolean", "description": "대기 해제 — 대기 전 상태로 되돌린다"},
                "needs_human": {"type": "string", "description": "🙋 사람 몫 1건 추가 — 'decide:<결정>' 또는 'act:<사람의 물리 행동>'"},
                "needs_human_done": {"type": "string", "description": "사람 몫 1건 해소(항목 문자열 그대로) — 이력에 남는다"},
            },
            "required": ["id"],
        },
    },
]


def _now():
    return datetime.datetime.now().astimezone().isoformat()


def _read_queue():
    out = []
    for d in (QUEUE,):
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json") or fn.endswith(".tmp"):
                continue
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    item = json.load(f)
                item["_file"] = fn
                out.append(item)
            except Exception:
                continue
    return out


def t_enqueue(a):
    # helper 재사용 — 원자적 쓰기·id 발급·스키마가 거기 있다(여기서 재구현하면 갈라진다)
    if not os.path.isfile(ENQUEUE):
        return f"❌ helper 없음: {ENQUEUE}"
    # prj3#Issue691: «message 또는 job» 하나 이상 — 검증은 helper 가 한다(한 곳)
    if not a.get("message") and not a.get("job"):
        return "❌ message 또는 job 중 하나는 필수다"
    cmd = ["bash", ENQUEUE]
    if a.get("message"):
        cmd += ["--message", a["message"]]
    if a.get("job"):
        cmd += ["--job", a["job"]]
        if a.get("job_arg"):
            cmd += ["--arg", a["job_arg"]]
    if a.get("due"):
        cmd += ["--due", a["due"]]
    elif a.get("watch"):
        cmd += ["--watch", a["watch"]]
    elif a.get("alert"):
        cmd += ["--alert"]
    else:
        return "❌ due·watch·alert 중 하나는 필수다(전부 없으면 언제 발화할지 알 수 없다)"
    if a.get("kind"):
        cmd += ["--kind", a["kind"]]
    if a.get("source"):
        cmd += ["--source", a["source"]]
    if a.get("target"):                                  # Issue770 — 검증(형식·매핑)은 helper 가 한다
        cmd += ["--target", a["target"]]
    if a.get("key"):
        cmd += ["--key", a["key"]]
    if a.get("group"):
        cmd += ["--group", a["group"]]
    if a.get("reask"):
        cmd += ["--reask"]
    if a.get("decision_count") is not None:                 # Issue1186 — 검증(1 이상 정수)은 helper 가 한다
        cmd += ["--decision-count", str(a["decision_count"])]
    if a.get("title") is not None:                          # Issue1211 — 길이·짝·옵션 검증은 helper 가 한다
        cmd += ["--title", str(a["title"])]
    if a.get("ask") is not None:
        cmd += ["--ask", str(a["ask"])]
    if a.get("options") is not None:
        cmd += ["--options", json.dumps(a["options"], ensure_ascii=False)]
    if a.get("anchor"):                                      # Issue1322_2 — 형식 검증은 helper 가 한다
        cmd += ["--anchor", str(a["anchor"])]
    if a.get("no_anchor") is not None:                       # Issue1322_3 — 사유 검증(빈 문자열 거부)·동시 지정 거부는 helper 가 한다
        cmd += ["--no-anchor", str(a["no_anchor"])]
    if a.get("wait_on"):
        cmd += ["--wait-on", str(a["wait_on"])]
        if a.get("recheck"):
            cmd += ["--recheck", str(a["recheck"])]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return f"❌ enqueue 실패 (rc={r.returncode})\n{r.stderr.strip() or r.stdout.strip()}"
    return r.stdout.strip() or "enqueued"


def _mq_class(item, now_str):
    """aoa-mq-lib.sh AOA_MQ_JQ_CLASS와 같은 분류 규칙이다(prj3#Issue1046)."""
    if item.get("status") == "waiting":
        return "wait"
    if item.get("status") == "watching" or (
        item.get("status") == "pending" and (item.get("due_ts") or "") > now_str
    ):
        return "reserved"
    return "action"


def _mq_ts(v):
    """aoa-mq-lib.sh AOA_MQ_JQ_EXPIRE 의 `mq_ts` 와 같은 규칙(prj3#Issue1256) — 로컬 표기를 UTC 로 읽어 epoch 초.
    날짜만(10자)은 09:00:00, 분 단위(16자)는 :00 을 붙인다. 해석 불가는 None."""
    t = str(v if v is not None else "")[:19]
    if len(t) == 10:
        t += "T09:00:00"
    elif len(t) == 16:
        t += ":00"
    try:
        return datetime.datetime.strptime(t, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
    except ValueError:
        return None


def _mq_expire(item, now_str, alert_days=1, stale_days=7):
    """만료 분류 — aoa-mq-lib.sh AOA_MQ_JQ_EXPIRE 와 **같은 규칙의 파이썬 판**이다(prj3#Issue1256).
    auto_ack(alert done_unacked 가 alert_days 경과) · stale(비[컨펌] 리마인드가 기한 후 stale_days 경과 — 종결 아님) ·
    old_decision([컨펌]·[사람]·needs_human 이 stale_days 경과 — 자동 종결 없음) · fresh. 일수 0 이하 = 그 규칙 끔."""
    n = _mq_ts(now_str)
    if n is None:
        return "fresh"
    msg = item.get("message") or ""
    nh = item.get("needs_human")
    dec = ("[컨펌]" in msg) or ("[사람]" in msg) or (isinstance(nh, (list, str)) and len(nh) > 0)
    stamps = [_mq_ts(m.get("ts")) for m in (item.get("merged") or []) if isinstance(m, dict)]
    stamps.append(_mq_ts(item.get("created_ts")))
    stamps = [x for x in stamps if x is not None]
    touch = max(stamps) if stamps else None
    due = _mq_ts(item.get("due_ts"))
    st = item.get("status") or ""
    is_open = st == "due" or (st == "pending" and due is not None and due <= n)
    if dec:
        base = due if due is not None else touch
        if (is_open or st == "done_unacked") and stale_days > 0 and base is not None and n - base >= stale_days * 86400:
            return "old_decision"
        return "fresh"
    if item.get("type") == "alert" and st == "done_unacked":
        if alert_days > 0 and touch is not None and n - touch >= alert_days * 86400:
            return "auto_ack"
        return "fresh"
    if item.get("type") == "scheduled" and is_open and stale_days > 0 and due is not None and n - due >= stale_days * 86400:
        return "stale"
    return "fresh"


def _policy_str(key, default):
    """policy.yml flat `key: value` 문자열 1개 — 인라인 주석 제거. 없으면 default."""
    try:
        with open(os.path.join(MQ, "policy.yml"), encoding="utf-8") as f:
            for ln in f:
                m = re.match(r"^\s*" + re.escape(key) + r"\s*:\s*([^#\s]*)", ln)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return default


def _expire_cfg():
    """(모드, alert 일수, stale 일수) — tick 7.9 와 같은 키·기본값. 모드 키가 없으면 classify(옛 policy 파일 보호),
    off 면 분류도 끈다(일수 0)."""
    mode = _policy_str("expire", "classify")
    if mode not in ("auto", "classify", "off"):
        mode = "classify"
    if mode == "off":
        return mode, 0, 0
    return mode, _policy_int("expire_alert_days", 1), _policy_int("expire_stale_days", 7)


def _ack_by(explicit=None):
    """ACK 주체 (prj3#Issue1184) — «confirmed» 가 *누가* 응답했는지를 담지 않아 사람의 결정과 봇의 자기 종결이
    구분되지 않았다. 명시 > 봇 컨텍스트(FBOT_ID) > 세션 id 순. 값은 `<종류>:<식별자>` 한 가지 꼴."""
    if explicit:
        return str(explicit)
    if os.environ.get("FBOT_ID"):
        return f"bot:{os.environ['FBOT_ID']}"
    return f"session:{os.environ.get('CLAUDE_SESSION_ID') or 'mcp'}"


def _policy_int(key, default):
    """policy.yml flat `key: value` 1개 읽기 — tick 의 pol() 과 같은 규약(중첩 없음)."""
    try:
        with open(os.path.join(MQ, "policy.yml"), encoding="utf-8") as f:
            for ln in f:
                m = re.match(r"^\s*" + re.escape(key) + r"\s*:\s*([0-9]+)", ln)
                if m:
                    return int(m.group(1))
    except OSError:
        pass
    return default


def _unexecuted_confirmed():
    """«확정-미실행» (prj3#Issue1184) — queue_done 의 confirmed 중 사람 결정([컨펌] [H:*])인데 세션이 소비
    (`aoa-mq-handoff.sh done` → execution.state=consumed)하지 않은 항목. 승격만 된 것(promoted)도 미실행이다 —
    접수대장에 옮겨졌을 뿐 처리된 것이 아니다. 추적 창은 policy `exec_track_days`(기본 30)."""
    days = _policy_int("exec_track_days", 30)
    cutoff = datetime.datetime.now() - datetime.timedelta(days=days)
    out = []
    if not os.path.isdir(QDONE):
        return out
    for fn in sorted(os.listdir(QDONE)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(QDONE, fn), encoding="utf-8") as f:
                it = json.load(f)
        except Exception:
            continue
        msg = it.get("message") or ""
        if it.get("status") != "confirmed" or "[컨펌]" not in msg or "[H:" not in msg:
            continue
        ex = it.get("execution") or {}
        if ex.get("state") == "consumed":
            continue
        ts = str(it.get("ack_ts") or "")[:19]
        try:
            ack_dt = datetime.datetime.fromisoformat(ts)
        except ValueError:
            ack_dt = None
        if ack_dt and ack_dt < cutoff:
            continue
        age = (datetime.datetime.now() - ack_dt).days if ack_dt else -1
        out.append({"id": it.get("id") or fn[:-5], "age_days": age, "state": ex.get("state") or "none",
                    "to": ex.get("to") or "", "by": it.get("acked_by") or "-", "message": msg})
    return out


def t_list(a):
    now_str = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    _mode, ad, sd = _expire_cfg()
    order = {"action": 0, "reserved": 1, "wait": 2, "stale": 3}

    def bucket(item):
        # 오래됨(stale·auto_ack 대기분)은 «할 일» 에서 분리한다(prj3#Issue1256). 오래된 결정은 할 일에 남긴다 — 사람 결정이 조용히 사라지면 안 된다
        cls = _mq_class(item, now_str)
        if cls == "action" and _mq_expire(item, now_str, ad, sd) in ("stale", "auto_ack"):
            return "stale"
        return cls

    items = sorted(_read_queue(), key=lambda item: order[bucket(item)])
    st = a.get("status")
    if st:
        items = [i for i in items if i.get("status") == st]
    items = items[: int(a.get("limit") or 20)]
    counts = {"action": 0, "reserved": 0, "wait": 0, "stale": 0}
    old_dec = 0
    for item in items:
        counts[bucket(item)] += 1
        if _mq_expire(item, now_str, ad, sd) == "old_decision":
            old_dec += 1
    # 확정-미실행 (prj3#Issue1184) — 있을 때만 머리에 센다. 응답은 끝이 아니다
    unexec = _unexecuted_confirmed()
    head = f"미종결 {len(items)}건 — 할 일 {counts['action']}"
    if old_dec:
        head += f"(그중 오래된 결정 {old_dec})"
    head += f" · 예약 {counts['reserved']} · 대기 {counts['wait']}"
    if counts["stale"]:
        head += f" · 오래됨 {counts['stale']}(할 일 제외 — 기한 후 {sd}일/알림 {ad}일 경과)"
    if unexec:
        head += f" · 확정-미실행 {len(unexec)}건(`aoa-mq-handoff.sh list`·digest «확정-미실행»)"
    lines = [head, ""]
    for i in items:
        msg = (i.get("message") or "").replace("\n", " ")
        # 봇 귀속(from_bot/to_bot) 있으면 함께 표시 — 있는 항목만 (prj3#Issue436_3 s4)
        bot = ""
        if i.get("from_bot") or i.get("to_bot"):
            bot = f" bot={i.get('from_bot','-')}→{i.get('to_bot','-')}"
        exp = _mq_expire(i, now_str, ad, sd)
        mark = {"stale": " 🕰️오래됨", "auto_ack": " 🕰️오래됨(자동 확인 대상)", "old_decision": " ⏳오래된 결정"}.get(exp, "")
        lines.append(
            f"* `{i.get('id','?')}` [{i.get('status','?')}/{i.get('type','?')}]{mark} "
            f"due={(i.get('due_ts') or '-')[:16]} ask={i.get('ask_count',0)}{bot}\n"
            f"    {msg[:160]}"
        )
        # 진행 3종 (Issue643) — **있는 항목만**. 부재가 정상이므로 "-" 로 채우지 않는다
        # (마이그레이션 없이 기존 항목이 그대로 렌더돼야 한다).
        if i.get("job"):                                  # prj3#Issue691 — 잡 지목 예약
            lines.append(f"    · 잡: {i['job']}" + (f" ⟨{i['job_arg']}⟩" if i.get("job_arg") else ""))
        merged_n = len(i.get("merged") or [])
        if i.get("group") or merged_n:
            lines.append(f"    · 묶음/병합: {i.get('group') or '-'} · {merged_n}건")
        for label, key in (("집은 주체", "claimed_by"), ("진행", "progress"), ("결과", "result")):
            v = i.get(key)
            if v:
                lines.append(f"    · {label}: {str(v)[:160]}")
        # Issue770 — 대상·승인·대기·사람 몫. 역시 **있는 항목만**
        if i.get("target"):
            lines.append(f"    · 대상: {i['target']}")
        if i.get("approved_ts"):
            lines.append(f"    · 착수 승인: {i.get('approved_by', '-')} {str(i['approved_ts'])[:16]}")
        if i.get("wait_for"):
            lines.append(f"    · ⏳ 대기: {str(i['wait_for'])[:160]} (재확인 {str(i.get('recheck_ts') or '-')[:16]})")
        if i.get("needs_human"):
            lines.append("    · 🙋 사람 몫: " + " / ".join(str(x) for x in i["needs_human"])[:300])
    return "\n".join(lines)


def _emit_closed(qid, status):
    """종결을 `mq.closed` 이벤트로 남긴다(prj3#Issue1322_2) — 발행 단일 지점 aoa-mq-emit.sh. best-effort: 실패가 종결을 막지 않는다."""
    emit = os.path.join(HERE, "aoa-mq-emit.sh")
    if not os.path.isfile(emit):
        return
    try:
        subprocess.run(["bash", emit, "closed", str(qid), str(status)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        pass


def t_ack(a):
    qid, status = a["id"], a["status"]
    target = None
    for i in _read_queue():
        if i.get("id") == qid or i.get("_file", "").startswith(qid):
            target = i
            break
    if not target:
        return f"❌ 큐에 없음: {qid} (이미 종결됐거나 id 오타)"

    fn = target.pop("_file")
    src = os.path.join(QUEUE, fn)
    qid_full = target.get("id") or fn[:-5]

    if status == "snoozed":
        # Issue770 원인 ⑤ — due_ts 를 바꾸는 경로는 helper --reschedule **하나**다(tick snooze 와 같은 결과:
        #   status=pending · 원래 시각 보존 · tick 과 같은 락). 여기서 계산하면 두 경로가 다시 갈라진다.
        if not os.path.isfile(ENQUEUE):
            return f"❌ helper 없음: {ENQUEUE}"
        days = int(a.get("snooze_days") or 1)
        r = subprocess.run(["bash", ENQUEUE, "--reschedule", qid_full, "--due", f"+{days}d"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return f"❌ 연기 실패 (rc={r.returncode})\n{r.stderr.strip() or r.stdout.strip()}"
        # 사유·결과는 버리지 않는다 — reschedule 은 due_ts 만 바꾸므로 진행 3종 단일 경로(helper)로 남긴다
        extra = []
        for sub, val in (("note", f"연기(+{days}d): {a['note']}" if a.get("note") else None),
                         ("result", a.get("result"))):
            if not val:
                continue
            pr = subprocess.run(["bash", PROGRESS, sub, qid_full, "--text", str(val)],
                                capture_output=True, text=True)
            if pr.returncode != 0:
                extra.append(f"⚠️ {sub} 기록 실패: {pr.stderr.strip() or pr.stdout.strip()}")
        new_due = "?"
        try:
            with open(src, encoding="utf-8") as f:
                new_due = str(json.load(f).get("due_ts") or "?")
        except Exception:
            pass
        return "\n".join([f"✅ {qid} → pending (due {new_due[:16]} 로 연기 · 원래 시각 보존)"] + extra)

    target["status"] = status
    target["acked"] = True
    target["ack_ts"] = _now()
    # ACK 주체 (prj3#Issue1184) — confirmed 는 «응답» 이지 «실행» 이 아니다. 누가 응답했는지는 여기,
    #   그 뒤 실행됐는지는 handoff 소비·승격이 queue_done 원 항목에 execution 으로 되적는다.
    target["acked_by"] = _ack_by(a.get("by"))
    if status == "dismissed":
        target["dismissed_by"] = target["acked_by"]
    if a.get("note"):
        target["ack_note"] = a["note"]
    # 결과 기록 (Issue643) — helper 를 거치지 않고 **여기서** 쓴다.
    #   ack 는 파일 전체를 한 번에 다시 쓰는 원자 연산이라, result 를 helper 로 따로 쓰면
    #   두 번의 비원자 쓰기 사이에 tick 이 끼어들 수 있다. 같은 트랜잭션에 담는 쪽이 안전하다.
    #   (종결과 무관하게 결과만 남길 때는 aoa_mq_progress → aoa-mq-progress.sh result 가 단일 지점)
    if a.get("result"):
        # 상한 400 **문자** + 절단 표식 — helper 의 oneline() 과 셈 단위·표식을 맞춘다
        # (prj3#Issue651: 두 경로가 «같은 400» 을 다르게 세던 비대칭이 버그의 뿌리였다).
        _r = " ".join(str(a["result"]).split())
        target["result"] = (_r[:399] + "\u2026") if len(_r) > 400 else _r
        target["result_ts"] = _now()

    os.makedirs(QDONE, exist_ok=True)
    dst = os.path.join(QDONE, fn)

    tmp = src + ".tmp"       # 원자적 쓰기 — 반쯤 쓰인 상태를 tick 이 읽으면 안 된다
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(target, f, ensure_ascii=False, indent=2)
    os.replace(tmp, src)
    if dst != src:
        shutil.move(src, dst)
    _emit_closed(qid_full, status)
    return f"✅ {qid} → {status}"


def t_progress(a):
    # helper 재사용 — 원자적 쓰기·락·필드 규약이 거기 있다. enqueue 와 같은 이유로
    # 여기서 재구현하면 두 경로가 갈라진다(2원 구조 금지).
    if not os.path.isfile(PROGRESS):
        return f"❌ helper 없음: {PROGRESS}"
    qid = a.get("id")
    if not qid:
        return "❌ id 필수"
    keys = ("progress", "result", "claimed_by", "wait_for", "resume", "needs_human", "needs_human_done")
    if not any(a.get(k) for k in keys):
        # 조회는 aoa_mq_list 가 한다 — 여기서 show 로 갈라지면 "어느 쪽으로 보나" 가 또 생긴다
        return "❌ " + "·".join(keys) + " 중 하나는 필수다(조회는 aoa_mq_list)"
    out = []
    # 순서: 표식·메모·결과 → 사람 몫 → 대기 전환/해제(상태를 바꾸는 것은 마지막)
    steps = (
        ("claim", a.get("claimed_by"), lambda v: ["--by", str(v)] + (["--force"] if a.get("force") else [])),
        ("note", a.get("progress"), lambda v: ["--text", str(v)]),
        ("result", a.get("result"), lambda v: ["--text", str(v)]),
        ("need", a.get("needs_human"), lambda v: ["--text", str(v)]),
        ("need-done", a.get("needs_human_done"), lambda v: ["--text", str(v)]),
        ("resume", a.get("resume"), lambda v: ["--via", "mcp"]),
        ("wait", a.get("wait_for"), lambda v: ["--for", str(v)] + (["--recheck", str(a["recheck"])] if a.get("recheck") else [])),
    )
    for sub, val, argf in steps:
        if not val:
            continue
        r = subprocess.run(["bash", PROGRESS, sub, qid] + argf(val),
                           capture_output=True, text=True)
        if r.returncode != 0:
            # fail-loud — 조용히 삼키면 "기록했다고 믿는데 비어 있는" 상태가 된다
            return f"❌ {sub} 실패 (rc={r.returncode})\n{r.stderr.strip() or r.stdout.strip()}"
        out.append(r.stdout.strip())
    return "\n".join(out) or "변경 없음"


HANDLERS = {"aoa_mq_enqueue": t_enqueue, "aoa_mq_list": t_list, "aoa_mq_ack": t_ack,
            "aoa_mq_progress": t_progress}


SESSION_TOUCH = os.path.join(MQ, ".last-session-touch")
DISCOVER_TTL_MS = 60000  # prj1#Issue484 — server/discover·tools/list 캐시 수명. prj20 cd8972f 와 동일 값


def touch_session():
    """세션 활성 마커 갱신 (F3-3 — prj5 Issue37).

    tick 은 이 파일의 mtime 으로 "지금 세션이 살아 있는가"를 판정해 통지 계층
    (폼 렌더·누적 경고)을 건너뛴다. MCP 서버는 Claude Code 세션당 stdio 로 뜨므로
    initialize·tools/call 이 곧 세션 활동의 지표다 — 타 repo 신호에 의존하지 않고
    prj5 안에서 판정이 완결된다.

    fail-soft: 마커를 못 써도 큐 동작은 계속돼야 한다. 실패하면 tick 이 통지를
    건너뛰지 않을 뿐이라 안전한 쪽(더 많이 알림)으로 기운다.
    """
    try:
        with open(SESSION_TOUCH, "a"):
            os.utime(SESSION_TOUCH, None)
    except Exception:
        pass


def reply(rid, result=None, error=None):
    m = {"jsonrpc": "2.0", "id": rid}
    if error:
        m["error"] = error
    else:
        # prj1#Issue600 — 2026-07-28 은 tools/list 를 포함한 모든 result 에 resultType 을 요구한다.
        # 메서드별로 넣으면 한 곳이 빠진다(Issue484 가 tools/call 에만 넣어 «tools fetch failed») → 판정 단일 지점.
        # 이 서버는 부분 응답을 만들지 않으므로 항상 complete.
        if isinstance(result, dict):
            result.setdefault("resultType", "complete")
        m["result"] = result
    sys.stdout.write(json.dumps(m, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        method, rid = req.get("method"), req.get("id")
        # prj1#Issue484 — server/discover 를 함께 마커로 삼는다. 신 클라이언트는 initialize 를 아예 보내지
        # 않으므로 이 항목이 빠지면 세션 개시 시점의 마커가 찍히지 않고, MCP 도구를 한 번도 부르지
        # 않는 세션은 tick 이 죽은 것으로 오판해 통지를 과다 발송한다.
        if method in ("server/discover", "initialize", "tools/call"):
            touch_session()                             # F3-3 세션 활성 마커
        if method == "server/discover":
            # MCP 2026-07-28 무상태 코어(SEP-2575). 이 서버의 모듈 전역은 TOOLS·HANDLERS·상수뿐이라
            # 요청 간 세션 변수가 없다 — 이 분기는 이미 무상태인 사실을 프로토콜 표면에 선언하는 것이다.
            reply(rid, {"ttlMs": DISCOVER_TTL_MS,
                        "cacheScope": "private",
                        "supportedVersions": ["2026-07-28"],
                        "capabilities": {"tools": {"listChanged": False}}})
        elif method == "initialize":
            # 삭제하지 않는다 — server/discover 를 모르는 구 클라이언트의 유일한 진입점이다.
            reply(rid, {"protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "aoa-mq", "version": "1.0.0"}})
        elif method == "tools/list":
            reply(rid, {"ttlMs": DISCOVER_TTL_MS, "cacheScope": "private", "tools": TOOLS})  # prj1#Issue484 캐시 힌트(SEP-2549)
        elif method == "tools/call":
            p = req.get("params") or {}
            fn = HANDLERS.get(p.get("name"))
            if not fn:
                reply(rid, error={"code": -32601, "message": f"unknown tool: {p.get('name')}"})
                continue
            try:
                text = fn(p.get("arguments") or {})
            except Exception as e:                      # fail-soft — 서버가 죽으면 세션이 끊긴다
                text = f"❌ 실행 오류: {e}"
            # prj1#Issue484 — resultType 은 2026-07-28 필수 필드. 부분 응답을 만들지 않으므로 항상 complete.
            reply(rid, {"content": [{"type": "text", "text": text}], "resultType": "complete"})
        elif rid is not None:
            reply(rid, error={"code": -32601, "message": f"unknown method: {method}"})


if __name__ == "__main__":
    main()
