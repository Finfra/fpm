#!/usr/bin/env python3
# test_prj_send_issue658.py — Issue658 회귀 테스트 (hub 프로젝트 행 «요청 보내기» → 그 prj 팀장 인박스)
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유).
# 왜: 봇 카드 «요청 보내기»(prj3#Issue576)는 봇을 알아야 쓸 수 있다. 사람이 아는 것은 «prj 번호» 라
#   터미널로 돌아가 `fpm-do <N>` 을 쳤다. Project List 행에서 그 prj 의 **팀장 봇 인박스**로 보내게 한다(A1).
#   지키는 것:
#     ① prj → 팀장 해소는 prj3 `fbot-org.py` 의 `lead_info`(= `lead --prj` CLI 본체) 단일 지점 — 새로 판정하지 않는다
#     ② 전송은 기존 `POST /fbot-inbox-send` 그대로 — 새 쓰기 엔드포인트 없음(조회 `GET /fbot-prj-lead` 만 추가)
#     ③ 팀장 공석·`route≠inbox`·해소기 부재면 **비활성 + 사유 표시**까지만(채용 요청 자동 생성 없음)
#        — 공석은 «정상 대기» 가 아니라 **불변식 위반**(등록 prj 전부 팀장, prj3#Issue1167)이라 응답에 `vacant` 를 싣고
#        사유·화면 문구가 그렇게 말한다(Issue664 ③)
#     ④ 봇 카드의 기존 «요청은 팀장에게» 안내는 그대로(test_fbot_card_actions_issue572 가 지킨다)
#
# 실행: python3 plugins/fpm-core/services/hub/test_prj_send_issue658.py
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ok   {name}")
    else:
        FAIL += 1; print(f"  FAIL {name}")


def _grab_js(src, name):
    i = src.index("function " + name + "(")
    j = src.index("{", src.index(")", i))
    depth = 0
    for k in range(j, len(src)):
        if src[k] == "{":
            depth += 1
        elif src[k] == "}":
            depth -= 1
            if depth == 0:
                return src[i:k + 1]
    raise AssertionError(f"함수 끝 미발견: {name}")


class _Mod:
    """prj3 해소기 대역 — lead_info 호출을 기록한다."""
    calls = []
    table = {}

    @staticmethod
    def try_prj(raw):
        s = str(raw).strip().lower()
        return int(s) if s.isdigit() else (s if re.fullmatch(r"\d+[a-z][a-z0-9]*", s) else None)

    @classmethod
    def lead_info(cls, prj, con=None):
        cls.calls.append(prj)
        return dict(cls.table.get(prj, {"prj": prj, "lead": None, "route": "request",
                                        "deliver": f"팀장 없음 — prj{prj} `Request.md` 접수"}))


def main():
    src = "".join(open(_p, encoding="utf-8").read() for _p in [server.__file__] + sorted(__import__("glob").glob(os.path.join(os.path.dirname(server.__file__), "hub_page_*.py"))))

    print("[A] prj → 팀장 해소 — prj3 lead_info 단일 지점")
    fn = getattr(server, "_fbot_prj_lead", None)
    check("_fbot_prj_lead 존재", callable(fn))
    if callable(fn):
        orig = server._org_mod
        _Mod.table = {
            1: {"prj": 1, "lead": "fbot-lead-pm", "route": "inbox", "title": "pm 팀장핀봇", "state": "checkout"},
            7: {"prj": 7, "lead": "fbot-lead-cg", "route": "mq", "title": "cg 팀장핀봇"},
        }
        server._org_mod = lambda: _Mod
        try:
            _Mod.calls = []
            r = fn("1")
            check("lead_info 를 부른다(해소 로직 복제 없음)", _Mod.calls == [1])
            check("정상 팀장 → sendable True · lead·title 실림",
                  r.get("sendable") is True and r.get("lead") == "fbot-lead-pm" and r.get("title") == "pm 팀장핀봇")
            r = fn(5)
            check("팀장 공석 → sendable False + 사유", r.get("sendable") is False and "공석" in (r.get("reason") or ""))
            check("팀장 공석 → vacant True (불변식 위반 표시용)", r.get("vacant") is True)
            check("공석 사유가 불변식 위반이라 말하고 충원 명령을 안내(Issue664 ③)",
                  "불변식" in (r.get("reason") or "") and "staff-local" in (r.get("reason") or ""))
            check("정상 팀장 → vacant False", fn("1").get("vacant") is False)
            check("route≠inbox 는 공석이 아니다 → vacant False", fn(7).get("vacant") is False)
            r = fn(7)
            check("route≠inbox → sendable False + 사유(route 명시)",
                  r.get("sendable") is False and "mq" in (r.get("reason") or ""))
            _Mod.calls = []
            r = fn("x;rm")
            check("형식 밖 prj → sendable False, 해소기 미호출", r.get("sendable") is False and _Mod.calls == [])
            server._org_mod = lambda: None
            r = fn(1)
            check("해소기 부재 → sendable False + 사유", r.get("sendable") is False and bool(r.get("reason")))

            class _Boom(_Mod):
                @classmethod
                def lead_info(cls, prj, con=None):
                    raise RuntimeError("db locked")
            server._org_mod = lambda: _Boom
            r = fn(1)
            check("해소 예외 → sendable False + 사유(침묵 금지)",
                  r.get("sendable") is False and "db locked" in (r.get("reason") or ""))
        finally:
            server._org_mod = orig

    print("\n[B] 엔드포인트 — 조회만 추가, 전송은 기존 /fbot-inbox-send")
    check("GET /fbot-prj-lead 라우트", 'parsed.path == "/fbot-prj-lead"' in src)
    h = src[src.index("def _handle_fbot_prj_lead"):] if "def _handle_fbot_prj_lead" in src else ""
    h = h[:h.index("\n    def ", 10)] if h else ""
    check("조회 핸들러는 IP 게이트를 탄다", "_ip_allowed(" in h)
    check("조회 핸들러는 _fbot_prj_lead 만 부른다(쓰기 없음)", "_fbot_prj_lead(" in h and "subprocess" not in h)

    print("\n[C] Project List — 행에 prj id · 선택 시 팀장 해소 · 전송은 /fbot-inbox-send")
    check("행 tr 에 data-prj", 'data-prj="${escapeHtml(p.id)}"' in src)
    check("모달에 요청 보내기 영역", 'id="pl-send"' in src and 'id="pl-send-msg"' in src and 'id="pl-send-btn"' in src)
    check("선택 시 /fbot-prj-lead 조회", "fetch('/fbot-prj-lead?prj='" in src)
    send = src[src.index("async function plSendRequest("):] if "async function plSendRequest(" in src else ""
    send = send[:send.index("\n}\n") + 2] if send else ""
    check("전송 = POST /fbot-inbox-send (to·body·prj)",
          "'/fbot-inbox-send'" in send and "to:" in send and "body:" in send and "prj:" in send)
    check("새 쓰기 엔드포인트 없음(fbot-prj-send 류)", "/fbot-prj-send" not in src)

    print("\n[D] 화면 판정 JS — plLeadView (node 실행)")
    node = shutil.which("node")
    if not node:
        check("node 있음", False)
    else:
        try:
            js = _grab_js(src, "plLeadView")
        except (ValueError, AssertionError) as e:
            js = ""
            check(f"plLeadView 존재 ({e})", False)
        if js:
            prog = ("const t=(k,v)=>k+(v?JSON.stringify(v):'');\n" + js + "\n" +
                    "const out={ok:plLeadView({sendable:true,lead:'fbot-lead-pm',title:'pm 팀장핀봇',prj:1}),"
                    "vac:plLeadView({sendable:false,lead:null,vacant:true,reason:'팀장 공석',prj:5}),"
                    "nov:plLeadView({sendable:false,lead:'fbot-lead-cg',vacant:false,reason:'route=mq',prj:7}),"
                    "err:plLeadView(null)};console.log(JSON.stringify(out));")
            r = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=20)
            try:
                o = json.loads(r.stdout)
            except ValueError:
                o = {}
                check(f"node 실행 ({r.stderr.strip()[:200]})", False)
            if o:
                check("정상 → 활성 · 수신 팀장 표시", o["ok"]["enabled"] is True and "pm 팀장핀봇" in o["ok"]["label"])
                check("공석 → 비활성 · 사유 표시", o["vac"]["enabled"] is False and "팀장 공석" in o["vac"]["label"])
                check("공석 → 불변식 위반 키(projectList.sendVacant)로 표시(Issue664 ③)",
                      o["vac"]["label"].startswith("projectList.sendVacant"))
                check("비공석 사유(route≠inbox)는 기존 sendNoLead 키 유지",
                      o["nov"]["label"].startswith("projectList.sendNoLead"))
                check("응답 없음 → 비활성", o["err"]["enabled"] is False)

    print("\n[E] i18n — 새 키 en·ko 동시")
    # realpath — services/hub 심링크 경유(release-check)에서도 번들 locales 를 본다(Issue659 선례)
    loc = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "data", "locales")
    en = json.load(open(os.path.join(loc, "en.json"), encoding="utf-8"))
    ko = json.load(open(os.path.join(loc, "ko.json"), encoding="utf-8"))
    keys = sorted(k for k in en if k.startswith("projectList.send"))
    check("projectList.send* 키 존재", len(keys) >= 3)
    check("en·ko 키 집합 일치", keys == sorted(k for k in ko if k.startswith("projectList.send")))
    check("projectList.sendVacant 키 en·ko 존재(Issue664 ③)", "projectList.sendVacant" in en and "projectList.sendVacant" in ko)
    check("sendVacant 문구가 불변식 위반을 말한다(ko)", "불변식" in ko.get("projectList.sendVacant", ""))
    # prj1 원본 locales 도 번들과 같아야 한다(번들은 원본의 동기 사본 — 직접 편집 금지)
    top = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))), "data", "locales")
    if os.path.isdir(top):
        tko = json.load(open(os.path.join(top, "ko.json"), encoding="utf-8"))
        ten = json.load(open(os.path.join(top, "en.json"), encoding="utf-8"))
        check("원본 data/locales 와 번들 sendVacant 일치", tko.get("projectList.sendVacant") == ko.get("projectList.sendVacant")
              and ten.get("projectList.sendVacant") == en.get("projectList.sendVacant"))

    print(f"\n── PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
