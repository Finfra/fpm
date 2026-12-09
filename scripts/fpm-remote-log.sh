#!/usr/bin/env bash
# fpm-remote-log.sh — 원격(소비자) ssh 실행 로그 판정 단일 지점 (Issue663_2) · source 전용
#
# 출고 드라이버 3종(fpm-post-release·fpm-ship-verify·fpm-consumer-propagate)이 같은 `grep -v` 를 각자 들고 있었고,
# Windows 쪽에는 `fpm.sh: No such` 까지 걸러 **소비자 로그인 셸 환경 결함을 로그에서 지웠다**
# (jpc1 ~/.bashrc 가 없는 fpm.sh 를 source — cdf 계열이 그 머신에서 안 뜨는 상태가 출고 증거에 0줄).
# 원칙: ssh 배너 잡음만 거르고, 원격 환경 오류는 FPMR 줄로 **승격**해 판정 표면에 올린다.
#
#   remote_log_filter          stdin → stdout. ssh 배너(post-quantum 경고·키 저장·업그레이드 안내)만 제거
#   remote_log_annotate <log>  로그 안의 알려진 원격 환경 결함을 `FPMR <key>=WARN(...)` 줄로 덧붙인다
#
# WARN 은 드라이버의 실패 집계(`=FAIL`)에 들지 않는다 — 소비자 셸 설정은 출고물이 아니라서다. 대신 숨기지 않는다.

remote_log_filter() {
    grep -v -E "post-quantum|store now|upgraded"
    return 0   # 전부 걸러져 빈 출력이어도 실패가 아니다(파이프 rc 는 호출측이 PIPESTATUS[0] 로 ssh 것을 본다)
}

remote_log_annotate() {
    local log="$1"
    [ -f "$log" ] || return 0
    if grep -q 'fpm.sh: No such' "$log"; then
        echo "FPMR login_env=WARN(로그인 셸이 없는 fpm.sh 를 source — 소비자 ~/.bashrc·~/.zshrc 의 FPM_BASE 경로 점검)" >> "$log"
    fi
    return 0
}
