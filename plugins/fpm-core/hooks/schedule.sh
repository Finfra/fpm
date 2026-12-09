#!/usr/bin/env bash
# ⚠️ 글로벌 SCAR — 모든 프로젝트 공유. 즉흥 수정 금지(cwd ≠ ~/.claude 면 Issue.md 등록 후 처리)
#    절차: ~/.claude/rules/global-scar-change-rules.md
# 🔒 집행: advisory — `check` 가 선언↔등재 drift 를 fail-loud(rc=1)로 알린다. 생성을 막지는 않는다
# 📚 설계 SSOT: ~/.claude/_doc_arch/schedule-arch.md   (Issue537)
#
# schedule.sh — 이벤트 구동 **단일 진입점**. 선언 파일 하나(data/schedule.yml)를 읽어
#   유닛을 굽고(write), 배선을 감사하고(check), 신호를 라우팅한다(dispatch).
#
#   schedule.sh status [--json] [--runs N]  # 선언 3종 + 실행 실적 (--json = hub /schedule-data 소비, prj3#Issue570)
#   schedule.sh user list                   # 사용자 잡 목록 (schedule.user.yml, prj3#Issue579)
#   schedule.sh user add --name N --run CMD --at 02:00|--every 5m|--manual [--cwd D --timeout S]
#     └ --at·--every 는 **반복 지정** 가능하고 `07:03=morning` 처럼 `=` 뒤에 그 배선의 arg 를 단다
#   schedule.sh user remove --name N [--cascade]  # 스케줄·mq 예약이 걸려 있으면 거부(Issue701). --cascade = 스케줄까지 함께
#   schedule.sh user job-add|job-edit --name N (--run CMD | --steps-json '[…]') [--desc …]  # 잡만 (prj3#Issue691)
#   schedule.sh user bind --job J --at HH:MM[=arg] | unbind --job J --event E          # 스케줄만
#   schedule.sh user note --job J --event E --desc TEXT   # 스케줄 1건 설명 (빈 값 = 지움)
#   schedule.sh user pause|resume --name J [--event E]   # 잡 전체 또는 스케줄 1건 멈춤
#   schedule.sh catalog [--json]            # 잡 스텝 후보 — 커맨드·스킬·잡·스크립트
#   schedule.sh job suggest --prompt P [--json]  # 프롬프트 → 잡 후보 1~3 (제안만, 저장 안 함)
#   schedule.sh dispatch <event>            # 신호원이 부르는 문 (선언된 바인딩을 따른다)
#   schedule.sh dispatch --job <잡> [--arg V] [--force] [--json]  # 일회성·화면 실행 (Issue540)
#   schedule.sh write  [event]     # timer·calendar → plist/unit 생성·등재 (멱등)
#   schedule.sh failwatch [--dry]           # 같은 잡이 연속 N회(기본 3·잡별 subscribe fail.n 이 덮음) rc≠0 이면 구독 채널로 1회 통지·백오프·해소 시 리셋 + stale 구독 판정 (Issue1202·1258)
#   schedule.sh subscribers <잡>|--all [--json] [--event E]  # 잡 subscribe: 선언 해석 — 통지 대상의 판정 단일 지점 (prj3#Issue1258)
#   schedule.sh catchup [--now ISO] [--dry]  # 전원 꺼짐 중 놓친 슬롯 보충 — 이벤트의 catchup: <창> 안, 최근 1건 (Issue878)
#   schedule.sh check              # 선언 ↔ 등재 대조 + raised_by 배선 검증
#   schedule.sh status             # OS·선언·실행 3계층 + 다음 실행 예정
#   schedule.sh show   <event>     # 생성될 유닛 내용 (등재하지 않음)
#   schedule.sh path   <event>     # 유닛 절대경로
#   schedule.sh backend            # launchd | systemd | none
#
# ## 왜 진입점이 하나인가
#   종전 구동 주체가 넷이었다 — launchd plist 5개·hub 서버 데몬 스레드·sleep hook·
#   jmDashboard 브라우저 리프레시. 그중 hub 스레드는 `launchctl` 이 존재조차 몰라
#   "돌았는지" 를 확인할 수단이 없었다. 신호원은 넷으로 두되 **판정은 여기 한 곳**이다.
#
# ## 상주하지 않는다
#   호출당 1회 실행하고 끝난다. 시각 판정은 launchd 가 이미 하므로 다시 하지 않는다.
#   단일 장애점은 *상주*해서 생기지 *단일*해서 생기지 않는다.
#
# ⚠️ 선언 파일의 바인딩 키는 `event`/`job` 이다. `on:` 은 YAML 1.1 에서 불리언 True 로
#    파싱되어 값이 통째로 사라진다(실측). 상세: 설계 문서 "키 이름은 event/job 이다".

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

# ── env knob 3종 ─────────────────────────────────────────────────────────
#   테스트가 실제 시스템을 건드리지 않고 돌 수 있게 하는 유일한 장치다.
#   격리 테스트는 세 개를 전부 갈아끼운다(설계 "테스트 시나리오" T1).
YML="${SCHEDULE_YML:-$ROOT/data/schedule.yml}"
LABEL_PREFIX="${SCHEDULE_LABEL_PREFIX:-kr.finfra.sched-}"
LEDGER="${SCHEDULE_LEDGER:-$ROOT/data/schedule/ledger.tsv}"
# prj3#Issue579: UI 가 쓰는 두 번째 선언. 기본은 YML 옆이며 **없어도 정상**이다.
#   시스템 선언(YML)은 주석이 본체라 기계가 쓰지 않는다 — 소유권 경계가 파일 경계다.
USER_YML="${SCHEDULE_USER_YML:-${YML%.yml}.user.yml}"

die() { printf 'schedule: %s\n' "$*" >&2; exit 1; }

[ -f "$YML" ] || die "선언 파일 없음: $YML"
command -v python3 >/dev/null || die "python3 없음 — YAML 파싱 불가"

# ── 백엔드 판정 — 플랫폼을 아는 유일한 곳 ────────────────────────────────
#   호출측(설치 스크립트·문서·사람)이 플랫폼을 알 필요가 없어야 한다.
#   fbot-schedule.sh 가 Issue454 에서 확립한 계약을 그대로 승계한다.
backend() {
  case "$(uname -s)" in
    Darwin) printf 'launchd\n' ;;
    Linux)  command -v systemctl >/dev/null 2>&1 && printf 'systemd\n' || printf 'none\n' ;;
    *)      printf 'none\n' ;;
  esac
}

# ── 파이썬 코어 호출 ─────────────────────────────────────────────────────
#   YAML 파싱·경로 전개·유닛 생성은 python3 이 맡는다. bash 는 진입점 계약만 갖는다.
_py() {
  SCHEDULE_YML="$YML" SCHEDULE_LABEL_PREFIX="$LABEL_PREFIX" \
  SCHEDULE_LEDGER="$LEDGER" SCHEDULE_ROOT="$ROOT" \
  SCHEDULE_USER_YML="$USER_YML" \
  python3 "$HERE/lib/schedule-core.py" "$@"
}

usage() {
  sed -n '7,27p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
  exit 1
}

cmd="${1:-}"; shift || true
case "$cmd" in
  backend)  backend ;;
  path)     [ $# -ge 1 ] || die "path <event> — 이벤트 이름이 필요하다"; _py path "$1" ;;
  show)     [ $# -ge 1 ] || die "show <event> — 이벤트 이름이 필요하다"; _py show "$1" ;;
  write)    _py write "$@" ;;
  check)    _py check "$@" ;;
  status)   _py status "$@" ;;
  catchup)  _py catchup "$@" ;;
  failwatch) _py failwatch "$@" ;;
  subscribers) [ $# -ge 1 ] || die "subscribers <잡> | --all [--json] [--event E]"; _py subscribers "$@" ;;
  dispatch) [ $# -ge 1 ] || die "dispatch <event> | dispatch --job <잡> [--arg <값>]"; _py dispatch "$@" ;;
  user)     [ $# -ge 1 ] || die "user list|job-add|job-edit|bind|unbind|note|pause|resume|add|remove — 서브커맨드가 필요하다"; _py user "$@" ;;
  catalog)  _py catalog "$@" ;;
  job)      [ $# -ge 1 ] || die "job suggest --prompt P [--json]"; _py job "$@" ;;
  ""|-h|--help|help) usage ;;
  *)        die "알 수 없는 서브커맨드: $cmd (help 로 목록)" ;;
esac
