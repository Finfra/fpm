#!/usr/bin/env python3
# test_job_subscribe_issue704.py — Issue704 회귀 테스트 (tdd playlist `job-subscribe-server`)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). 잡·mq 의 «받는 곳» 서버 쪽 배선을 검증한다.
#
#   ① `_job_subscribe_args(action, body)` — 화면 payload 의 `subscribe` 를 prj3 `schedule.sh user
#      job-add|job-edit --subscribe-json` 인자로 옮긴다. 키가 없으면 인자를 싣지 않는다(손대지 않은 폼이
#      선언을 지우지 않게). 해석·검증은 prj3 `_sub_parse` 몫 — 여기는 형태만 거른다
#   ② `_mq_subscribers_batch(items)` — prj3 `aoa-mq-lib.sh` 의 `aoa_mq_subscribers` 를 **bash 1회**로
#      항목 전부에 돌린다(판정 단일 지점 — hub 가 받는 곳을 다시 판정하지 않는다)
#   ③ `_mq_subs_label` · `_mq_item_md(subs=…)` — 문서 뷰 정보 표 «받는 곳» 행
#
#   격리: FPM_TMP_ROOT 임시 폴더 · lib 은 AOA_MQ_LIB 로 가짜 lib 을 쓴다(인자 왕복 판정).
#         실 lib 판정 1건은 파일이 있을 때만 돈다(prj3 미설치 머신은 건너뜀).
#
# 실행: python3 plugins/fpm-core/services/hub/test_job_subscribe_issue704.py
"""잡·mq 받는 곳(구독) 서버 배선 테스트."""
import json
import os
import shutil
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="hub-sub704-")
os.environ["FPM_TMP_ROOT"] = _TMP
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hub_schedule  # noqa: E402
import mq  # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + name + ("" if cond else "  — " + str(detail)))
    if not cond:
        FAIL.append(name)


print("① _job_subscribe_args")
f = hub_schedule._job_subscribe_args
check("키 없음 → 인자 없음", f("job-edit", {"name": "x"}) == ([], None), f("job-edit", {"name": "x"}))
check("None → 인자 없음", f("job-edit", {"subscribe": None}) == ([], None))
check("none → --subscribe-json none", f("job-edit", {"subscribe": "none"}) == (["--subscribe-json", "none"], None))
check("수정의 빈 문자열 → 선언 지움", f("job-edit", {"subscribe": ""}) == (["--subscribe-json", ""], None))
check("추가의 빈 문자열 → 인자 없음(지울 선언이 없다)", f("job-add", {"subscribe": ""}) == ([], None))
m = {"fail": {"n": 1, "to": ["mq-alert"]}, "result": ["digest:정보"]}
a, e = f("job-add", {"subscribe": m})
check("매핑 → JSON 문자열", e is None and a[0] == "--subscribe-json" and json.loads(a[1]) == m, (a, e))
check("한글 채널은 이스케이프하지 않는다", e is None and "digest:정보" in a[1], a)
for bad in ({}, [], 3, "all", True):
    a, e = f("job-edit", {"subscribe": bad})
    check("잘못된 형태 거부: %r" % (bad,), a is None and bool(e), (a, e))

print("② _mq_subscribers_batch (가짜 lib — 인자 왕복)")
fake = os.path.join(_TMP, "fake-lib.sh")
with open(fake, "w") as fh:
    fh.write('aoa_mq_subscribers() { MQ_SUBS="t=$1 b=$2 m=${3// /_} s=$4"; }\n')
os.environ["AOA_MQ_LIB"] = fake
items = [
    {"id": "q1", "target": "prj3", "message": "본문 prj7\n둘째 줄\t탭", "source": "a@b"},
    {"id": "q2", "to_bot": "naru", "message": "", "source": ""},
    {"id": "bad id!", "message": "x"},                       # id 형식 오류 → 제외
]
r = mq._mq_subscribers_batch(items)
check("항목별 결과", set(r) == {"q1", "q2"}, r)
check("인자 순서 target·to_bot·message·source", r.get("q1") == ["t=prj3", "b=", "m=본문_prj7_둘째_줄_탭", "s=a@b"], r.get("q1"))
check("빈 필드는 빈 값 그대로", r.get("q2") == ["t=", "b=naru", "m=", "s="], r.get("q2"))
check("빈 목록 → 빈 결과(bash 미기동)", mq._mq_subscribers_batch([]) == {})
# Issue763 — Windows(Git Bash)에는 /bin/bash 가 없다. 하드코딩이면 FileNotFoundError → {} 로 조용히 «행이 안 선다»
_gb = r"C:\Program Files\Git\bin\bash.exe"
check("bash 해석: /bin/bash 있으면 그것", mq._bash_bin(isfile=lambda p: p == "/bin/bash", which=lambda n: _gb) == "/bin/bash")
check("bash 해석: /bin/bash 없으면 PATH 의 bash", mq._bash_bin(isfile=lambda p: False, which=lambda n: _gb) == _gb)
check("bash 해석: WSL 스텁(System32)은 건너뛴다",
      mq._bash_bin(isfile=lambda p: False, which=lambda n: r"C:\Windows\System32\bash.exe") == "/bin/bash")
check("bash 해석: FPM_BASH 가 최우선",
      mq._bash_bin(isfile=lambda p: True, which=lambda n: _gb, env={"FPM_BASH": _gb}) == _gb)
_real_isfile = os.path.isfile
os.path.isfile = lambda p: False if p == "/bin/bash" else _real_isfile(p)
try:
    r2 = mq._mq_subscribers_batch(items)
finally:
    os.path.isfile = _real_isfile
check("/bin/bash 없는 환경에서도 받는 곳 판정이 돈다", set(r2) == {"q1", "q2"}, r2)
os.environ["AOA_MQ_LIB"] = os.path.join(_TMP, "없음.sh")
check("lib 없음 → 빈 결과(추측 금지)", mq._mq_subscribers_batch(items) == {})

real = os.path.expanduser("~/.claude/mcp/aoa-mq/aoa-mq-lib.sh")
if os.path.isfile(real):
    os.environ["AOA_MQ_LIB"] = real
    r = mq._mq_subscribers_batch([{"id": "r1", "target": "prj3", "to_bot": "naru", "message": "x", "source": "s"}])
    toks = r.get("r1") or []
    check("실 lib: target → session:prj3 · to_bot → bot:naru", "session:prj3" in toks and "bot:naru" in toks, toks)
else:
    print("  (실 lib 없음 — 건너뜀)")
os.environ.pop("AOA_MQ_LIB", None)

print("③ 라벨 · 문서 뷰")
L = mq._mq_subs_label
check("세션·봇·Discord 라벨", L(["session:prj3", "bot:naru", "discord"]) == "prj3 세션 · 봇 naru · Discord",
      L(["session:prj3", "bot:naru", "discord"]))
check("기본 세션", L(["session:default"]) == "기본 세션", L(["session:default"]))
check("모르는 토큰은 원문", L(["x:y"]) == "x:y")
check("빈 목록 → 빈 문자열", L([]) == "")
it = {"id": "20261101-090000-001", "message": "본문", "status": "pending", "type": "scheduled"}
md = mq._mq_item_md(it, subs=["session:prj3", "discord"])
check("정보 표에 «받는 곳» 행", "| 받는 곳 | prj3 세션 · Discord |" in md, md[-400:])
check("subs 없으면 행 없음(Issue506 규약)", "받는 곳" not in mq._mq_item_md(it))

print("④ prj3 왕복 (격리 yml — schedule.sh 가 있을 때만)")
if os.path.isfile(hub_schedule.SCHEDULE_SH):
    os.environ.update({"SCHEDULE_YML": os.path.join(_TMP, "sys.yml"), "SCHEDULE_USER_YML": os.path.join(_TMP, "user.yml"),
                       "SCHEDULE_LEDGER": os.path.join(_TMP, "ledger.tsv"),
                       "SCHEDULE_LABEL_PREFIX": "kr.finfra.schedtest704-"})
    with open(os.environ["SCHEDULE_YML"], "w") as fh:
        fh.write("jobs: {}\nevents: {}\nbindings: []\n")
    with open(os.environ["SCHEDULE_USER_YML"], "w") as fh:
        fh.write("jobs: {}\nevents: {}\nbindings: []\n")

    def sub_of(name):
        d = hub_schedule._schedule_collect()
        return next((j.get("subscribe") for j in d.get("jobs") or [] if j.get("name") == name), "없음")

    def call(action, sub):
        a, e = f(action, {"subscribe": sub})
        return hub_schedule._schedule_user_cmd([action, "--name", "t704", "--run", "true"] + a)

    ok, msg = call("job-add", {"fail": {"n": 1, "to": ["mq-alert", "discord"]}})
    s1 = sub_of("t704")
    check("job-add 선언 → status 에 declared·fail n=1", ok and s1["declared"] and s1["events"]["fail"]["n"] == 1
          and s1["events"]["fail"]["to"] == ["mq-alert", "discord"], (ok, msg, s1))
    ok, msg = hub_schedule._schedule_user_cmd(["job-edit", "--name", "t704", "--desc", "x"])
    check("subscribe 없는 job-edit 은 선언을 보존", ok and sub_of("t704")["declared"], (ok, msg))
    ok, msg = call("job-edit", "none")
    check("job-edit none → 무통지", ok and sub_of("t704")["none"], (ok, msg))
    ok, msg = call("job-edit", "")
    check("job-edit \"\" → 미선언(지움)", ok and sub_of("t704")["declared"] is False, (ok, msg))
    ok, msg = call("job-edit", {"fail": ["nope"]})
    check("모르는 채널 → prj3 가 거부하고 사유를 준다", not ok and "채널" in msg, (ok, msg))
    check("거부 뒤 선언은 그대로(원복)", sub_of("t704")["declared"] is False)
else:
    print("  (schedule.sh 없음 — 건너뜀)")

shutil.rmtree(_TMP, ignore_errors=True)
print("\n결과: %s" % ("전건 통과" if not FAIL else "실패 %d — %s" % (len(FAIL), ", ".join(FAIL))))
sys.exit(1 if FAIL else 0)
