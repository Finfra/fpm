---
title: fpm-pm-do
description: 다른 prj 로 명령을 위임하고 완료까지 동기 블로킹 후 commit hash 회수. `* depends:` 선언 이슈는 선행 prj 를 자동 위임·대기 후 본 작업 진행
date: 2026-05-16
---

# 진입 게이트 — 위임은 명시 opt-in (Issue286)

본 스킬은 **명시 위임 토큰**(`fpm-do`·`/fpm-do`·`prj<N>`·"N번 프로젝트")이 있을 때만 진입한다.

* bare 숫자로 시작하는 입력(`11 /dev`, `3 해결해줘`)은 **현재 프로젝트의 이슈 번호** → 본 스킬 호출 금지
* 양쪽으로 읽히면 `AskUserQuestion` 1회 확인. 수면 모드 규칙①(자율 진행) 적용 제외 — 타 prj 세션 기동은 현재 프로젝트 밖 부작용 = 크리티컬
* 상세: [`~/.claude/rules/input-interpretation-rules.md`](../../rules/input-interpretation-rules.md)

# 개요

실행체 경로(prj3#Issue1254): 플러그인 번들 소비자는 `${CLAUDE_PLUGIN_ROOT}/bin/fpm-do`, 저작 머신은 `~/.bin/fpm-do` — 아래로 해소하고 `"$FPM_DO"` 로 부른다(`fpm-do` 표기는 모두 이 실행체).

<!-- fpm-resolve:fpm-do -->
```bash
# fpm-do 실행체 해소 (prj3#Issue1254) — 플러그인 번들 우선, 없으면 ~/.bin 원본. 호출은 "$FPM_DO" <인자…>
FPM_DO="${CLAUDE_PLUGIN_ROOT:+$CLAUDE_PLUGIN_ROOT/bin/fpm-do}"
[ -n "$FPM_DO" ] && [ -x "$FPM_DO" ] || FPM_DO="$HOME/.bin/fpm-do"
```

`fpm-do <prj번호> "<명령>"` — 호출한 prj에서 다른 prj로 명령을 위임함. 대상 prj의 Issue.md `✅ 완료` 섹션에 **해당 이슈 블록이 나타날 때까지** 동기 대기하고, 있으면 hash를 회수함(hash 는 없을 수 있고 그래도 완료다 — Issue387).

업무 접수 위임(`fpm-do <prj> "Req<N> 처리"`, Issue1096)은 대상 prj `Request.md` 의 `# ✅ 완료` 섹션에서 같은 규칙으로 판정·회수한다 — 명시 `Issue<N>` 이 있으면 `Issue.md` 가 우선이고, 판정 단일 지점은 [`hooks/lib/issue-completion.py`](../../hooks/lib/issue-completion.py) `ledger_file` 이다(`~/.bin/fpm-do` 의 `ledger_select` 가 `LEDGER_FILE`·`LEDGER_PFX` 를 정한다). 규약: [request-rules](../../_doc_arch/rules-ondemand/request-rules.md).

⚠️ **`✅`+`commit:` 이 완비인데 블록이 완료 섹션 **밖**에 있으면** 첫 폴링에서 즉시 경고함(Issue391).
판정은 미완료 그대로지만 — 섹션 소속은 issue-g 규칙0 이 요구하는 것이라 넓히지 않음 — 30분을
침묵하는 대신 *"섹션 이동만 누락된 것으로 보인다"* 를 알려서 대상 세션이 바로 고칠 수 있게 함.

핵심 시나리오:
* prj1.IssueN이 prj2.IssueM 선행 필요 → `fpm-do 2 "이슈M 해결"` 호출 → prj2 완료까지 블로킹 → 완료 hash 반환 → prj1.N 본 작업 진행
* 이슈 frontmatter 또는 항목에 `* depends: prj<N>#Issue<M>` 선언 시 `/fpm-do --auto-deps`로 자동 해결

# 인자

| 형태                            | 설명                                                                            |
| :------------------------------ | :------------------------------------------------------------------------------ |
| `fpm-do <번호> "<명령>"`         | 단일 위임. ex: `fpm-do 15 "이슈3 해결"`                                          |
| `fpm-do --auto-deps`             | 호출 컨텍스트의 현재 이슈 `* depends:` 파싱 후 미완료 dep 순차 위임             |
| `fpm-do --auto-deps <IssueN>`    | 명시한 이슈의 `* depends:` 처리                                                 |
| `fpm-do --no-wait <번호> "<명령>"` | 위임만 하고 즉시 리턴 (블로킹 생략). ⚠️ **호출은 즉시 끝나지만 완료 감시는 계속된다** — 축A 워처가 뒤에서 폴링하다 다음 프롬프트에 결과를 알린다(Issue371). "즉시 리턴" 을 *"이후 아무 일도 없다"* 로 읽지 말 것 |
| `fpm-do --status <번호>`         | 대상 prj 윈도우 capture만 출력                                                  |
| `fpm-do --approve publish …`     | 사용자가 **명시 승인한 게시**를 위임 세션에 싣는다(env `FPM_APPROVED`) — 없으면 위임 세션은 안전 hook 의 게시 금지로 기록만 남긴다. 허용 목록 `publish` 1종·위임 세션 안에서는 거부·다른 인자 어느 자리에나 둔다(prj3#Issue995) |

## 프롬프트 길이 — 한도 없음 (prj3#Issue1047, 2026-10-09)

* 기동 줄은 `send_launch_line` 이 `/tmp/fpm-do-launch.XXXXXX`(mktemp·0600)에 쓰고 pane 에는 `. '<파일>'` 만 보낸다 — 파일은 첫 줄에서 자기 삭제
* 종전 1KB 한도(Issue416 800B 경고·Issue489 1,000B 차단·`FPM_DO_FORCE_LONG`)는 걷었다. 원인은 tmux 가 아니라 macOS `MAX_CANON` 1024B — pane 셸이 ZLE 밖(새 창 rc 로딩·앞 `cd` 실행 중)일 때 들어온 긴 줄의 1024B 뒤와 Enter 가 버려졌다
* 생존 봇 창 주입(interactive 분기)은 claude TUI 가 직접 받으므로 이 한도와 무관 — 단 개행은 제출로 읽히므로 프롬프트는 여전히 한 줄
* 상세가 길면 대상 prj `_doc_work/delegation_*.md` 에 두고 경로를 넘기는 것은 여전히 좋은 습관이다(길이 때문이 아니라 추적성)
* 이슈번호 없는 위임(문서 정정·조사)은 정상이다 — `감시 번호: …Issue없음` 으로 기동되고 완료 폴링만 생략된다(①)

# Projects.md lookup

```bash
PM_BASE="$HOME/_git/___pm/projects"
PRJ_NUM="$1"
PRJ_PATH_RAW=$(/bin/cat "${PM_BASE}/${PRJ_NUM}" 2>/dev/null)
[ -z "$PRJ_PATH_RAW" ] && echo "ERROR: prj ${PRJ_NUM} not in ${PM_BASE}" && exit 1
PRJ_PATH=$(echo "$PRJ_PATH_RAW" | /usr/bin/sed "s|^~|$HOME|")
[ ! -d "$PRJ_PATH" ] && echo "ERROR: ${PRJ_PATH} dir missing" && exit 1
```

# 도메인 자동 판정

```bash
PROJECTS_MD="$HOME/_git/___pm/Projects.md"
DOMAIN_IDX=$(/usr/bin/head -n 2 "$PROJECTS_MD" 2>/dev/null | /usr/bin/grep "Dmn" | /usr/bin/awk -F'|' '{for(i=1;i<=NF;i++) if($i~/Dmn/) print i; exit}')
[ -z "$DOMAIN_IDX" ] && DOMAIN_IDX=5
DOMAIN=$(/usr/bin/grep -E "^\| +${PRJ_NUM} +\|" "$PROJECTS_MD" 2>/dev/null | /usr/bin/awk -F'|' -v idx="$DOMAIN_IDX" '{print $idx}' | /usr/bin/tr -d ' ')
case "$DOMAIN" in
  m)      SUFFIX="-m" ;;
  w)      SUFFIX="-w" ;;
  g\(*\)|g) SUFFIX="-g" ;;
  *)      echo "ERROR: 알 수 없는 도메인 '$DOMAIN' (prj${PRJ_NUM}) — fallback 없이 실패 처리함" >&2; exit 1 ;;
esac
```

명령 변환 규칙:
* `이슈N 해결` / `Issue N 해결` / `Issue N fix` → `/issue-fix${SUFFIX} N`
* `이슈N 등록` → `/issue-reg${SUFFIX} ...`
* 슬래시 명령(`/...`)으로 시작 → 그대로 전달
* 그 외 자연어 → 그대로 전달 (Claude가 해석)

# 의존성 사전 해결

호출자가 `--auto-deps` 모드면:

```bash
CALLER_ISSUE_MD="${PWD}/Issue.md"
[ ! -f "$CALLER_ISSUE_MD" ] && echo "ERROR: caller Issue.md missing" && exit 1

CURRENT_ISSUE="${2:-$(detect_current_issue)}"  # 인자 또는 진행중 첫 이슈

DEPS=$(/usr/bin/awk -v iss="$CURRENT_ISSUE" '
  $0 ~ "^## "iss":" {flag=1; next}
  flag && /^## / {flag=0}
  flag && /^\* depends:/ {print; flag=0}
' "$CALLER_ISSUE_MD" | /usr/bin/sed 's/^\* depends:[[:space:]]*//')

# DEPS = "prj15#Issue3, prj25#Issue7"
echo "$DEPS" | /usr/bin/tr ',' '\n' | while IFS= read -r dep; do
  # Issue371 축D — 괄호 주석 제거 후 트림. ⚠️ `${dep%%(*}` 금지: zsh 가 `(` 를 glob 으로
  #   읽어 `bad pattern` 으로 전건 실패한다(실측). sed 로 자른다.
  dep=$(echo "$dep" | /usr/bin/sed -E 's/\(.*//; s/^[[:space:]]*//; s/[[:space:]]*$//')
  [ -z "$dep" ] && continue

  # issue-g 규칙2 의 2형식. 서브이슈(Issue334_1) 포함.
  #   ⚠️ 종전 sed 치환 1발은 **매치 실패 시 원본을 반환**해 DEP_PRJ 에 문자열 전체가 들어갔다.
  #      같은 prj 형식(`Issue<M>`)·괄호 주석·타 prj 서브이슈가 전부 깨졌다(실측 2026-08-09).
  DEP_PRJ=""; DEP_ISS=""
  if echo "$dep" | /usr/bin/grep -qE '^prj[0-9]+#Issue[0-9]+(_[0-9]+)*$'; then
    DEP_PRJ=$(echo "$dep" | /usr/bin/sed -E 's/^prj([0-9]+)#Issue.*$/\1/')
    DEP_ISS=$(echo "$dep" | /usr/bin/sed -E 's/^prj[0-9]+#Issue(.*)$/\1/')
  elif echo "$dep" | /usr/bin/grep -qE '^Issue[0-9]+(_[0-9]+)*$'; then
    DEP_ISS=$(echo "$dep" | /usr/bin/sed -E 's/^Issue(.*)$/\1/')
  else
    # 조용히 건너뛰지 않는다 — 선행을 빠뜨린 채 "해결됨" 을 내면 그게 더 위험하다
    echo "ERROR: depends 항목 파싱 실패 — '${dep}' (형식: prj<N>#Issue<M> 또는 Issue<M>)" && exit 1
  fi

  # 같은 prj 선행은 **위임하지 않는다** — 같은 프로젝트이므로 이 세션의 작업이다
  if [ -z "$DEP_PRJ" ]; then
    if dep_completed_local "$PWD" "$DEP_ISS"; then
      echo "[skip] Issue${DEP_ISS} (같은 prj) already ✅"; continue
    fi
    echo "ERROR: 같은 prj 선행 Issue${DEP_ISS} 미완료 — 위임 대상이 아니므로 중단" && exit 1
  fi

  # 이미 완료인지 검사 (타 prj)
  if dep_completed "$DEP_PRJ" "$DEP_ISS"; then
    echo "[skip] $dep already ✅"
    continue
  fi
  # depth 증가 + 재귀 위임 (DFS)
  : ${PM_DO_DEPTH:=0}
  if [ "$PM_DO_DEPTH" -ge "${PM_DO_DEPTH_LIMIT:-3}" ]; then
    echo "ERROR: depth limit (${PM_DO_DEPTH_LIMIT:-3}) reached at $dep" && exit 1
  fi
  PM_DO_DEPTH=$((PM_DO_DEPTH+1)) fpm-do "$DEP_PRJ" "이슈${DEP_ISS} 해결" || exit 1
done
```

선행 판정은 **별도 함수가 아니다** — 폴링과 같은 `is_completed` 를 재사용한다(타 prj 는
`resolve_path` 로 경로를 푼 뒤 같은 함수에 넘긴다). 판정이 갈리면 *"폴링은 완료로 보는데
auto-deps 는 미완료로 보는"* 상태가 성립하므로 **한 벌만 둔다**(Issue387).

```bash
if [ -z "$dep_prj" ]; then                      # 같은 prj — 위임 대상이 아니다
  is_completed "$PWD" "$dep_iss" && continue
  echo "ERROR: 같은 prj 선행 Issue${dep_iss} 미완료 — 위임 대상이 아니므로 중단한다"; return 1
fi
dep_path=$(resolve_path "$dep_prj") || return 1  # 타 prj — 경로를 풀어 같은 함수로
is_completed "$dep_path" "$dep_iss" && continue
```

⚠️ 이 절에는 예전에 `dep_completed`·`dep_completed_local` 두 벌이 적혀 있었고, 그중 하나는
**섹션 종료 처리(`flag=0`)가 없어** 완료 섹션 이후까지 훑는 다른 판정이었다. 실동작 코드에는
그런 함수가 없다 — 문서만 갈려 있었다(2026-08-11 실측, Issue387).

# HR 게이트 경유 — 신규 기동은 스폰 판정 단일 SSOT 를 탄다 (Issue436_3 T4, 2026-08-24)

신규 스폰 허가 판정의 단일 SSOT 는 인사핀봇(HR) 게이트다 — [fbot-arch.md §호출 경계](../../_doc_arch/fbot-arch.md). `~/.bin/fpm-do` 는 **신규 기동 else 가지 진입 직전**에 게이트 `check` 를 호출한다.

* 호출 계약: `python3 ~/.claude/hooks/fbot-hr-gate.py check --parent <FBOT_ID|-> --depth <PM_DO_DEPTH>` — 종료코드 **0 허가 / 1 거부(사유 stdout) / 2 사용법 오류(호출 계약 깨짐) / 3 내부 오류(DB·policy — 판정 불능, 허가 아님)**(prj3#Issue930 — 게이트 `fbot-hr-gate.py` docstring «종료코드 계약» 이 정본). parent 는 `FBOT_ID` env 있으면 그 값, 없으면 `-`(일반 위임 = 비봇, check 만 경유·레지스트리 등록 없음 — UX 불변) · `FBOT_ID` 가 곧 `--parent` 면 게이트가 **그 봇 자신의 몸체 기동**으로 보고 깊이 = 그 봇의 기존 체인 깊이(새 자식 +1 아님 — prj3#Issue842)
* **fail-open 은 «게이트를 부를 수 없을 때» 뿐**: 게이트 파일 부재·실행체 부재(126/127) 시 기존 `PM_DO_DEPTH >= DEPTH_LIMIT` 독자 검사로 폴백한다 — 위임 인프라가 게이트 미설치로 마비되면 안 된다. **게이트가 답을 냈다면(rc 1·2·3) 차단**이다 — rc 2 는 «호출 계약 깨짐» 으로 stderr 에 알리고 차단, rc 3 은 판정 불능이라 차단. 종전엔 rc 2 가 `--depth` 미지원 호환으로 fail-open 이었으나 게이트가 `--depth` 를 지원해 그 분기는 소멸했고, 오히려 게이트가 미등록 봇·parent 순환·DB 오류를 argparse 오류와 같은 2 로 내 거부가 통과했다(2026-10-03 실측 — prj3#Issue930)
* **판정 단일성**: 기존 깊이 상한 독자 판정(`auto_deps`·신규 기동)은 전부 `hr_gate_check()` 한 함수로 흡수했다. 게이트 실재 시 fpm-do 자체 판정 분기는 없다. `PM_DO_DEPTH` env 전파(+1)는 유지 — 게이트가 체인 깊이를 아는 재료다
* **거부 시**: 사유 출력 + 중단 + 이번 호출이 새로 만든 빈 tmux 창 회수(창 생성이 게이트보다 앞서므로). 호출 전부터 있던 창은 보존
* **불경유 경로**: 생존 pane 프롬프트 주입(interactive 분기)은 SendMessage 동형이라 게이트를 타지 않는다(계약 명시)
* 테스트 override: `FBOT_HR_GATE` env 로 게이트 경로 대체 가능(모의 거부·부재 시뮬레이션용)

# 위임 윈도우 GC (Issue401, 2026-08-16)

위임이 만든 `pm:` 윈도우는 **작업이 끝나도 남는다** — 워커 Claude 는 `-p` 1-shot 이라 죽지만 껍데기 zsh 가 살아 있다. 회수 코드가 없어 위임할수록 쌓였다.

## 회수 조건 — 3중, 하나라도 어긋나면 건드리지 않는다

| # | 조건 | 왜 |
| :-- | :--- | :--- |
| ① | pane 에 **claude 자식 0** | 살아 있으면 작업 중이다. 절대 kill 금지 |
| ② | 마지막 활동 후 **유예 경과**(기본 120분) | `--status`(capture-pane)로 스크롤백을 볼 실익을 죽이지 않는다 |
| ③ | **비활성** 윈도우 | 사용자가 보고 있을 수 있다 |

* 대상은 **`pm` 세션 한정**이고 **`kill-session` 은 쓰지 않는다**(윈도우만). 다른 tmux 세션 불가침
* 실행 시점은 **위임 직전** — `pm` 을 실제로 쓰는 순간이라 hook 배선이 필요 없다(예산 무관, [hook-rules](../../_doc_arch/rules-ondemand/hook-rules-detail.md) 규칙3 준수). 실패해도 위임은 계속된다(`|| true`)
* 수동: `fpm-do --gc` · 임계 조정: `PM_DO_GC_MINUTES=0 fpm-do --gc`(즉시 전부)

## 왜 무한 증가는 아니었나 (그래도 GC 가 필요한 이유)

윈도우 이름이 prj 별 고정(`pmdo{N}`·`cdft` 의 `WIN_NAME`)이라 같은 prj 재위임 시 **재사용**된다 → 상한은 **등록 prj 수 ≤ 45**. 무한은 아니지만 껍데기가 **영구히** 남고, 45개면 윈도우 목록이 실사용에 방해된다.

# 호스트 분기 — 수송 수단 고르기 (prj3#Issue1372_5)

위임 전에 **내 세션의 호스트**를 읽는다: `source ~/.claude/hooks/lib/host-detect.sh; host_detect "$CLAUDE_CODE_SESSION_ID" "$PPID"; echo "$HOST"` (`orca`·`vscode`·`zed`·`terminal`). 정본 절차: [`session-delegation-rules.md`](../../_doc_arch/rules-ondemand/session-delegation-rules.md) «수송 수단 고르기» — 설계 정본은 prj1 `_doc_arch/host-contract.md` «위임 진입».

| 호스트 | 길 |
| :--- | :--- |
| `orca` | 세 걸음(아래) — 한 명령으로 묶지 않는다 |
| 그 밖 | 이 스킬의 `fpm-do` 절차 그대로(러너 `tmux`·`detached`·`pty`) |

* **세 걸음** — ① `"$HOME/.bin/fpm-contract" brief <prj번호> "<지시>"` (지시문·`watch`·`job`) ② `source ~/.claude/hooks/lib/orca-adapter.sh; orca_repo_add <경로>; orca_agent_launch claude path:<경로> "<prompt>"` (`--surface terminal`, 터미널 핸들 보관) ③ `"$HOME/.bin/fpm-contract" await <prj번호> <이슈>` → 종료 값 0 완료(stdout=해시)·3 시간 초과·4 판정 불가·5 번호 없음·6 기동 실패(기록이 `fail` 로 닫힘)·64 사용법 오류. `await` 는 띄운 주체를 묻지 않아 사람이 손으로 띄운 Orca 창에도 붙는다(걸음 ①② 생략)
* **실패 시 자동 전환 없음** — 어댑터가 실패하면 오류 본문을 그대로 사용자에게 보이고, `"$HOME/.bin/fpm-contract" fail <job>`(걸음 ① 의 `job=`)으로 기동 기록을 «기동 실패» 로 닫은 뒤 멈춘다(prj3#Issue1372_8 — 종료 값 0 닫음·1 이미 다른 상태·4 판정 불가·5 job 없음·64 사용법 오류). 같은 일을 몰래 `fpm-do` 로 다시 맡기지 않는다 — 다음 수단은 사람이 고른다. 호스트가 `orca` 가 아니거나 불확실하면 **진입 시** fpm-do 로 간다(실패 후 전환과 다르다)
* **승인은 수송 수단과 무관** — 걸음 ② 직전에 아래 «사용자 승인» 의 위임 계획 컨펌을 같은 모양으로 받는다(타 prj 세션 기동 = 승인 필수)
* **`orca` 는 러너가 아니라 호스트다** — `FPM_RUNNER` 허용값은 `tmux`·`detached`·`pty` 그대로. Orca 안에서도 창 없이 무인으로 돌릴 때·사용자가 «fpm-do 로» 라고 명시할 때는 fpm-do 를 쓴다

# 완료 통지 바인딩 (Issue399, 2026-08-15)

세션 간 메시징이 열려 완료 통지에 **가속 경로**가 생겼다. 폴링을 없애는 것이 아니라 **먼저 도착하는 길**을 하나 더 내는 것이다.

## 왜 리더가 먼저 보내야 하는가 — 주소 획득 문제

워커에게 "리더에게 통지하라"고 시키려면 워커가 **리더 주소**를 알아야 하는데, 그것을 넘길 방법이 없다:

* 🟢 **자기 세션 이름을 얻을 수단이 없다** (실측 2026-08-15) — env 에 없고, `ListAgents` 는 **peer 만** 보여준다. 리더 Claude 도 자기 이름을 모르므로 fpm-do 에 인자로 줄 수 없다
* 🟢 워커가 `ListAgents` 로 추측하는 것도 안 된다 — 같은 prj 세션이 복수일 수 있다(실측: `pm-a3`·`pm-3f` 동시 존재)

**해법은 역방향이다 — 리더가 한 통 보내면 워커가 그 `from` 을 리더 주소로 알게 된다. 왕복 자체가 바인딩이다.**

## 리더측 절차 (Claude 가 수행 — bash 아님)

`--no-wait` 로 위임한 뒤, 결과를 빨리 받고 싶을 때만 한다. **선택 사항**이다.

1. 위임 후 워커 세션이 뜰 때까지 둔다 (기동에 수 초 — 실측 9초 시점에 목록 등장)
2. `ListAgents` 로 워커를 특정한다. **이름만으로 고르지 말 것** — 같은 prj 세션이 여럿일 수 있다. 행에 함께 나오는 **tmux 좌표와 경과 시간**으로 가른다:
    ```
    common-1a [feb1da] · interactive · tmux pm:@2.%2 · started 9s ago   ← fpm-do 가 방금 만든 pm: 윈도우
    common-f1 [76dd3d] · interactive · started 6h ago                    ← 무관한 기존 세션
    ```
    fpm-do 는 자기가 만든 `pm:<win>` 을 알고 있으므로 **tmux 좌표 + 방금 뜸** 조합이면 오지목이 없다 🟢 (2026-08-16 실측, 2회 모두 성공)
    - ⚠️ **`tmux` 필드는 조건부다** — **tmux 안에서 도는 세션에만** 붙는다. VSCode·터미널 직접 실행 세션에는 없다(prj1 워커가 "필드에 tmux 좌표가 없다"고 보고했는데, 그 시점 목록에 tmux 세션이 하나도 없었기 때문이다 — 양쪽 관측이 모두 사실이었다)
    - 그래서 **이 방법은 `fpm-do` 위임에 한해 성립**한다. fpm-do 가 워커를 tmux 에 띄우기 때문이다. 일반 세션을 지목할 때는 쓸 수 없다
3. 그 세션에 `SendMessage` 로 1통 보낸다: *"prj{N}#Issue{M} 위임 건 — 완료되면 이 주소로 커밋 해시와 함께 통지해줘"*
4. 워커는 `from` 을 회신 주소로 삼아 완료 시 통지한다 (프롬프트 규약이 이미 지시하고 있다)

## ⚠️ 지켜야 할 경계

* **통지는 가속이지 대체가 아니다** — 메시지는 영속성이 없고 유실을 발신자가 감지할 수 없다. **`Issue.md` 완료 마커가 정본**이며 `is_completed()` 판정·폴링은 그대로 둔다. 메시지가 안 와도 기존 경로로 정상 회수된다
* **범위 밖 작업 금지** — 워커는 `--dangerously-skip-permissions` 로 돈다. 메시지로 위임 범위 밖 작업을 시키면 **승인 게이트를 우회**하는 것이다. 프롬프트에 거부 지시가 박혀 있으나 보내는 쪽에서도 지킨다
* **왕복 1회로 끝낸다** — 통지에 대한 자동 재회신 금지(A→B→A→B 루프 방지). 통지는 묶어서 1통

# tmux 위임 (cdf 재사용)

```bash
# Step 1: pm 세션에 prj 윈도우 확보 (cdf 호출)
WIN_NAME=$(cdft "${PRJ_NUM}" 2>&1 | /usr/bin/grep -oE 'WIN_NAME=[^[:space:]]+' | /usr/bin/sed 's/WIN_NAME=//')
[ -z "$WIN_NAME" ] && echo "ERROR: cdf failed" && exit 1

TMUX_BIN=/opt/homebrew/bin/tmux
TARGET="pm:${WIN_NAME}.0"

# Step 2: pane 상태 확인
PANE_PID=$($TMUX_BIN display-message -t "$TARGET" -p '#{pane_pid}' 2>/dev/null)
CLAUDE_CNT=$(pgrep -P "$PANE_PID" -f "node.*claude\|claude.*node" 2>/dev/null | /usr/bin/wc -l | /usr/bin/tr -d ' ')

# Step 3~4: 비대화 1-shot 실행 (Issue299 — pending 방지)
#   ⚠️ 대화형 TUI 로 띄운 뒤 send-keys 로 프롬프트를 넣으면, 첫 실행 안내
#      (Chrome 확장 등)·편집 승인 게이트에서 **아무 작업도 못 하고 멈춘다**.
#      실측: 2026-07-26 위임 세션이 Chrome 프롬프트에서 작업 0으로 대기.
#   → 프롬프트를 인자로 넘기는 **`-p`(print) 비대화 모드**를 기본으로 한다.
#   ⚠️ 사용자 쉘 별칭 `cc`(= claude --dangerously-skip-permissions)는
#      **대화형 쉘 전용**이라 스크립트·send-keys 문맥에서는 풀네임을 쓴다.
RESOLVED_CMD=$(resolve_cmd "$CMD_RAW" "$SUFFIX")
# Issue351 — 변환이 원본 지시를 버리는 것을 막는다(실측 2026-08-06: 금지 문구 포함 명령이
#   "/issue-fix-g 40" 으로 축약되며 제약 전부 소실). 변환이 실제로 일어났을 때만 원문을 꼬리에 보존.
#   ⚠️ 한 줄 유지 — send-keys 는 개행을 그대로 흘려 대상 zsh 파싱을 깨뜨린다.
#   기본 안전 지시(파괴적 작업 금지)는 프롬프트가 아니라 아래 env 를 읽는
#   hooks/pm-do-safety-context.sh 가 SessionStart 에서 주입한다 — 변환 경로와 무관하게 항상 남는다.
# Issue399 — 완료 통지 규약이 꼬리에 항상 붙는다(아래 "완료 통지 바인딩" 절 참조).
DELEGATE_PROMPT="$RESOLVED_CMD"
if [ "$RESOLVED_CMD" != "$CMD_RAW" ]; then
  DELEGATE_PROMPT="${RESOLVED_CMD} — [원본 지시 원문 — 제약이 있으면 위 커맨드보다 우선] ${CMD_RAW}"
fi
# Issue342 S3 — 기동자 신호. SessionStart 훅이 caps.launched_by 로 실어 hub 카드가
#   위임 세션을 사람이 띄운 세션과 구분한다. 실동작 코드 `~/.bin/fpm-do` 와 같은 값이어야 한다.
#   Issue351 — 같은 env 를 pm-do-safety-context.sh 도 읽는다. 값을 바꾸면 안전 지시가 끊긴다.
CLAUDE_BIN="FPM_SESSION_ORIGIN=pm-do claude --dangerously-skip-permissions"

if [ "$CLAUDE_CNT" -gt 0 ]; then
  # 이미 대화형 Claude 가 그 pane 을 점유 중 → 프롬프트만 입력(기존 경로).
  # 이 경로는 게이트에 걸릴 수 있으므로 아래 "pending 징후" 확인이 필수.
  # ⚠️ Issue351 — 세션이 이미 떠 있어 SessionStart 훅이 다시 돌지 않는다 → 기본 안전 지시
  #   미주입. 원본 보존(DELEGATE_PROMPT)만이 방어선이다. 무인 위임은 아래 -p 경로를 쓸 것.
  $TMUX_BIN send-keys -t "$TARGET" "$DELEGATE_PROMPT" Enter
  echo "[delegated:interactive] pm:${WIN_NAME}.0 ← ${DELEGATE_PROMPT}"
else
  # pane 이 비어 있으면 비대화 1-shot 으로 실행 (기본 경로)
  # ⚠️ prj1#Issue335 — send-keys 가 보낸 문자열은 대상 zsh 가 **다시 파싱**한다.
  #   프롬프트에 < > | $ 백틱이 있으면 리다이렉션·파이프로 해석되어 명령이 조각나고
  #   claude 가 아예 안 뜨거나 잘린 프롬프트를 받는다(2026-07-28 실측: `zsh: no such file or directory: 성공`).
  #   반드시 zsh ${(qq)} 로 단일 인자화할 것. 메타문자 개별 이스케이프는 누락이 남으므로 금지.
  QUOTED_CMD=${(qq)DELEGATE_PROMPT}
  $TMUX_BIN send-keys -t "$TARGET" "${CLAUDE_BIN} -p ${QUOTED_CMD}" Enter
  echo "[delegated:print] pm:${WIN_NAME}.0 ← ${CLAUDE_BIN} -p ${QUOTED_CMD}"
fi
```

`resolve_cmd`:
```bash
resolve_cmd() {
  local cmd="$1" suffix="$2"
  if echo "$cmd" | /usr/bin/grep -qE '^/'; then
    echo "$cmd"; return
  fi
  local issnum=$(echo "$cmd" | /usr/bin/grep -oE '(이슈|Issue)[[:space:]]*[0-9]+' | /usr/bin/grep -oE '[0-9]+' | head -1)
  if [ -n "$issnum" ] && echo "$cmd" | /usr/bin/grep -qE '(해결|fix|close|종결)'; then
    echo "/issue-fix${suffix} ${issnum}"; return
  fi
  if [ -n "$issnum" ] && echo "$cmd" | /usr/bin/grep -qE '(등록|reg|register)'; then
    echo "/issue-reg${suffix}"; return
  fi
  echo "$cmd"
}
```

# 실행 모드 — `-p` 비대화가 기본 (Issue299·Issue300)

> 규칙 SSOT: [`_doc_arch/rules-ondemand/session-delegation-rules.md`](../../_doc_arch/rules-ondemand/session-delegation-rules.md). 실동작 코드는 **`~/.bin/fpm-do`** 이며 본 문서와 동일 분기를 갖는다(둘 중 하나만 고치면 반쪽 — Issue300 실측).

| 모드 | 명령 | 언제 | 특징 |
| :--- | :--- | :--- | :--- |
| **비대화(기본)** | `FPM_SESSION_ORIGIN=pm-do claude --dangerously-skip-permissions -p '<프롬프트>'` | 위임·자동화 전부 | 게이트 없음. 끝나면 프로세스 종료 → 완료 판정이 명확 |
| 대화형(예외) | `FPM_SESSION_ORIGIN=pm-do claude --dangerously-skip-permissions` + send-keys | 사람이 중간 개입할 작업 | **첫 실행 안내·승인 게이트에서 멈춘다**. 사람이 붙어 있을 때만 |

* `FBOT_ID=<봇>` 는 **봇 결속 신호**다(prj3#Issue438) — 봇으로 스폰할 때 command-prefix 로 함께 붙인다.
    - ⚠️ **호출자 셸의 env 는 전달되지 않는다.** tmux 새 창은 tmux **서버**의 env 를 상속하므로 `FBOT_ID=x fpm-do …` 처럼 호출해도 대상 세션에는 닿지 않는다
    - 빠뜨리면 봇으로 띄운 세션이 **일반 세션으로 뜬다** — 출근 훅 미발화·작업이 봇 이름에 귀속되지 않음(계약 F4)·hub 봇 카드에 미표시. 실발생 2026-08-26
    - 실제 형태: `FBOT_ID=fbot-chief-narae FPM_SESSION_ORIGIN=pm-do claude --dangerously-skip-permissions -p '<프롬프트>'`
* `FPM_SESSION_ORIGIN=pm-do` 는 **기동자 신호**다(Issue342 S3) — hub 카드가 위임 세션을 사람이 띄운 세션과 구분한다. 빠뜨려도 위임 자체는 동작하나 카드에서 출처가 미상이 된다. ⚠️ **Issue351 이후로는 안전 지시 주입의 열쇠이기도 하다** — 빠뜨리면 방어선이 사라진다(아래)

## 안전 지시는 어디서 오는가 (Issue351)

위임 세션은 `--dangerously-skip-permissions` 로 돌아 **도구 승인 게이트가 0** 이다. [`session-delegation-rules.md`](../../_doc_arch/rules-ondemand/session-delegation-rules.md) 는 *"프롬프트에 파괴적 작업 금지를 명시하라"* 고 요구했지만, `resolve_cmd` 변환이 그 문구를 통째로 버렸다(실측 2026-08-06 — 금지 문구 포함 명령이 `/issue-fix-g 40` 으로 축약). 그래서 방어선을 **두 겹**으로 나눴다.

| 겹 | 무엇 | 어디서 | 변환에 견디나 |
| :--- | :--- | :--- | :--- |
| **기본** | 파괴적 작업 금지 일반 지시(`rm -rf`·`git reset --hard`·외부 시스템 쓰기·프로젝트 밖 부작용) | [`hooks/pm-do-safety-context.sh`](../../hooks/pm-do-safety-context.sh) — `FPM_SESSION_ORIGIN=pm-do` 를 보고 SessionStart 에서 `additionalContext` 주입 | ✅ 프롬프트를 안 거치므로 무관 |
| **특화** | 이 작업 한정 제약(ex: *"rclone 실행 금지"*) | `DELEGATE_PROMPT` — 변환이 일어났을 때 원문을 꼬리에 보존 | ✅ 변환돼도 원문이 남음 |

* **왜 프롬프트에만 두지 않았나** — 변환 경로가 늘어날 때마다 방어선이 다시 샌다. 기동 신호(env)는 변환과 독립이다
* ⚠️ **대화형 경로는 기본 겹이 없다** — 세션이 이미 떠 있으면 SessionStart 가 다시 돌지 않는다. 특화 겹만 유효하므로 무인 위임에는 `-p` 를 쓴다
* 위임 세션이 두 겹을 모두 받으면 **더 구체적인 쪽(특화)이 우선**한다. 단 범위를 넓히는 방향으로는 해석하지 않는다

* 사용자 쉘에서 손으로 띄울 때는 별칭 `cc -p '<프롬프트>'` 가 동일하다. **별칭은 대화형 쉘 전용**이므로 스크립트·`send-keys`·cron 에서는 `claude --dangerously-skip-permissions -p` 풀네임을 쓴다
* `-p` 는 1-shot 이다. 다단계 대화가 필요하면 프롬프트에 절차를 전부 적거나 `--continue`/`--resume` 으로 이어붙인다
* **pending 징후**: `tmux capture-pane` 에 `Do you want`·`❯ 1. Yes`·`Enter to confirm` 이 보이면 게이트에 걸린 것이다. 위임이 진척 0 이면 이걸 먼저 확인한다

# 완료 폴링

동기·비동기 양쪽이 **단일 폴링 지점**(`poll_delegate`)을 쓴다. 결과는 `POLL_*` 전역으로 돌려준다.

```bash
# 반환 0=완료 · 3=타임아웃이지만 세션은 아직 작업 중 · 2=타임아웃+세션 종료
poll_delegate() {
  local prj_path="$1" iss_num="$2" target="$3"
  local max_iters=$((TIMEOUT / POLL_INTERVAL))
  local start_ts=$(/bin/date +%s) iter=0
  POLL_HASH=""; POLL_ELAPSED=0; POLL_ITERS=0
  while [ "$iter" -lt "$max_iters" ]; do
    if is_completed "$prj_path" "$iss_num"; then
      POLL_HASH=$(extract_hash "$prj_path" "$iss_num")
      POLL_ELAPSED=$(( $(/bin/date +%s) - start_ts )); POLL_ITERS=$iter
      return 0
    fi
    /bin/sleep "$POLL_INTERVAL"; iter=$((iter + 1))
  done
  POLL_ELAPSED=$(( $(/bin/date +%s) - start_ts )); POLL_ITERS=$iter
  pane_has_claude "$target" && return 3   # Issue371 축C
  return 2
}
```

## 축C — 타임아웃은 실패가 아니다 (Issue371)

종전엔 `TIMEOUT` 초과를 무조건 실패로 보고해서 **31분에 끝난 작업도 실패로 읽혔다**. 이제 `pane_has_claude` 로 위임 세션 생존을 확인해 갈라 본다:

| 반환 | 상황 | 보고 |
| :-: | :--- | :--- |
| 0 | `✅` 감지 | 완료 + hash + 소요시간 |
| **3** | 타임아웃 + **세션 생존** | *"진행 중 — 실패가 아니다"*. `PM_DO_TIMEOUT` 증액 또는 `--no-wait` 전환 안내 |
| 2 | 타임아웃 + 세션 종료 | 실패. `✅` 미기록 |

## 축B — 위임 이력 (Issue371)

종전 fpm-do(구 `pm-do`) 는 자기 상태를 **어디에도 기록하지 않았다** — 지역변수와 tmux 스크롤백에만 있어 *"어제 무엇을 위임했나"* 에 답할 수단이 0이었다.

* 경로: **`~/_git/___common/data/aoa/deleg/log.jsonl`** (`PM_DO_LOG` 로 덮어쓰기, `PM_DO_LOG_DISABLE=1` 로 끄기)
    - 위치는 **prj5 소유**다(prj5#Issue62 · prj3#Issue381, 2026-08-11) — aoa 계열 상주 자산의 런타임 저장소를 `___common/data/aoa/` 로 단일화했다. **집행만 prj3 몫**이다(writer 가 `~/.bin/fpm-do`)
    - 📌 기존 `~/.claude/data/aoa/deleg/log.jsonl` 은 **지우지 않는다** — 공존 구간을 인정한다
* `.gitignore` 대상 — 증가형 append-only 로그. ⚠️ prj5 `.gitignore` 의 `data/aoa/deleg/`(커밋 `4c19f6d`)가 **선행 조건**이다. 그 전에는 문서가 *"이미 ignore"* 라 적었지만 실제로는 아니었고(추적 12건), 그대로 옮겼으면 위임 로그가 타 repo 에 커밋됐다
* **필드명을 aoa-memory `job` 테이블과 맞춘다** — DB 도입 시 `INSERT … SELECT` 로 이관되게

```json
{"id":"20260809T080000Z-123","store":"deleg","kind":"delegate","status":"running",
 "payload":"prj15#Issue3 /issue-fix-m 3","result":"","attempts":1,"created_at":1786262126}
```

| 시점 | status | result |
| :--- | :--- | :--- |
| 기동 직후 | `running` | `""` |
| 완료 | `done` | hash |
| 타임아웃 + 세션 생존 | `running` | `timeout-alive` |
| 타임아웃 + 세션 종료 | `failed` | `timeout-dead` |

`job_id` 는 위임 1건을 관통해 기동·종료 레코드를 묶는다. 기록 실패는 **fail-soft**(위임을 막지 않는다).

⚠️ **경계 — 여기서 더 나가지 않는다.** append 1건까지가 안전선이고, 이 파일을 여러 프로세스가 조회·중재하기 시작하면 그게 DB 재발명이다. 선례: aoa-mq `handoff/` 가 "소비 후 삭제" 규약만 있고 강제가 없어 10건 무기한 누적.

## 축A — `--no-wait` 완료 알림 (Issue371)

종전 `--no-wait` 는 던지고 끝이라 **완료를 아무도 알려주지 않았다.** 백그라운드 감시를 붙이고 결과를 호출자 수신함에 넣는다.

```bash
if [ "$wait_mode" != "wait" ]; then
  send_sh="$HOME/.claude/hooks/session-send.sh"
  [ -x "$send_sh" ] || { echo "[fpm-do] WARN: ${send_sh} 없음 — 감시 없이 리턴"; return 0; }
  caller_pwd="$PWD"
  (
    poll_delegate "$prj_path" "$iss_num" "$target"; rc=$?
    case "$rc" in
      0) msg="✅ prj${prj_num}#Issue${iss_num} 완료 — hash ${POLL_HASH:-noHash} (${POLL_ELAPSED}s)" ;;
      3) msg="⏳ … ${TIMEOUT}s 경과했으나 위임 세션은 아직 작업 중. 실패가 아니다" ;;
      *) msg="⚠️ … ${TIMEOUT}s 타임아웃 + 세션 종료(✅ 미기록). 확인 필요" ;;
    esac
    "$send_sh" "$caller_pwd" "$msg" "fpm-do"
  ) >/dev/null 2>&1 &
  echo "[fpm-do] --no-wait — 즉시 리턴. 완료되면 다음 프롬프트에 알림이 뜬다"
  return 0
fi
```

* 배달은 [`hooks/session-inbox.sh`](../../hooks/session-inbox.sh) 가 호출자의 **다음 프롬프트**에 주입한다(pull). **새 hook 을 만들지 않는다**
* ⚠️ **push(`send-keys`)로 알리지 않는다** — 비tmux·IDE 세션에 닿지 않고, 상대가 입력 중이면 깨지고, 전달 여부를 알 수 없다
* ⚠️ `>/dev/null 2>&1 &` 로 fd 를 끊는다 — 안 끊으면 호출자(Claude Bash 도구 등)가 자식의 파이프를 기다려 **즉시 리턴이 무의미해진다**
* ⚠️ **`set -e` 함정** — `poll_delegate; rc=$?` 로 쓰면 타임아웃 반환(2/3) 순간 **서브셸이 즉사**해 알림도 로그도 남지 않는다. **`|| rc=$?` 필수**. 동기 경로도 동일(2026-08-09 실위임에서 발각). 인라인 while 이던 종전 코드엔 없던 함정이라, **함수 추출 리팩터 시 반드시 점검**
* 실행 검증(2026-08-09, 실위임 **2회**) — 양쪽 경로 전 구간 통과:
    - **타임아웃**(rc=2): 기동 → `running` → 40s 후 `failed`/`timeout-dead` → 수신함 → 배너 도달
    - **완료**(rc=0): prj101#Issue2 → 30s 후 `done` + **hash `332e82d` 회수** → 배너 `✅ … 완료 — hash 332e82d (30s)`
    - ⚠️ hash 검증에는 **추적되는 파일**이 필요하다 — 대상 repo 가 문서를 gitignore 하면 커밋이 안 생겨 `extract_hash` 를 확인할 수 없다

`extract_completion_hash`:
```bash
extract_completion_hash() {
  local path="$1" iss="$2"
  /usr/bin/awk '/^# ✅ 완료/{flag=1; next} flag && /^# /{flag=0} flag' "${path}/Issue.md" \
    | /usr/bin/grep -E "^## Issue${iss}:.*✅" \
    | /usr/bin/grep -oE 'commit:[[:space:]]*[a-f0-9]+' \
    | /usr/bin/sed 's/commit:[[:space:]]*//' \
    | head -1
}
```

* hash 추출 패턴: `Issue<N>:.*commit: <hash>.*✅`
* hash 없이 ✅만 있으면 hash 자리에 `noHash` 반환 후 사용자 안내

# 사용자 승인 (Opus 4.8 실행 제약)

호출 직전 출력 후 컨펌:

```
[fpm-do plan]
  대상 prj: 15 (~/_git/__all/fSnippet)
  도메인: m → /issue-fix-m
  명령: /issue-fix-m 3
  타임아웃: 1800s, 폴링: 60s
진행할까요? (y/N)
```

`--auto-deps`로 다건 위임 시 전체 계획을 일괄 출력 후 한 번에 컨펌.

# 환경 변수

| 변수                  | 기본값 | 설명                           |
| :-------------------- | :----- | :----------------------------- |
| `PM_DO_POLL_INTERVAL` | 60     | 폴링 간격 (초)                 |
| `PM_DO_TIMEOUT`       | 1800   | 타임아웃 (초, 30분)            |
| `PM_DO_DEPTH_LIMIT`   | 3      | 재귀 의존성 depth 상한         |
| `PM_DO_DEPTH`         | 0      | 내부 사용 (재귀 카운터)        |
| `PM_DO_LAUNCH_DIR`    | `/tmp` | 기동 파일 디렉토리 (Issue1047) |

# 보고 형식

성공:
```
[fpm-do] prj15#Issue3 → completed
  hash: 7a8f3c2
  duration: 612s (10.2m)
  poll iters: 11
```

실패(타임아웃):
```
[fpm-do] prj15#Issue3 → TIMEOUT
  elapsed: 1800s
  last pane capture (50 lines):
  ...
```

# 의존 룰·SCAR

* **`~/.claude/_doc_arch/fpm-do.md` — 본 자산의 설계 SSOT (prj3 소유)**. 자산 3벌 동기화 경계(⚠️ prj1 plugin 배포판이 Issue351 미반영), 실행 10단계 실측, `--auto-deps` 파싱 결함. ⚠️ 본 SKILL 은 *실행 단계*, 설계 문서는 *왜·어디가 갈라졌나*를 담는다
* `~/.claude/_doc_arch/session-delegation.md` — 위임 아키텍처 전반(3계층 중복·결손·DB 도입 경계)
* **`~/.claude/_doc_arch/rules-ondemand/session-delegation-rules.md` — 세션 기동 표준 SSOT (Issue300)**. `-p` + `--dangerously-skip-permissions` 강제, 게이트를 사용자에게 넘기지 않기
* `~/.claude/rules/issue-g.md` 규칙2 `* depends:` 필드 정의 (Issue17)
* `~/_git/___pm/.claude/skills/cdf/index.md` — tmux pane 라우팅
* `~/_git/___pm/Projects.md` — 번호↔경로↔Domain SSOT
* `${CLAUDE_PLUGIN_ROOT}/bin/fpm-do`(번들 사본) · `~/.bin/fpm-do`(원본) — bash 호출용 래퍼 (비-Claude 컨텍스트)

# Opus 4.8 실행 제약

공통 제약은 [`~/.claude/rules/execution-rules.md`](~/.claude/rules/execution-rules.md) 참조. 이 skill 특화:

* 재귀 위임 depth 상한: 3 (무한 루프 방지)
* 폴링 횟수 상한: `TIMEOUT / POLL_INTERVAL` (기본 30회)
* 사용자 승인 필수: 첫 위임 직전 1회 + `--auto-deps` 다건 시 일괄 1회
* 파괴적 동작 없음 — kill·rm·force-push 미사용

## 자유 명령(이슈 번호 없음) 완료 판정 (prj3#Issue979_3)

비봇 위임의 자유 명령은 `timeout` 래퍼 + `--output-format json` 으로 띄우고 **exit code + JSON `result`** 로 완료를 판정한다(Issue.md 마커 불필요). 마감(`PM_DO_TIMEOUT`) 초과 시 몸체를 kill 하고 로그를 `~/.claude/data/fpm-do-free/` 에 보존한다. 상세: [`_doc_arch/fpm-do.md`](../../_doc_arch/fpm-do.md) "자유 명령 완료 판정".
