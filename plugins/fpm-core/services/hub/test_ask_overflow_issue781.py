#!/usr/bin/env python3
# test_ask_overflow_issue781.py — Issue781 회귀 테스트
#
# ⚠️ 글로벌 SCAR 아님 (___pm 프로젝트 소유). `..ask` 모달의 **가로 넘침**을 검증한다.
#   증상: 카드에 답을 길게 쓰면(보기 선택 + 자유입력) legend 의 답 요약(`.fpm-q-pick`,
#   줄바꿈 금지)이 길어지고, fieldset 기본값 `min-inline-size:min-content` 가 그 길이만큼
#   카드를 넓혀 모달 오른쪽 밖으로 밀어낸다 — 질문·보기·입력칸 오른쪽이 잘린다.
#
# 2단 구성:
#   1. 계약 검사 — CSS 에 넘침 차단 선언이 살아 있는가. 항상 실행
#   2. 배치 검사 — headless Chrome 으로 실제 배치를 재서 폭을 단언한다(jsdom 은 배치를 계산하지
#      않는다). Chrome 이 없으면 **skip 을 명시**하고 넘어간다(거짓 통과 금지 — Issue435 교훈).
#
# 실행: python3 services/hub/test_ask_overflow_issue781.py
"""`..ask` 모달 가로 넘침(Issue781) 계약 + 실배치 테스트."""
import html as html_mod
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ask  # noqa: E402
import server  # noqa: E402

PASS = 0
FAIL = 0
SKIP = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


def skip(name, why):
    global SKIP
    SKIP += 1
    print(f"  skip {name} — {why}")


def decls(css, selector):
    """`selector{...}` 블록들의 선언을 합쳐 dict 로 낸다(주석 제거 후 정확 일치)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = {}
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if selector in [s.strip() for s in sel.split(",")]:
            for d in body.split(";"):
                if ":" in d:
                    k, v = d.split(":", 1)
                    out[k.strip()] = v.strip()
    return out


# ── 1. 계약 ──────────────────────────────────────────────────────────────
print("[계약]")
FS = decls(server.ASK_MODAL_CSS, ".fpm-ask-body fieldset")
check("fieldset 이 내용 최소폭으로 늘지 않음(min-width:0)",
      FS.get("min-width") == "0" or FS.get("min-inline-size") == "0")
PICK = decls(server.ASK_MODAL_CSS, ".fpm-q-pick")
check("답 요약은 한 줄 말줄임 유지",
      PICK.get("white-space") == "nowrap" and PICK.get("text-overflow") == "ellipsis")

# ── 2. 실배치 (headless Chrome) ──────────────────────────────────────────
print("\n[배치]")

LONG_ANSWER = ("첫날 http://host.tailnet.ts.net:9877/p/BigdataItcen202612/h/1/1#/14 페이지에서 "
               "vscode설치 및 클로드 설정 및 putty접근 테스트 진행 예정")
LONG_TITLE = "실습 노트를 서버에 그대로 두고 교육생이 직접 열어 읽게 할지 아니면 변환해서 따로 나눠 줄지 정한다"


def card(n, title, label, desc, textarea=False):
    h = (f'<fieldset class="q-card" data-question="q{n}"><legend>{n}. {title}</legend>'
         '<p>제안한 목차(안내서 6편 · 실습 노트 7파일 27실습 · 발표자 노트 갱신)로 task 작성과 '
         '이슈 등록을 진행할지 정한다.</p>'
         f'<label><input type="radio" name="q{n}" value="a"> {label}<br><small>{desc}</small></label>'
         f'<label><input type="radio" name="q{n}" value="__other__"> 기타 (직접 입력)</label>'
         '<input type="text" class="q-other" placeholder="직접 입력">')
    if textarea:
        h += '<textarea class="q-textarea" placeholder="보충"></textarea>'
    return h + "</fieldset>"


FORM = "".join([
    card(1, "독자", "교육생", "교육생이 직접 읽는다"),
    card(2, LONG_TITLE, "md 그대로 (서버에 둠)", "변환 없이 서버 아래에 두고 읽는다"),
    card(3, "배포 형식", "md 그대로 (서버에 둠)", "변환 없이 서버 ~/scenario 아래에 두고 VS Code 로 읽는다"),
    card(4, "진행", "이 목차로 진행 (Recommended)",
         "plan 의 열린 질문에 결론을 적고 task 작성 → 이슈 등록 → 1순위부터 구현을 시작한다", textarea=True),
]) + '<button type="button">전송</button>'

# 재는 순서: 초기 → 2·4번에 보기 선택(4번은 다시 펼침) → 4번 자유입력에 긴 답.
PROBE = """<script>
window.addEventListener('load',function(){
 var m=document.getElementById('fpm-ask-modal'),b=m.querySelector('.fpm-ask-body');
 var fs=m.querySelectorAll('fieldset');
 function fire(el,t){el.dispatchEvent(new Event(t,{bubbles:true}));}
 function w(el){return Math.round(el.getBoundingClientRect().width);}
 function h(el){return Math.round(el.getBoundingClientRect().height);}
 function snap(){return {body:b.clientWidth,scroll:b.scrollWidth,
   cards:[].map.call(fs,w),
   legendH:[].map.call(fs,function(f){return h(f.querySelector('legend'));}),
   pickW:[].map.call(fs,function(f){return w(f.querySelector('.fpm-q-pick'));})};}
 var out={init:snap()};
 [1,3].forEach(function(i){var r=fs[i].querySelector('input[type=radio]');r.checked=true;fire(r,'change');});
 fs[3].classList.remove('fpm-q-done');
 var ta=fs[3].querySelector('textarea');ta.value=__ANSWER__;fire(ta,'input');
 out.filled=snap();
 var p=document.createElement('pre');p.id='probe';p.textContent=JSON.stringify(out);
 document.body.appendChild(p);
});
</script>""".replace("__ANSWER__", json.dumps(LONG_ANSWER))


def find_chrome():
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if os.path.exists(mac):
        return mac
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return None


def measure(chrome, page_html, size):
    """페이지를 headless Chrome 으로 열어 PROBE 가 남긴 실측값을 읽는다. 못 읽으면 None."""
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page_html)
        try:
            dom = subprocess.run(
                [chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
                 f"--user-data-dir={os.path.join(td, 'profile')}",
                 f"--window-size={size}", "--virtual-time-budget=3000",
                 "--dump-dom", "file://" + path],
                capture_output=True, text=True, timeout=90).stdout
        except (OSError, subprocess.SubprocessError):
            return None
    m = re.search(r'<pre id="probe">(.*?)</pre>', dom, re.S)
    return json.loads(html_mod.unescape(m.group(1))) if m else None


def assert_layout(tag, got):
    init, filled = got["init"], got["filled"]
    check(f"{tag}: 초기에는 가로 넘침 없음", init["scroll"] <= init["body"])
    check(f"{tag}: 긴 답 뒤에도 가로 넘침 없음(scrollWidth ≤ clientWidth)",
          filled["scroll"] <= filled["body"])
    check(f"{tag}: 긴 답 뒤에도 카드 폭이 그대로",
          filled["cards"] == init["cards"])
    # 답 요약이 제목 자리를 빼앗아 «4. 진/행» 처럼 제목이 꺾이면 안 된다.
    check(f"{tag}: 짧은 제목은 요약이 길어져도 한 줄 유지",
          filled["legendH"][3] == init["legendH"][3])
    # 제목이 줄을 다 차지해도 접힌 카드에서 고른 답은 보여야 한다(Issue455 요지).
    check(f"{tag}: 긴 제목 카드도 답 요약이 보임", filled["pickW"][1] > 40)


CHROME = find_chrome()
if not CHROME:
    skip("실배치 폭 검사", "headless Chrome 없음")
else:
    snippet = server._ask_modal_snippet({"title": "t", "form_html": FORM}).decode()
    modal_page = ('<!doctype html><html><head><meta charset="utf-8"></head><body><h1>맥락 문서</h1>'
                  + snippet + PROBE + "</body></html>")
    got = measure(CHROME, modal_page, "720,1100")
    if got is None:
        skip("a 문서 위 모달", "Chrome 실행·실측 회수 실패")
    else:
        assert_layout("모달", got)

    # 대시보드 iframe 폼(/ask-form)은 같은 조각을 정적 상자로 쓴다 — 좁은 창에서 같은 성질.
    form_page = ask._ask_form_page({"id": "0" * 16, "title": "t", "form_html": FORM}).decode()
    form_page = form_page.replace("</body></html>", PROBE + "</body></html>")
    got = measure(CHROME, form_page, "520,1100")
    if got is None:
        skip("iframe 폼 페이지", "Chrome 실행·실측 회수 실패")
    else:
        assert_layout("iframe 폼", got)

print(f"\nPASS {PASS} · FAIL {FAIL} · SKIP {SKIP}")
sys.exit(1 if FAIL else 0)
