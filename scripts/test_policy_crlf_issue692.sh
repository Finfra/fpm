#!/bin/bash
# test_policy_crlf_issue692.sh — 정책 파서 출력의 CR(\r) 제거 회귀 테스트 (Issue692 · run-remote win-pc 실측)
#
# 배경: Windows(Git Bash) 의 python3 는 text 모드 stdout 에 CRLF 를 쓴다. pol_emit 이 그 줄을
#   그대로 읽으면 패턴 끝에 \r 이 붙어 exclude·personal_guard·sanitize 가 **전부 빗나간다**
#   — 후보 반출에 private/·정책 파일이 실렸다(2026-11-03 jpc1 run-remote, os-test-candidate A② FAIL).
#   판정 단일 지점은 pol_emit — 파서(yq·python3) 어느 쪽이 CRLF 를 내도 소비처는 LF 만 본다.
#
# 격리: CRLF 를 내는 stub(python3·yq)을 PATH 앞에 둔다. 실 정책·실 미러 무접촉.
# 실행: bash scripts/test_policy_crlf_issue692.sh   (수 초)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB="$HERE/fpm-policy-lib.sh"
PASS=0; FAIL=0
ok()   { echo "  ok   $1"; PASS=$((PASS+1)); }
fail() { echo "  FAIL $1"; FAIL=$((FAIL+1)); }

SB="$(mktemp -d "${TMPDIR:-/tmp}/policy-crlf.XXXXXX")"; trap 'rm -rf "$SB"' EXIT
cat > "$SB/policy.yml" <<'EOF'
exclude:
  - private/
  - /data/publishable-policy.yml
personal_guard:
  - SECRETWORD692
sanitize:
  - from: internal-host-692
    to: example-host
EOF

REAL_PY="$(command -v python3 || true)"
REAL_YQ="$(command -v yq || true)"
BASEPATH="/usr/bin:/bin"

# 한 파서 경로를 CRLF stub 으로 돌려 검사한다. $1=라벨 $2=stub 디렉토리
run_case() {
  local label="$1" stub="$2" out
  out="$(PATH="$stub:$BASEPATH" FPM_SRC="$SB" FPM_POLICY="$SB/policy.yml" bash -c '
    . "'"$LIB"'"
    pol_emit exclude | od -c | tr -s " " | tr "\n" " "
    echo
    read_policy || { echo READ_FAIL; exit 0; }
    for e in "${EXCLUDES[@]}"; do case "$e" in *$'"'"'\r'"'"'*) echo EXCL_CR ;; esac; done
    case "$PERSONAL_RE" in *$'"'"'\r'"'"'*) echo GUARD_CR ;; esac
    case "$SANITIZE_TSV" in *$'"'"'\r'"'"'*) echo SAN_CR ;; esac
    mkdir -p "'"$SB"'/src-$$/private" "'"$SB"'/dst-$$"
    echo personal > "'"$SB"'/src-$$/private/notes.md"; echo keep > "'"$SB"'/src-$$/keep.txt"
    ( cd "'"$SB"'/src-$$" && rsync -a "${EXCLUDES[@]}" . "'"$SB"'/dst-$$"/ )
    [ -e "'"$SB"'/dst-$$/private/notes.md" ] && echo PRIVATE_LEAK
    [ -f "'"$SB"'/dst-$$/keep.txt" ] || echo KEEP_MISSING
  ' 2>&1)"
  case "$out" in *'\r'*) fail "$label: pol_emit 출력에 \\r 잔존" ;; *) ok "$label: pol_emit 출력에 \\r 없음" ;; esac
  case "$out" in *READ_FAIL*) fail "$label: read_policy 실패" ;; *) ok "$label: read_policy 성공" ;; esac
  case "$out" in *EXCL_CR*) fail "$label: EXCLUDES 에 \\r" ;; *) ok "$label: EXCLUDES 에 \\r 없음" ;; esac
  case "$out" in *GUARD_CR*) fail "$label: personal_guard 정규식에 \\r" ;; *) ok "$label: personal_guard 정규식에 \\r 없음" ;; esac
  case "$out" in *SAN_CR*) fail "$label: sanitize TSV 에 \\r" ;; *) ok "$label: sanitize TSV 에 \\r 없음" ;; esac
  case "$out" in *PRIVATE_LEAK*) fail "$label: exclude 가 빗나가 private/ 가 반출됨" ;; *) ok "$label: exclude 적용 — private/ 미반출" ;; esac
  case "$out" in *KEEP_MISSING*) fail "$label: 일반 파일이 빠짐" ;; *) ok "$label: 일반 파일은 반출" ;; esac
}

echo "A. python3 경로 (Windows python3 = CRLF stdout 재현)"
if [ -z "$REAL_PY" ] || ! "$REAL_PY" -c 'import yaml' 2>/dev/null; then
  echo "  skip — python3+pyyaml 없음"
elif PATH="$BASEPATH" command -v yq >/dev/null 2>&1; then
  echo "  skip — $BASEPATH 에 yq 가 있어 python3 경로를 강제할 수 없음"
else
  mkdir -p "$SB/py"
  printf '#!/bin/bash\n"%s" "$@" | sed "s/$/\\r/"\nexit ${PIPESTATUS[0]}\n' "$REAL_PY" > "$SB/py/python3"; chmod +x "$SB/py/python3"
  run_case "python3" "$SB/py"
fi

echo "B. yq 경로 (CRLF 를 내는 yq 빌드 재현)"
if [ -z "$REAL_YQ" ]; then
  echo "  skip — yq 없음"
else
  mkdir -p "$SB/yq"
  printf '#!/bin/bash\n"%s" "$@" | sed "s/$/\\r/"\nexit ${PIPESTATUS[0]}\n' "$REAL_YQ" > "$SB/yq/yq"; chmod +x "$SB/yq/yq"
  run_case "yq" "$SB/yq"
fi

echo
echo "결과: PASS $PASS / FAIL $FAIL"
[ "$FAIL" -eq 0 ]
