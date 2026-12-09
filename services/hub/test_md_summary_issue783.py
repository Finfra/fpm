#!/usr/bin/env python3
# Issue783 B1 — hub 문서 카드 요약(md)이 링크 URL 을 본문에 이어 붙이고 단어 안 `_` 를 지운다.
#   실측: `* [mg-layers_task.md](vscode://file/…/_doc_work/plan/mg-layers_task.md) 전면 갱신`
#        → `mg-layerstask.mdvscode://file$HOME/git/cg/docwork/plan/mg-layerstask.md 전면 갱신`
#   기대: 링크는 표시 텍스트만, 이미지는 alt 만, 강조·코드 표지만 벗기고 식별자 안 `_` 는 보존, 목록 표지 제거.
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import server  # noqa: E402

PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


def summ(body: str) -> str:
    fd, p = tempfile.mkstemp(suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("---\ntitle: t\nsid: abc\n---\n\n# 헤딩\n\n" + body)
    try:
        return server.Handler._extract_html_summary(p)
    finally:
        os.unlink(p)


s = summ("* [mg-layers_task.md](vscode://file/Users/u/_git/___cg/_doc_work/plan/mg-layers_task.md) 전면 갱신 — 체크박스 67(완료 3)\n")
check("링크는 표시 텍스트만 — URL 이 본문에 붙지 않음", "vscode://" not in s and "_doc_work/plan" not in s)
check("식별자 안 밑줄 보존(mg-layers_task.md)", "mg-layers_task.md" in s)
check("목록 표지 제거 — 요약이 '*'·공백으로 시작하지 않음", s and not s.startswith(("*", " ", "-")))
check("괄호 안 일반 문장은 보존 — (완료 3)", "(완료 3)" in s)

s = summ("**굵게** 와 _기울임_ 과 `code_name` 그리고 ![그림](a.png) 끝\n")
check("강조 표지 제거", "**" not in s and "굵게" in s and "기울임" in s and "_기울임_" not in s)
check("인라인 코드는 내용 보존(밑줄 포함)", "code_name" in s and "`" not in s)
check("이미지는 alt 만", "그림" in s and "a.png" not in s and "!" not in s)

s = summ("1. 첫 항목 [링크](http://x/y_z)\n2. 둘째\n")
check("번호 목록 표지 제거", s.startswith("첫 항목"))
check("http 링크 URL 제거", "http://" not in s and "링크" in s)

print(f"\nPASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
