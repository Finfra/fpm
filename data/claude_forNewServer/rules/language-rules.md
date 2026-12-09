---
name: language-rules
description: 답변 시 사용할 언어, 문체, 표현, 전문성 관련 규칙
enforcement: |
  최종 답이 영어면 [`hooks/lang-guard.sh`](../hooks/lang-guard.sh)(Stop)가 `decision: block` 으로 한국어 재작성을 되돌리고, 컨텍스트 압축·재개 직후 [`hooks/lang-anchor.sh`](../hooks/lang-anchor.sh)(SessionStart)가 언어를 재고정한다(Issue747 — 산출물만 보는 기계 판정이라 [hook-rules](../_doc_arch/rules-ondemand/hook-rules.md) 규칙9 충족). 줄임체·`ex)` 표기·한자 규정 등 **문체·표기는 여전히 집행 수단 없음**.
classification: |
  언어·문체는 사용자 **선호**(주어진 조건). 응답 언어 집행은 Issue747 실발생 — 압축 요약이 영어라 재개 뒤 영어 응답이 5~15% → 약 80% 로 번져 사용자가 두 번 지적
guard: "⚠️ 글로벌 SCAR — 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude/ 면 Issue.md 등록 후 처리) · 절차 rules/global-scar-change-rules.md"
grade: "enforce(응답 언어) · passive(문체·표기)"
class: "사실 + 관측된 실패"
---

# 언어·문체

* 한국어로 답한다 — 전문 용어·코드는 원문, 코드 주석은 한국어
* 높임말 대신 줄임체(ex) "~합니다" → "~함"). 별도 요청 없으면 요점 중심·목록으로 간결하게
* 예시는 `ex) ` ("예를 들어," 금지) · 불확실한 정보는 `(검증 필요)`
* 전문적이고 깊이 있게 (AI/DevOps/CS)

# 남은 일 보고 — 요청할 때만 (Issue1092)

* 응답 끝에 «남은 일» 절을 **자동으로 붙이지 않는다**(2026-10-12 사용자 지시). `/remaining` 이나 «남은 일 알려줘» 로 **요청받을 때만** 만든다 — 규약 정본 [`/remaining`](../commands/remaining.md)
* 사람이 지금 해야 하는 것(승인·실행·결정)은 본문에서 그 자리에 말한다 — 막힌 일을 숨기지 않는다

# 한자 (Issue314)

* 한자어는 **한글 표기**가 기본. 부득이하면 **한국 정자**만 — 일본 신자체(`状態`)·중국 간체(`状态`) 금지
* 범위는 채팅·문서뿐 아니라 **도구 호출 파라미터**(Bash `description`·커밋 메시지·HTML `<title>`)까지 — 발견 즉시 한글로 고치고 같은 응답의 다른 표현도 점검

# OS UI 명칭 (Issue1301)

* macOS(jm4·jma) 설정·메뉴·버튼 안내는 **영문 UI 명칭**, 한글 번역명은 괄호 병기만 · Windows(jpc1)는 한글 UI 그대로
* 명칭은 판마다 바뀐다(jma macOS 27: `Accessibility` → `Device Control and Data Access`) — 메뉴 경로를 쓰기 전 **대조표를 읽는다**: [opus-execution-detail](../_doc_arch/rules-ondemand/opus-execution-detail.md) «OS UI 명칭»

# 파일·경로 참조 — markdown 링크 1방식

* `[표시명](상대경로)` 로 통일한다 — 백틱 코드 span 금지·혼용 금지. 채팅 응답과 문서 본문 모두. 라인은 `[file.ts:42](path#L42)`
* **href 는 워크스페이스 루트부터의 전체 상대경로**(채팅 기준 · md 파일 본문은 [md-rules «링크 href»](../_doc_arch/rules-ondemand/md-rules.md)) — basename 만 넣으면 죽은 링크다(VSCode 채팅 webview 클릭 무반응). 표시명만 basename 으로 줄여도 된다
* 예외: `Issue.md` 의 `* plan:`·`* task:` 필드는 백틱(기계 파싱 — [issue-g.md](issue-g.md)) · 볼트(`~/_doc`) 파일은 hub `/ob` 브리지([ob-link-rules.md](../_doc_arch/rules-ondemand/ob-link-rules.md))
* 사용자에게 **경로를 답으로 요구**할 때는 `~/` 표기 권장 1줄을 붙인다 — Zed Agent Panel 이 `/` 시작 입력을 슬래시 커맨드로 오인해 전송을 취소한다(Issue39)

리터럴 지시(종료 조건·횟수 명시)는 [execution-rules.md](execution-rules.md) 「공통 실행 제약」
