#!/usr/bin/env python3
"""issue-completion.py — «이 이슈는 완료인가» 판정 단일 지점 (prj3#Issue944)

⚠️ 글로벌 SCAR 변경 가드 (prj3#Issue46): 본 파일은 모든 프로젝트가 공유. cwd ≠ ~/.claude 면
  즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리. 설계 SSOT: ~/.claude/_doc_arch/fbot-arch.md
  «완료 판정 단위» · ~/.claude/_doc_arch/issue-concurrency.md «완료 표기 경고» · 절차: ~/.claude/rules/global-scar-change-rules.md

소비처 — 규칙을 복제하지 않고 이 모듈을 불러 쓴다:
  * `hooks/fbot-lead.py` — sweep·회수의 배분 완료 판정(`issue_completed_in` 을 그 이름 그대로 다시 내보낸다)
  * `sh/issue-tx.py` — `move --to 완료`·`commit --issues` 의 완료 표기 경고(`done_unmarked`)
종전엔 fbot-lead 안에 있었다. issue-tx 가 같은 판정으로 «완료 섹션에 옮겼는데 sweep 이 못 보는 블록» 을 알리도록
뽑았다 — fbot-lead 를 통째로 import 하면 4.6k 줄 CLI(타 세션이 상시 고치는 파일)에 이슈 트랜잭션 도구가 묶인다.

⚠️ 같은 규칙의 zsh 판 `~/.bin/fpm-do` `is_completed` 가 따로 있다(언어가 달라 공유 불가). 둘의 일치는
[test-issue-completion-contract.py](../test-issue-completion-contract.py) 가 사례표로 지킨다 — 여기를 고치면 그쪽도.
"""
import os
import re

# 해시 기록 표기 — `~/.bin/fpm-do` 의 `HASH_RE` 와 **같은 식**이어야 한다(prj3#Issue693_2).
#   `commit: `abc1234`` (헤더 관행) · `* Hash: abc1234` (양식 SSOT 본문). 대소문자 무시.
# 🔧 prj3#Issue790 — `<repo>:<hash>` 접두를 선택적으로 인정한다(prj16 `public-path-rules.md` 규약
#   `commit: public:45688ee`). prj3#Issue1372_4 — `~/.bin/fpm-do` 의 `HASH_RE`·`completed_block`·`extract_hash` 도 같은 접두를 인정한다
#   (extract_hash 는 접두를 떼고 해시만 낸다). 두 판의 일치는 hooks/test-issue-completion-contract.py 사례표가 지킨다.
ISSUE_HASH_RE = re.compile(r"(commit|hash):[ \t]*`?(?:[a-z0-9_-]+:)?[a-f0-9]{7,40}", re.I)

# 헤더 완료 신호 — `✅`(prj3 관행) · `완료:`(prj82 등) · `해결:`(prj3 관행) · `commit:`(해시 기록·«commit: 없음 — 사유»)
DONE_SIGNALS = ("✅", "완료:", "해결:", "commit:")

# 블록 경계 = 다음 이슈 헤더(서브 `### Issue<N>_<M>` 포함) — fpm-do 와 같다.
#   업무 접수대장 `Request.md` 의 `## Req<N>:` 도 같은 블록이다 (prj3#Issue1096_3)
_ISSUE_HEAD_RE = re.compile(r"^#{2,}\s+(?:Issue|Req\d)")
_REQ_ID_RE = re.compile(r"^(?:prj[0-9]+[a-z0-9]*#)?Req\d+(?:_\d+)*$")


# prj3#Issue1284 — topic 맨 앞의 Req 지목(`Req42 처리 — …`·`prj7#Req42 x`·`Req42처리`). `_REQ_ID_RE` 는 `$` 앵커라 자유 문장을
#   못 잡아 Req 장부 대조 없이 topic 증적만으로 닫혔다. 번호 뒤 숫자가 이어지면 다른 번호다(greedy + `(?!\d)`)
_REQ_REF_RE = re.compile(r"^\s*(?:prj[0-9]+[a-z0-9]*#)?(Req\d+(?:_\d+)*)(?!\d)")

# Req 가 «아직 손이 가야 하는» 섹션 — `# 📥 접수`·`# 🚧 처리중`. 보류·완료·반려는 사람이 이미 처분한 자리다
_REQ_WAIT_SECTIONS = ("접수", "처리")


def req_ref(text: str):
    """topic·식별자가 맨 앞에서 지목한 Req 의 **장부 키**(`Req42`·`Req43_2`, prj 접두 제거) — 지목이 없으면 None (prj3#Issue1284)."""
    mo = _REQ_REF_RE.match(text or "")
    return mo.group(1) if mo else None


def section_of(lines, issue: str):
    """그 항목 헤더(`##`·`###`)가 속한 최상위 `# ` 섹션 줄 — 항목이 없으면 None (prj3#Issue1284)."""
    head_re = re.compile(r"^#{2,}\s+" + re.escape(issue) + r":")
    sec = None
    for ln in lines:
        if ln.startswith("# "):
            sec = ln.rstrip("\n")
        elif head_re.match(ln):
            return sec
    return None


_FBOTREQ_ID_RE = re.compile(r"fbotreq-\d+-[0-9a-f]+")


def req_header_requests(cwd: str, req: str):
    """Req 헤더(`## Req37: … (접수: …, 요청: fbotreq-…)`)가 싣는 인박스 요청 id 들 — 순서 유지·중복 제거 (prj3#Issue1387 ⓐ).

    서브(`Req37_1`)는 부모(`Req37`) 헤더를 읽는다 — 요청 출처는 `## Req<N>` 블록 머리에만 적힌다. 파일 부재·헤더 부재는 빈 목록.
    «배분 ↔ 요청 연결» 의 원장 쪽 근거를 헤더 텍스트에서 건지는 **단일 파서**다(fbot-lead `request_from_req_header` 가 부른다)."""
    key = (req or "").split("_", 1)[0]
    if not cwd or not key:
        return []
    try:
        with open(os.path.join(os.path.expanduser(cwd), "Request.md"), encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        return []
    head_re = re.compile(r"^##\s+" + re.escape(key) + r":")
    for ln in lines:
        if head_re.match(ln):
            out = []
            for x in _FBOTREQ_ID_RE.findall(ln):
                if x not in out:
                    out.append(x)
            return out
    return []


def req_waiting_in(cwd: str, req: str):
    """Req 가 대상 repo `Request.md` 의 접수·처리중 섹션에 있는가 — 3-state (prj3#Issue1284).

    True=접수·처리중(완료 이동 대기 후보) · False=보류·완료·반려 등 다른 섹션 · None=판독 불가(파일 부재·항목 없음)."""
    if not cwd or not req:
        return None
    try:
        with open(os.path.join(os.path.expanduser(cwd), "Request.md"), encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        return None
    sec = section_of(lines, req)
    if sec is None:
        return None
    return any(w in sec for w in _REQ_WAIT_SECTIONS)


def _ledger_key(issue: str) -> str:
    """장부 헤더 대조 키 — `prj7#Req42` 는 Request.md 의 `## Req42:` 다(접두 제거, prj3#Issue1284 2차 리뷰). Issue 는 그대로."""
    if ledger_file(issue) == "Request.md":
        return req_ref(issue) or issue
    return issue


def ledger_file(issue: str) -> str:
    """식별자 → 그 항목이 사는 파일 이름 — 판정 단일 지점 (prj3#Issue1096).

    `Req<N>` 은 업무 접수대장 `Request.md`, 그 밖은 시스템 개발 `Issue.md`. fpm-do(zsh)는 같은 규칙의 사본을 갖는다."""
    return "Request.md" if _REQ_ID_RE.match((issue or "").strip()) else "Issue.md"


def is_done_section(line: str) -> bool:
    """최상위 `# ` 헤딩이고 «완료» 를 담는가 — `# ✅ 완료`·`# 🏁 완료-해결순` 둘 다. 보류·취소·참고는 안 걸린다.
    완료 섹션명은 프로젝트마다 달라 정확 일치가 아니라 포함으로 본다."""
    return line.startswith("# ") and "완료" in line


def has_done_section(lines) -> bool:
    """대장에 최상위 `# …완료` 섹션이 하나라도 있는가 — 없으면 완료 판정이 불가능하다 (prj3#Issue1119).

    판정 계약(`# ` 최상위 + «완료» 포함)은 `is_done_section` 그대로다 — `## ✅ 완료` 같은 한 단계 깊은 섹션은
    넓혀 받지 않는다(`## Issue<N>: …완료…` 이슈 제목과 섞인다). 섹션이 없으면 «미완료» 가 아니라 «판정 불가»다."""
    return any(is_done_section(ln) for ln in lines)


def done_block(lines, issue: str):
    """완료 섹션 안의 그 이슈 블록(헤더 줄 포함 줄 목록) — 완료 섹션에 없으면 None.

    ``lines`` 는 개행을 떼었든(`split("\\n")`) 붙였든(`splitlines(keepends=True)`) 같다.
    `##`·`###` 둘 다 받는다 — 서브 이슈(`### Issue<N>_<M>:`)가 그 깊이를 쓴다. 블록은 다음 이슈 헤더에서 끝나므로
    서브의 해시가 부모 완료로 번지지 않는다."""
    head_re = re.compile(r"^#{2,}\s+" + re.escape(issue) + r":")
    in_done, block = False, None
    for ln in lines:
        if ln.startswith("# "):
            if block is not None:
                break
            in_done = is_done_section(ln)
            continue
        if not in_done:
            continue
        if _ISSUE_HEAD_RE.match(ln):
            if block is not None:
                break
            if head_re.match(ln):
                block = [ln]
            continue
        if block is not None:
            block.append(ln)
    return block


# prj3#Issue1325 — 서브 이슈 키(`Issue<N>_<M>`·`Req<N>_<M>`). issue-g 규칙6 «서브 완료는 표시만, 부모 종결 때 함께 이동» 이라
#   서브는 완료 섹션이 아니라 **제자리**(부모 묶음 쪽 섹션)에서 ✅ 를 단 채 남는다. 판정을 «완료 섹션 소속» 만으로 두면
#   서브 배분은 영원히 미완료다. 비서브 이슈는 이 예외를 받지 않는다(Issue944·1119 계약).
_SUB_KEY_RE = re.compile(r"^(?:Issue|Req)\d+(?:_\d+)+$")
# 제자리 완료로 읽지 않는 섹션 — 처분 자리(보류·취소·참고). 완료 섹션은 `done_block` 이 따로 본다
_NON_INPLACE_MARKS = ("보류", "취소", "참고")


def is_sub_key(issue: str) -> bool:
    return bool(_SUB_KEY_RE.match((issue or "").strip()))


def inplace_sub_block(lines, issue: str):
    """서브 이슈의 제자리 블록(헤더 줄 포함) — 완료·보류·취소·참고 섹션 밖에서 찾는다. 서브 키가 아니면 None (prj3#Issue1325)."""
    if not is_sub_key(issue):
        return None
    head_re = re.compile(r"^#{2,}\s+" + re.escape(issue) + r":")
    ok_sec, block = False, None
    for ln in lines:
        if ln.startswith("# "):
            if block is not None:
                break
            ok_sec = not is_done_section(ln) and not any(m in ln for m in _NON_INPLACE_MARKS)
            continue
        if not ok_sec:
            continue
        if _ISSUE_HEAD_RE.match(ln):
            if block is not None:
                break
            if head_re.match(ln):
                block = [ln]
            continue
        if block is not None:
            block.append(ln)
    return block


def block_completed(block) -> bool:
    """블록이 완료 신호를 달고 있는가 — 헤더에 `DONE_SIGNALS` 중 하나, 없으면 블록 어디든 `ISSUE_HASH_RE`.

    🔧 prj3#Issue693_2 — 헤더에 신호가 없어도 **블록에 해시가 기록**돼 있으면 완료다. 양식 SSOT
      (`___pm/data/template/Issue.md` «완료 형태»)는 헤더를 `(등록: …)` 만 두고 본문에 `* Hash: {commit-hash}` 를 적는다."""
    if not block:
        return False
    if any(t in block[0] for t in DONE_SIGNALS):
        return True
    return any(ISSUE_HASH_RE.search(ln) for ln in block)


def completed_in_lines(lines, issue: str) -> bool:
    """그 이슈가 완료 섹션에 있고 완료 신호를 달고 있는가 (prj3#Issue644 ⑥).

    서브 이슈(`Issue<N>_<M>`)는 완료 섹션이 아니어도 제자리 블록이 완료 신호를 달면 완료다 (prj3#Issue1325)."""
    block = done_block(lines, issue)
    if block is not None and block_completed(block):
        return True
    return block_completed(inplace_sub_block(lines, issue))


def done_unmarked(lines, issue: str) -> bool:
    """완료 섹션에 있는데 완료 판정을 통과하지 못하는가 — 종결 때 제목 표기를 빠뜨린 블록 (prj3#Issue944).

    sweep 은 이 블록을 영원히 미완료로 읽는다. 완료 섹션 밖·부재는 거짓(경고 대상이 아니다)."""
    block = done_block(lines, issue)
    return block is not None and not block_completed(block)


def issue_completed_in(cwd: str, issue: str):
    """그 이슈가 대상 repo(``cwd``)의 **완료 섹션**에 있고 완료 신호를 달고 있는가 (prj3#Issue644 ⑥).

    3-state — True=완료 · False=미완료 · None=**판정 불가**(대장 파일 접근 불가 — `Req<N>` 은 Request.md, Issue1096 ·
    **최상위 완료 섹션 없음** — `## ✅ 완료` 처럼 한 단계 깊은 양식 이탈, prj3#Issue1119).
    판정 규칙은 `~/.bin/fpm-do` 의 `completed_block`/`is_completed` 와 **같은 것**이다 — 둘이 갈리면
    "위임은 완료로 보는데 원장은 아니다" 같은 어긋남이 생긴다.
    """
    if not cwd or not issue:
        return None
    issue = _ledger_key(issue)
    path = os.path.join(os.path.expanduser(cwd), ledger_file(issue))
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        return None                      # 부재·권한 — **미완료로 단정하지 않는다**(부재와 미감지를 구별)
    if not has_done_section(lines):
        return None                      # 완료 섹션이 없으면 «미완료» 가 아니라 «판정 불가» — 기다려도 안 변한다(Issue1119)
    return completed_in_lines(lines, issue)


def issue_done_unmarked(cwd: str, issue: str):
    """``done_unmarked`` 의 파일 판독판 — 3-state (prj3#Issue968).

    True=완료 섹션에 있으나 완료 표기 누락 · False=그 외 · None=**판독 불가**(``issue_completed_in`` 과 같은 규칙 —
    최상위 완료 섹션 없음 포함, Issue1119).
    완료 판정 regex 는 확장하지 않는다(Issue944) — 감지·통지용이다.
    """
    if not cwd or not issue:
        return None
    issue = _ledger_key(issue)
    path = os.path.join(os.path.expanduser(cwd), ledger_file(issue))
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        return None
    if not has_done_section(lines):
        return None
    return done_unmarked(lines, issue)
