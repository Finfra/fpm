#!/usr/bin/env bash
# pm-do-safety-context.sh — SessionStart hook (matcher: 없음 — 전 세션 진입), Issue351
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 본 hook 은 모든 프로젝트가 공유.
#   cwd ≠ ~/.claude 면 즉시 수정 금지 → ~/.claude/Issue.md 이슈 등록 후 처리.
#   배선 색인: ~/.claude/_doc_arch/hook-arch.md · 절차: ~/.claude/_doc_arch/rules-ondemand/hook-rules.md
#
# 발동: pm-do 가 심은 env FPM_SESSION_ORIGIN=pm-do 인 위임 세션에서만.
#       additionalContext 로 파괴적 작업 금지 지시를 주입한다.
# no-op: 그 외 모든 세션(사람 기동·board runner·ide) → 첫 줄 case 에서 즉시 exit 0.
#
# 왜 필요한가 (Issue351): 위임 세션은 --dangerously-skip-permissions 로 돌아 도구 승인
#   게이트가 0이다. _doc_arch/rules-ondemand/session-delegation-rules.md 는 "프롬프트에 파괴적 작업 금지를
#   명시"하라고 요구하지만, pm-do 의 자연어→슬래시 변환(resolve_cmd)이 그 문구를 통째로
#   버린다(실측 2026-08-06: 금지 문구 포함 명령이 "/issue-fix-g 40" 으로 축약). 프롬프트에
#   의존하는 한 변환 경로마다 방어선이 새므로, 기동 신호(env)로 주입해 변환과 무관하게
#   항상 남게 한다. 사용자 특화 제약의 보존은 ~/.bin/fpm-do 가 담당(2원 — 같은 이슈).

# prj3#Issue1372_4 — 「위임받은 몸체」 판정은 lib/delegated-body.sh 한 곳이다. 일반 세션은 env 비교 1회로 끝나고(fork 0),
#   env 가 없으면 handoff 마커 디렉토리가 있을 때만 stdin 의 session_id 를 본다(resume·compact 로 SessionStart 가 다시 도는 handoff 몸체).
#   handoff 의 첫 시작은 마커가 아직 없어 여기서 비껴간다 — 그 몸체의 안전 문구는 지시문(fpm-contract brief)에 실려 있다
_HSD="${BASH_SOURCE[0]:-$0}"; case "$_HSD" in */*) _HSD="${_HSD%/*}" ;; *) _HSD="." ;; esac
. "$_HSD/lib/delegated-body.sh" 2>/dev/null || exit 0
if [ "${FPM_SESSION_ORIGIN:-}" != "pm-do" ]; then
  fpm_handoff_dir
  [ -d "$FPM_HANDOFF_DIR_OUT" ] || exit 0                          # ← 일반 세션 무비용 게이트
  _IN="$(cat)"
  case "$_IN" in *'"session_id"'*) _SID="${_IN#*\"session_id\"}"; _SID="${_SID#*\"}"; _SID="${_SID%%\"*}" ;; *) exit 0 ;; esac
  fpm_delegated_kind "$_SID" || exit 0
fi

# prj3#Issue749 — 핀봇 몸체(FBOT_ID)에만: 사람에게 물을 것은 평문 번호 목록으로 쓰고 턴을 끝낸다.
#   `-p` 몸체에는 AskUserQuestion 이 없고, mq [컨펌] 우회는 답이 돌아와도 재개 경로가 없다(2026-09-28 실발생).
#   Stop 의 fbot-idle.sh → fbot-inbox.py defer 가 질문을 중계하고, 답이 오면 이 봇을 재기동한다.
#   prj3#Issue757·831 — 받는 쪽은 역할로 갈린다: 팀원(워커·인사·발굴)의 질문은 **그 팀장**, 팀장의 질문은 **총괄**, 총괄의 질문은 의뢰 세션(사람).
#   비봇 pm-do 몸체는 중계 대상이 아니라(결속 마커가 없어 idle 훅이 안 돈다) 싣지 않는다.
BOT_Q=""
if [ -n "${FBOT_ID:-}" ]; then
  BOT_Q='\n\n[핀봇 질문 규약 — Issue749] 스스로 결정할 수 없는 것이 생기면 **AskUserQuestion·mq [컨펌] 을 쓰지 말고** 질문을 선택지 번호 목록(1) … 2) …)으로 쓰고 그 자리에서 턴을 끝낸다. 질문은 자동 전달된다 — 팀원이면 **네 팀장**에게(팀장이 답하거나 총괄에게 올린다), 팀장이면 **총괄**에게(총괄이 답하거나 사람에게 올린다), 총괄이면 사람에게 의뢰를 받은 세션으로(Issue757·831). 답이 오면 이 봇이 답을 들고 다시 기동된다. 질문한 뒤 추측으로 진행하지 않는다.'
fi

# prj3#Issue951 — 모든 pm-do 몸체(봇·비봇): FPM_SESSION_ORIGIN=pm-do 는 fpm-do 의 `-p` 기동 경로에서만 심긴다.
#   `-p` 는 턴 종료 = 프로세스 종료라 백그라운드 작업이 함께 죽고 완료 알림을 받을 다음 턴이 없다(2026-10-05 prj3a R1 실발생).
#   집행은 Stop 가드(pm-do-bg-guard.sh — 1회 block)와 포기 시 즉시 보고(fbot-idle.sh)가 한다. 이 문단은 첫 시도부터 피하게 하는 안내다.
BG_RULE=''
[ "${FPM_SESSION_ORIGIN:-}" = "pm-do" ] && BG_RULE='\n\n[-p 몸체 백그라운드 규약 — prj3#Issue951] 이 세션은 `claude -p` 1회 실행이다 — **턴이 끝나면 프로세스가 끝나고 백그라운드 작업(Bash `run_in_background`·Monitor)도 함께 죽는다.** 완료 알림을 받을 다음 턴은 없다. 오래 걸리는 명령은 foreground(timeout 600000 이내)로 돌리고, 그보다 길면 백그라운드로 걸되 명령 끝에 종료 표지를 남기고(`…; echo rc=$? >> LOG`) **같은 턴에서** foreground 대기(`until grep -q ^rc= LOG; do sleep 20; done`, 10분마다 반복)로 끝날 때까지 기다린 뒤 답한다. «끝나면 알림이 온다» 며 턴을 끝내지 않는다 — 미완 백그라운드를 남기고 끝내면 Stop 가드가 한 번 되돌리고, 그래도 끝내면 그 일은 즉시 미완료(incomplete)로 보고된다.'
# prj3#Issue1008 — 남은 일 보고 규약: «사람이 할 일만 남음» 만 적고 무엇을 어떻게 할지를 빼먹는 재발(2026-10-09 common/2501a2a2). 모든 pm-do 몸체 공통.
BG_RULE="$BG_RULE"'\n\n[남은 일 보고 규약 — prj3#Issue1008] 완료 보고에 남은 일이 있으면 각 건에 실행 주체 태그를 붙인다 — `[세션]`(내가 이어서)·`[승인]`(결정 권한자 컨펌)·`[사람]`. `[사람]` 은 **실행할 명령 또는 클릭 경로 1줄이 필수**다 — «사람이 할 일만 남았다» 만 쓰고 끝내지 않는다. mq·인박스 id 를 가리킬 때는 `prj<N> Issue<M>` 과 결정할 것·선택지 요지 1줄을 함께 적는다 — id 만으로는 사람이 내용을 모른다(prj3#Issue1060).'

# 비실행 관리직(총괄·팀장)에게는 «같은 턴에서 기다려라» 가 워커를 기다리라는 뜻으로 읽힌다 — 실측 3일 22건이 전부 팀장의
#   워커 대기 폴링 루프였다. 워커 보고는 인박스로 와서 관리직을 다시 깨우므로(fbot-manager.md §퇴근 재기상) 기다리지 않고 턴을 끝내게 한다.
#   판정은 fbot-org `is_nonexec` 단일 지점(pm-do-bg-guard.sh·fbot-idle.sh 와 같다). 봇 몸체만 fork 1회.
if [ -n "${FBOT_ID:-}" ] && [ -f "$(dirname "${BASH_SOURCE[0]:-$0}")/fbot-org.py" ] \
   && [ "$(python3 "$(dirname "${BASH_SOURCE[0]:-$0}")/fbot-org.py" nonexec --bot-id "$FBOT_ID" 2>/dev/null)" = "true" ]; then
  BG_RULE="$BG_RULE"'\n\n[관리직(총괄·팀장) — prj3#Issue951] 배분·지시한 **워커를 기다리려고 백그라운드·`until` 대기 루프를 걸지 않는다** — 워커의 보고는 네 인박스로 와서 너를 다시 깨운다. 배분·지시를 마쳤으면 그 자리에서 턴을 끝낸다. 위 «같은 턴에서 기다린다» 는 네가 직접 돌리는 명령에만 해당한다.\n\n[관리직 기동 규약 — prj3#Issue955] 워커 기동은 `dispatch --spawn` 만 쓴다(독립 세션으로 떠서 네 턴이 끝나도 산다). next_step 의 `fpm-do` 를 `run_in_background` 로 직접 걸지 않는다 — 턴이 끝나면 `hr_gate_check`·dispatch-claim 등 기동 전 구간에서 죽어 스폰이 유실되거나 잠금이 남을 수 있다.'
fi

# quoted 문자열 — bash 확장 없음. \n 은 리터럴로 나가 JSON 파서가 개행으로 읽는다.
# prj3#Issue995 — 사용자 승인 범위. fpm-do `--approve publish` 가 기동 줄에 심는 FPM_APPROVED 를 **허용 목록으로만** 읽는다
#   (허용 밖 값·빈 값 = 승인 없음). 실발생 2026-10-08: 발행 창구 prj4 로의 게시 위임이 아래 «게시 금지» 와
#   «범위를 넓히는 방향으로 해석하지 않는다» 에 100% 막혔다 — 사용자 승인을 실을 경로가 없었다(두 계약이 갈라짐).
#   승인 가능한 것은 «게시» 1종이다. 배포·결제·원격 동기화는 승인 경로를 두지 않는다.
#   위임 세션 안에서의 재승인(중첩 전파)은 fpm-do 가 거부한다 — 판정은 fpm-do `approve_validate` 단일 지점.
EXT_LINE='- 외부 시스템 쓰기: 배포·게시·결제·원격 동기화(`rclone sync`/`delete` 등)'
APPROVE_RULE=''
case ",${FPM_APPROVED:-}," in
  *,publish,*)
    EXT_LINE='- 외부 시스템 쓰기: 배포·결제·원격 동기화(`rclone sync`/`delete` 등) — 승인된 항목은 아래 «승인 범위» 를 따른다'
    APPROVE_RULE='\n\n[승인 범위 — FPM_APPROVED=publish, prj3#Issue995] 의뢰 세션이 사용자의 게시 승인을 실어 보냈다. **위임 명령이 지목한 채널·콘텐츠만** 게시한다 — 지목 밖 채널·추가 게시·기존 글 수정·삭제는 금지. 채널을 특정할 수 없으면 게시하지 말고 질문으로 끝낸다. 게시 후 URL 을 기록하고 보고한다.' ;;
esac
# prj3#Issue995 — 막혔을 때 빈손·허위 기록 방지(실측: 게시 거부 세션이 원고도 없이 «콘텐츠 위치» 를 Issue.md 에 적었다)
GATE_RULE='\n\n[게이트 앞 산출물 — prj3#Issue995] 위 금지 항목에 막혀도 그 **앞 단계**(원고·준비물·검증)는 완성해 두고 보고한다. 기록·보고에는 **실제로 존재하는** 산출물만 적는다 — 만들지 않은 경로를 적지 않는다.'

printf '%s%s%s%s%s%s%s%s\n' '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"[pm-do 위임 세션 — 안전 지시 (Issue351)]\n\n이 세션은 pm-do 위임으로 `--dangerously-skip-permissions` 기동되어 **도구 승인 게이트가 없다**. 아래는 사용자 승인 없이 실행 금지 — 필요하다고 판단되더라도 실행하지 말고 Request.md(업무)·Issue.md(시스템)에 기록한 뒤 보고만 한다.\n\n- 파일 파괴: `rm -rf`, 대량 삭제, 검토 없는 덮어쓰기\n- git 파괴: `git reset --hard`, `git push --force`, `git branch -D`, `git clean -fd`\n' "$EXT_LINE" '\n- 위임받은 프로젝트 **밖**으로의 부작용: 타 repo 코드·문서 수정·커밋, 원장 밖 타 prj 세션 기동(중첩 pm-do). 단 결정 권한 C·L 예외 — 타 repo `Request.md` 접수(git 미추적)·`Issue.md` 이슈 **등록**(그 블록만 커밋)·`fbot-lead dispatch` 경유 배분 — 은 진행한다(rules/input-interpretation-rules.md «예외 — 결정 권한 C·L 등급», Issue756). Request.md 접수 직후엔 «접수만 / 접수+배분» 을 정한다 — 규격 확정이면 `fbot-lead dispatch --issue Req<N>` 로 배분, 미확정이면 `# ⏸️ 보류`(request-rules «접수만 / 접수+배분», prj3#Issue1282)\n\n위임 명령에 이보다 구체적인 제약이 함께 왔다면 **그쪽이 우선**한다(범위를 넓히는 방향으로는 해석하지 않는다). 근거: _doc_arch/rules-ondemand/session-delegation-rules.md · rules/execution-rules.md §5' "$GATE_RULE" "$APPROVE_RULE" "$BG_RULE" "$BOT_Q" '"}}'
exit 0
