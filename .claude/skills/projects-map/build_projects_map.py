#!/usr/bin/env python3
"""Projects.md → Projects_map.htm 생성기.

설계 SSOT: _doc_arch/projects-map-design.md
표(### 📋 프로젝트) = 속성(id·경로·이모지·색) SSOT.
트리(# Project Map) = 계층(소속) SSOT.

Issue294: 표현을 mermaid flowchart 로 전환. mmdc 프리렌더는 쓰지 않는다 —
정적 SVG 는 `click ... href` 를 앵커로 만들지 않아(실측: `class="clickable"` 만 부여)
링크가 죽는다. hub 가 주입하는 canonical UMD 런타임으로 브라우저에서 렌더해야 `<a>` 가 생긴다.
그 런타임은 `securityLevel: strict` 이라 `vscode://` 같은 커스텀 스킴은 sanitize 되므로,
노드 링크는 상대경로 http 브리지(`/open-prj?id=N`)를 쓴다(`/ob` 브리지와 같은 해법).
mermaid 런타임 <script> 는 여기서 저작하지 않는다 — hub `_normalize_mermaid_runtime` 이 주입한다.

외부 의존 없음(표준 라이브러리만).
"""

import argparse
import datetime
import html
import json
import os
import hashlib
import re
import sys
import urllib.parse
from pathlib import Path

MISC_LABEL = "미할당"
# Issue574: `# Project Map` 안 `### 숨김` 절 = **일부러 그리지 않는** 프로젝트. 맵이 아니다 — 그래프에서
#   빼되 완전성 계산에는 «배치됨»으로 넣어 `미할당`(아직 목적 없음)과 섞이지 않게 한다.
HIDDEN_LABEL = "숨김"
# Issue577: Main Map 은 목적의 뿌리라 박스로 감싸지 않는다 — Issue583 부터 맨 위 머리 다이어그램 · 간격 압축 지시문
MAIN_MAP = "Main Map"
FLOW_INIT = '%%{init: {"flowchart": {"nodeSpacing": 22, "rankSpacing": 38, "padding": 6}}}%%'

# Issue294: 계층 소스 섹션 헤딩. 현행은 `# Project Map` 이며, 완전 일치 하드코딩이
#   헤딩 rename 한 번에 생성 실패로 이어졌으므로(회귀) 구 표기도 함께 받아 준다.
TREE_HEADINGS = {"# Project Map", "# Project Tree", "# 프로젝트 트리"}

# Issue303: 프로젝트 id = 정수 | 정수+소문자 | 정수+소문자+정수 (9 / 9a / 9a1).
#   접미는 "9 의 하위 프로젝트" 소속을 나타낸다. `\d+` 로 두면 접미 id 행·노드가 조용히
#   누락되어 맵에서 사라진다. 설계 SSOT: _doc_arch/project-id-scheme.md
PID_PAT = r"[0-9]+(?:[a-z][0-9]*)?"
PID_RE = re.compile(rf"^([0-9]+)(?:([a-z])([0-9]*))?$")


def pid_sort_key(pid):
    """id 정렬키 — (정수부, 문자부, 하위정수부). 부모 정수 → 그 자식들 → 다음 정수 순."""
    m = PID_RE.match(str(pid))
    if not m:
        return (float("inf"), "", 0)
    return (int(m.group(1)), m.group(2) or "", int(m.group(3) or 0))


# Issue550: 본표 행은 컬럼 수를 고정하지 않는다 — 열 위치는 헤더 명칭으로 찾는다(parse_table).
#   종전 8컬럼 고정 정규식은 tdd 컬럼이 끼자 0행을 반환했다.
TABLE_ROW_RE = re.compile(rf"^\|\s*({PID_PAT})\s*\|(.*)\|\s*$")
# 헤더가 없는 구 8컬럼 표의 위치 fallback (id·프로젝트명·한국어명칭·Dmn·경로·설명·이모지·color)
LEGACY_COLS = {"name": 1, "path": 4, "emoji": 6, "color": 7}
TREE_NODE_RE = re.compile(r"^(?P<indent>\s*)-\s+(?P<rest>.+?)\s*$")
ID_NODE_RE = re.compile(rf"^(?P<id>{PID_PAT})\.\s+(?P<emoji>\S+)\s+(?P<name>.+)$")


def find_root(explicit):
    if explicit:
        return Path(explicit).resolve()
    # .claude/skills/projects-map/build_projects_map.py -> root = parents[3]
    return Path(__file__).resolve().parents[3]


def read_toggle(root):
    setting_path = root / "data" / "projects_map_setting.yml"
    if not setting_path.exists():
        return True
    for line in setting_path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*enabled\s*:\s*(true|false)\s*(#.*)?$", line, re.IGNORECASE)
        if m:
            return m.group(1).lower() == "true"
    return True


def parse_table(md_text):
    """id -> {name, path, emoji, color} — 열 위치는 헤더 명칭(프로젝트명·경로·이모지·color)으로 찾는다"""
    table = {}
    in_table = False
    cols = dict(LEGACY_COLS)
    for line in md_text.splitlines():
        if line.strip().startswith("### 📋 프로젝트"):
            in_table = True
            continue
        if in_table:
            if line.strip().startswith("# ") or (
                line.strip() and not line.strip().startswith("|") and not line.strip().startswith(">")
            ):
                # left the table section (next heading or prose)
                if not line.strip().startswith("|"):
                    in_table = False
                    continue
            if line.strip().startswith("|"):
                hdr = [c.strip() for c in line.strip().strip("|").split("|")]
                if "id" in hdr and any("color" in c.lower() for c in hdr):
                    find = lambda pred, dflt: next((i for i, c in enumerate(hdr) if pred(c)), dflt)
                    cols = {
                        "name": find(lambda c: "프로젝트명" in c, LEGACY_COLS["name"]),
                        "path": find(lambda c: c == "경로", LEGACY_COLS["path"]),
                        "emoji": find(lambda c: "이모지" in c, LEGACY_COLS["emoji"]),
                        "color": find(lambda c: "color" in c.lower(), LEGACY_COLS["color"]),
                    }
                    continue
            m = TABLE_ROW_RE.match(line)
            if m:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                cell = lambda k: cells[cols[k]] if cols[k] < len(cells) else ""
                pid = m.group(1).strip()
                table[pid] = {
                    "name": cell("name"),
                    "path": cell("path").strip("`"),
                    "emoji": cell("emoji"),
                    "color": cell("color"),
                }
    return table


# Issue298: 노드 표기 — 확정 규약(설계 "표기 규칙 4개")
#   프로젝트  `- {id}. {emoji} {name} : {목적}`
#   담당 주체  `- @{id}. {name} : {목적}`  또는 구 표기 `- {id}.{name}@{맵} : {목적}`
#   참조      `- "{맵이름}"`
#   그룹      `- {label} : {목적}`
ID_NODE_LOOSE_RE = re.compile(rf"^(?P<at>@)?(?P<id>{PID_PAT})\.\s*(?P<rest>.+)$")
REF_NODE_RE = re.compile(r'^"(?P<ref>[^"]+)"$')
MAP_HEAD_RE = re.compile(r"^(?P<level>#{2,3})\s+(?P<name>.+?)\s*$")
SUBMAP_CONTAINER = {"Sub Map", "Main Map"}


def split_node(rest):
    """노드 원문 → (kind, id, label, purpose, actor).

    kind: "project" | "ref" | "group"
    `:` 뒤는 **목적**이며 라벨에서 분리한다(설계 "`:` 의 정의").
    """
    rest = rest.strip()
    m = REF_NODE_RE.match(rest)
    if m:
        return "ref", None, m.group("ref").strip(), None, False
    purpose = None
    if ":" in rest:
        head, tail = rest.split(":", 1)
        # `Goal: 수익실현` 처럼 id 없는 노드도 동일 규칙 적용
        rest, purpose = head.strip(), tail.strip() or None
    m = ID_NODE_LOOSE_RE.match(rest)
    if not m:
        return "group", None, rest, purpose, False
    body = m.group("rest").strip()
    actor = bool(m.group("at"))
    # 구 표기 `common@프로모션` — `@` 뒤 맵 이름은 섹션이 이미 알려주므로 버린다.
    if "@" in body:
        body, _ = body.split("@", 1)
        actor = True
    return "project", m.group("id"), body.strip(), purpose, actor


def parse_maps(md_text):
    """`# Project Map` 구간을 맵 단위로 파싱 → {맵이름: [루트노드…]}.

    Issue298: 코드펜스 의존 제거. 소스는 펜스 없는 진짜 markdown 리스트이며
    `## Main Map` · `### {맵이름}` 헤딩이 구간을 나눈다. 펜스가 남아 있어도
    무시하고 읽어 구 소스와 호환된다. 헤딩의 따옴표(`### "프로모션"`)도 벗겨
    참조(`- "프로모션"`)와 같은 이름으로 맞춘다.
    """
    lines = md_text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() in TREE_HEADINGS:
            start = i
            break
    if start is None:
        return {}
    maps, cur, roots, stack = {}, None, None, []
    for raw in lines[start + 1:]:
        st = raw.strip()
        if st.startswith("# "):          # 다음 H1 = 구간 종료
            break
        if st.startswith("```"):          # 펜스는 무시(구 소스 호환)
            continue
        hm = MAP_HEAD_RE.match(raw)
        if hm:
            name = hm.group("name").strip().strip('"').strip()
            if name in SUBMAP_CONTAINER and hm.group("level") == "##" and name == "Sub Map":
                cur = None               # 컨테이너 헤딩 — 그 자체는 맵이 아님
                continue
            cur, stack = name, []
            roots = maps.setdefault(name, [])
            continue
        if cur is None:
            continue
        m = TREE_NODE_RE.match(raw)
        if not m:
            continue
        depth = len(m.group("indent")) // 2
        kind, pid, label, purpose, actor = split_node(m.group("rest"))
        node = {"id": pid, "label": label, "kind": kind, "purpose": purpose,
                "actor": actor, "children": []}
        while stack and stack[-1][0] >= depth:
            stack.pop()
        (stack[-1][1]["children"] if stack else roots).append(node)
        stack.append((depth, node))
    return maps


def resolve_refs(maps):
    """Issue298 P3: 참조로 파싱된 노드 중 **참조가 될 수 없는 것**을 그룹으로 되돌린다.

    참조(`- "이름"`)는 다른 맵으로 이어지는 잎이어야 한다. 다음 둘은 참조일 수 없다:

    * **자식이 있는 노드** — 참조는 대상 맵이 내용을 갖고 있으므로 자식을 달 이유가 없다
    * **대상 맵이 없는 이름** — 오타이거나, 그룹 레이블에 따옴표를 붙인 경우

    되돌리지 않으면 렌더가 그 노드를 만들지 않아 **자식들이 부모를 잃고 조용히 흩어진다**.
    사람이 따옴표를 그룹 표시로 쓴 실수를 조용한 소실이 아니라 경고로 드러낸다.
    """
    names = set(maps.keys())
    fixed = []

    def walk(nodes):
        for n in nodes:
            if n.get("kind") == "ref":
                why = None
                if n["children"]:
                    why = "자식이 있음"
                elif n["label"] not in names:
                    why = "그 이름의 맵이 없음"
                if why:
                    n["kind"] = "group"
                    fixed.append((n["label"], why))
            walk(n["children"])

    for roots in maps.values():
        walk(roots)
    return fixed


def parse_tree(md_text):
    """구 인터페이스 호환 — 전 맵의 루트를 한 리스트로 이어 반환."""
    out = []
    for roots in parse_maps(md_text).values():
        out.extend(roots)
    return out


def collect_tree_ids(nodes):
    ids = set()
    for n in nodes:
        if n["id"]:
            ids.add(n["id"])
        ids |= collect_tree_ids(n["children"])
    return ids


def split_hidden(maps):
    """Issue574: `### 숨김` 절을 맵 목록에서 떼어 그 id 를 **적힌 순서대로** 낸다(중복 제거).
    숨김은 맵이 아니다 — 남겨 두면 «숨김» subgraph 로 그려져 숨긴 것이 오히려 드러난다."""
    out, seen = [], set()

    def walk(nodes):
        for n in nodes:
            if n.get("id") and n["id"] not in seen:
                seen.add(n["id"]); out.append(n["id"])
            walk(n["children"])

    walk(maps.pop(HIDDEN_LABEL, []))
    return out


def enforce_completeness(maps, table, hidden=None):
    """Issue298: 미할당 판정을 **전 맵 id 합집합** 기준으로. 맵이 여러 개인데 한 맵만
    보면 다른 맵에 있는 프로젝트가 미할당로 잘못 잡힌다. 합성 노드는 별도 `미할당` 맵에
    담아, 사람이 쓴 맵을 오염시키지 않는다.
    Issue574: `hidden`(숨김 절 id)은 배치된 것으로 센다 — 일부러 안 그린 것은 «목적 없음» 이 아니다."""
    tree_ids = set(hidden or [])
    for roots in maps.values():
        tree_ids |= collect_tree_ids(roots)
    missing = sorted((set(table.keys()) - tree_ids), key=pid_sort_key)
    if missing:
        maps[MISC_LABEL] = [
            {"id": pid, "label": table[pid]["name"], "kind": "project",
             "purpose": None, "actor": False, "children": []}
            for pid in missing
        ]
    return missing


# ── 데드 루프 감지 ───────────────────────────────────────────────────────
def detect_dead_loops(nodes, ancestors=None, path=None, found=None, seen=None):
    """목적 맵의 구조 결함 2종을 검출한다. 설계: _doc_arch/projects-map-design.md "데드 루프·중복 정의 감지"

    * cycle — 조상 경로에 같은 id 가 다시 나타남. "A 를 하려면 B 가 필요하고 B 를 하려면
      A 가 필요하다" → 어느 것도 먼저 착수할 수 없는 **데드 루프**. 목적 맵에서는 논리 결함이다.
    * duplicate — 같은 id 가 서로 다른 위치에 2회 이상 정의됨. 순환은 아니지만 mermaid 가
      노드를 중복 정의해 그래프가 깨진다(설계 문서 "한 프로젝트가 여러 목적에 필요할 때" 참조).

    반환: {"cycles": [[id...]], "duplicates": {id: [경로문자열, ...]}}
    """
    if found is None:
        found = {"cycles": [], "duplicates": {}}
        seen, ancestors, path = {}, [], []
    for n in nodes:
        pid = n["id"]
        label = pid or n["label"]
        if pid:
            if pid in ancestors:
                # 조상에서 자신까지의 구간만 잘라 순환 고리를 보고한다.
                cut = ancestors.index(pid)
                found["cycles"].append(ancestors[cut:] + [pid])
                continue  # 더 내려가면 무한 재귀
            seen.setdefault(pid, []).append(" > ".join(path + [label]))
        child_anc = ancestors + [pid] if pid else ancestors
        detect_dead_loops(n["children"], child_anc, path + [label], found, seen)
    if not ancestors and not path:  # 최상위 호출에서만 집계
        found["duplicates"] = {k: v for k, v in seen.items() if len(v) > 1}
    return found


def build_reference_graph(maps):
    """Issue298 P2: 맵들 → 참조를 간선으로 환원한 **전체 그래프**.

    노드 키 — 프로젝트는 `#{id}`(맵을 가로질러 같은 노드), 그룹은 `{맵}/{경로}`(맵 안에서만 고유).
    참조(`- "맵"`)는 노드를 만들지 않고 **부모 → 대상 맵 루트** 간선이 된다(렌더와 같은 규약).

    반환: (edges: {키: [키…]}, labels: {키: 표시명}, self_refs: [(맵, 부모표시명)])
    """
    edges, labels, self_refs = {}, {}, []
    roots_of = {}
    for name, roots in maps.items():
        keys = []
        for n in roots:
            kind = n.get("kind") or ("project" if n.get("id") else "group")
            if kind == "ref":
                continue
            keys.append(f"#{n['id']}" if n.get("id") else f"{name}/{n['label']}")
        roots_of[name] = keys

    def walk(name, nodes, parent_key, path):
        for n in nodes:
            kind = n.get("kind") or ("project" if n.get("id") else "group")
            if kind == "ref":
                target = n["label"]
                if target == name:
                    self_refs.append((name, parent_key or "(맵 최상위)"))
                    continue
                if parent_key:
                    for dst in roots_of.get(target, []):
                        edges.setdefault(parent_key, []).append(dst)
                continue
            key = f"#{n['id']}" if n.get("id") else f"{name}/{'/'.join(path + [n['label']])}"
            labels[key] = f"{n['label']}" + (f" #{n['id']}" if n.get("id") else "")
            if parent_key:
                edges.setdefault(parent_key, []).append(key)
            walk(name, n["children"], key, path + [n["label"]])

    for name, roots in maps.items():
        walk(name, roots, None, [])
    return edges, labels, self_refs


def detect_reference_cycles(maps):
    """참조 환원 그래프에서 순환을 찾는다(DFS back-edge).

    트리 안의 순환만 보던 `detect_dead_loops` 와 달리, **맵을 건너뛰는 순환**을 잡는다 —
    `42 → "빠른_강의" → (그 맵 루트) 42` 같은 형태. 자기 참조(맵이 자기를 참조)는 별도 보고.
    """
    edges, labels, self_refs = build_reference_graph(maps)
    cycles, seen_sig = [], set()
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {}

    def dfs(u, stack):
        color[u] = GRAY
        stack.append(u)
        for v in edges.get(u, []):
            c = color.get(v, WHITE)
            if c == GRAY:                      # back-edge → 순환
                cut = stack.index(v)
                ring = stack[cut:] + [v]
                sig = tuple(sorted(set(ring)))
                if sig not in seen_sig:
                    seen_sig.add(sig)
                    cycles.append([labels.get(k, k) for k in ring])
            elif c == WHITE:
                dfs(v, stack)
        stack.pop()
        color[u] = BLACK

    for k in list(edges.keys()) + list(labels.keys()):
        if color.get(k, WHITE) == WHITE:
            dfs(k, [])
    return {"cycles": cycles, "self_refs": self_refs}


def format_reference_report(report):
    """참조 그래프 검출 결과 → 사람이 읽는 줄 목록."""
    lines = []
    for cyc in report["cycles"]:
        lines.append("데드 루프(참조 포함): " + " → ".join(cyc) + "  (서로를 요구해 착수 불가)")
    for name, parent in report["self_refs"]:
        lines.append(f'자기 참조: 맵 "{name}" 안에서 자신을 참조 — {parent}')
    return lines


def format_dead_loop_report(report):
    """검출 결과를 사람이 읽는 줄 목록으로. 결함 없으면 빈 리스트.

    Issue298 P1-6: **중복 정의 경고를 철회**했다. 같은 프로젝트가 여러 목적에 필요한 것은
    정상이며(`10 finfraHome` 은 프로모션·컨설팅·SNS 마케팅 모두에 필요), 렌더가 노드를
    1회만 정의하고 간선을 여러 개 걸어 다중 부모로 합치므로 그래프도 깨지지 않는다.
    `duplicates` 는 호출부가 넘기면 무시한다 — 아래 목적 충돌만 정보로 알린다.
    """
    lines = []
    for cyc in report["cycles"]:
        lines.append("데드 루프: " + " → ".join(cyc) + "  (서로를 요구해 착수 불가)")
    for pid, purposes in sorted(report.get("purpose_conflicts", {}).items(),
                                key=lambda kv: pid_sort_key(kv[0])):
        lines.append(f"목적 충돌(정보): #{pid} 에 서로 다른 목적이 적힘 — "
                     + " | ".join(purposes))
    return lines


def detect_purpose_conflicts(maps):
    """같은 프로젝트에 서로 다른 `:` 목적이 적힌 경우를 모은다.

    다중 부모 자체는 정상이지만, 목적이 갈리면 렌더가 어느 것을 표시할지 모호해진다.
    결함이 아니라 **정보**로 알린다.
    """
    seen = {}

    def walk(nodes):
        for n in nodes:
            if n.get("id") and n.get("purpose"):
                seen.setdefault(n["id"], set()).add(n["purpose"])
            walk(n["children"])

    for name, roots in maps.items():
        if name == MISC_LABEL:
            continue
        walk(roots)
    return {k: sorted(v) for k, v in seen.items() if len(v) > 1}


# ── mermaid 렌더 (Issue294) ─────────────────────────────────────────────
_MMD_UNSAFE = str.maketrans({'"': "'", "`": "'", "[": "(", "]": ")",
                             "{": "(", "}": ")", "|": "/", "\n": " "})


def mmd_label(text):
    """mermaid 라벨 안전화 — 따옴표·대괄호·백틱은 파서를 깨뜨린다.
    백틱은 특히 markdown-string("`...`") 으로 오인되어 노드가 통째로 사라진다."""
    return text.translate(_MMD_UNSAFE).strip()


def mmd_id(prefix, key):
    """mermaid 노드 id — 영숫자·언더스코어만 허용.

    Issue573: 치환이 일어난 키(한글·공백 등)에는 **원문의 짧은 해시**를 접미한다. 치환만 하면 한글은
    글자 수만 남아 같은 길이 맵 이름이 같은 id 가 되고(`생애 판정`·`강의_과목` → `SG_____`), mermaid 가
    두 subgraph 를 한 박스로 합치며 같은 id 의 그룹 노드는 둘째 것이 사라진다 — 경고 없는 조용한 병합이다.
    ASCII 키(`P9a`·`SGfApp`)는 그대로 둔다 — 런타임 JS 가 `flowchart-P{id}-` 에 의존한다."""
    k = str(key)
    safe = re.sub(r"[^A-Za-z0-9_]", "_", k)
    if safe != k:
        safe += "_" + hashlib.sha1(k.encode("utf-8")).hexdigest()[:6]
    return prefix + safe


def node_label(node):
    """노드 라벨 — 목적(`:` 뒤)이 있으면 이름 **아래 줄**에 함께 그린다.

    목적은 이 지도의 존재 이유다(설계 "`:` 는 목적이지 설명이 아니다"). 툴팁으로만
    두면 마우스를 올려야 보이므로 지도를 훑어서는 "무엇을 위해"가 읽히지 않는다.
    흐름은 좌→우지만 목적은 이름 밑에 붙어야 이름과 한 덩어리로 읽힌다.
    목적이 없는 노드는 한 줄 그대로 — 빈 줄로 높이만 키우지 않는다.
    """
    label = node["label"]
    purpose = node.get("purpose")
    if not purpose:
        return label
    return f"{label}<br/><small>{mmd_label(purpose)}</small>"


def text_on(color):
    """배경색 luminance 로 대비되는 글자색 선택 (어두운 peacock 색 위 검정 글씨 방지)."""
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", (color or "").strip())
    if not m:
        return "#1a1a1a"
    r, g, b = (int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    return "#ffffff" if (0.299 * r + 0.587 * g + 0.114 * b) < 140 else "#1a1a1a"


def collect_map(nodes, table, maps_ctx, parent_nid=None, map_name=""):
    """한 맵의 노드 트리를 순회하며 (노드 정의, 간선) 을 맵 컨텍스트에 모은다.

    Issue298:
    * 참조 노드는 **mermaid 노드를 만들지 않는다** — 부모에서 대상 맵의 루트로 간선만 건다.
      노드를 만들면 껍데기가 생기고, 서브트리를 복제하면 순환에서 무한 전개된다.
    * 그룹 노드(id 없음)는 목적·중간 목표라 링크 대상이 아니지만 그래프에는 그린다 —
      맵 안에서 무엇이 무엇에 기여하는지가 그룹을 통해 드러나야 하기 때문.
    """
    for n in nodes:
        kind = n.get("kind") or ("project" if n.get("id") else "group")
        if kind == "ref":
            maps_ctx["refs"].append((parent_nid, n["label"]))
            continue
        if kind == "group":
            # Issue298: 그룹 id 는 **맵 이름으로 네임스페이스**한다. 맵마다 카운터를
            #   리셋하면 서로 다른 맵의 그룹이 같은 `G0` 를 갖게 되어, 렌더의 중복 노드
            #   방지가 뒤 노드를 통째로 삼키고 간선이 엉뚱한 노드로 붙는다(실측: Main Map
            #   의 `Goal` 과 fApp 의 `App 개발` 이 충돌해 후자가 사라지고 fBanner 가
            #   Goal 에 매달렸다).
            nid = mmd_id("G", f"{map_name}_{len(maps_ctx['nodes']) + len(maps_ctx['ref_seq'])}")
            maps_ctx["ref_seq"].append(nid)
            maps_ctx["nodes"].append({
                "nid": nid, "id": None, "label": mmd_label(n["label"]),
                "purpose": n.get("purpose"), "actor": False,
                "dead": False, "color": "", "path": "",
            })
        else:
            pid = n["id"]
            nid = mmd_id("P", pid)
            meta = table.get(pid)
            if meta is None:
                maps_ctx["nodes"].append({
                    "nid": nid, "id": pid, "label": f'{mmd_label(n["label"])} #{pid} (표에 없음)',
                    "purpose": n.get("purpose"), "actor": n.get("actor", False),
                    "dead": True, "color": "", "path": "",
                })
            else:
                path = os.path.expanduser(meta["path"])
                # Issue###: 이모지 복원 + 겹침 방지 — 한 줄 유지. 이모지를 고정폭 span 에
                #   담아(inline-block + margin) 글리프 실폭이 달라도 이름과의 간격이 일정.
                #   별도 줄(<br/>)은 노드 상단에서 이모지가 잘려 회피.
                emoji = mmd_label(meta["emoji"])
                label_parts = (f'<span style="display:inline-block;margin-right:0.4em">'
                               f'{emoji}</span>{mmd_label(meta["name"])} #{pid}')
                maps_ctx["nodes"].append({
                    "nid": nid, "id": pid,
                    "label": label_parts,
                    "purpose": n.get("purpose"), "actor": n.get("actor", False),
                    "dead": not os.path.exists(path),
                    "color": meta["color"] or "", "path": path,
                })
        if parent_nid:
            maps_ctx["edges"].append((parent_nid, nid))
        else:
            # Issue298 P4: 최상위 노드의 nid 를 그대로 기록한다. 참조 간선의 도착점이며,
            #   그룹 루트(`App 개발`·`보조 도구`)는 id 가 없어 밖에서 nid 를 되계산할 수 없다.
            maps_ctx["roots"].append(nid)
        collect_map(n["children"], table, maps_ctx, parent_nid=nid, map_name=map_name)


def box_order(maps):
    """Issue583: 박스(서브맵) 표시 순서 — Main Map 에 참조(`"맵"`)가 **등장하는 순서** 가 먼저, 참조되지 않은
    서브맵은 파일 순서로 뒤에 붙는다.

    한 장 flowchart 에서는 박스 세로 순서를 지정할 수 없다 — dagre 가 교차 최소화로 정하고 데이터 편집마다
    다시 섞인다(prj6#Issue19 후속 실측: 서브맵 순서 120 가지 × 참조 순서 2 가지를 렌더해도 원하는 순서 0건).
    순서의 SSOT 는 사람이 쓴 Main Map `Goal` 자식 순서다.
    """
    subs = [n for n in maps if n not in (MAIN_MAP, MISC_LABEL)]
    order = []

    def walk(nodes):
        for n in nodes:
            if n.get("kind") == "ref" and n["label"] in subs and n["label"] not in order:
                order.append(n["label"])
            walk(n["children"])

    walk(maps.get(MAIN_MAP, []))
    return order + [n for n in subs if n not in order]


def box_anchor(name):
    """박스 `<section>` id — 서브맵 안 참조 표식(«→ 맵»)의 클릭 도착점."""
    return mmd_id("box-", name)


def node_style_lines(nodes):
    """노드 스타일·클릭 줄 — 죽은 경로(회색 점선)·판정 주체(굵은 테두리)·peacock 색·`/open-prj` 링크."""
    lines, styled = [], set()
    for n in nodes:
        if n["nid"] in styled:
            continue
        styled.add(n["nid"])
        if n["dead"]:
            lines.append(f'  style {n["nid"]} fill:#e8e8e8,stroke:#bbb,color:#999,'
                         f"stroke-dasharray:4 3")
        elif n["actor"]:
            lines.append(f'  style {n["nid"]} fill:{n["color"] or "#ffffff"},'
                         f'stroke:#333,stroke-width:3px,color:{text_on(n["color"])}')
        elif n["color"]:
            lines.append(f'  style {n["nid"]} fill:{n["color"]},stroke:#00000033,'
                         f'color:{text_on(n["color"])}')
        if n["id"]:
            tip = n["purpose"] or n["path"] or "경로 미상"
            # Issue294: 커스텀 스킴은 mermaid strict 가 sanitize → 상대경로 http 브리지만 유효
            lines.append(f'  click {n["nid"]} href "/open-prj?id={n["id"]}" '
                         f'"{mmd_label(tip)}"')
    return lines


def render_box(name, roots, table):
    """맵 하나 → mermaid flowchart 1장. 노드가 없으면 None(빈 박스를 그리지 않는다).

    * **Main Map(머리)의 참조는 그리지 않는다** — 박스 순서가 곧 Goal 의 부채꼴이다(Issue583). 부채꼴을
      그리면 Goal 에서 뻗은 화살표가 가리킬 박스가 이 다이어그램 밖에 있어 끝이 허공에 뜬다.
    * **서브맵 안 참조는 «→ 맵» 표식 노드**로 남긴다 — 다른 박스로 이어진다는 사실이 사라지면 안 된다.
      표식은 그 박스로 가는 앵커 링크다.
    * 다른 박스에도 나오는 노드(ex: m2slide 42 — 프로모션 정의 + 강의_과목 뿌리)는 **두 박스 모두에** 그린다.
      세션 배지·hover 는 `flowchart-P{id}-` 를 `querySelectorAll` 로 찾으므로 두 곳 모두 붙는다.
    """
    c = {"nodes": [], "edges": [], "refs": [], "ref_seq": [], "roots": []}
    collect_map(roots, table, c, map_name=name)
    stubs = [] if name == MAIN_MAP else c["refs"]
    if not c["nodes"] and not stubs:
        return None
    lines = [FLOW_INIT, "flowchart LR"]
    seen = set()
    for n in c["nodes"]:
        if n["nid"] in seen:
            continue
        seen.add(n["nid"])
        lines.append(f'  {n["nid"]}["{node_label(n)}"]')
    stub_ids = []
    for i, (parent_nid, ref_name) in enumerate(stubs):
        rid = mmd_id("R", f"{name}_{i}")
        stub_ids.append((rid, ref_name))
        lines.append(f'  {rid}["→ {mmd_label(ref_name)}"]')
    for src, dst in c["edges"]:
        lines.append(f"  {src} --> {dst}")
    for (parent_nid, _), (rid, _) in zip(stubs, stub_ids):
        if parent_nid:
            lines.append(f"  {parent_nid} -.-> {rid}")
    lines += node_style_lines(c["nodes"])
    for rid, ref_name in stub_ids:
        lines.append(f"  style {rid} fill:none,stroke:#999,stroke-dasharray:3 3,color:#777")
        lines.append(f'  click {rid} href "#{box_anchor(ref_name)}" "{mmd_label(ref_name)} 박스로"')
    return "\n".join(lines)


def render_boxes(maps, table):
    """맵들 → [(맵 이름, mermaid 원문)…] — **머리(Main Map) 1장 + 서브맵마다 1장**, 위에서 아래로 쌓을 순서.

    Issue583: 종전(`render_mermaid`)은 전 맵을 한 장에 subgraph 로 담았다(Issue298 P4-0). 한 장이면 참조를
    노드→노드 간선으로 이을 수 있지만 **박스 세로 순서를 지정할 수 없다**(dagre 가 정한다). 사용자 선택은
    박스별 분리 렌더 — 순서는 Main Map 참조 순서(`box_order`)가 정한다. 대안 ELK(`considerModelOrder`)는
    세 박스 순서는 지키지만 Infra 가 맨 위로 오고 폭이 1227 → 2033 으로 넓어져 기각(Issue583 상세).

    `미할당` 은 그래프에 그리지 않는다(Issue298 P1-6) — 다이어그램 아래 리스트로 따로 낸다.
    """
    out = []
    for name in [MAIN_MAP] + box_order(maps):
        if name not in maps:
            continue
        src = render_box(name, maps[name], table)
        if src:
            out.append((name, src))
    return out


def render_node(node, table, depth=0):
    if node["id"] is None:
        inner = "".join(render_node(c, table, depth + 1) for c in node["children"])
        return (
            f'<details open><summary>{html.escape(node["label"])}</summary>'
            f"<ul>{inner}</ul></details>"
        )

    pid = node["id"]
    meta = table.get(pid)
    if meta is None:
        return f'<li class="dead">{html.escape(pid)}. {html.escape(node["label"])} (표에 없음)</li>'

    path = os.path.expanduser(meta["path"])
    exists = os.path.exists(path)
    quoted = urllib.parse.quote(path, safe="/")
    file_href = "file://" + quoted
    vscode_href = "vscode://file" + quoted
    emoji = html.escape(meta["emoji"])
    name = html.escape(meta["name"])
    color = meta["color"] or "#dddddd"
    swatch = f'<span class="swatch" style="background:{html.escape(color)}"></span>'

    if exists:
        main_link = f'<a class="node-link" href="{file_href}">{emoji} {name}</a>'
    else:
        main_link = (
            f'<span class="node-link dead" title="경로 없음: {html.escape(path)}">'
            f"{emoji} {name}</span>"
        )

    children_html = "".join(render_node(c, table, depth + 1) for c in node["children"])
    children_block = f"<ul>{children_html}</ul>" if children_html else ""

    return (
        f'<li data-name="{html.escape(meta["name"].lower())}" '
        f'data-prj="{html.escape(pid)}">'
        f"{swatch}{main_link} "
        f'<span class="id-tag">#{html.escape(pid)}</span> '
        f'<a class="mini-link" href="{vscode_href}" title="VSCode 로 열기">🆚</a> '
        f'<button type="button" class="copy-btn" data-copy="cdf {html.escape(pid)}" '
        f'title="cdf {html.escape(pid)} 복사">📋</button>'
        # Issue299: 활성 세션 배지가 런타임에 채워지는 자리. 빌드 시점엔 비어 있다 —
        #   세션은 초 단위로 바뀌므로 스냅샷을 박으면 열자마자 거짓이 된다.
        f'<span class="sess-slot" data-prj="{html.escape(pid)}"></span>'
        f"{children_block}</li>"
    )


HTML_HEAD = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Projects_map</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    max-width: 900px; margin: 2rem auto; padding: 0 1rem; line-height: 1.6; }
  /* 헤더는 body 직속 <header> 로 방출 → 서버가 canonical full-bleed CSS 주입 (전체 폭). */
  h1 { font-size: 1.4rem; margin: 0; padding: 0.35rem 0.9rem; border-radius: 8px;
    display: inline-block; }
  .quick-btn { font-size: 1.25rem; line-height: 1; border: none; background: none;
    cursor: pointer; padding: 0.2rem 0.4rem; border-radius: 6px; opacity: 0.75; }
  .quick-btn:hover { opacity: 1; background: rgba(127,127,127,0.15); }
  /* Issue398: note 는 클릭-열기가 아니라 그 자리에서 바로 고치는 편집면이다. */
  #note { cursor: text; }
  /* Issue375: 맵 배경은 더 이상 클릭 대상이 아니다 — pointer 커서를 주면 거짓 신호가 된다. */
  .meta { color: #777; font-size: 0.85rem; margin-bottom: 1rem; }
  input#filter { width: 100%; box-sizing: border-box; padding: 0.5rem; font-size: 1rem;
    margin-bottom: 1rem; }
  ul { list-style: none; padding-left: 1.2rem; }
  details { margin: 0.2rem 0; }
  summary { cursor: pointer; font-weight: 600; }
  li { margin: 0.15rem 0; }
  .swatch { display: inline-block; width: 0.7em; height: 0.7em; border-radius: 2px;
    margin-right: 0.3em; vertical-align: middle; }
  .node-link { text-decoration: none; }
  .node-link:hover { text-decoration: underline; }
  .node-link.dead { color: #999; text-decoration: line-through; cursor: not-allowed; }
  .id-tag { color: #999; font-size: 0.8em; }
  .mini-link, .copy-btn { font-size: 0.8em; text-decoration: none; border: none;
    background: none; cursor: pointer; opacity: 0.6; }
  .mini-link:hover, .copy-btn:hover { opacity: 1; }
  li.hidden { display: none; }
  /* Issue299: 활성 세션 배지 — 아이콘만. 세션 제목을 본문에 그리면 노드가 부풀어
     맵의 가독성이 무너지므로 설명은 title 툴팁으로만 둔다. */
  .sess-badge { cursor: pointer; font-size: 0.85em; line-height: 1;
    margin-left: 0.15em; user-select: none; }
  .sess-badge:hover { filter: brightness(1.35); }
  /* Issue301: hub 응답이 끊기면 배지는 더 이상 현재 상태가 아니다 — 눈에 보이게 표시 */
  .sess-badge.stale { opacity: 0.3; filter: grayscale(1); }
  .sess-slot:not(:empty) { margin-left: 0.25em; }
  /* Issue371: 노드 hover 팝업 — 프로젝트 축(이 맵)에서 이슈 축(이슈맵)으로 내려가는 통로.
     세션 배지와 달리 버튼을 눌러야 하므로 커서를 팝업으로 옮기는 동안 살아 있어야 한다
     (노드 이탈 시 즉시 숨기지 않고 유예를 둔다 — 스크립트 HIDE_MS). */
  #prj-pop { position: fixed; z-index: 3000; display: none; min-width: 150px;
    background: #fff; border: 1px solid #ccc; border-radius: 8px; padding: 0.45rem 0.6rem;
    box-shadow: 0 4px 14px rgba(0,0,0,0.18); font-size: 0.82rem; line-height: 1.35; }
  #prj-pop .pp-name { font-weight: 600; margin-bottom: 0.35rem; white-space: nowrap; }
  #prj-pop .pp-id { color: #999; font-weight: 400; margin-left: 0.3em; }
  #prj-pop .pp-btn { display: block; text-align: center; text-decoration: none;
    padding: 0.28rem 0.5rem; border-radius: 6px; border: 1px solid #b9c6e4;
    background: #eef3fd; color: #234; white-space: nowrap; }
  #prj-pop a.pp-btn:hover { background: #dde7fb; border-color: #8fa6d8; }
  /* Issue372 3단 — ①맵 없음: 링크 없이 가장 흐리게 · ②맵 문서만(그래프 0): 덜 흐리게 +
     링크(이슈 목록·완료 이력은 그대로 있다) · ③맵+선수 관계 그래프: 그대로 밝게 */
  #prj-pop .pp-btn.dim { opacity: 0.35; filter: grayscale(1); cursor: default; }
  #prj-pop .pp-btn.soft { opacity: 0.62; filter: grayscale(0.45); }
  #prj-pop a.pp-btn.soft:hover { opacity: 1; filter: none; }
  @media (prefers-color-scheme: dark) {
    #prj-pop { background: #26262b; border-color: #45464d; }
    #prj-pop .pp-btn { background: #2f3444; border-color: #46506b; color: #cfd8ea; }
    #prj-pop a.pp-btn:hover { background: #39415a; }
  }
  /* Issue305: 맵을 열자마자 눈에 들어와야 하는 수기 메모(_note.md). 부제 바로 아래
     고정 위치 — 아래로 밀면 스크롤해야 보여서 "열 때마다 상기" 목적이 깨진다. */
  #note { margin: 0 0 1.2rem; padding: 0.7rem 1.1rem; border-left: 4px solid #c9a227;
    border-radius: 0 8px 8px 0; background: #fdf9e8; font-size: 0.67rem;
    transition: border-left-color 0.2s ease; }
  #note p { margin: 0.25rem 0; }
  #note ul { list-style: disc; padding-left: 1.3rem; margin: 0.25rem 0; }
  #note li { margin: 0.15rem 0; }
  #note.placeholder { color: #999; font-style: italic; }
  /* Issue616: 접힌 메모 요약줄 */
  details.note-wrap { margin: 0 0 1rem; }
  details.note-wrap > summary { cursor: pointer; font-size: 0.75rem; color: #8a6d0b; }
  details.note-wrap > summary small { color: #999; }
  details.note-wrap > #note { margin-top: 0.4rem; }
  #note:focus { outline: 1px dashed #c9a227; outline-offset: 2px; }
  /* Issue398: 편집 순간 왼쪽 금색 바가 사라지고(syncing), 서버 동기화 완료 1초 뒤
     다시 나타난다 — 바 복귀 = 저장됨. '.' 입력은 즉시 동기화·즉시 복귀.
     (배경 흐림 방식은 사용자 피드백으로 폐기 — 눈에 안 들어옴)
     실패는 sync-err(빨간 바)로 남긴다 — 내용은 브라우저에 있어 다음 입력이 재시도. */
  #note.syncing { border-left-color: transparent; }
  #note.sync-err { border-left-color: #c0392b; background: #fdf1f0; }
  .deadloop { background: #fdf1f0; border: 1px solid #e0a49c; border-left: 4px solid #c0392b;
    border-radius: 8px; padding: 0.8rem 1.1rem; margin: 1rem 0; }
  .deadloop ul { list-style: disc; padding-left: 1.4rem; margin: 0.5rem 0; }
  .deadloop li { margin: 0.2rem 0; }
  .deadloop small { color: #7a4a44; }
  #misc { margin: 1.2rem 0; padding: 0.8rem 1.1rem; border: 1px solid #d8d8d0;
    border-radius: 8px; background: #fafaf5; font-size: 0.94rem; }
  .misc-list { list-style: none; padding-left: 0; display: flex; flex-wrap: wrap;
    gap: 0.3rem 0.9rem; margin: 0.6rem 0 0; }
  .misc-list li { margin: 0; }
  /* Issue583: 박스마다 다이어그램 1장 — 제목(서브맵 이름) + 얇은 테두리로 박스 경계를 대신한다.
     머리(Main Map)는 목적의 뿌리라 테두리 없이 맨 위에 둔다(Issue577 과 같은 이유). */
  .map-box { margin: 0 0 1rem; padding: 0.35rem 0.7rem 0.5rem; border: 1px solid #d8d8d0;
    border-radius: 8px; }
  .map-box.map-head { border: 1px solid #d8d8d0; padding: 0.35rem 0.7rem 0.5rem; }
  .map-box-title { margin: 0 0 0.2rem; font-size: 0.95rem; font-weight: 600; color: #555; cursor: pointer; }
  @media (prefers-color-scheme: dark) {
    body { background: #1e1e1e; color: #ddd; }
    #note { background: #26230f; border-left-color: #a8871f; }
    #note.placeholder { color: #8a8a8a; }
    #note.syncing { border-left-color: transparent; }
    #note.sync-err { background: #2a1614; border-left-color: #c0392b; }
    .deadloop { background: #2a1614; border-color: #7a3a32; }
    .deadloop small { color: #d9a49c; }
    #misc { background: #202024; border-color: #3a3b40; }
    .map-box { border-color: #3a3b40; }
    .map-box-title { color: #bbb; }
  }
</style>
</head>
<body>
"""

HTML_TAIL_SCRIPT = """
<script>
document.getElementById('filter').addEventListener('input', function (e) {
  var q = e.target.value.trim().toLowerCase();
  document.querySelectorAll('li[data-name]').forEach(function (li) {
    var name = li.getAttribute('data-name');
    li.classList.toggle('hidden', q.length > 0 && name.indexOf(q) === -1);
  });
});
document.querySelectorAll('.copy-btn').forEach(function (btn) {
  btn.addEventListener('click', function () {
    var text = btn.getAttribute('data-copy');
    function ok() {
      var o = btn.textContent;
      btn.textContent = '✓';
      setTimeout(function () { btn.textContent = o; }, 1000);
    }
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      ok();
    } catch (e) {
      window.prompt('복사할 명령', text);
    }
  });
});
</script>
</body>
</html>
"""

# Issue305: 수기 메모의 출처는 `{root}/_note.md` 하나뿐이다. 예전에는 산출물 안의
#   `<!-- PROJECTS-MAP:NOTES -->` 구간을 재생성 때 보존하는 방식이었는데, 편집하려면
#   자동 생성물을 열어 마커 사이를 고쳐야 해서 실사용 이력이 0이었다. 파일로 옮기면
#   에디터에서 바로 고칠 수 있고, 산출물은 순수 생성물로 남는다.
#
#   고정 문구는 파일이 없을 때의 폴백이다. 공개 미러(fpm)에는 `_note.md` 가 실리지
#   않으므로(untracked + exclude), 공개측에서 빌더를 돌리면 자동으로 이 문구가 뜬다.
#   별도 `--public` 플래그를 두지 않는 이유 — 호출부마다 플래그를 넘겨야 하는데,
#   파일 부재만으로 이미 같은 결과가 나온다.
# Issue398 후속: 빈 상태(앱 첫 시작·공개 미러 설치 직후)에 저장 위치·온라인 편집 가능을 안내.
NOTE_PLACEHOLDER = ("메모 없음 — 여기에 바로 입력하세요 (온라인 수정 가능). "
                    "gitignore 된 _note.md 에 저장됩니다.")


# ── 활성 세션 오버레이 (Issue299) ────────────────────────────────────────
# 왜 런타임 주입인가 — 맵은 `Projects.md` 가 바뀔 때만 재생성되는 산출물인데 세션은 초
# 단위로 뜨고 진다. 빌드 시점 스냅샷을 박으면 파일을 여는 순간 이미 거짓이다. 그래서
# 배지는 항상 hub 에서 그때그때 받아 그린다.
#
# 왜 mermaid 라벨이 아니라 SVG `<text>` 오버레이인가 — mermaid 의 라벨은 크기가 렌더
# 시점에 확정된 `<foreignObject>` 안에 들어 있고, 브라우저는 그 경계 밖을 잘라낸다.
# 렌더가 끝난 뒤 라벨에 배지를 덧붙이면 보이지 않을 수 있다. 노드 `<g>` 에 직접 얹으면
# 클리핑 대상이 아니라 안전하다.
#
# 데이터 소스는 기존 `GET /boards` 의 `live_sessions` 를 그대로 쓴다 — 이 맵 하나 때문에
# hub 에 신규 엔드포인트를 늘리지 않는다. 클릭은 Issue131 의 `POST /open-session`.
SESSION_SCRIPT_TMPL = """
<script>
(function () {
  var PRJ_PATHS = __PRJ_PATHS__;
  var POLL_MS = 5000;
  var SVG_NS = 'http://www.w3.org/2000/svg';

  function normPath(p) { return String(p || '').replace(/\\/+$/, ''); }

  // 세션 cwd 는 프로젝트 서브폴더일 수 있다 — 등록 루트를 만날 때까지 상향 탐색한다
  // (서버 _resolve_project_root 와 같은 규칙).
  function prjOf(cwd) {
    var p = normPath(cwd);
    while (p) {
      if (PRJ_PATHS[p]) return PRJ_PATHS[p];
      var i = p.lastIndexOf('/');
      if (i <= 0) return null;
      p = p.slice(0, i);
    }
    return null;
  }

  // Issue301: 실패 원인을 뭉개지 않는다. 전송 실패·HTTP 오류·JSON 파싱 실패는 서로
  // 다른 사건이고, 한 문장으로 묶으면 어디를 봐야 하는지 알 수 없다(실측: 서버 로그엔
  // 요청 자체가 없는데 화면은 "hub 서버 미응답"만 말해 클라이언트 실패인지 서버
  // 거절인지 구분이 안 됐다).
  function openSession(cwd, sid) {
    fetch('/open-session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cwd: cwd, sid: sid })
    }).then(function (r) {
      return r.text().then(function (t) {
        var j = null;
        try { j = JSON.parse(t); } catch (e) { /* 비-JSON 응답 — 원문을 그대로 보여 준다 */ }
        return { status: r.status, ok: r.ok, j: j, text: t };
      });
    }).then(function (res) {
      if (res.j && res.j.error) {
        alert('세션 열기 실패 (HTTP ' + res.status + ')\\n' + res.j.error);
        return;
      }
      if (!res.ok) {
        alert('세션 열기 실패 (HTTP ' + res.status + ')\\n' + String(res.text).slice(0, 200));
        return;
      }
      // 원격 클라이언트는 서버가 host 에서 열어 줄 수 없다 — 브라우저가 URI 로 직접 연다.
      if (res.j && res.j.status === 'remote') {
        if (res.j.folder_uri) { location.href = res.j.folder_uri; }
        setTimeout(function () { location.href = res.j.uri; }, 600);
      }
    }).catch(function (e) {
      // 여기까지 오면 요청이 hub 에 닿지 못한 것 — 서버 로그에도 흔적이 없다.
      // origin 을 함께 보여 준다(`.local` mDNS 해석 실패 등이 이 경로로 나타난다).
      console.error('[projects-map] /open-session 요청 실패', e);
      alert('세션 열기 실패 — hub 에 요청이 닿지 않았습니다.\\n'
        + 'origin: ' + location.origin + '\\n' + e);
    });
  }

  // Issue273 hub 와 동일한 model_tier 신호등: 🟣 opus / 🔵 sonnet / 🟢 haiku / 🟠 fable.
  // model_tier 미상이면 🟢 로 폴백(구 동작 유지). dashboard 는 model 무관 📊.
  var MODEL_DOT = { opus: '\\u{1F7E3}', sonnet: '\\u{1F535}', haiku: '\\u{1F7E2}', fable: '\\u{1F7E0}' };
  function glyph(s) {
    if (s.content_type === 'dashboard') { return '\\u{1F4CA}'; }
    return MODEL_DOT[s.model_tier] || '\\u{1F7E2}';
  }

  // 설명은 툴팁에만 둔다 — 맵 본문에 세션 제목을 그리면 노드가 부풀어 지도가 읽히지 않는다.
  function tip(s) {
    var t = s.title || s.name || '';
    var kind = s.content_type === 'dashboard' ? 'dashboard' : 'session';
    var mdl = s.model_tier ? ' \\u00b7 ' + (s.model_id || s.model_tier) : '';
    return (t ? t + ' \\u00b7 ' : '') + kind + mdl + ' \\u00b7 ' + String(s.sid || '').slice(0, 8);
  }

  function makeBadge(s) {
    var b = document.createElement('span');
    b.className = 'sess-badge';
    b.textContent = glyph(s);
    b.title = tip(s);
    b.addEventListener('click', function (e) {
      e.preventDefault(); e.stopPropagation();
      openSession(s.cwd, s.sid);
    });
    return b;
  }

  function attachToMermaid(g, sessions) {
    var box;
    try { box = g.getBBox(); } catch (e) { return; }
    sessions.forEach(function (s, i) {
      var t = document.createElementNS(SVG_NS, 'text');
      t.setAttribute('class', 'sess-badge sess-badge-mmd');
      t.setAttribute('x', String(box.x + box.width - 4 - i * 15));
      t.setAttribute('y', String(box.y + 15));
      t.setAttribute('text-anchor', 'end');
      t.setAttribute('font-size', '13');
      t.style.cursor = 'pointer';
      t.textContent = glyph(s);
      var ttl = document.createElementNS(SVG_NS, 'title');
      ttl.textContent = tip(s);
      t.appendChild(ttl);
      t.addEventListener('click', function (e) {
        e.preventDefault(); e.stopPropagation();
        openSession(s.cwd, s.sid);
      });
      g.appendChild(t);
    });
  }

  function clearBadges() {
    document.querySelectorAll('.sess-badge').forEach(function (n) { n.remove(); });
  }

  // Issue301: 폴 실패를 조용히 삼키면 화면의 배지가 "지금 상태"인 척한다. 실패가
  // 이어지면 흐리게 만들고 툴팁에 사실을 적어, 클릭해서 실패하기 전에 알 수 있게 한다.
  var STALE_NOTE = ' \\u00b7 \\u26a0\\ufe0f hub \\uc751\\ub2f5 \\uc5c6\\uc74c \\u2014 \\ucd5c\\uc2e0 \\uc0c1\\ud0dc \\uc544\\ub2d8';

  function setStale(on) {
    document.querySelectorAll('.sess-badge').forEach(function (b) {
      b.classList.toggle('stale', on);
      // 툴팁 위치가 둘이다 — HTML 배지는 title 속성, SVG 배지는 자식 <title> 엘리먼트
      var child = b.querySelector ? b.querySelector('title') : null;
      var base = b.getAttribute('data-tip');
      if (base === null) {
        base = child ? child.textContent : (b.getAttribute('title') || '');
        b.setAttribute('data-tip', base);
      }
      var txt = on ? base + STALE_NOTE : base;
      if (child) { child.textContent = txt; } else { b.setAttribute('title', txt); }
    });
  }

  // Issue301: 5초마다 전 배지를 지웠다 새로 만들면, 하필 그 순간을 누른 클릭이 사라진
  // 요소 대신 노드 링크(/open-prj)로 새어 나간다. 세션 집합이 실제로 바뀔 때만 다시
  // 그린다. 노드 수를 키에 섞어 mermaid 렌더가 늦게 끝난 경우도 한 번은 잡는다.
  var lastKey = null;

  function renderKey(sessions) {
    return sessions.map(function (s) {
      return s.cwd + '|' + s.sid + '|' + s.content_type + '|' + (s.model_tier || '');
    }).sort().join(',') + '#' + document.querySelectorAll('svg g.node').length;
  }

  function render(sessions) {
    var key = renderKey(sessions);
    if (key === lastKey) { return; }
    lastKey = key;
    clearBadges();
    var byPrj = {};
    sessions.forEach(function (s) {
      var id = prjOf(s.cwd);
      if (!id) return;
      (byPrj[id] = byPrj[id] || []).push(s);
    });
    Object.keys(byPrj).forEach(function (id) {
      var list = byPrj[id];
      // 같은 프로젝트가 여러 맵에 나오면 노드도 여럿 — 전부에 찍는다.
      document.querySelectorAll('.sess-slot[data-prj="' + id + '"]').forEach(function (slot) {
        list.forEach(function (s) { slot.appendChild(makeBadge(s)); });
      });
      // 노드 id 는 `mermaid-<ts>-flowchart-P{id}-{n}` 형태다 — 앞의 렌더 고유 접두가
      // 붙으므로 prefix 매칭으로는 안 잡힌다. 뒤의 `-` 가 P1 과 P10 을 갈라 준다.
      document.querySelectorAll('svg g.node[id*="flowchart-P' + id + '-"]')
        .forEach(function (g) { attachToMermaid(g, list); });
    });
  }

  var failStreak = 0;

  function poll() {
    fetch('/boards', { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) { throw new Error('HTTP ' + r.status); }
        return r.json();
      })
      .then(function (d) {
        if (failStreak > 0) { failStreak = 0; setStale(false); }
        render(d.live_sessions || []);
      })
      .catch(function (e) {
        // hub 밖(file:// 직접 열람)이면 첫 폴부터 실패하고 배지도 없다 — 정상 동작.
        // 배지가 이미 떠 있는데 실패가 이어지면 그 배지는 낡은 것이다.
        failStreak += 1;
        console.warn('[projects-map] 활성 세션 조회 실패 (' + failStreak + '회):', e);
        if (failStreak >= 2) { setStale(true); }
      });
  }

  // mermaid 렌더 완료 시점을 이 스크립트가 알 수 없다 — 초반엔 촘촘히, 이후엔 주기적으로
  // 다시 그린다. 매 회 배지를 지우고 새로 만들므로 늦게 뜬 SVG 도 다음 회차에 잡힌다.
  [300, 1200, 2500].forEach(function (ms) { setTimeout(poll, ms); });
  setInterval(function () { if (!document.hidden) poll(); }, POLL_MS);
})();
</script>
"""


def vscode_href(path):
    """절대경로 → `vscode://file{인코딩}` 링크. render_node 의 vscode_href 산출과 동일 규약."""
    quoted = urllib.parse.quote(os.path.expanduser(str(path)), safe="/")
    return "vscode://file" + quoted


CLICK_SCRIPT_TMPL = """
<script>
(function () {
  var NOTE_HREF = "__NOTE_HREF__";
  var PROJECTS_HREF = "__PROJECTS_HREF__";

  document.getElementById('btn-note').addEventListener('click', function () {
    location.href = NOTE_HREF;
  });
  document.getElementById('btn-projects-md').addEventListener('click', function () {
    location.href = PROJECTS_HREF;
  });

  // Issue398: note 박스 클릭 → VSCode 오픈은 제거했다 — 클릭은 이제 인라인 편집 진입이다.
  //   (구 Issue305 연장 동작. VSCode 로 열려면 헤더의 📝 버튼이 단일 진입점.)

  // Issue375: 맵 배경(#map-canvas) 전역 클릭 → Projects.md 는 제거했다.
  //   맵이 화면 대부분을 차지해 "빈 곳"이 사실상 페이지 전체였고, 노드를 살짝
  //   빗나간 클릭·드래그·확대 조작까지 전부 VSCode 를 여는 오작동으로 읽혔다.
  //   Projects.md 열기는 헤더의 🗂️ 버튼(btn-projects-md)이 단일 진입점이다.
})();
</script>
"""


# Issue398: note 박스 인라인 편집 — 저장 버튼 없이 초단위 자동 동기화.
#   input → .syncing(왼쪽 바 숨김) → 1초 throttle 로 POST /projects-map/note → 성공 1초 뒤
#   바 복귀(= 저장됨 신호). '.' 입력은 즉시 flush + 즉시 복귀(1초 대기 생략). 실패 시 .sync-err 유지 — 내용은
#   브라우저 DOM 에 남아 있으므로 다음 입력·pagehide sendBeacon 이 재시도한다.
#   직렬화는 렌더 DOM → md 역변환(li → "* ", 그 외 블록 → 평문 줄) — read_note 가
#   지원하는 부분집합(bullet·문단)과 정확히 왕복한다.
# Issue631: «프로젝트 그룹» 패널 — `data/groups.yml` 현황(= `/fpm-group --list`)을 맵 위에서 보고 팝업으로
#   추가·수정·삭제한다. 데이터는 맵 재빌드와 무관하게 열 때마다 `GET /projects-map/groups` 로 읽고, 쓰기는
#   `POST /projects-map/groups` → `sh/pm-group`(스키마 검증) 경유다 — 이 파일이 groups.yml 을 직접 읽지 않는다.
GROUPS_PANEL_HTML = """
<style>
  #groups-panel { margin: 1rem 0; padding: 0.6rem 1.1rem 0.9rem; border: 1px solid #d8d8d0;
    border-radius: 8px; background: #f6f9fc; }
  #groups-panel > summary { cursor: pointer; font-weight: 600; }
  #groups-panel .g-bar { display: flex; align-items: center; gap: 0.6rem; margin: 0.6rem 0; }
  #groups-panel .g-add { border: 1px solid #8aa; background: #fff; border-radius: 6px;
    padding: 0.2rem 0.7rem; cursor: pointer; font-size: 0.9rem; }
  #groups-panel .g-card { border: 1px solid #d3dbe3; border-radius: 8px; padding: 0.5rem 0.8rem;
    margin: 0.5rem 0; background: #fff; }
  #groups-panel .g-head { display: flex; align-items: baseline; gap: 0.6rem; }
  #groups-panel .g-name { font-weight: 700; }
  #groups-panel .g-desc { color: #666; font-size: 0.9rem; flex: 1; }
  #groups-panel .g-btn { border: none; background: none; cursor: pointer; font-size: 1rem; padding: 0 0.2rem; }
  #groups-panel .g-members { display: flex; flex-wrap: wrap; gap: 0.3rem 0.5rem; margin-top: 0.35rem; }
  .g-chip { display: inline-flex; align-items: center; gap: 0.25rem; font-size: 0.85rem; padding: 0.05rem 0.5rem;
    border: 1px solid #c9d3dc; border-radius: 999px; background: #eef3f8; color: inherit; text-decoration: none; }
  #groups-panel .g-msg { color: #888; font-size: 0.9rem; }
  #group-modal { border: 1px solid #aaa; border-radius: 10px; padding: 1rem 1.2rem; width: min(560px, 92vw);
    background: #fff; color: #222; }
  #group-modal::backdrop { background: rgba(0,0,0,0.4); }
  #group-modal h2 { margin: 0 0 0.6rem; font-size: 1.1rem; }
  #group-modal label { display: block; font-size: 0.85rem; margin: 0.6rem 0 0.15rem; color: #555; }
  #group-modal input[type=text] { width: 100%; box-sizing: border-box; padding: 0.3rem 0.5rem; font-size: 0.95rem; }
  #group-modal .gm-sel { list-style: none; margin: 0.2rem 0; padding: 0; max-height: 180px; overflow: auto;
    border: 1px solid #ddd; border-radius: 6px; }
  #group-modal .gm-sel li { display: flex; align-items: center; gap: 0.3rem; padding: 0.15rem 0.5rem; font-size: 0.9rem; }
  #group-modal .gm-sel li span { flex: 1; }
  #group-modal .gm-pick { max-height: 150px; overflow: auto; border: 1px solid #ddd; border-radius: 6px; margin-top: 0.2rem; }
  #group-modal .gm-pick div { padding: 0.12rem 0.5rem; font-size: 0.88rem; cursor: pointer; }
  #group-modal .gm-pick div:hover { background: #eef3f8; }
  #group-modal .gm-err { color: #c0392b; font-size: 0.88rem; white-space: pre-wrap; min-height: 1.2em; margin-top: 0.5rem; }
  #group-modal .gm-act { display: flex; justify-content: flex-end; gap: 0.5rem; margin-top: 0.6rem; }
  #group-modal button { padding: 0.25rem 0.9rem; cursor: pointer; }
  @media (prefers-color-scheme: dark) {
    #groups-panel { background: #1c2128; border-color: #3a3b40; }
    #groups-panel .g-add { background: #2a2f36; color: #ddd; border-color: #556; }
    #groups-panel .g-card { background: #22262d; border-color: #3a3b40; }
    #groups-panel .g-desc { color: #aaa; }
    .g-chip { background: #2a3340; border-color: #44505e; }
    #group-modal { background: #24262b; color: #ddd; border-color: #555; }
    #group-modal label { color: #aaa; }
    #group-modal .gm-sel, #group-modal .gm-pick { border-color: #444; }
    #group-modal .gm-pick div:hover { background: #2a3340; }
  }
</style>
<details id="groups-panel" open>
  <summary>👥 프로젝트 그룹 <span id="g-count"></span></summary>
  <div class="g-bar"><button type="button" class="g-add" id="g-add">＋ 그룹 추가</button>
    <span class="g-msg" id="g-msg">불러오는 중…</span></div>
  <div id="g-list"></div>
</details>
<dialog id="group-modal">
  <h2 id="gm-title">그룹</h2>
  <label for="gm-name">이름 (소문자 kebab, 프로젝트명과 겹치지 않게)</label>
  <input type="text" id="gm-name" autocomplete="off">
  <label for="gm-desc">설명</label>
  <input type="text" id="gm-desc" autocomplete="off">
  <label>구성원 — 순서가 의미를 가짐 (2개 이상)</label>
  <ul class="gm-sel" id="gm-sel"></ul>
  <input type="text" id="gm-filter" placeholder="프로젝트 검색해서 추가… (번호·이름)" autocomplete="off">
  <div class="gm-pick" id="gm-pick"></div>
  <div class="gm-err" id="gm-err"></div>
  <div class="gm-act"><button type="button" id="gm-cancel">취소</button>
    <button type="button" id="gm-save">저장</button></div>
</dialog>
"""

GROUPS_SCRIPT = """
<script>
(function () {
  var panel = document.getElementById('groups-panel');
  if (!panel) return;
  var $ = function (id) { return document.getElementById(id); };
  var state = { groups: {}, projects: {} }, editing = null, sel = [];
  var modal = $('group-modal');

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function pname(id) { return state.projects[id] || '?'; }

  function post(body) {
    return fetch('/projects-map/groups', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); });
  }

  function render() {
    var names = Object.keys(state.groups), list = $('g-list');
    list.textContent = '';
    $('g-count').textContent = '(' + names.length + ')';
    $('g-msg').textContent = names.length ? '' : '그룹이 없습니다';
    names.forEach(function (n) {
      var g = state.groups[n], card = el('div', 'g-card'), head = el('div', 'g-head');
      head.appendChild(el('span', 'g-name', n));
      head.appendChild(el('span', 'g-desc', g.desc || ''));
      var eb = el('button', 'g-btn', '✎'); eb.type = 'button'; eb.title = '수정';
      eb.onclick = function () { openModal(n); };
      var db = el('button', 'g-btn', '🗑'); db.type = 'button'; db.title = '삭제';
      db.onclick = function () { removeGroup(n); };
      head.appendChild(eb); head.appendChild(db);
      var mem = el('div', 'g-members');
      (g.members || []).forEach(function (id) {
        var a = el('a', 'g-chip', '#' + id + ' ' + pname(id));
        a.href = '/open-prj?id=' + encodeURIComponent(id);
        mem.appendChild(a);
      });
      card.appendChild(head); card.appendChild(mem); list.appendChild(card);
    });
  }

  function load() {
    return fetch('/projects-map/groups').then(function (r) { return r.json(); }).then(function (j) {
      if (j.error) { $('g-msg').textContent = '⚠️ ' + j.error; return; }
      state = j; render();
    }).catch(function () { $('g-msg').textContent = '⚠️ hub 서버 미응답'; });
  }

  function renderSel() {
    var ul = $('gm-sel'); ul.textContent = '';
    sel.forEach(function (id, i) {
      var li = el('li'); li.appendChild(el('span', null, '#' + id + ' ' + pname(id)));
      [['↑', -1], ['↓', 1]].forEach(function (d) {
        var b = el('button', null, d[0]); b.type = 'button';
        b.onclick = function () {
          var j = i + d[1]; if (j < 0 || j >= sel.length) return;
          var t = sel[i]; sel[i] = sel[j]; sel[j] = t; renderSel();
        };
        li.appendChild(b);
      });
      var x = el('button', null, '×'); x.type = 'button';
      x.onclick = function () { sel.splice(i, 1); renderSel(); renderPick(); };
      li.appendChild(x); ul.appendChild(li);
    });
    if (!sel.length) ul.appendChild(el('li', null, '구성원 없음 — 아래에서 검색해 추가'));
  }

  function renderPick() {
    var q = $('gm-filter').value.trim().toLowerCase(), box = $('gm-pick'); box.textContent = '';
    Object.keys(state.projects).forEach(function (id) {
      if (sel.indexOf(id) >= 0) return;
      var label = '#' + id + ' ' + state.projects[id];
      if (q && label.toLowerCase().indexOf(q) < 0) return;
      var d = el('div', null, label);
      d.onclick = function () { sel.push(id); renderSel(); renderPick(); };
      box.appendChild(d);
    });
  }

  function openModal(name) {
    editing = name;
    var g = name ? state.groups[name] : { desc: '', members: [] };
    $('gm-title').textContent = name ? '그룹 수정 — ' + name : '그룹 추가';
    $('gm-name').value = name || ''; $('gm-name').readOnly = !!name;
    $('gm-desc').value = g.desc || '';
    sel = (g.members || []).slice(); $('gm-filter').value = ''; $('gm-err').textContent = '';
    renderSel(); renderPick();
    if (modal.showModal) modal.showModal(); else modal.setAttribute('open', '');
  }
  function closeModal() { if (modal.close) modal.close(); else modal.removeAttribute('open'); }

  function save() {
    var body = { op: editing ? 'set' : 'add', name: $('gm-name').value.trim(),
                 desc: $('gm-desc').value.trim(), members: sel };
    $('gm-err').textContent = '';
    post(body).then(function (r) {
      if (!r.ok) { $('gm-err').textContent = r.j.error || '저장 실패'; return; }
      closeModal(); load();
    }).catch(function () { $('gm-err').textContent = 'hub 서버 미응답'; });
  }

  function removeGroup(name) {
    if (!window.confirm('그룹 "' + name + '" 을(를) 삭제할까요?\\n구성원 프로젝트는 그대로 남고 그룹 정의만 사라집니다.')) return;
    post({ op: 'rm', name: name }).then(function (r) {
      if (!r.ok) { window.alert('삭제 실패: ' + (r.j.error || '')); return; }
      load();
    });
  }

  $('g-add').onclick = function () { openModal(null); };
  $('gm-cancel').onclick = closeModal;
  $('gm-save').onclick = save;
  $('gm-filter').addEventListener('input', renderPick);
  load();
})();
</script>
"""

# Issue632: 접힘·펼침 상태 영속 — 페이지의 모든 <details>(그룹·다이어그램 박스·미할당·숨김·텍스트 트리)를 localStorage 에 기억한다.
#   mermaid 는 display:none 안에서 크기를 못 재므로, 렌더가 끝난 뒤(또는 8초 뒤) 저장된 «접힘» 을 적용한다.
DETAILS_PERSIST_SCRIPT = """
<script>
(function () {
  var KEY = 'pmap.details.v1', saved = {}, applying = true;
  try { saved = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { saved = {}; }
  function keyOf(d) {
    if (d.id) return '#' + d.id;
    if (d.dataset.map) return 'map:' + d.dataset.map;
    var s = d.querySelector(':scope > summary');
    var up = d.parentElement && d.parentElement.closest ? d.parentElement.closest('details') : null;
    return (up ? keyOf(up) + '>' : '') + 'sum:' + (s ? s.textContent.trim().slice(0, 60) : '?');
  }
  function all() { return Array.prototype.slice.call(document.querySelectorAll('details')); }
  function apply() {
    all().forEach(function (d) {
      var k = keyOf(d);
      if (k in saved) d.open = !!saved[k];
    });
    applying = false;
  }
  document.addEventListener('toggle', function (e) {
    var d = e.target;
    if (applying || !d || d.tagName !== 'DETAILS') return;
    saved[keyOf(d)] = d.open;
    try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (err) { /* 저장 불가 환경 — 상태만 비영속 */ }
  }, true);
  var t0 = Date.now();
  (function wait() {
    var pend = document.querySelectorAll('pre.mermaid:not([data-processed])').length;
    if ((pend === 0 && Date.now() - t0 > 300) || Date.now() - t0 > 8000) { apply(); return; }
    setTimeout(wait, 150);
  })();
})();
</script>
"""

NOTE_EDIT_SCRIPT = """
<script>
(function () {
  var note = document.getElementById('note');
  if (!note || !note.isContentEditable) return;
  var dirty = false, timer = null, restoreT = null;

  function textOf(el) {
    return (el.textContent || '').replace(/\\u00a0/g, ' ').trim();
  }

  function serialize() {
    if (note.classList.contains('placeholder')) return '';
    var lines = [];
    Array.prototype.forEach.call(note.childNodes, function (n) {
      if (n.nodeType === 3) {              // 직접 타이핑된 bare 텍스트
        var t = n.textContent.trim();
        if (t) lines.push(t);
        return;
      }
      if (n.nodeType !== 1) return;
      if (n.tagName === 'UL' || n.tagName === 'OL') {
        Array.prototype.forEach.call(n.querySelectorAll('li'), function (li) {
          var t = textOf(li);
          if (t) lines.push('* ' + t);
        });
      } else {                             // p · div(Enter 로 생긴 블록) · 기타
        var t = textOf(n);
        if (t) lines.push(t);
      }
    });
    return lines.join('\\n');
  }

  function restore() {
    if (!dirty) note.classList.remove('syncing');
  }

  function flush(immediate) {
    if (timer) { clearTimeout(timer); timer = null; }
    dirty = false;
    fetch('/projects-map/note', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ md: serialize() })
    }).then(function (r) {
      if (!r.ok) throw new Error('http ' + r.status);
      note.classList.remove('sync-err');
      if (restoreT) clearTimeout(restoreT);
      if (immediate) restore();                       // '.' — 1초 대기 생략
      else restoreT = setTimeout(restore, 1000);      // 동기화 후 1초 뒤 왼쪽 바 복귀
    }).catch(function () {
      dirty = true;                                   // 미반영 — 다음 입력·pagehide 가 재시도
      note.classList.add('sync-err');
    });
  }

  note.addEventListener('focus', function () {
    if (note.classList.contains('placeholder')) {     // 폴백 문구는 실내용이 아니다
      note.classList.remove('placeholder');
      note.textContent = '';
    }
  });

  note.addEventListener('input', function (e) {
    dirty = true;
    note.classList.add('syncing');                    // 수정 순간 왼쪽 바 숨김
    if (e && typeof e.data === 'string' && e.data.indexOf('.') !== -1) {
      flush(true);                                    // 마침표 → 즉시 동기화·즉시 원복
      return;
    }
    if (!timer) timer = setTimeout(function () { timer = null; flush(false); }, 1000);
  });

  window.addEventListener('pagehide', function () {   // 마지막 키입력 1초 창 유실 방지
    if (!dirty || !navigator.sendBeacon) return;
    navigator.sendBeacon('/projects-map/note',
      new Blob([JSON.stringify({ md: serialize() })], { type: 'application/json' }));
  });
})();
</script>
"""


# Issue371: 노드 hover 팝업 — 프로젝트 축(이 맵)에서 이슈 축(이슈맵)으로 내려가는 통로.
#   이슈맵 유무(`issue_map`)는 hub `/projects-list` 에서 **런타임에** 받는다. 맵은 Projects.md
#   가 바뀔 때만 재생성되는데 이슈맵은 그보다 자주 생기고 낡으므로, 빌드 시점에 박으면
#   파일을 여는 순간 거짓이 된다 — 활성 세션 오버레이(Issue299)와 같은 판단이다.
#   판정 자체는 서버 `_issue_map_visible` 단일 지점이라 hub 카드·Project List 와 어긋나지 않는다.
POPUP_SCRIPT_TMPL = """
<script>
(function () {
  var HIDE_MS = 260;        // 노드 → 팝업으로 커서를 옮기는 유예. 0 이면 버튼을 누를 수 없다
  var REFRESH_MS = 60000;   // 이슈맵 유무는 초 단위로 변하지 않는다 — 세션 폴링(5s)과 다른 축
  var byId = null, pop = null, hideT = null, curId = null, curG = null;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  function ensurePop() {
    if (pop) return pop;
    pop = document.createElement('div');
    pop.id = 'prj-pop';
    pop.addEventListener('mouseenter', function () { clearTimeout(hideT); });
    pop.addEventListener('mouseleave', hide);
    document.body.appendChild(pop);
    return pop;
  }

  function load() {
    fetch('/projects-list', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        var m = {};
        (d.projects || []).forEach(function (p) { m[String(p.id)] = p; });
        byId = m;
        markNodes();
      })
      .catch(function () { /* hub 미가동 — 팝업만 안 뜬다. 맵 본체는 그대로 */ });
  }

  // ── Issue372: 노드 테두리 표식 (hover 없이 상시) ──────────────────────────────
  //   왼쪽 점선 = 이슈맵 **문서**가 있다 · 위쪽 점선까지 = **선수 관계 그래프**도 있다.
  //   hover 팝업만으로는 "어디에 관계도가 있나"를 맵 전체에서 훑을 수 없다.
  //   ⚠️ SVG `rect` 는 한 변만 파선으로 만들 수 없다(stroke-dasharray 는 둘레 전체에 적용).
  //   그래서 변마다 `<line>` 을 노드 `<g>` 에 얹는다 — 세션 배지가 `<text>` 를 얹는 것과
  //   같은 방식이고, `<foreignObject>` 라벨 클리핑에도 걸리지 않는다.
  var MARK_CLS = 'imap-mark';
  var MARK_COLOR = '#444';        // 노드 fill 은 프로젝트 파스텔색이라 어두운 선이 양 테마에서 읽힌다
  var lastMarkKey = null;

  function shapeOf(g) {
    // 세션 배지(<text>)가 붙으면 g 의 bbox 가 부푼다 → 도형 자신을 잰다
    return g.querySelector('rect, polygon, ellipse, circle, path') || g;
  }

  function markKey() {
    if (!byId) return null;
    var n = document.querySelectorAll('svg g.node').length;
    var f = 0, gph = 0;
    Object.keys(byId).forEach(function (k) {
      if (byId[k].issue_map_file) f++;
      if (byId[k].issue_map) gph++;
    });
    return n + '|' + f + '|' + gph;
  }

  function markNodes() {
    var key = markKey();
    if (key === null || key === lastMarkKey) return;
    lastMarkKey = key;
    document.querySelectorAll('.' + MARK_CLS).forEach(function (n) { n.remove(); });
    var NS = 'http://www.w3.org/2000/svg';
    document.querySelectorAll('svg g.node').forEach(function (g) {
      var id = prjIdOf(g);
      var p = id && byId[id];
      if (!p || !p.issue_map_file) return;
      var b;
      try { b = shapeOf(g).getBBox(); } catch (e) { return; }
      function line(x1, y1, x2, y2) {
        var l = document.createElementNS(NS, 'line');
        l.setAttribute('x1', x1); l.setAttribute('y1', y1);
        l.setAttribute('x2', x2); l.setAttribute('y2', y2);
        l.setAttribute('stroke', MARK_COLOR);
        l.setAttribute('stroke-width', '2');
        l.setAttribute('stroke-dasharray', '4 3');
        l.setAttribute('pointer-events', 'none');   // 노드 클릭(/open-prj)을 가리지 않는다
        l.setAttribute('class', MARK_CLS);
        g.appendChild(l);
      }
      line(b.x, b.y, b.x, b.y + b.height);                    // ② 왼쪽 — 맵 문서 있음
      if (p.issue_map) { line(b.x, b.y, b.x + b.width, b.y); } // ③ 위쪽 — 선수 관계 그래프도 있음
    });
  }

  // 노드 id 는 `mermaid-<ts>-flowchart-P{id}-{n}` (활성 세션 오버레이와 같은 규약).
  function prjIdOf(g) {
    var m = /flowchart-P([^-]+)-/.exec(g.id || '');
    return m ? m[1] : null;
  }

  function show(g, id) {
    var p = byId && byId[id];
    if (!p) return;   // 목록을 아직 못 받았거나 표에 없는 노드 → 팝업 없음
    var el = ensurePop();
    curId = id;
    // Issue372 3단. ② 는 링크를 건다 — 그래프가 비었다고 문서가 빈 것은 아니다
    //   (이슈 목록·완료 이력은 그대로 실려 있고 서버도 정상 serve 한다).
    var href = '/issue-map?cwd=' + encodeURIComponent(p.path);
    var btn;
    if (p.issue_map) {
      btn = '<a class="pp-btn" href="' + href +
        '" target="_blank" title="이 프로젝트의 이슈 의존 관계도 열기">🗺️ 이슈 맵</a>';
    } else if (p.issue_map_file) {
      btn = '<a class="pp-btn soft" href="' + href +
        '" target="_blank" title="선수 관계 없음 — 관계도는 비었지만 이슈 목록·완료 이력은 볼 수 있다">🗺️ 이슈 맵</a>';
    } else {
      btn = '<span class="pp-btn dim" title="이슈맵 없음 — /fpm-issue-map 으로 생성">🗺️ 이슈 맵</span>';
    }
    el.innerHTML = '<div class="pp-name">' + esc(p.name) +
      '<span class="pp-id">#' + esc(p.id) + '</span></div>' + btn;
    el.style.display = 'block';
    curG = g;
    place();
  }

  // 좌표 계산을 show 에서 떼어낸 이유 — 스크롤·리사이즈 때 **닫는 대신 따라가게** 하려면
  //   같은 계산이 두 곳에서 필요하다. (닫는 방식은 스크롤 직후 막 연 팝업까지 지웠다)
  function place() {
    if (!pop || !curG || pop.style.display === 'none') return;
    var r = curG.getBoundingClientRect();
    var left = Math.min(Math.max(4, r.left + r.width / 2 - pop.offsetWidth / 2),
                        window.innerWidth - pop.offsetWidth - 4);
    var top = r.top - pop.offsetHeight - 8;
    if (top < 4) { top = r.bottom + 8; }   // 위쪽 공간이 없으면 아래로 뒤집는다
    pop.style.left = left + 'px';
    pop.style.top = top + 'px';
  }

  function hide() {
    clearTimeout(hideT);
    curId = null;
    curG = null;
    if (pop) pop.style.display = 'none';
  }

  document.addEventListener('mouseover', function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    if (t.closest('#prj-pop')) { clearTimeout(hideT); return; }
    var g = t.closest('svg g.node');
    if (!g) return;
    var id = prjIdOf(g);
    if (!id) return;
    clearTimeout(hideT);
    if (id !== curId) show(g, id);
  });

  // ⚠️ mouseout 은 **노드 안 자식끼리 옮겨 다닐 때도** 발동한다(라벨 → 테두리 → 배경).
  //   target 만 보고 숨기면 커서가 노드 위에 그대로 있는데 팝업이 스스로 닫힌다(실측).
  //   그래서 "어디로 나갔는가"(relatedTarget)를 보고 노드·팝업 **밖으로** 나간 경우만 닫는다.
  function inZone(el) {
    return !!(el && el.closest && (el.closest('svg g.node') || el.closest('#prj-pop')));
  }

  document.addEventListener('mouseout', function (e) {
    if (!inZone(e.target)) return;
    if (inZone(e.relatedTarget)) return;   // 노드↔팝업 내부 이동 — 유지
    clearTimeout(hideT);
    hideT = setTimeout(hide, HIDE_MS);
  });

  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); });
  // 스크롤·리사이즈로 노드가 움직이면 팝업도 따라간다. capture 로 내부 스크롤 컨테이너까지 받는다
  window.addEventListener('scroll', place, true);
  window.addEventListener('resize', place);

  load();
  setInterval(load, REFRESH_MS);
  // mermaid 렌더 완료 시점을 알 수 없다 — 초반엔 촘촘히, 이후 주기적으로 다시 얹는다.
  //   markNodes 는 key(노드 수·신호 수)가 그대로면 즉시 반환하므로 반복 비용이 없다.
  [400, 1400, 2600, 4200].forEach(function (ms) { setTimeout(markNodes, ms); });
  setInterval(markNodes, 5000);
})();
</script>
"""


# Issue726 ③: «📡 토픽 구독» 오버레이 — aoa-mq 토픽 구독(prj3#Issue1287) 중 prj 간 구독을 맵 위에 선으로 긋는다.
#   데이터는 hub `GET /topics-data` 의 `prj_edges`(토픽 소유 prj → 채널 prj) 하나뿐이다 — 등록부·엔진을 여기서 읽지
#   않는다(판정은 엔진, 엣지 계산은 hub topics.py). 맵 재빌드와 무관하게 열 때마다 읽는다. 쓰기 경로 없음(GET 전용).
#   노드 탐색은 활성 세션 오버레이와 같은 규칙(`g.node[id*="flowchart-P{id}-"]`) — 두 노드가 **같은 맵(svg)** 에 있을 때만
#   선을 긋고, 아니면 범례에 «맵에 없음» 으로 남긴다. 선은 노드 아래에 깔아(svg 첫 자식) 라벨을 가리지 않는다.
TOPIC_PANEL_HTML = """
<style>
  #topic-overlay { margin: 1rem 0; padding: 0.5rem 1.1rem 0.7rem; border: 1px solid #d8d8d0;
    border-radius: 8px; background: #faf7fc; }
  #topic-overlay > summary { cursor: pointer; font-weight: 600; }
  #topic-overlay .t-bar { display: flex; align-items: center; gap: 0.6rem; margin: 0.4rem 0; font-size: 0.9rem; }
  #topic-legend ul { margin: 0.2rem 0; padding-left: 1.2rem; font-size: 0.88rem; }
  #topic-legend .t-miss, #topic-legend .t-out { color: #888; }
  #topic-legend .t-err { color: #c0392b; }
  #topic-legend code { font-size: 0.85rem; }
  .topic-line { fill: none; stroke: #8e44ad; stroke-width: 2; stroke-dasharray: 6 4; opacity: 0.75; }
  @media (prefers-color-scheme: dark) {
    #topic-overlay { background: #241f29; border-color: #3a3b40; }
    .topic-line { stroke: #c39bd3; }
  }
</style>
<details id="topic-overlay" open>
  <summary>📡 토픽 구독 (prj 간) <span id="topic-count"></span></summary>
  <div class="t-bar"><label><input type="checkbox" id="topic-toggle" checked> 맵에 구독 선 보기</label>
    <a href="/mq?tab=topics" target="fpm-mq" title="구독 편집 — /mq 구독 탭">📮 구독 편집</a></div>
  <div id="topic-legend">불러오는 중…</div>
</details>
"""

TOPIC_SCRIPT = r"""
<script>
(function () {
  var SVG_NS = 'http://www.w3.org/2000/svg';
  var KEY = 'projects-map.topic-lines';
  var DATA = null;
  function esc(t) {
    return String(t == null ? '' : t).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  // 엣지 → 그릴 선(같은 맵·같은 쌍은 1개로 묶음) + 맵에 없는 엣지. present(svg, prjId) 는 그 맵에 노드가 있는가
  function plan(edges, svgs, present) {
    var lines = [], missing = [], idx = {};
    (edges || []).forEach(function (e) {
      var placed = false;
      (svgs || []).forEach(function (svg, si) {
        if (!present(svg, e.from) || !present(svg, e.to)) return;
        placed = true;
        var k = si + '|' + e.from + '|' + e.to;
        if (!idx[k]) { idx[k] = { svg: svg, from: e.from, to: e.to, topics: [], grades: [] }; lines.push(idx[k]); }
        if (idx[k].topics.indexOf(e.topic) < 0) idx[k].topics.push(e.topic);
        if (idx[k].grades.indexOf(e.grade) < 0) idx[k].grades.push(e.grade);
      });
      if (!placed) missing.push(e);
    });
    return { lines: lines, missing: missing };
  }
  function legendHtml(d, p) {
    if (!d || !d.ok) return '<span class="t-err">구독 등록부를 읽지 못했다 — ' + esc((d && d.error) || 'hub 응답 없음') + '</span>';
    if (d.empty) return '등록부 없음 또는 비어 있음 — 토픽·구독이 아직 없다';
    var pe = d.prj_edges || {}, ed = pe.edges || [], od = pe.outside || [];
    if (!ed.length && !od.length) return 'prj 간 구독 없음 — 명시 구독이 없다(암묵 구독 depends·origin 은 선으로 그리지 않는다)';
    var miss = {};
    ((p && p.missing) || []).forEach(function (e) { miss[e.sub] = 1; });
    var li = ed.map(function (e) {
      return '<li' + (miss[e.sub] ? ' class="t-miss"' : '') + '>prj' + esc(e.from) + ' → prj' + esc(e.to) + ' · <code>'
        + esc(e.topic) + '</code> [' + esc(e.grade) + ']' + (miss[e.sub] ? ' — 맵에 없음(두 노드가 같은 맵에 없다)' : '') + '</li>';
    }).concat(od.map(function (o) {
      return '<li class="t-out"><code>' + esc(o.topic) + '</code> → <code>' + esc(o.channel) + '</code> — ' + esc(o.reason) + '</li>';
    }));
    return '<ul>' + li.join('') + '</ul>';
  }
  function nodeOf(svg, id) { return svg.querySelector('g.node[id*="flowchart-P' + id + '-"]'); }
  function center(svg, g) {
    var bb = g.getBBox(), pt = svg.createSVGPoint();
    pt.x = bb.x + bb.width / 2; pt.y = bb.y + bb.height / 2;
    return pt.matrixTransform(svg.getScreenCTM().inverse().multiply(g.getScreenCTM()));
  }
  function on() { try { return localStorage.getItem(KEY) !== '0'; } catch (e) { return true; } }
  function svgs() { return Array.prototype.slice.call(document.querySelectorAll('#map-canvas svg')); }
  function draw() {
    document.querySelectorAll('.topic-lines').forEach(function (n) { n.remove(); });
    var ed = (DATA && DATA.ok && DATA.prj_edges && DATA.prj_edges.edges) || [];
    var ss = svgs();
    var p = plan(ed, ss, function (svg, id) { return !!nodeOf(svg, id); });
    document.getElementById('topic-legend').innerHTML = legendHtml(DATA, p);
    document.getElementById('topic-count').textContent = DATA && DATA.ok ? '— 선 ' + p.lines.length + '개' : '';
    if (!on()) return p;
    p.lines.forEach(function (l, i) {
      var a, b;
      try { a = center(l.svg, nodeOf(l.svg, l.from)); b = center(l.svg, nodeOf(l.svg, l.to)); } catch (e) { return; }
      var mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      var g = document.createElementNS(SVG_NS, 'g');
      g.setAttribute('class', 'topic-lines');
      var mk = 'topic-arrow-' + i;
      g.innerHTML = '<defs><marker id="' + mk + '" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        + '<path d="M0,0 L10,5 L0,10 z" fill="#8e44ad"/></marker></defs>';
      var pl = document.createElementNS(SVG_NS, 'polyline');
      pl.setAttribute('class', 'topic-line');
      pl.setAttribute('points', a.x + ',' + a.y + ' ' + mid.x + ',' + mid.y + ' ' + b.x + ',' + b.y);
      pl.setAttribute('marker-mid', 'url(#' + mk + ')');
      var t = document.createElementNS(SVG_NS, 'title');
      t.textContent = 'prj' + l.from + ' → prj' + l.to + ' · ' + l.topics.join(', ') + ' [' + l.grades.join('·') + ']';
      pl.appendChild(t);
      g.appendChild(pl);
      l.svg.insertBefore(g, l.svg.firstChild);
    });
    return p;
  }
  // mermaid 렌더는 비동기다 — 노드가 생길 때까지 0.5초 간격으로 최대 20회 다시 긋는다
  function settle(n) {
    var p = draw();
    if (n > 0 && p && !document.querySelectorAll('#map-canvas svg g.node').length) setTimeout(function () { settle(n - 1); }, 500);
  }
  window.TopicOverlay = { plan: plan, legendHtml: legendHtml, draw: draw };
  var tg = document.getElementById('topic-toggle');
  tg.checked = on();
  tg.addEventListener('change', function () {
    try { localStorage.setItem(KEY, tg.checked ? '1' : '0'); } catch (e) { /* 저장 불가 — 이번 화면만 */ }
    draw();
  });
  fetch('/topics-data', { cache: 'no-store' })
    .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(function (d) { DATA = d; settle(20); })
    .catch(function (e) { DATA = { ok: false, error: 'hub /topics-data 실패 — ' + e.message }; draw(); });
})();
</script>
"""


def render_click_script(note_href, projects_href):
    return (CLICK_SCRIPT_TMPL
            .replace("__NOTE_HREF__", note_href)
            .replace("__PROJECTS_HREF__", projects_href))


def render_session_script(table):
    """활성 세션 오버레이 스크립트 — 경로→id 매핑만 빌드 시점에 박는다."""
    paths = {}
    for pid, meta in table.items():
        p = os.path.expanduser(meta["path"]).rstrip("/")
        if p:
            paths[p] = pid
    return SESSION_SCRIPT_TMPL.replace("__PRJ_PATHS__", json.dumps(paths, ensure_ascii=False))


def read_note(root):
    """Issue305: `{root}/_note.md` 를 읽어 (htm, md) 두 판을 돌려준다.

    파일이 없거나 내용이 비면 고정 문구로 폴백한다 — 공개 미러가 이 경로를 탄다.
    마크다운 전부를 지원하지 않는다: 메모는 bullet 과 짧은 문장이 전부이고,
    파서를 들이면 자동 생성물에 외부 의존이 생긴다. bullet 과 문단만 처리한다.
    """
    path = Path(root) / "_note.md"
    raw = ""
    if path.exists():
        raw = path.read_text(encoding="utf-8").strip()
    # Issue398: 박스 자체가 편집면 — 타이핑만으로 hub POST /projects-map/note 에 자동 저장.
    attrs = ('contenteditable="true" spellcheck="false" '
             'title="직접 수정 — 자동 저장 (_note.md)"')
    # Issue616: 메모는 «이 PC 사용자의 데이터» 다 — 제품 표면 최상단에 펼쳐 두지 않고 접어서 출처를 밝힌다.
    #   #note(편집면)는 <details> 안에 그대로 있어 자동 저장 JS(getElementById('note'))는 영향받지 않는다.
    def wrap(inner):
        return ('<details class="note-wrap"><summary>📝 내 메모 '
                '<small>(이 PC 전용 · _note.md — 공개 미러에는 실리지 않음)</small></summary>'
                + inner + '</details>')

    if not raw:
        return (wrap(f'<div id="note" class="placeholder" {attrs}>'
                     f'{html.escape(NOTE_PLACEHOLDER)}</div>'),
                NOTE_PLACEHOLDER)

    parts, bullets = [], []

    def flush():
        if bullets:
            parts.append("<ul>" + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    for line in raw.splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        m = re.match(r"^[*\-]\s+(.*)$", s)
        if m:
            bullets.append(html.escape(m.group(1)))
        else:
            flush()
            parts.append(f"<p>{html.escape(s)}</p>")
    flush()
    return (wrap(f'<div id="note" {attrs}>' + "".join(parts) + "</div>"), raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None, help="___pm 루트 경로 (기본: 스크립트 위치 기준 자동)")
    ap.add_argument("--projects", default=None, help="Projects.md 경로 (기본: {root}/Projects.md)")
    ap.add_argument("--out", default=None, help="출력 경로 (기본: {root}/Projects_map.htm)")
    ap.add_argument("--strict", action="store_true",
                    help="데드 루프·중복 정의 검출 시 종료코드 1 (기본: 경고만 하고 생성은 진행)")
    args = ap.parse_args()

    root = find_root(args.root)
    projects_path = Path(args.projects) if args.projects else root / "Projects.md"
    out_path = Path(args.out) if args.out else root / "Projects_map.htm"

    if not read_toggle(root):
        print("projects_map_setting.yml enabled=false — 생성 스킵(no-op)")
        return 0

    if not projects_path.exists():
        print(f"Projects.md 없음: {projects_path}", file=sys.stderr)
        return 1

    md_text = projects_path.read_text(encoding="utf-8")
    table = parse_table(md_text)
    maps = parse_maps(md_text)
    # Issue574: 숨김 절은 참조 해석·루프 검사 **전에** 뗀다 — 남겨 두면 `- "숨김"` 이 참조로 통과하고
    #   숨긴 노드가 검사 대상에 섞인다
    hidden = split_hidden(maps)
    _refixed = resolve_refs(maps)
    if not maps:
        print("# Project Map 섹션을 찾지 못함", file=sys.stderr)
        return 1

    # 데드 루프 감지 — 미할당 합성 노드가 섞이기 전(enforce_completeness 앞)에 검사한다.
    #   합성 노드는 생성기가 만든 것이라 사람이 고칠 결함이 아니다.
    #   Issue298: 순환은 맵별로, 중복 정의는 **맵을 가로질러** 검사한다 — 같은 프로젝트가
    #   서로 다른 맵에 실물로 정의되는 것이 실제 발생 패턴이고, 맵별로만 보면 놓친다.
    loop_lines = [f'참조로 볼 수 없어 그룹으로 처리: "{_lbl}" ({_why})' for _lbl, _why in _refixed]
    for _name, _roots in maps.items():
        rep = detect_dead_loops(_roots)
        rep["duplicates"] = {}          # 중복은 아래에서 전 맵 기준으로 다시 계산
        loop_lines += format_dead_loop_report(rep)
    #   Issue298 P1-6: 중복 정의는 결함이 아니다(다중 부모 = 정상). 목적 충돌만 정보로 알린다.
    loop_lines += format_dead_loop_report({"cycles": [], "purpose_conflicts": detect_purpose_conflicts(maps)})
    #   Issue298 P2: 참조를 간선으로 환원한 전체 그래프에서 맵을 건너뛰는 순환·자기 참조 검출.
    loop_lines += format_reference_report(detect_reference_cycles(maps))

    # Issue574: 숨김 절을 떼어 낸다. 숨김과 맵에 동시에 적힌 id 는 **그린다**(맵은 사람이 쓴 목적) —
    #   모순이므로 경고로 드러낸다. 조용히 한쪽을 고르면 어느 쪽이 의도인지 사람이 모른다.
    _drawn = set()
    for _roots in maps.values():
        _drawn |= collect_tree_ids(_roots)
    _both = [pid for pid in hidden if pid in _drawn]
    if _both:
        loop_lines.append(f"숨김 절과 맵에 동시에 적힘 — 그려진다: {', '.join('#' + x for x in _both)}"
                          " (숨길 것이면 맵에서, 그릴 것이면 숨김 절에서 지운다)")
    hidden = [pid for pid in hidden if pid not in _drawn]

    missing = enforce_completeness(maps, table, hidden)

    # Issue294: 표현은 mermaid flowchart. 텍스트 트리는 다이어그램이 못 뜨는 환경
    #   (런타임 미주입·CSP 차단)의 fallback 으로 <details> 안에 함께 싣는다.
    # Issue583: 박스(서브맵)마다 다이어그램 1장 — Main Map 참조 순서대로 위에서 아래로 쌓는다
    boxes = render_boxes(maps, table)
    canvas_html = []
    for name, src in boxes:
        head = name == MAIN_MAP
        title = "프로젝트 다이어그램" if head else name
        canvas_html.append(
            f'<details class="map-box{" map-head" if head else ""}" id="{box_anchor(name)}" open '
            f'data-map="{html.escape(name)}">'
            f'<summary class="map-box-title">{html.escape(title)}</summary>'
            + f'<pre class="mermaid">{html.escape(src)}</pre></details>')
    tree_html = "".join(
        f'<details open><summary>{html.escape(name)}</summary><ul>'
        + "".join(render_node(n, table) for n in roots) + "</ul></details>"
        for name, roots in maps.items()
    )

    note_html, note_md = read_note(root)

    # 제목 배경색 — prj1(이 저장소 자체) peacock color 를 그대로 쓴다. 하드코딩 대신
    # table 조회로 얻어, Projects.md 의 color 가 바뀌면 제목도 함께 따라간다.
    title_color = (table.get("1") or {}).get("color") or "#ffffdd"
    note_href = vscode_href(Path(root) / "_note.md")
    projects_href = vscode_href(projects_path)
    # Issue: 서버 합성 헤더(<div id=topbar> 안에 <header> 승격)는 flex 자식이라 절반 폭에
    #   그친다. builder 가 body 직속 canonical <header> 를 직접 방출하면 서버 합성이 no-op
    #   되고(전체 폭 full-bleed CSS 는 _normalize_hub_header_css 가 주입), 🔗 복사·닫기·hub
    #   링크 shim 은 클래스 기반이라 그대로 동작한다. 📝🗂️ 는 header-actions 우측에 배치.
    proj_label = html.escape(os.path.basename(str(root)))
    proj_cwd = html.escape(str(root))
    badge_onclick = (
        "event.preventDefault();fetch('/open-project',{method:'POST',"
        "headers:{'Content-Type':'application/json'},"
        f"body:JSON.stringify({{cwd:'{proj_cwd}'}})}})"
        ".then(function(r){return r.json();}).then(function(j){if(j&&j.error)"
        "alert('VSCode 열기 실패: '+j.error);})"
        ".catch(function(){alert('hub 서버 미응답 — VSCode 열기 실패');});"
    )
    topbar_html = (
        '<header>'
        '<a class="hub-link" href="/hub" target="fpm-hub" title="통합 모니터링 Hub">'
        '<img src="/fpm-icon.png" alt="Hub" style="height:1.2em;vertical-align:-0.25em;"></a>'
        f'<h1 style="background:{html.escape(title_color)};color:{text_on(title_color)};'
        'flex:0 0 auto;margin-right:auto;text-align:left;padding:0.25rem 0.7rem;'
        'border-radius:6px">Projects_map</h1>'
        '<nav class="header-actions">'
        '<button type="button" class="quick-btn" id="btn-note" title="_note.md 열기 (VSCode)">📝</button>'
        '<button type="button" class="quick-btn" id="btn-projects-md" title="Projects.md 열기 (VSCode)">🗂️</button>'
        f'<a class="proj-badge" href="#" title="클릭 → VSCode 로 {proj_label} 열기" '
        f'onclick="{badge_onclick}">\U0001F4C1 {proj_label}</a>'
        '<button type="button" class="close-btn" title="이 문서 탭 닫기" '
        'onclick="window.close()">✕</button>'
        '</nav>'
        '</header>'
    )

    # Issue298 P1-6: 미할당는 그래프 밖 리스트로. 링크는 유지해 바로 열 수 있게 한다.
    misc_html = ""
    if missing:
        items = []
        for pid in missing:
            meta = table.get(pid) or {}
            nm = html.escape(f'{meta.get("emoji","")} {meta.get("name", pid)}'.strip())
            # Issue299: 미할당도 세션은 뜬다 — 그래프에 없다고 배지까지 빠지면
            #   "지금 어디가 살아 있는가"에 구멍이 생긴다.
            items.append(f'<li><a href="/open-prj?id={html.escape(pid)}">{nm}</a> '
                         f'<span class="id-tag">#{html.escape(pid)}</span>'
                         f'<span class="sess-slot" data-prj="{html.escape(pid)}"></span></li>')
        misc_html = ('<details id="misc" open><summary><b>미할당 ' + str(len(missing)) + '건</b></summary>'
                     "아직 어느 목적에도 붙지 않은 프로젝트입니다. 결함이 아니라 "
                     "<b>목적 미할당 신호</b>이므로, 목적이 생기면 맵에 넣고 없으면 그대로 둡니다."
                     f'<ul class="misc-list">{"".join(items)}</ul></details>')

    # Issue574: 숨김은 접힘 목록으로만 — 그래프에서는 뺐지만 «어디 갔나» 를 찾을 수 있게 링크는 남긴다
    hidden_html = ""
    if hidden:
        items = []
        for pid in hidden:
            meta = table.get(pid) or {}
            nm = html.escape(f'{meta.get("emoji","")} {meta.get("name", pid)}'.strip())
            items.append(f'<li><a href="/open-prj?id={html.escape(pid)}">{nm}</a> '
                         f'<span class="id-tag">#{html.escape(pid)}</span>'
                         f'<span class="sess-slot" data-prj="{html.escape(pid)}"></span></li>')
        hidden_html = ('<details id="hidden"><summary><b>숨김 ' + str(len(hidden)) + '건</b> — '
                       "맵을 간추리려고 일부러 그리지 않는 프로젝트입니다(Projects.md <code>### 숨김</code>)."
                       f'</summary><ul class="misc-list">{"".join(items)}</ul></details>')

    warn_html = ""
    if loop_lines:
        items = "".join(f"<li>{html.escape(x)}</li>" for x in loop_lines)
        warn_html = ('<div class="deadloop"><b>⚠️ 확인 필요 '
                     f'{len(loop_lines)}건</b><ul>{items}</ul>'
                     "<small>데드 루프는 서로를 요구해 어느 쪽도 먼저 착수할 수 없는 상태로 "
                     "<b>결함</b>입니다. 목적 충돌은 같은 프로젝트에 서로 다른 목적이 적힌 "
                     "경우로 <b>정보</b>이며, 같은 프로젝트가 여러 목적에 필요한 것 자체는 "
                     "정상입니다. 상세: _doc_arch/projects-map-design.md</small></div>")

    body = [
        HTML_HEAD,
        topbar_html,
        warn_html,
        f'<div class="meta">프로젝트 {len(table)}건'
        + (f" · 미할당 편입 {len(missing)}건" if missing else "")
        + (f" · 숨김 {len(hidden)}건" if hidden else "")
        + " · 노드 클릭 → VSCode 로 열기 · 🗂️ 버튼 → Projects.md · note 박스 직접 수정 → _note.md 자동 저장</div>",
        note_html,                      # Issue305: 부제 바로 아래 고정 — 열자마자 보이게
        GROUPS_PANEL_HTML,              # Issue631: 프로젝트 그룹 패널 + 추가·수정·삭제 팝업
        "<!-- PROJECTS-MAP:MERMAID -->",
        '<div id="map-canvas">',
        *canvas_html,
        "</div>",
        "<!-- /PROJECTS-MAP:MERMAID -->",
        TOPIC_PANEL_HTML,               # Issue726: prj 간 토픽 구독 범례·토글
        misc_html,
        hidden_html,
        '<details id="text-tree"><summary>텍스트 트리 (필터·복사)</summary>',
        '<input id="filter" type="text" placeholder="프로젝트명 필터…">',
        "<!-- PROJECTS-MAP:TREE -->",
        tree_html,
        "<!-- /PROJECTS-MAP:TREE -->",
        "</details>",
        render_session_script(table),   # Issue299: 활성 세션 오버레이 (</body> 앞)
        TOPIC_SCRIPT,                   # Issue726: 토픽 구독 선 오버레이(GET /topics-data)
        GROUPS_SCRIPT,                  # Issue631
        DETAILS_PERSIST_SCRIPT,         # Issue632: 접힘 상태 영속
        POPUP_SCRIPT_TMPL,              # Issue371: 노드 hover → 이슈맵 진입 팝업
        render_click_script(note_href, projects_href),  # note/Projects.md 클릭 오픈
        NOTE_EDIT_SCRIPT,               # Issue398: note 인라인 편집 — 초단위 자동 동기화
        HTML_TAIL_SCRIPT,
    ]
    out_path.write_text("\n".join(body), encoding="utf-8")

    # Issue303: VSCode 탐색기에서 클릭 한 번으로 보기 위한 형제 .md.
    #   .htm 은 hub 서버가 serve 시점에 mermaid 런타임을 주입해야 그려지므로(Issue244)
    #   탐색기 클릭(= 텍스트 에디터)으로는 원시 소스만 보인다. .md 는 VSCode 기본
    #   마크다운 미리보기가 `bierner.markdown-mermaid` 로 직접 렌더하므로 서버·CDN 이
    #   모두 불필요하다. 상호작용(필터·복사·세션 배지)은 .htm 전용으로 남는다.
    md_path = out_path.with_suffix(".md")
    md_body = [
        "---",
        f"name: {md_path.stem}",
        'description: "Projects.md 트리에서 생성된 프로젝트 관계도 (자동 생성 — 직접 편집 금지)"',
        f"date: {datetime.date.today().isoformat()}",
        "---",
        "",
        f"> 자동 생성물입니다. 편집하지 마세요 — 소스는 [Projects.md](Projects.md) 의 `# 프로젝트 트리` 섹션이며,",
        f"> `python3 .claude/skills/projects-map/build_projects_map.py` 로 재생성됩니다.",
        ">",
        "> 필터·복사·활성 세션 배지가 필요하면 hub 판을 여세요 — <http://127.0.0.1:9876/projects-map>",
        "",
        f"프로젝트 {len(table)}건"
        + (f" · 미할당 편입 {len(missing)}건" if missing else "")
        + (f" · 숨김 {len(hidden)}건" if hidden else ""),
        "",
        # Issue305: htm 판과 같은 자리(부제 아래)에 `_note.md` 를 싣는다. 인용 블록으로
        #   감싸 자동 생성 본문과 수기 메모를 눈으로 구분한다.
        "\n".join(f"> {ln}" if ln.strip() else ">" for ln in note_md.splitlines()),
        "",
        "# 프로젝트 맵",
        "",
    ]
    # Issue583: htm 판과 같은 순서 — 머리(Main Map) 다음 서브맵마다 `## 이름` + mermaid 1장
    for name, src in boxes:
        if name != MAIN_MAP:
            md_body += [f"## {name}", ""]
        md_body += ["```mermaid", src, "```", ""]
    if loop_lines:
        md_body += [f"# ⚠️ 확인 필요 {len(loop_lines)}건", ""]
        md_body += [f"* {x}" for x in loop_lines]
        md_body += [""]
    if missing:
        md_body += [f"# 미할당 {len(missing)}건", "",
                    "아직 어느 목적에도 붙지 않은 프로젝트입니다. 결함이 아니라 목적 미할당 신호입니다.",
                    ""]
        for pid in missing:
            meta = table.get(pid) or {}
            nm = f'{meta.get("emoji","")} {meta.get("name", pid)}'.strip()
            path = meta.get("path", "")
            md_body.append(f"* {nm} `#{pid}`" + (f" — [{path}](vscode://file{path})" if path else ""))
        md_body += [""]
    if hidden:
        md_body += [f"# 숨김 {len(hidden)}건", "",
                    "맵을 간추리려고 일부러 그리지 않는 프로젝트입니다(Projects.md `### 숨김`).", ""]
        for pid in hidden:
            meta = table.get(pid) or {}
            md_body.append(f'* {meta.get("emoji","")} {meta.get("name", pid)}'.strip() + f" `#{pid}`")
        md_body += [""]
    md_path.write_text("\n".join(md_body), encoding="utf-8")

    print(f"Projects_map.htm 생성 완료 — 프로젝트 {len(table)}건, 미할당 편입 {len(missing)}건"
          + (f", 숨김 {len(hidden)}건" if hidden else ""))
    print(f"  형제 md: {md_path} (VSCode 탐색기 클릭 → 미리보기로 렌더)")
    if loop_lines:
        print(f"  ⚠️ 확인 필요 {len(loop_lines)}건:", file=sys.stderr)
        for x in loop_lines:
            print(f"    - {x}", file=sys.stderr)
    if missing:
        print(f"  미할당 id: {', '.join(missing)}")
    print(f"  출력: {out_path}")
    # 결함이 있어도 산출물은 남긴다 — 맵이 사라지는 편이 더 나쁘다. --strict 만 종료코드로 알린다.
    if loop_lines and args.strict:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
