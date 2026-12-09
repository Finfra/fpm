#!/usr/bin/env python3
# test_fbot_map_retention_issue749.py — fbot-map 결정 카드·받은 일 표시 보정 (prj1#Issue749)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 왜: 나래 카드의 «사람 결정대기» 가 mq message 600자 전문을 줄줄이 늘어놓고(title 이 있어도 전문), 레거시 anchor 항목은
#   «✓ 완료» 버튼이 결정처럼 보여 문서로 가서 풀게 했다. «받은 일» 은 open 요청 전부(46건 = accepted 44 + 미응답 2)라
#   «인박스»(미응답) 숫자와 어긋났다(2026-11-11 실측, prj3#Issue1341·1342 는 데이터 쪽).
# 픽스처 전용 — queue/·요청 원장 실데이터 무접촉(메모리 dict·인메모리 sqlite 만).
#
# 실행: python3 plugins/fpm-core/services/hub/test_fbot_map_retention_issue749.py
import json
import os
import shutil
import sqlite3
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import server  # noqa: E402
import hub_page_fbot  # noqa: E402

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ok   {name}")
    else:
        FAIL += 1; print(f"  FAIL {name} {extra}")


DAY = 86400
NOW = 100 * DAY
ACC = json.dumps({"status": "accepted", "body": "수령", "by": "narae", "at": 300})
FULL = {"nodes": [{"bot_id": "narae", "title": "나래(총괄핀봇)", "role": "chief", "state": "working", "core": True}], "edges": []}


def _mq(mid, message, **kw):
    it = {"id": mid, "message": message, "source": "narae@x", "status": "due", "anchor": ""}
    it.update(kw)
    return it


def t_server_title():
    print("[① 서버 — 결정 카드 행에 title 이 실린다(없으면 message 첫 줄, [컨펌]·[H:..] 꼬리표 제외)]")
    long = "[컨펌] [H:배포] 출고 승인 요청\n" + ("본문 " * 200)
    items = [_mq("m-t", long, title="명시 제목", anchor="prj1#Req11"),
             _mq("m-n", long),
             _mq("m-e", "[컨펌] 한 줄뿐")]
    d = server._fbot_board_payload(FULL, {}, mq_items=items, now=NOW)
    rows = {r["id"]: r for r in d["bots"]["narae"]["decisions"]}
    check("title 필드가 있으면 그대로", rows["m-t"].get("title") == "명시 제목", rows["m-t"].get("title"))
    check("title 이 없으면 첫 줄 — 꼬리표 제거", rows["m-n"].get("title") == "출고 승인 요청", rows["m-n"].get("title"))
    check("한 줄 메시지도 제목이 비지 않는다", rows["m-e"].get("title") == "한 줄뿐", rows["m-e"].get("title"))
    check("본문(message)은 600자 상한 유지", len(rows["m-n"]["message"]) <= 600)


def _req(rid, result, ts, owner="narae", extra=None):
    pl = {"from": "sess-a", "body": rid}
    pl.update(extra or {})
    return {"id": rid, "kind": "fbot_request", "status": "open", "owner": owner,
            "payload": json.dumps(pl), "result": result, "created_at": ts}


def t_server_received():
    print("[② 서버 — «받은 일» = 인박스 술어(미응답) ∪ 최근 14일 안 수락분]")
    xs = [_req("r-old-acc", ACC, NOW - 30 * DAY),          # 오래된 수락분 — 빠진다
          _req("r-new-acc", ACC, NOW - 2 * DAY),           # 최근 수락분 — 남는다
          _req("r-old-un", None, NOW - 30 * DAY),          # 오래된 미응답 — 인박스에 있으므로 남는다
          _req("r-new-un", None, NOW - 1 * DAY),
          _req("r-q", None, NOW - 1 * DAY, extra={"kind": "question"})]   # 질문은 인박스 아님
    d = server._fbot_board_payload(FULL, {}, extra_jobs=xs, now=NOW)
    rec = set(d["bots"]["narae"]["work"]["received"])
    check("오래된 수락분은 받은 일에서 빠진다", "r-old-acc" not in rec, rec)
    check("최근 수락분은 남는다", "r-new-acc" in rec, rec)
    check("오래된 미응답도 남는다(인박스와 같은 술어)", "r-old-un" in rec and "r-new-un" in rec, rec)

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE job (id TEXT, kind TEXT, status TEXT, owner TEXT, payload TEXT, result TEXT, created_at INT)")
    con.executemany("INSERT INTO job VALUES (?,?,?,?,?,?,?)",
                    [(r["id"], r["kind"], r["status"], r["owner"], r["payload"], r["result"], r["created_at"]) for r in xs])
    inbox_ids = {i["id"] for i in server._fbot_inbox_counts(con)["items"]}
    check("인박스 행(미응답·비질문) ⊆ 받은 일 — 숫자가 어긋나지 않는다", inbox_ids <= rec, (inbox_ids, rec))


def _fn(src, name):
    i = src.index("function %s(" % name)
    j = src.index("{", i)
    depth, k = 0, j
    while True:
        c = src[k]
        depth += c == "{"
        depth -= c == "}"
        k += 1
        if depth == 0:
            break
    return src[i:k]


def t_ui():
    print("[③ 화면 — 제목 우선·접기·상한·«종결만» 라벨]")
    fj = hub_page_fbot._FBOT_BOARD_JS
    node = shutil.which("node")
    if not node:
        print("  skip node 없음"); return
    try:
        esc_line = [ln for ln in fj.splitlines() if ln.strip().startswith("const esc = ")][0]
        a = fj.index("const mqDocUrl=")
        b = fj.index("function decideHtml(")
        head = fj[a:b]
        fns = _fn(fj, "decideHtml")
    except (ValueError, IndexError) as ex:
        check("decideHtml 등 화면 요소 존재", False, ex); return
    js = "const state={data:{summary:{}}};\n" + esc_line + "\n" + head + "\n" + fns + r"""
const long="[컨펌] [H:배포] 본문 첫 줄\n"+"가".repeat(500);
const req={id:"m1",title:"결정 제목",body:long,message:long,anchor:"prj1#Req11",status:"due",options:[]};
const leg={id:"m2",title:"본문 첫 줄",body:"가".repeat(500),message:long,anchor:"fbotreq-abc",status:"due",options:[]};
const non={id:"m3",title:"앵커 없음",body:"",message:"[컨펌] 앵커 없음",anchor:"",status:"due",options:[]};
const H=x=>decideHtml({decisions:[x],waits:[]});
console.log(JSON.stringify({req:H(req),leg:H(leg),non:H(non)}));
"""
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        check("화면 VM 실행", False, r.stderr[:500]); return
    o = json.loads(r.stdout.strip().splitlines()[-1])
    req, leg, non = o["req"], o["leg"], o["non"]
    check("제목이 먼저 — fb-dtitle 에 title", 'class="fb-dtitle"' in req and "결정 제목" in req.split("<details")[0], req[:200])
    check("본문은 기본 접힘(<details> open 없음)", "<details" in req and "<details open" not in req)
    shown = req.split('<details class="fb-more"')[0]
    check("표시 상한 — 더보기 앞 본문 가 200자 이하", shown.count("가") <= 200, shown.count("가"))
    check("상한 넘으면 «더보기» 로 나머지 보존(300자 전부 있다)", "더보기" in req and req.count("가") == 500 and 'class="fb-more"' in req, req.count("가"))
    check("Req anchor 는 결정 버튼(fb-decx) · «종결만» 없음", "fb-decx" in req and "종결만" not in req)
    check("레거시 anchor(fbotreq-) 는 결정 버튼 없이 «종결만» 라벨", "fb-decx" not in leg and leg.count("종결만") >= 2, leg[-500:])
    check("anchor 없음도 «종결만»", "fb-decx" not in non and "종결만" in non)
    check("한 줄 메시지는 본문 접기 없이 제목만", "<details" not in non.split("fb-dacts")[0] and "앵커 없음" in non, non[:240])


def main():
    t_server_title()
    t_server_received()
    t_ui()
    print(f"\n{PASS}/{PASS + FAIL}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
