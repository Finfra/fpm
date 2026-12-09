#!/usr/bin/env python3
"""prj1(___pm) 세션이 상시 로드하는 prj1 몫 컨텍스트 바이트를 센다 (Issue773).

대상:
  * CLAUDE.md
  * .claude/rules/*.md
  * 로컬 SCAR 목록 — .claude/commands/*.md · .claude/skills/*/SKILL.md 의
    «이름 + description». frontmatter 에 `disable-model-invocation: true` 인 것은
    모델에게 노출되지 않으므로 뺀다.

출력: 사람이 읽는 표(기본) 또는 --json. 읽기 전용 — 파일을 바꾸지 않는다.
토큰은 바이트/3.3 근사다(전후 비교용, 절대값 아님).
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BYTES_PER_TOKEN = 3.3
EMPHASIS = re.compile(r"\*\*[^*\n]+\*\*")  # 마크다운 굵게 표지
PRESSURE = re.compile(r"\b(IMPORTANT|NEVER|ALWAYS)\b|!!!")


def _frontmatter(text):
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    return m.group(1) if m else ""


def _field(fm, key):
    m = re.search(rf"^{key}:\s*(.*)$", fm, re.M)
    if not m:
        return ""
    return m.group(1).strip().strip('"').strip("'")


def measure(root=ROOT):
    out = {"files": {}, "scar_listing": {"exposed": [], "hidden": [], "bytes": 0}}
    for rel in ["CLAUDE.md"] + sorted(
        os.path.relpath(p, root) for p in glob.glob(os.path.join(root, ".claude/rules/*.md"))
    ):
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        t = open(p, encoding="utf-8").read()
        out["files"][rel] = {
            "bytes": len(t.encode("utf-8")),
            "lines": t.count("\n"),
            "emphasis": len(EMPHASIS.findall(t)),
            "pressure": len(PRESSURE.findall(t)),
        }
    scar = out["scar_listing"]
    cands = sorted(glob.glob(os.path.join(root, ".claude/commands/*.md"))) + sorted(
        glob.glob(os.path.join(root, ".claude/skills/*/SKILL.md"))
    )
    for p in cands:
        t = open(p, encoding="utf-8").read()
        fm = _frontmatter(t)
        name = _field(fm, "name") or (
            os.path.basename(os.path.dirname(p)) if p.endswith("SKILL.md") else os.path.basename(p)[:-3]
        )
        desc = _field(fm, "description")
        if _field(fm, "disable-model-invocation").lower() == "true":
            scar["hidden"].append(name)
            continue
        scar["exposed"].append(name)
        scar["bytes"] += len((name + ": " + desc).encode("utf-8"))
    total = sum(v["bytes"] for v in out["files"].values()) + scar["bytes"]
    out["total_bytes"] = total
    out["approx_tokens"] = round(total / BYTES_PER_TOKEN)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--root", default=ROOT)
    a = ap.parse_args(argv)
    r = measure(a.root)
    if a.json:
        json.dump(r, sys.stdout, ensure_ascii=False, indent=2)
        print()
        return 0
    for rel, v in r["files"].items():
        print(f"{rel:34s} {v['bytes']:6d} B  lines={v['lines']:4d}  bold={v['emphasis']:3d}  pressure={v['pressure']}")
    s = r["scar_listing"]
    print(f"{'local SCAR listing (exposed)':34s} {s['bytes']:6d} B  exposed={len(s['exposed'])} hidden={len(s['hidden'])}")
    print(f"{'TOTAL':34s} {r['total_bytes']:6d} B  ≈{r['approx_tokens']} tokens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
