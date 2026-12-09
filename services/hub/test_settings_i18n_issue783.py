#!/usr/bin/env python3
# Issue783 B2 — 설정 모달의 모든 키가 두 언어 카탈로그에 설명(settings.field.*)을 갖고, ko 에 라벨(settings.label.*)을 갖는다.
#   실측(2026-12-07 ego-browser): ko 뷰에 `simple_browser_focus` 가 원본 키로 노출 · en 뷰에서 5개 키 도움말이 한국어
#   (schema 내장 comment fallback — Issue210 과 같은 부류). 카탈로그 누락은 화면을 열어야만 보여 회귀 테스트로 고정한다.
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import settings  # noqa: E402

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {extra}")


for label, base in (("bundle", os.path.join(HERE, "..", "..", "data", "locales")),
                    ("repo", os.path.join(HERE, "..", "..", "..", "..", "data", "locales"))):
    for lg in ("ko", "en"):
        p = os.path.normpath(os.path.join(base, lg + ".json"))
        if not os.path.isfile(p):
            print(f"  skip {label}/{lg}.json 없음")
            continue
        d = json.load(open(p, encoding="utf-8"))
        miss = [s["key"] for s in settings.HUB_SETTING_SCHEMA if "settings.field." + s["key"] not in d]
        check(f"{label}/{lg}: 설정 키 전부 settings.field.* 보유", not miss, str(miss))
        if lg == "ko":
            miss_l = [s["key"] for s in settings.HUB_SETTING_SCHEMA if "settings.label." + s["key"] not in d]
            check(f"{label}/ko: 설정 키 전부 settings.label.* 보유(원본 키 노출 없음)", not miss_l, str(miss_l))
        if lg == "en":
            import re
            ko_in_en = [k for k, v in d.items() if k.startswith("settings.") and re.search(r"[가-힣]", v)]
            check(f"{label}/en: settings.* 값에 한글 없음", not ko_in_en, str(ko_in_en))

print(f"\nPASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
