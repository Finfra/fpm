---
name: issue-g
description: 모든 프로젝트 공통 이슈 관리 규칙
date: 2026-04-04
enforcement: |
  [`hooks/rule-guard.sh`](../hooks/rule-guard.sh) 가 검출해 경고하는 것은 셋이다: `Issue.md` 편집 시 **`* depends:` 토큰 문법**(F5-7)·**산문 절 길이 초과**(규칙9, Issue342), 그리고 `_doc_work/{plan,report}/*.md` 편집 시 **규칙2 산출물 필드 결손**(Issue411 — 이슈도 frontmatter 도 그 파일을 안 가리키면 경고). 나머지 조항(섹션 이동·완료 순서·`(!)` 마커 진입 조건·`trigger` 기재)은 **집행 수단 없음** — 사람·Claude 의 준수에 의존한다. 예외로 규칙10 의 **낡은 blob 커밋**(스테이징 뒤 HEAD 이동)은 git pre-commit 의 `issue-tx precommit` 이 **거부**한다(Issue752)
classification: |
  `Issue.md` 섹션·필드 **포맷 규약**. issue-map 등 소비처가 이 형식을 전제
guard: "⚠️ 글로벌 SCAR — 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude/ 면 Issue.md 등록 후 처리) · 절차 rules/global-scar-change-rules.md"
grade: "advisory (일부 조항만)"
class: "사실"
---
> 📖 **상세 조건부** — `depends` 토큰 문법·`(!)` 마커·`trigger`/`status` 필드·산문 절 길이 상한·포맷 예시·규칙5/10/11 상세: [issue-detail.md](../_doc_arch/rules-ondemand/issue-detail.md)

이슈는 프로젝트 루트 `Issue.md` 에서 **통합 관리**한다(하위 레포에 별도 이슈 파일 두지 않음). 양식·예제 SSOT 는 `___pm/data/template/Issue.md` — 작성 시 Read.

**경계 (Issue1096·1100) — «소스 수정은 Issue! 프로젝트 활용은 Request!»** 판정 한 줄 *«완료되면 이 repo 의 시스템(코드·SCAR·설계·테스트·설정)이 바뀌는가?»* — 바뀌면 `Issue.md`(**출처는 근거가 아니다** — 타 prj·봇·mq 가 맡긴 일도 같다, Issue1231), 아니면(산출물 생산·조사·검토·결정 상신·보류 요청) 업무 접수대장 `Request.md`(`Req<N>` — 형식·도구 [request-rules.md](../_doc_arch/rules-ondemand/request-rules.md)). 단 **`Request.md` 가 없는 repo 에는 사용자 허락 없이 `Request.md`·Req 를 만들지 않는다**(Issue1261) — 활용 업무는 요청자에게 되돌리거나 생성을 묻는다. 만들 때는 양식([`data/template/Request.md`](../data/template/Request.md)), 파일명 단수. 로컬 규약이 «접수 = Issue.md 이슈» 라 해도 이 경계가 이긴다(prj7#Issue88 선례)

# 규칙

- 규칙0 (프로세스): 착수 시 `🚧 진행중`, 완료 시 `✅ 완료` 로 옮긴다. **`✅ 완료` 삽입 위치는 헤더 바로 아래**(완료 시각 역순) — 번호 순 append 금지
- 규칙1 (언어): 제목·목적·상세·결과는 **한국어**(기술 용어 제외)
- 규칙2 (포맷): 붙여쓰기 번호(Issue1) · `* 목적`·`* 상세`·`* 구현 명세`(로직·검증 포함). plan/task 가 있으면 `* plan:`·`* task:` 를 `* 목적:` 바로 아래에 **백틱 경로**로(Issue.md 기준 상대경로 — 소비처가 파싱하므로 링크 금지). 선행이 있으면 같은 자리에 `* depends:` — 같은 prj `Issue<M>` · 다른 prj `prj<N>#Issue<M>` · 혼합은 쉼표 나열
- 규칙3 (커밋): 완료 이슈는 커밋 해시 기록(여럿은 쉼표)
- 규칙4 (정리): 이슈 등록 시 `이슈후보` 섹션의 중복 항목 삭제
- 규칙5 (이슈후보): `🌱 이슈후보` 는 **사람이 등록 전 잊지 않으려 적는 메모장**(번호 없는 `1. 항목명`). **AI(세션·봇·hook)는 새 항목을 추가하지 않는다** — 발견·잔여·후속은 정식 이슈·`(!)`·`Request.md` 로, 아니면 보고에만. 사용자 명시 요청만 예외
- 규칙6 (서브 이슈): 복잡한 기능은 `Issue1_2` 형식 서브 이슈로 부모 바로 아래 배치. 서브 완료는 표시만 하고 부모 종결 때 함께 이동
- 규칙7 (서브 동기화): 서브 이슈는 활성·완료 무관 항상 메인 이슈 하위
- 규칙8 (결정사항 = 링크 표): `🤔 결정사항` 에는 **결정 한 줄 + 정본 링크**(워크스페이스 루트 상대 링크 + `"절 이름"`) 표만 둔다. 근거·이력은 정본(`_doc_arch/` 해당 절, 없으면 `_doc_arch/decisions.md`)이 소유 — 표 밖 산문·중첩 불릿·하위 절 금지. 철회되면 행을 빼고 정본에 철회를 남긴다
- 규칙10 (동시편집, Issue664): 공유 `Issue.md` 는 동시에 고쳐진다고 전제하고 번호 발급·스테이징·커밋·블록 이동·조회·정리를 전부 [`sh/issue-tx.py`](../sh/issue-tx.py)(`alloc --title`·`stage`·`commit --issues <내 이슈> -m …`·`move`·`find`·`show`·`archive`)로 한다 — 맨 `git add Issue.md`·`git commit` 은 타 세션 미커밋분을 쓸어담는다(Issue754). «한 세션만 만진다»·«착수 전 mtime 점검» 은 해법이 아니다 · 설계 [issue-concurrency.md](../_doc_arch/issue-concurrency.md)
- 규칙11 (참조 표기, Issue1142): 이슈를 **지목하는 모든 자리**(응답·보고·커밋·문서)에서 번호 `Issue<N>` 은 프로젝트마다 겹친다 — **세션 cwd 프로젝트의 것이 아니면 `prj<번호>#Issue<N>` 필수**(prj 이름 금지). 자기 `Issue.md` 안·cwd 프로젝트 이슈는 단축형 허용

# Issue.md 기본 섹션

```
Issue Management, 🤔 결정사항, 🌱 이슈후보, 🚧 진행중, 📕 중요, 📙 일반, 📗 선택, ✅ 완료, ⏸️ 보류, 🚫 취소, 📜 참고
```

프로젝트별로 완료 섹션명이 다를 수 있다(ex) `🏁 완료-해결순`) — 프로젝트 rules 가 오버라이드.
