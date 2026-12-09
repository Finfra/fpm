---
name: fpm-do
description: "다른 prj로 명령 위임 후 동기 블로킹·완료 hash 회수. 의존성 자동 해결 지원"
date: 2026-05-16
---

skill: "fpm-pm-do"

# 사용법

```
/fpm-do <prj번호> "<명령>"
/fpm-do --auto-deps [IssueN]
/fpm-do --no-wait <prj번호> "<명령>"
/fpm-do --status <prj번호>
/fpm-do --approve publish <prj번호> "<명령>"
```

* `--approve publish` (prj3#Issue995) — 사용자가 **게시를 명시 승인**했을 때만 붙인다. 없으면 위임 세션은 안전 hook 의 «게시 금지» 로 기록만 남기고 끝난다(발행 창구 prj4 위임도 같다). 배포·결제·원격 동기화는 위임으로 승인하지 않는다

# 실행 모드 (Issue299)

위임 실행은 **비대화 `-p` 가 기본**이다: `claude --dangerously-skip-permissions -p '<프롬프트>'`. 대화형 TUI 로 띄운 뒤 `send-keys` 로 프롬프트를 넣는 방식은 첫 실행 안내(Chrome 확장 등)·편집 승인 게이트에서 **진척 0 으로 멈춘다**(2026-07-26 실측). 사람이 쉘에서 손으로 띄울 땐 별칭 `cc -p '<프롬프트>'` 가 동일하나, **별칭은 대화형 쉘 전용**이라 스크립트·`send-keys`·cron 에서는 풀네임을 쓴다. 규칙 SSOT: [`_doc_arch/rules-ondemand/session-delegation-rules.md`](../_doc_arch/rules-ondemand/session-delegation-rules.md) · 구현: [`skills/fpm-pm-do/SKILL.md`](../skills/fpm-pm-do/SKILL.md) "실행 모드" · 실동작 코드: `${CLAUDE_PLUGIN_ROOT}/bin/fpm-do`(번들) 또는 `~/.bin/fpm-do`(원본) · **설계 SSOT: [`_doc_arch/fpm-do.md`](../_doc_arch/fpm-do.md)**(*왜 이렇게 설계했나*·자산 3벌 동기화 경계·알려진 결함).

# 실행체 경로 (prj3#Issue1254)

실행체는 플러그인 소비자에서 `${CLAUDE_PLUGIN_ROOT}/bin/fpm-do`, 저작 머신에서 `~/.bin/fpm-do` 다 — 아래 해소를 먼저 하고 `"$FPM_DO"` 로 호출한다(PATH 에 `fpm-do` 가 있으면 그대로 써도 같다).

<!-- fpm-resolve:fpm-do -->
```bash
# fpm-do 실행체 해소 (prj3#Issue1254) — 플러그인 번들 우선, 없으면 ~/.bin 원본. 호출은 "$FPM_DO" <인자…>
FPM_DO="${CLAUDE_PLUGIN_ROOT:+$CLAUDE_PLUGIN_ROOT/bin/fpm-do}"
[ -n "$FPM_DO" ] && [ -x "$FPM_DO" ] || FPM_DO="$HOME/.bin/fpm-do"
```

# 인자: $ARGUMENTS

> ⚠️ **해석 게이트 (Issue286)**: 위임은 **명시 토큰 opt-in**. `fpm-do`·`/fpm-do`·`prj<N>`·"N번 프로젝트" 없이 bare 숫자로 시작하는 입력(`11 /dev`)은 **현재 프로젝트의 이슈 번호**로 해석하고 본 커맨드를 호출하지 말 것. 양쪽으로 읽히면 `AskUserQuestion` 1회 확인(수면 모드에서도 예외 — 타 prj 세션 기동은 현재 프로젝트 밖 부작용 = 크리티컬). 상세: [`rules/input-interpretation-rules.md`](../rules/input-interpretation-rules.md)

# 처리 흐름

1. 인자 파싱 (위 4가지 형태 중 하나)
2. `--auto-deps` 모드: 현재 prj의 `Issue.md`에서 지정 이슈의 `* depends:` 필드 파싱 → 각 dep를 순차 재귀 위임
3. 그 외: `~/_git/___pm/projects/<prj번호>` lookup → 경로 P
4. `Projects.md`에서 Domain 자동 판정 → suffix(`-g`/`-w`/`-m`) 결정
5. 명령 변환: `이슈N 해결` → `/issue-fix{suffix} N` (스킬의 `resolve_cmd` 규칙)
6. 사용자 컨펌: 위임 계획(대상 prj, 명령, 타임아웃) 출력 후 진행 승인
7. tmux 위임: cdf로 윈도우 확보 → Claude 띄움(필요 시) → 명령 전달
8. `--no-wait` 아니면 폴링: 60초 간격, 30분 타임아웃 (이슈 번호 없는 자유 명령은 exit code + JSON 판정 · 마감 초과 시 몸체 kill — Issue979_3)
9. 완료 hash 회수 → stdout 보고

* 업무 접수 위임(`"Req<N> 처리"`, Issue1096)은 대상 prj `Request.md` `# ✅ 완료` 에서 같은 규칙으로 판정·회수한다 (명시 `Issue<N>` 우선 · 판정 단일 지점 `hooks/lib/issue-completion.py` `ledger_file`, `~/.bin/fpm-do` `ledger_select` 가 `LEDGER_FILE`/`LEDGER_PFX` 결정 — [request-rules](../_doc_arch/rules-ondemand/request-rules.md))

# 호스트와 수송 수단 (prj3#Issue1372_5)

위임 진입은 **맡기는 세션의 호스트**를 보고 갈린다 — 판정 `source ~/.claude/hooks/lib/host-detect.sh; host_detect "$CLAUDE_CODE_SESSION_ID" "$PPID"; echo "$HOST"`. 절차 정본: [`session-delegation-rules.md`](../_doc_arch/rules-ondemand/session-delegation-rules.md) «수송 수단 고르기».

* **호스트 `orca`** — 기본 길은 Orca 창이다: `fpm-contract brief` → 어댑터(`hooks/lib/orca-adapter.sh` `orca_agent_launch`)로 띄움 → `fpm-contract await`. **세 걸음을 한 명령으로 묶지 않는다**(묶으면 이름만 다른 Orca 러너가 되고, 사람이 띄운 창에 `await` 만 붙이는 길이 막힌다)
* **그 밖(`vscode`·`zed`·`terminal`)** — 이 커맨드(`fpm-do`) 그대로
* **Orca 안에서도 fpm-do 를 쓴다** — 창 없이 무인으로 돌릴 때 · 사용자가 «fpm-do 로» 라고 명시할 때
* **러너는 `tmux`·`detached`·`pty` 셋 그대로다** — `orca` 는 러너(`FPM_RUNNER`)가 아니라 **호스트**다. `FPM_RUNNER=orca` 는 허용값이 아니라 거부된다. Orca 창으로 띄운 몸체는 러너가 없고 호스트가 `orca` 인 세션으로 등록된다
* **Orca 기동이 실패하면 fpm-do 로 자동 전환하지 않는다** — 오류를 그대로 보이고 `fpm-contract fail <job>` 으로 `brief` 의 기동 기록을 «기동 실패» 로 닫은 뒤 멈추며(prj3#Issue1372_8 — 그 이슈의 `await` 는 `6`), 다음 수단은 사람이 고른다
* **승인 지점은 수송 수단과 무관하다** — 위 «처리 흐름» 6단계의 컨펌(타 prj 세션 기동 = 승인 필수)은 Orca 길에서도 같다

# 상세

스킬 본문([`skills/fpm-pm-do/SKILL.md`](../skills/fpm-pm-do/SKILL.md)) 참조. 슬래시 커맨드는 인자 라우팅만 담당.

# 예시

```
/fpm-do 15 "이슈3 해결"
  → prj15(fSnippet) 윈도우에서 /issue-fix-m 3 실행 후 hash 회수

/fpm-do --auto-deps Issue5
  → 현재 prj의 Issue5의 * depends 파싱
  → "prj15#Issue3, prj25#Issue7" 발견
  → 각각 순차 위임·완료 대기

/fpm-do --no-wait 25 "/build"
  → prj25에 /build 명령만 전달 후 즉시 리턴

/fpm-do --status 15
  → pm:fapp 윈도우 capture 출력
```

# Opus 4.8 실행 제약

* 재귀 위임 depth 상한 3
* 폴링 횟수 = 타임아웃/간격 (기본 30회)
* 첫 위임 직전 사용자 컨펌 1회 + `--auto-deps` 다건 시 일괄 1회
