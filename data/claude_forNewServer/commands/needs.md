---
name: needs
description: "nPTiR needs 입구 — 주제를 brainstorming 또는 writing-plans 로 라우팅해 plan 생성"
date: 2026-04-19
---

# /needs {주제}

> **규칙 로드**: 실행 전 `~/_git/___pm/_doc_arch/sp-nptir-rules.md` 를 Read할 것.

nPTiR needs 단계 단일 입구. 주제 확실성에 따라 A경로(brainstorming) 또는 B경로(sp-plan)로 자동 라우팅하고 `_doc_work/plan/{주제}_plan.md` 단일 산출물을 생성함.

# 입력

* `{주제}`: 자유 기술 또는 영문 kebab-case (ex: "dark-mode 추가할지 고민", `auth-rewrite`)
* 인자 없으면 1회 질의

# 동작

## 1. 사전 확인

* nPTiR 루트 위치 확인: 가장 가까운 `Issue.md` 디렉토리
* 동일 주제 plan 존재 시 덮어쓰기 금지 → 사용자 확인
* 규칙 로드: [`~/_git/___pm/_doc_arch/sp-nptir-rules.md`](~/_git/___pm/_doc_arch/sp-nptir-rules.md) 신호 판정 기준표
* **`_doc_arch` 자동 지정** (Issue145 — 추가 프롬프트 없이 needs→설계문서 연결): Glob 으로 `_doc_arch/{주제}.md` 탐색.
    - **존재** → 4단계 frontmatter 에 `arch: _doc_arch/{주제}.md` 자동 주입 (확인 생략).
    - **없음** + 탐색 중 설계 결정 발생(triage `중간`·`복잡`) → 스켈레톤 자동 생성 제안 (Y/N 1회). Y → 작성 + `arch:` 주입 / N → 생략.
    - **없음** + 단순 구현(triage `단순`) → `arch:` 생략.
    - 상세 절차·스켈레톤 템플릿: [`~/.claude/_doc_arch/rules-ondemand/nptir-rules.md`](../_doc_arch/rules-ondemand/nptir-rules.md) "needs → `_doc_arch` 자동 지정 규칙".

## 2. 신호 판정 (R1 라우팅)

| 구분       | 키워드·표현 예시                                    | 경로     |
| :--------- | :-------------------------------------------------- | :------- |
| 탐색 필요  | "어떻게 할지", "옵션", "뭐가 좋을까", "방안 모호"   | **A**    |
| 방향 명확  | "plan 만들어줘", "X로 구현", "계획만 쪼개줘"        | **B**    |
| 애매       | 위 둘 다 아님                                       | 1회 질문 |

**판정 실패 시**: 재시도 1회 → 실패 시 사용자에게 "A 탐색 / B 계획만" 명시 질문.

**Jev 후보 (shadow, Issue863_13)**: `python3 ~/.claude/hooks/lib/selection.py judge --kind needs.route --text "<주제>" --static <explore|direct|ambiguous>` 의 `jev` 를 «Jev 후보: explore (0.71)» 식으로 옆에 적는다.
표시만 한다 — 위 표와 사람 명시가 이기고, `ambiguous` 는 지금처럼 1회 질문한다. 실패·`jev` null 이면 표 판정 그대로(Jev 호출은 재시도하지 않음) · 공통 규칙 [issue-reg-g](issue-reg-g.md) §0

## 3. 경로별 실행

### A경로 — 탐색 후 계획

1. `superpowers:brainstorming` 호출 — 단일 대화 컨텍스트에서 요구사항·대안·트레이드오프 탐색
2. 탐색 요약을 plan 파일 `## Needs Exploration` 섹션으로 흡수
3. `superpowers:writing-plans` 호출 (선택, 사용자 동의 시) — 본문 구조화
4. plan 파일 저장

### B경로 — 계획 직행

1. `superpowers:writing-plans` 호출 — 주제 기반 plan 즉시 생성
2. plan 파일 저장
3. `## Needs Exploration` 섹션 생략 (탐색 단계 skip)

## 4. plan 파일 생성

**경로**: `{nPTiR루트}/_doc_work/plan/{주제}_plan.md`

**frontmatter**:

```yaml
---
name: {주제}_plan
description: {writing-plans 출력의 요약 1줄}
date: {오늘 YYYY-MM-DD}
issue: TBD
arch: _doc_arch/{주제}.md   # 1단계 자동 지정에서 _doc_arch 연결 시만 주입, 없으면 생략
---
```

**본문 구조** (md-rules.md Outline 준수):

```markdown
# 배경 및 목표
## Needs Exploration        <-- A경로일 때만 작성
# 적용 범위
# 구현 순서
# 완료 조건
# 리스크 및 완화
# 열린 질문
```

* **`# 열린 질문` 은 A·B 경로 공통 필수**다. 아직 정하지 못한 결정을 여기 남긴다 — 0건이면 절을 지우지 말고 `없음` 이라 적는다
* `superpowers:brainstorming` 호출 여부·성공 여부와 **무관**하게 작성한다. SP 대화는 휘발이라 plan 에 남지 않는다
* 리스크(일어날 수 있는 나쁜 일)와 섞지 않는다. 규약 전문: [`nptir-detail.md`](../_doc_arch/rules-ondemand/nptir-detail.md) "열린 질문 (Open questions)"

## 5. 후속 연결

plan 생성 완료 직후 사용자에게 1회 질의:

> "이슈로 등록할까요? (Y: /issue-reg-g 연쇄 / N: plan만 저장)"

* Yes → `/issue-reg-g` 연쇄 호출 (이슈 번호 발급 + plan frontmatter `issue:` 업데이트 + Issue.md 양방향 링크)
* No → plan frontmatter `issue: TBD` 유지, 종료

# 산출물

* **단일 파일**: `_doc_work/plan/{주제}_plan.md`
* `_doc_work/needs/` 폴더 **미사용** (needs 산출물은 plan 내부 흡수)
* brainstorming 대화 내용은 plan `## Needs Exploration`에 요약 (원문 저장 금지)

# 종료 조건

* plan 파일 생성 확인 (`ls _doc_work/plan/{주제}_plan.md` 성공)
* `# 열린 질문` 절 존재 확인 (`grep -q '^# 열린 질문'`) — 없으면 보충 후 종료
* 후속 질의 응답 수령 (Y/N)
* Y 선택 시: Issue.md 이슈 등록 + 양방향 링크 확인 후 종료
* N 선택 시: plan 파일 저장 후 종료

추가 작업(task 생성·구현 시작) **자동 진행 금지**.

# Opus 4.8 실행 제약

공통 제약은 [`~/.claude/rules/execution-rules.md`](../rules/execution-rules.md) 참조. 본 커맨드 특화 제약:

* 신호 판정 재시도 최대 1회, 이후 사용자 명시 선택 대기
* A경로의 brainstorming 대화 턴 상한 5회 (공통 규칙 준수)
* plan 파일 생성 실패 시 1회 재시도 → 실패 시 보고 + 중단
* Issue.md 자동 갱신은 `/issue-reg-g` 위임. 본 커맨드 단독 수정 금지

# 참조

* [`~/_git/___pm/_doc_arch/sp-nptir-rules.md`](~/_git/___pm/_doc_arch/sp-nptir-rules.md) — superpowers × nPTiR 통합 규칙
* [`~/.claude/_doc_arch/rules-ondemand/nptir-rules.md`](../_doc_arch/rules-ondemand/nptir-rules.md) — nPTiR 상위 규칙
* [`~/.claude/commands/sp-plan.md`](sp-plan.md) — B경로 단축 커맨드
* `~/.claude/plugins/cache/superpowers-marketplace/superpowers/*/skills/brainstorming/SKILL.md`
* `~/.claude/plugins/cache/superpowers-marketplace/superpowers/*/skills/writing-plans/SKILL.md`
