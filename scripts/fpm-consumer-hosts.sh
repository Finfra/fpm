#!/usr/bin/env bash
# fpm-consumer-hosts.sh — 출고 소비자 호스트 목록 단일 지점 (Issue663_4 · plan P1-B.5) · source 또는 CLI
#
# 왜: 전파(fpm-consumer-propagate)·P1(fpm-post-release)·검증(fpm-ship-verify) 세 드라이버가 기본 호스트를
#   `HOSTS=(jma fg1 jpc1:win)` 로 각자 들고 있었다. 머신을 더하거나 바꾸면 세 곳을 고쳐야 했고, 공개 미러로
#   나가는 드라이버에 ssh 별칭이 박혀 있었다. 명부는 이미 둘로 나뉘어 있다(Issue543 M3):
#     tdd/machines.yml      공개 메타 — id·platform·role·status (호스트명 없음)
#     tdd/remote.local.sh   비공개 — FPM_TDD_SSH_<id>=<ssh 대상> (gitignore · 미러 제외)
#   이 둘을 조인해 «status: active 이고 role 에 소비자» 인 머신의 ssh 대상을 낸다. windows 는 `:win` 접미(cmd 로그인 셸).
#
#   consumer_hosts   stdout 에 한 줄씩 `<ssh 대상>[:win]`. rc 1 = 명부·설정 없음 · 0대 · active 소비자 중 ssh 대상 누락
#                    (한 대라도 빠지면 실패 — «전 소비자 전파·검증 완료» 가 일부만 돌고 green 이 되지 않게. 빼려면 --host 로 명시)
#   환경: FPM_MACHINES(기본 tdd/machines.yml) · FPM_REMOTE_LOCAL(기본 tdd/remote.local.sh)
# 사용: bash scripts/fpm-consumer-hosts.sh   (확인용 — 드라이버는 source 해서 부른다)

CH_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

consumer_hosts() {
    local mf="${FPM_MACHINES:-$CH_REPO/tdd/machines.yml}" lf="${FPM_REMOTE_LOCAL:-$CH_REPO/tdd/remote.local.sh}"
    local id plat key tgt n=0 miss=0
    [ -f "$mf" ] || { echo "🚨 [consumer-hosts] 머신 명부 없음: $mf" >&2; return 1; }
    [ -f "$lf" ] || { echo "🚨 [consumer-hosts] 로컬 ssh 설정 없음: $lf — FPM_TDD_SSH_<id>=<대상> 을 적거나 --host 로 지정" >&2; return 1; }
    # machines.yml 은 단순 블록(- id: … / platform: … / role: … / status: …) — 소비자·active 만 «id platform» 으로
    while read -r id plat; do
        key="$(printf '%s' "$id" | tr '-' '_')"
        # 로컬 설정은 서브셸에서 읽는다 — 호출측 환경을 오염시키지 않는다
        tgt="$( . "$lf" >/dev/null 2>&1; eval "printf '%s' \"\${FPM_TDD_SSH_$key:-}\"" )"
        if [ -z "$tgt" ]; then
            echo "🚨 [consumer-hosts] $id: $lf 에 FPM_TDD_SSH_$key 없음 — active 소비자 누락(--host 로 범위를 명시하거나 설정 추가)" >&2
            miss=$((miss + 1)); continue
        fi
        [ "$plat" = windows ] && tgt="$tgt:win"
        printf '%s\n' "$tgt"; n=$((n + 1))
    done < <(awk '
        function flush() { if (id != "" && st == "active" && role ~ /소비자/) print id, plat; id=""; plat=""; role=""; st="" }
        /^  - id:/      { flush(); id=$3 }
        /^    platform:/ { plat=$2 }
        /^    role:/     { sub(/^    role:[ ]*/, ""); role=$0 }
        /^    status:/   { st=$2 }
        END { flush() }' "$mf")
    [ "$n" -gt 0 ] || { echo "🚨 [consumer-hosts] 소비자 호스트 0대 — $mf · $lf 확인" >&2; return 1; }
    [ "$miss" -eq 0 ] || return 1
}

# consumer_win_bash — `:win` 호스트(ssh 로그인 셸 = cmd)에서 부를 Git Bash 명령 단일 지점 (Issue663_8 · plan PW-4)
#   cmd 의 `bash` 는 WSL 스텁이라 풀경로가 필요하다. 종전엔 드라이버 3종·tdd 러너가 같은 리터럴을 각자 들고 있었다.
#   덮어쓰기: FPM_WIN_BASH='"D:\Git\bin\bash.exe"' (Git 을 기본 위치 밖에 깐 머신 — cmd 인자라 큰따옴표 포함)
consumer_win_bash() { printf '%s' "${FPM_WIN_BASH:-\"C:\\Program Files\\Git\\bin\\bash.exe\"}"; }

if [ "${BASH_SOURCE[0]}" = "$0" ]; then consumer_hosts; fi
