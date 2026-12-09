#!/usr/bin/env python3
# Issue783 B3 — 대시보드(hub_page_dash.py)의 UI 문구(툴팁·title·placeholder·aria-label·toast)에 한국어 리터럴을 두지 않는다.
#   실측(2026-12-07 ego-browser, language: en): 세션 출처 배지·모델·기동자·이슈 배지 툴팁, 헤더 Aoa-mq·fBot 링크 title,
#   뷰어 URL 없음 토스트가 한국어로 샜다. 문구는 카탈로그(t() · {T:key})를 거친다 — 주석·fallback 인자는 대상 아님.
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "hub_page_dash.py"), encoding="utf-8").read()

PAT = re.compile(r"""(?:data-tip|data-title|title|placeholder|aria-label)=\\?"[^"$]*[가-힣]"""
                 r"""|\btip:\s*'[^']*[가-힣]"""
                 r"""|\btoast\(\s*'[^']*[가-힣]""")
hits = []
for i, ln in enumerate(SRC.splitlines(), 1):
    code = ln.split("//", 1)[0] if "//" in ln and not re.search(r"https?://", ln.split("//", 1)[0] + "//") else ln
    if code.lstrip().startswith(("#", "//")):
        continue
    if PAT.search(code):
        hits.append(f"{i}: {ln.strip()[:120]}")

for h in hits:
    print("  FAIL", h)
print(f"\nPASS={0 if hits else 1} FAIL={len(hits)}")
sys.exit(1 if hits else 0)
