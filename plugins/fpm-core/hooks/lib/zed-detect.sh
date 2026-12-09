#!/bin/bash
# zed-detect.sh — [폐기 예정 shim] Zed 판정은 호스트 판정기 hooks/lib/host-detect.sh 로 옮겼다 (prj3#Issue1372_1)
#
# ⚠️ 글로벌 SCAR 변경 가드 (Issue46): 모든 프로젝트 공유. cwd ≠ ~/.claude 면 즉시 수정 금지.
#   zed_detect_by_proc · zed_mark · zed_is_marked 의 정의는 host-detect.sh 에 있다(옛 이름 호환용으로 그 파일을 source 할 뿐).
#   이 파일을 직접 source 하는 hook 은 없다 — 번들 동기본·옛 테스트가 이름을 참조해 남겨 두었고, 지우는 일은 fileops 몫이다.
. "${BASH_SOURCE[0]%/*}/host-detect.sh"
