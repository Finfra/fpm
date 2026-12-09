---
title: issue-map
description: "Issue.md 를 파싱해 이슈 의존 관계도(Issue_map.htm)를 자립형 HTML 로 자동 생성. 화살표 색으로 착수 가능/차단을 표시하고 임계 경로·전이 트리거를 함께 렌더"
date: 2026-07-18
---

> ⚠️ **글로벌 SCAR 변경 가드** (Issue46)
>
> 본 스킬은 모든 프로젝트가 공유. 즉흥 수정 금지.
>
> * cwd ≠ `~/.claude/` → 즉시 수정 금지, `~/.claude/Issue.md` 이슈 등록 후 별도 세션에서 처리
> * 영속 설계 SSOT: (자기 자신이 SSOT)
> * 절차: `~/.claude/rules/global-scar-change-rules.md`

# 목적

`Issue.md` 는 이슈를 나열하지만 **무엇이 무엇을 막고 있는지**는 텍스트만으로 파악하기 어렵다. 본 스킬은 `Issue.md` 를 단일 SSOT 로 삼아 의존 관계도·임계 경로·착수 가능 여부를 한 장의 HTML(`Issue_map.htm`)로 생성한다.

산출물은 **fPm hub 렌더물이 아니라 프로젝트에서 지속 관리되는 독립 문서**다. 다이어그램을 SVG 로 선렌더해 파일 안에 넣으므로 서버·네트워크 없이 파일 하나로 열람된다.

nPTiR(`Issue.md`)을 쓰는 **모든 프로젝트**에서 사용 가능한 글로벌 SCAR 다 (Issue246 으로 prj58 로컬에서 승격).

# 트리거

* `/issue-map` 슬래시 커맨드
* "이슈맵 갱신", "issue map 만들어줘", "의존 관계도 다시 그려줘"
* 이슈 등록·종결 직후 지도 갱신이 필요할 때
* **자동 호출 (Issue253 종결 · Issue264 등록)**: `Issue_map.htm` 이 존재하는 프로젝트는 아래 두 경로에서 매번 자동 재생성됨 — 수동 실행은 등록·종결 사이클 밖에서 필요할 때만
    - `issue-closer-g` **3-2** 단계 — 이슈 종결 시 (Issue253)
    - `issue-reg-g` **5-1** 단계 — 이슈 등록 시 (Issue264). 등록이 노드·화살표를 늘리는 이벤트이므로 종결과 대칭 적용

# 실행

**nPTiR 루트(= `Issue.md` 가 있는 디렉토리)에서 실행**한다. 생성기는 cwd 기준으로 `Issue.md` 를 읽고 `Issue_map.htm` 을 쓴다.

## 생성기 경로 해석 (`$BIM` — 플러그인·글로벌 양쪽 지원, Issue316)

본 스킬은 **글로벌 SCAR(`~/.claude/skills/issue-map/`)** 와 **fpm-core 플러그인 번들(`${CLAUDE_PLUGIN_ROOT}/skills/fpm-issue-map/`)** 두 경로로 배포된다. 경로를 하드코딩하면 플러그인 전용 설치 환경(prj1 미설치 머신)에서 파일을 못 찾아 영구 실패한다 — 아래 resolver 를 **먼저 실행**해 `$BIM` 을 확정한 뒤 그것만 호출한다.

```bash
BIM=""
for c in "${CLAUDE_PLUGIN_ROOT:-/nonexistent}/skills/fpm-issue-map/build_issue_map.py" \
         "$HOME/.claude/skills/issue-map/build_issue_map.py"; do
  [ -f "$c" ] && { BIM="$c"; break; }
done
[ -n "$BIM" ] || { echo "issue-map 생성기 없음 (플러그인·글로벌 양쪽 부재) — 중단"; exit 1; }
```

* 우선순위: **플러그인 번들 → 글로벌**. 플러그인 설치 환경에서는 번들 사본이 배포 버전이므로 우선한다.
* 둘 다 없으면 **fail-loud 중단**. 손으로 mermaid 를 쓰는 등 규격 이탈 대체품을 만들지 않는다(fg1 실측 회귀 — Issue316).

```bash
# 기본 — Issue.md → Issue_map.htm 생성
python3 "$BIM"

# 파싱 결과만 확인 (파일 미생성) — 형식 오류 진단용
python3 "$BIM" --check

# 파싱·판정 결과를 JSON 으로 stdout 출력 (htm 미생성·mmdc 미호출) — 기계 소비용
python3 "$BIM" --json

# 교착(순환 대기) 진단만 출력 (파일 미생성)
python3 "$BIM" --deadlock

# 타 프로젝트를 조회하지 않음 (오프라인·속도 우선)
python3 "$BIM" --no-cross

# 핀봇 담당 배지 오버레이 (옵트인 — 배분 원장 읽기 전용 조인, Issue740)
python3 "$BIM" --fbot

# 경로 지정
python3 "$BIM" --issue Issue.md --out Issue_map.htm
```

생성 후 확인:

```bash
open -a Firefox "file://$PWD/Issue_map.htm"
```

# 입력 규약 (Issue.md)

파서는 글로벌 [`rules/issue-g.md`](../../rules/issue-g.md) 형식을 그대로 따른다. 확장 필드 2개(`* trigger:` · `* status:`)는 **선택**이며, 없으면 해당 표현만 생략된다 (Issue246 에서 `issue-g.md` 선택 필드로 편입).

| 요소 | 형식 | 용도 |
| :--- | :--- | :--- |
| 섹션 | `# ✅ 완료` · `# 🚧 진행중` · `# 📕 중요` · `# 📙 일반` · `# 📗 선택` | 노드 색상·상태 판정 |
| 제외 섹션 | `# ⏸️ 보류` · `# 🚫 취소` | **맵에서 제외** — 노드·표 양쪽에서 빠짐. 단 **미완료 활성 이슈가 `depends` 로 가리키는 보류·취소 이슈**는 회색 점선 유령 노드로만 남아 차단 사실을 보존 (Issue259) · ⏸️ 보류는 헤더 토글로 켤 수 있다 (Issue974 — 아래 «보류 포함 토글») |
| 이슈 | `## Issue7: 제목 (등록: ...)` | 노드 생성 |
| 서브 이슈 | `### Issue5_1: 제목` | 노드 생성 + **부모 암묵 의존**(depends 미선언 시) |
| 선행 | `* depends: Issue3, Issue5` | 화살표 생성 |
| 타 prj 선행 | `* depends: prj16#Issue42` | 대상 프로젝트 `Issue.md` 를 읽어 상태 판정 후 **점선 노드로 편입** (Issue252) |
| 트리거 (확장) | `* trigger: PR #1982 merge 완료` | 그 이슈로 들어오는 화살표의 **라벨** + 전이 트리거 표 항목 |
| 상태 메모 (확장) | `* status: PR #1982 OPEN · merge 대기` | 이슈 표의 상태 칸을 이 문구로 대체 |
| 간단 이슈 마커 | `## Issue260: 제목 (!) (등록: ...)` | **해결책 미정 = 착수 불가 노드.** 지도에 올려 `depends`/`trigger` 로 엮기 위해 번호만 받은 자리표시자이며 fix 대상이 아님(Issue268). 제목 그대로 title 문자열에 남아 노드 라벨에 노출됨(파서 동작 불변). 상세 규약: `rules/issue-g.md` 규칙2 |

`* trigger:` 는 **후행 이슈**에 적는다. ex) Issue14 에 `* trigger: PR #1982 merge 완료` 를 넣으면 `Issue1 → Issue14` 화살표에 그 문구가 붙는다.

**`depends` 를 적었다면 `trigger` 도 적는 것을 권장한다** (Issue248). `depends` 는 *연결의 존재*만 말하고, `trigger` 는 *그 연결이 풀리는 조건*을 말한다. 후자가 비면 화살표는 "막혀 있다"까지만 보여주고 **무엇을 해야 풀리는지**를 사람이 매번 이슈 본문에서 재추론해야 한다. 조건은 **관측·판정 가능**하게 쓴다.

* 좋음: `* trigger: prj1#Issue286 이 ✅ 완료 + commit hash 기록됨`
* 나쁨: `* trigger: 준비되면` (누가 언제 판정하는지 불명)

# 그래프 가지치기 — 무엇이 그래프에 남는가 (Issue247)

그래프는 **서로 이어진 남은 작업만** 보여준다. 두 부류가 그래프에서 빠진다.

| 제외 부류 | 조건 | 어디로 가는가 |
| :--- | :--- | :--- |
| **정리 완료** | 자신이 완료 + 후행이 없거나 전부 완료 | **문서에서 제외** (건수만 고지 — Issue250) |
| **미연결** | `depends` 화살표가 하나도 안 붙은 **미완료** 이슈 | **진행 전 이슈** 표 + 이슈 표(`그래프` 칸 = `미연결`) |

* 완료됐지만 후행이 미완료면 그 화살표가 "지금 착수 가능"을 뜻하므로 계속 표시된다
* 고립 노드를 빼는 이유: 의존 관계도는 **무엇이 무엇을 막는가**를 답하는 그림이다. 화살표 없는 노드는 그 질문에 기여하지 않으면서 시야만 먹는다

## 이슈 표 범위 (Issue250)

이슈 표에 남는 것은 **그래프 연동분 ∪ 미완료 전량**이다. `완료 && 그래프 미표시` 행은 뺀다 — 이슈맵은 "지금 무엇이 막혀 있나"를 답하는 문서이고, 그래프와 무관한 과거 완료 이슈를 매번 수백 행 다시 그릴 이유가 없다(prj3 실측: 240행·74KB → 8행·32KB).

* **미완료는 고립이든 아니든 전량 유지** — 잔여 작업 누락 금지
* 전이 트리거 표도 같은 필터를 탄다
* 전량(감사·이력 확인)이 필요하면 `--all`
* 상단 메타 줄의 `이슈 N건 · 완료 M건` 은 **항상 전체 실태**를 보여준다 — hub 카드 미완료 배지가 이 문구를 읽는다(prj1#Issue623 · 문구 변경 금지)

## 잔여 이슈가 0건이면 (Issue1039)

맵을 **지우지 않고** 쓴다 — 메타 줄은 `이슈 N건 · 완료 N건`, 관계도 자리는 «생략» 안내(`ISSUE-MAP:GRAPH` 안 `<svg` 없음 → hub 🗺️ 아이콘만 숨는다). 구 동작(Issue606(A))은 맵을 지워 배지가 0 이 아닌 `–` 가 됐다. 종결 절차([issue-closer-g](../../commands/issue-closer-g.md) 3-2)는 맵 존재 여부와 무관하게 매번 생성한다

## depends 연결이 0건이면

의존 관계도·임계 경로 **섹션 자체를 생략**하고 "진행 전 이슈" 목록만 렌더한다. 이때는 `mmdc` 를 아예 호출하지 않으므로 **mermaid-cli 미설치 환경에서도 이슈맵이 생성된다**.

전량 표시(정리 완료·미연결 모두 포함)가 필요하면 `--all` 을 붙인다.

```bash
python3 "$BIM" --all
```

# 기계 출력 `--json` (Issue436_3)

파싱·판정 결과를 stdout 에 **순수 JSON 1건**으로 출력한다. htm 을 생성하지 않고 mmdc 도 호출하지 않으므로 빠르고 무의존이다. 경고류는 전부 stderr 로 나간다. 소비처는 fbot-lead(착수 판정 재료) 등 — **판정은 htm 렌더와 동일 지점(`blocking_of`)을 공유**하므로 소비처가 착수 가능을 재판정하지 않는다.

```json
{"root": "<프로젝트 절대경로>", "generated": <epoch int>,
 "issues": [{"id": "Issue5", "title": "...", "section": "🚧 진행중",
             "state": "done|held|blocked|unknown|startable",
             "depends": ["Issue3", "prj1#Issue286"], "blocked_by": [], "startable": true,
             "edge_ids": ["Issue3->Issue5", "prj1#Issue286->Issue5"]}],
 "cross": [{"ref": "prj1#Issue286", "status": "done|blocked|unknown"}]}
```

* `startable` = 미완료이고 미해소 선행이 0인 이슈 (`state == "startable"` 과 동치)
* `edge_ids` = 이 이슈로 **들어오는** 엣지 id (`<선행>-><후행>`, depends 선언 순 · 선행 없으면 `[]`) — 엣지 id 의 단일 정의 지점(`edge_ids_of`). 배분 payload `graph_edges`·후행 착수 이벤트 `corr` 가 이 문자열을 그대로 쓴다 (Issue1236)
* `blocked_by` = 미완료 로컬 선행 + 미완료 타 prj 선행 + **미확인** 타 prj 선행. 미확인은 `startable` 이 아니다(거짓 안전 신호 금지)
* `held` = 보류·취소 유령 노드 — 기다려도 자동 해제되지 않음

# 후행 착수 이벤트 `--unlock` (Issue1236)

*"이 이슈가 끝나면 무엇이 풀리나"* — 선행이 완료되어 후행이 `startable` 로 **전이하는 순간**의 이벤트를 JSON 1건으로 출력한다 (htm 미생성). 판정은 `blocking_of` 를 «선행 완료 가정» 으로 한 번 더 부를 뿐이다. 계약 정본 [`_doc_arch/execution-graph-arch.md`](../../_doc_arch/execution-graph-arch.md).

```bash
python3 ~/.claude/skills/issue-map/build_issue_map.py --unlock Issue1
# {"closed": "Issue1", "events": [{"event": "successor-startable", "corr": "Issue1->Issue2",
#   "predecessor": "Issue1", "successor": "Issue2", "edge_ids": ["Issue1->Issue2"]}]}
```

* 전이하는 후행만 이벤트 — 다른 선행이 남은 합류 노드(마지막 선행에서만)·이미 완료·보류(유령) 후행은 제외
* `corr` = 엣지 id — 종결 알림과 후행 착수(`fbot-lead dispatch --from-graph` 의 payload `graph_edges`)를 잇는 상관 키
* 없는 이슈·이미 완료된 이슈는 거부(rc≠0, stdout 없음) — 빈 이벤트 목록으로 오독하지 않는다

# 핀봇 담당 오버레이 `--fbot` (Issue740)

*"이 이슈를 누가 맡았고 누가 시켰나"* 를 노드에 얹는다. 담당의 SSOT 는 **배분 원장**이다 — `Issue.md` 에 담당을 쓰지 않는다(정본: [fbot-org.md](../../_doc_arch/fbot-org.md) §이슈 축 연동 결정 1·3).

| 항목 | 규약 |
| :--- | :--- |
| 옵트인 | 기본 off — `Issue_map.htm` 은 공유 산출물이라 봇 명부가 새면 안 된다 |
| 원장 | `hooks/fbot-state.py` `aoa_dir()` 의 `registry.db` 를 `mode=ro` 로 연다(경로 해석 복제 금지 — `AOA_MEMORY_DIR` 존중) |
| 대상 배분 | `job.kind='fbot_dispatch'` 중 **아직 안 끝난 것**(`open`·`blocked`·`logged`·`deferred`) + **최근 3일** 종결분 — hub `FBOT_RECENT_SECS` 와 같은 창 |
| 이슈 매칭 | `payload.issue` 의 **선두 식별자**(`Issue47` · `718` · `prj5#Issue99 …`). 이슈 식별자로 시작하지 않는 topic 은 붙이지 않는다 |
| prj 판정 | `prj<N>#` 접두 > `payload.prj`(fbot-lead 가 cwd 로 해소한 **작업 위치**) > `payload.cwd` 가 맵 루트와 같음. 같은 번호는 prj 마다 있으므로 prj 가 맞을 때만 붙인다 |
| 노드 배지 | 봇 아이콘(`data/fbot/icons`, 없으면 색 점) + bot_id(`fbot-` 생략) + 배분 사인(⏳ ✓ ⛔ ⌇ ✕ ▪ ⏸ — hub 와 동일). 워커당 1개, 노드당 2개 + `+k` |
| 표 | 이슈 목록에 **담당(fbot)** 열 — 사인 · 전체 bot_id · `← 배분자` · 상대시각 |
| 원장 부재·읽기 실패 | **오류 exit 아님** — stderr 1줄(`ℹ️ fbot 오버레이 생략 — …`) 후 오버레이만 빠진 맵 생성 |
| `--json --fbot` | 최상위 `fbot` 키만 **추가**(`{ok, reason, db, window_secs, issues: {IssueN: [{worker, owner, status, sign, created_at, dispatch_id, role, color}]}}`). `--fbot` 없는 `--json` 은 기존 4키 그대로(fbot-lead 소비 계약 불변) |

## 토픽 구독 표식 (prj3#Issue1299)

*"선행이 닫히면 이 후행이 자동 배분되는가"* 를 화살표 라벨에 얹는다. `* on-unlock: dispatch role=… by=…` 를 선언한 후행으로 들어가는 모든 엣지에만 붙는다(미선언 후행·엣지는 종전과 동일). 기본 켜짐 — 끄려면 `--no-topics`.

| 표식 | 뜻 |
| :--- | :-- |
| ⚡ 자동 배분 | on-unlock 선언 + 등록부 dispatch 구독(그 prj·role·by·승인 기록)이 일치 |
| 🔒 미승인 | on-unlock 은 있으나 허가가 안 맞음(구독 없음·by 불일치·`approval-self`) — 배분되지 않는다 |
| ⏳ 배분 보류 | 허가는 맞으나 후행 `* trigger:` 등 다른 조건이 막음 |
| ❓ on-unlock 형식 | 엔진이 줄을 읽지 못함 |

* **판정은 엔진 `mcp/aoa-mq/aoa-topic.py` `plan()` 한 곳** — 빌더는 import 해 «선행이 닫혔다고 가정한 후행 1건» 만 넘기고 매칭을 복제하지 않는다. CLI `subscribers` 는 선행이 열려 있으면 후행을 돌려주지 않아(startable 아님) 쓰지 않는다
* 엔진·등록부·prj 등록을 못 읽으면 표식을 추측하지 않고 범례에 `토픽 구독 표식 생략 — <사유>` 1줄. on-unlock 선언이 0건이면 범례 자체가 없다
* `--json --topics` — 이슈별 `topic_mark`(`dispatch`·`unapproved`·`gated`·`invalid`, 미선언은 키 없음) + 최상위 `topics{ok,reason,declared}`. `--topics` 없는 `--json` 은 불변(엔진 `implicit_successors` 가 이 JSON 을 부르므로 기본 경로에서 엔진을 다시 부르지 않는다)
* 엔진 경로 주입: env `ISSUE_MAP_TOPIC_ENGINE`(테스트·번들 사본용). 번들 사본(fpm-core)은 엔진이 없을 수 있어 위 «생략 사유» 로 떨어진다

## 이슈 앵커 · 딥링크 (Issue740)

`--fbot` 과 무관하게 항상 붙는다 — 캐스케이드·봇 카드(prj1 M3·M4)가 특정 이슈로 착지하는 수신 계약이다.

* 관계도 노드 `id="issue-<N>"` · 이슈 목록 행 `id="issue-<N>-row"` · 둘 다(임계 경로 노드 포함) `data-issue="<N>"`. `<N>` 은 `Issue` 를 뗀 나머지(`740` · `757_1`)
* `Issue_map.htm#issue=<N>` 으로 열면 같은 `data-issue` 전부를 선택 표시(발광)하고 노드로 — 노드가 없으면(정리 완료) 표 행으로 — 스크롤한다. `<N>` 은 `Issue740` · `prj3#Issue740` 표기도 받는다. `hashchange` 도 수신
* 이슈 목록의 번호 칸이 곧 딥링크(`#issue=<N>`)라 복사해 공유할 수 있다
* mermaid 원래 id(`flowchart-IssueN-k`)의 순번 `k` 는 그래프가 바뀌면 흔들리므로 외부 링크 키로 쓰지 않는다

## 관계도 확대 · 이동 (Issue828)

노드가 많은 prj 의 관계도는 자연 폭이 화면의 몇 배라, 그대로 두면 화면 폭으로 눌려 글자를 읽을 수 없다. 관계도·임계 경로 SVG 는 확대 상자(`.zoom-box`)에 들어간다.

* 도구 막대: `－`·`＋`(×1.25) · 현재 배율 · `맞춤`(화면 폭, 생성 시 캡 복원) · `1:1`(자연 폭 = 글자 판독 크기) · `⛶` 전체 화면(미지원 환경에선 숨김)
* Ctrl/⌘+휠(트랙패드 핀치)은 커서 기준 확대 — 한 이벤트 폭은 ×0.67~×1.49 로 자른다. 휠 단독은 페이지 스크롤 그대로다
* 드래그로 이동 — 3px 넘게 움직여야 드래그이고, 드래그 끝의 클릭은 삼킨다
* 딥링크(`#issue=<N>`) 착지 노드가 확대 상자 안이고 1:1 미만이면 1:1 로 키운 뒤 스크롤한다(`window.__issueMapZoom`)
* 배율 기준은 `fit_svg` 가 남기는 `data-natural-w`(mmdc `max-width`, 없으면 viewBox 폭). 작은 그래프 과확대 방지 캡(Issue251)은 그대로다
* `ISSUE-MAP:GRAPH` 블록 안에 `<svg` 가 남는다 — hub 의 관계도 유무 판정(`_issue_map_has_graph`)은 불변

## ⏸️ 보류 포함 토글 (Issue974)

보류 이슈의 의존 흐름을 보고 싶을 때 헤더의 **⏸️ 보류** 버튼으로 켠다. 기본값은 **미포함**(Issue259 동작 그대로)이고, 누른 값은 `localStorage` 키 `issueMap.includeHeld` 에 저장돼 다음에 열어도 유지된다(키는 prj 공통 — hub 가 같은 origin 으로 서빙).

* 생성기는 보류 이슈가 있으면 **«보류 포함» 변형을 한 번 더 렌더**해 같은 파일에 `hidden` 으로 싣는다(`.im-v[data-variant="held"]`). 보류 0건이면 변형을 만들지 않고 버튼은 비활성
* 포함 변형의 보류 이슈는 정식 노드(⏸️ 표시·회색 점선)이고 **로컬·타 prj 선행을 모두** 그린다 — 타 prj 선행은 외부 노드·«타 프로젝트 연동» 표·교착 진단에 들어간다. 보류 선행 → 후행 화살표는 보라 점선, 임계 경로 머리로는 세지 않는다
* 🚫 취소는 토글 대상이 아니다 — 포함 변형에서도 종전대로 제외(활성 선행일 때만 유령)
* `ISSUE-MAP:*` 마커는 기본 변형에만 1벌 — hub 판정·`--check`·`--json`·`--deadlock` 은 기본 변형 기준 그대로
* 포함 변형은 앵커 id 에 `held-` 접두(`held-issue-<N>`·`held-issue-<N>-row`)를 달고 mermaid SVG id 를 `my-svg-held` 로 바꾼다 — 같은 id 면 화살촉 marker 가 숨긴 변형을 가리켜 사라진다. 딥링크는 보이는 변형의 앵커로 착지한다
* 저장소가 막힌 환경(사생활 모드 등)에서도 throw 없이 기본값으로 렌더한다

# 타 프로젝트 연동 · 교착 진단 (Issue252)

`* depends: prj1#Issue286` 처럼 **다른 프로젝트를 기다리는 선행**을 그래프에 편입한다. 편입 전에는 이런 이슈가 지도상 "착수 가능"으로 보였다 — 실제로는 남의 프로젝트를 기다리는 중인데도.

## 참조 표기 해석

경로 SSOT 는 **projects 레지스트리 디렉토리**의 `{번호}` 파일(= 대상 경로 1줄)이다. 레지스트리 위치는 하드코딩하지 않고 `~/.info/__pmBasePath.txt` 의 1줄(= projects 디렉토리 절대경로 **그 자체**, 추가 join 금지)로 해석한다 (Issue436_3 — fpm MCP `_base_dir()` 동일 규약). 파일 부재·무효 시 cross-prj 조회만 스킵하고(stderr 경고 1줄) 로컬 렌더는 정상 동작한다. 아래 표기를 모두 흡수한다.

| 표기 | 해석 |
| :--- | :--- |
| `prj1#Issue286` | 번호 직접 지정 |
| `___pm#Issue99` · `.claude#Issue28` | 경로 basename 별칭 |
| `~/.claude#Issue28` | 원문 경로 별칭. **자기 prj 를 가리키면 로컬 의존으로 강등** |
| `` `___pm#Issue66` `` | 백틱 제거 후 해석 |
| `prj1 ___pm#Issue98` | 두 표기 겹침 — 마지막 토큰 채택 |
| `prj1#Issue269 (완료 — …)` | 괄호 주석은 위치 무관하게 제거 |

## 상태 판정 3값

대상 프로젝트 `Issue.md` 를 직접 열어 판정한다(프로젝트당 1회 캐시).

| 판정 | 화살표 | 의미 |
| :--- | :--- | :--- |
| ✅ 완료 | 녹색 | 선행이 끝남 → 착수 가능 |
| ⛔ 대기 | 빨강 | 선행 미완료 → 차단 |
| ⚠️ 미확인 | 회색 점선 | 대상 prj·이슈를 못 찾음 → **차단 여부 판정 불가** |

**미확인을 "착수 가능"으로 부르지 않는다.** 못 읽은 것을 안전으로 오인하면 이슈맵이 거짓 신호를 준다. 미확인은 표기 오타이거나 projects 레지스트리에 매핑이 없는 prj 다.

## 교착(순환 대기) 진단

"A 가 B 를 기다리고 B 가 A 를 기다리는" 상태는 **누구도 스스로 풀 수 없다**. 이슈 텍스트만 봐서는 prj 를 가로지르는 순환을 알아챌 수 없으므로 자동 검출한다.

```bash
python3 "$BIM" --deadlock
```

* 노드 = `(프로젝트, 이슈)`, 간선 = "기다린다"(후행 → 선행). DFS 로 되돌아오는 사슬을 찾는다
* **완료된 선행은 아무도 막지 않으므로 탐색을 끊는다** — 과거의 상호 참조가 교착으로 오검출되지 않음
* 탐색 상한: 홉 3 · 프로젝트 20 (무한 탐색 금지, `execution-rules.md` 준수)
* 판정 3종
    - 🔴 **교착**: 순환 검출 → 사슬을 출력. 한쪽 의존을 끊거나 이슈를 분할해야 풀림
    - 🟡 **미검출 · 미확인 있음**: 순환은 없으나 못 읽은 외부 선행이 있어 **교착 아님이 증명되지 않음**
    - 🟢 **교착 없음**: 외부 선행 전부 해석 + 순환 0건. 대기 중인 것은 **단순 대기**이며 선행 완료 시 자동 해제

## 오프라인

다른 프로젝트를 읽을 수 없는 환경에서는 `--no-cross` — 타 prj 선행을 조회하지 않고 승격 전 동작(로컬 의존만)으로 되돌아간다.

# 색상 규약

| 대상 | 색 | 의미 |
| :--- | :--- | :--- |
| 노드 | 섹션별 파스텔 | 완료(녹) · 진행중(청) · 중요(적) · 일반(하늘) · 선택(회) |
| 노드 | **회색 점선** | 보류·취소 **유령 노드** — 활성 이슈의 선행이라 남은 것뿐. 표·집계에는 미포함 (Issue259) |
| 노드 | **점선 테두리** | **타 프로젝트 이슈** — 주황(대기) · 녹(완료) · 회색(미확인) |
| 화살표 | **녹색** `#2f8a2f` | 선행 이슈 완료 → 후행 **착수 가능** |
| 화살표 | **빨강** `#c0392b` | 선행 미완료 → 후행 **차단** |
| 화살표 | 회색 점선 `#9a9a9a` | 타 prj 선행 **미확인** (차단 여부 판정 불가) |
| 화살표 | 보라 점선 `#8a7ab0` | 선행이 **보류·취소** → 차단이지만 기다려도 **자동 해제되지 않음** (Issue259) |

# 단계 그룹 (선택)

프로젝트 루트 기준 `data/issue_stage_map.json` 이 있으면 이슈를 로드맵 단계별 subgraph 로 묶는다. **없으면 그룹 없이 평면 렌더**(대부분의 프로젝트가 이 경우 — 파일을 만들 의무 없음).

```json
{
  "1단계 · AI 프로젝트화": ["Issue2", "Issue3", "Issue4"],
  "2단계 · JSON Formatter": ["Issue5", "Issue5_1", "Issue5_2"]
}
```

단계를 쓰는 프로젝트는 정의 출처를 자기 `_doc_arch/` 로드맵 문서에 두고, 이슈가 추가되면 이 파일에도 배치를 추가한다(누락 이슈는 그룹 밖에 그려지므로 즉시 눈에 띈다).

# 산출물 구조

`Issue_map.htm` 은 주석 마커로 구획된다. 재생성 시 **메모 구간만 보존**되고 나머지는 전량 교체된다.

| 마커 | 내용 | 재생성 시 |
| :--- | :--- | :--- |
| `ISSUE-MAP:GRAPH` | 전체 의존 관계 SVG (연결 0건이면 사유 안내문으로 대체) | 교체 |
| `ISSUE-MAP:CRITICAL` | 임계 경로 SVG (미완료 최장 사슬 자동 계산). **연결 0건이면 섹션 부재** | 교체 |
| `ISSUE-MAP:CROSS` | **타 프로젝트 연동** 표 + 교착 진단 결과 | 교체 |
| `ISSUE-MAP:PENDING` | **진행 전 이슈** 표 (미연결 미완료 이슈) | 교체 |
| `ISSUE-MAP:TRIGGER` | 전이 트리거 표 | 교체 |
| `ISSUE-MAP:TABLE` | 이슈 표 (그래프 연동분 ∪ 미완료) + 생략 건수 고지 | 교체 |
| `ISSUE-MAP:NOTES` | **수기 메모** | **보존** |

따라서 사람이 덧붙일 해설·병목 분석은 반드시 `ISSUE-MAP:NOTES` 구간 안에 쓴다.

# 산출물 파일명·git 정책

* 파일명은 `Issue_map.htm` **고정**. prj1#Issue284(hub 프로젝트 카드 이슈맵 아이콘)가 이 이름을 탐지 기준으로 삼는다
* `Issue_map.htm` 은 **생성 산출물**이므로 git 추적 대상이 아니다. `_doc_work` 계열을 ignore 하는 프로젝트는 `.gitignore` 에 `Issue_map.htm` 을 추가한다 (전 프로젝트 스윕: prj1#Issue286)

# 의존 도구

* **mmdc** (`@mermaid-js/mermaid-cli`) — mermaid → SVG 선렌더. **선택 의존**(Issue317) — 미설치면 `npx -y @mermaid-js/mermaid-cli` 로 자동 대체하므로 node/npx 만 있으면 동작한다. 첫 npx 실행은 패키지 다운로드로 수 분 소요 가능(timeout 600s). 상시 사용하면 `npm i -g @mermaid-js/mermaid-cli` 로 전역 설치가 빠름
* puppeteer 내장 Chrome 이 없으면 스크립트가 `/Applications/Google Chrome.app` 을 자동 사용한다. 다른 경로면 `PUPPETEER_EXECUTABLE_PATH` 환경변수로 지정
* mmdc·npx 가 **둘 다** 없거나 렌더가 실패하면 스크립트가 `mmdc·npx 모두 없음` / `mmdc 렌더 실패` 로 **즉시 종료**한다(fail-loud). 부분 산출물을 쓰지 않으므로 기존 `Issue_map.htm` 은 훼손되지 않음
* 그 외 외부 의존 없음 (Python 표준 라이브러리만 사용)

# 완료 조건

1. `python3 "$BIM"` 가 오류 없이 종료하고 이슈 건수를 출력
2. 생성된 `Issue_map.htm` 에 `<svg` 2개가 인라인으로 포함되고 외부 리소스 요청(`src="http`)이 0건
3. 이전 파일의 `ISSUE-MAP:NOTES` 내용이 보존됨
4. `--deadlock` 이 타 prj 선행 목록 + 🔴/🟡/🟢 판정 1줄을 출력 (Issue252)
5. `--fbot` 회귀 — `python3 skills/issue-map/tests/test-fbot-overlay.py` green (배지·3일 창·원장 부재·앵커·옵트인·`--json` 스키마, Issue740)

# 제약

* 파서는 `Issue.md` 의 **형식 규약을 신뢰**한다. 헤더 레벨·필드명이 규약에서 벗어나면 해당 이슈가 누락되므로, 이상하면 `--check` 로 먼저 파싱 결과를 확인할 것
* **자기 파싱은 엄격, 타 prj 조회는 관용** (Issue368) — 남의 repo 포맷을 강제할 수 없고, 실재하는 이슈를 "없음" 으로 판정하면 차단 여부가 미판정으로 남아 더 나쁘다. 타 prj 조회에만 ① 제목 구분자 `.` 허용(`## Issue308. 제목`) ② 섹션 헤더 접두 일치(`# ✅ 완료 (아카이브 — …)`) ③ **아카이브 fallback**(`_doc_work/{issue,Issue}_OLD.md`, 활성에 없는 키만 보충)이 적용된다. 자기 `Issue.md` 는 종전대로 콜론·정확일치만 인정하므로 규약 이탈이 눈감아지지 않는다
* 이슈 50건을 넘어가면 단일 그래프 가독성이 떨어진다. 그 시점에는 단계별 분할 렌더를 검토
* `Issue.md` 가 없는 디렉토리에서 실행하면 즉시 실패한다 — nPTiR 루트에서 실행할 것
