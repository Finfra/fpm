#!/usr/bin/env bash
# fpm-candidate-lib.sh — 후보 반송 공용 함수 (Issue705 · plan S2-c · 설계 _doc_arch/fpm-release-test.md F-4)
#
# source 전용. 묻는 것: *«공개·push 없이 이 repo 의 한 커밋을 다른 머신에 깔 수 있는가.»*
#   tdd/run-remote.sh ②(후보 단일 커밋 bundle)와 scripts/os-test-ctl.sh clear --candidate(공개 반출 트리 bundle +
#   로컬 마켓)가 같은 «이력 없는 단일 커밋 + Windows 심링크 실파일화» 를 쓰도록 한 곳에 둔다.
#
# 제공
#   fpm_cand_commit_tree <DIR> <platform> <msg>   DIR 트리를 이력 없는 단일 커밋 repo 로 만든다(DIR/.git 생성).
#                                                 windows 면 심볼릭 링크를 실파일로 편다(W2 — 개발자 모드 없이는 git 이 링크를 텍스트로 만든다)
#   fpm_cand_export <REPO> <REV> <DEST>           REV 커밋을 공개 반출 트리로 전개 — check-unshipped-deps.sh 기본 블록·fpm-sync forward 와
#                                                 같은 순서(policy EXCLUDES → fpm-sanitize.sh). 원본·미러 무접촉
#   fpm_cand_market <EXPORT_DIR> <MARKET_DIR>     반출 트리의 plugins/<플러그인> 으로 로컬 마켓(.claude-plugin/marketplace.json)을 만든다.
#                                                 마켓·플러그인 이름은 반출 트리 data/install_manifest.sh(FPM_MKT_NAME·FPM_PLUGIN_NAME) 가 SSOT
#   fpm_cand_platform <ID> [machines.yml]         머신 id → platform(macos|linux|windows). 없으면 빈 값

_FPM_CAND_HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"

fpm_cand_commit_tree() {
  local dir="$1" plat="$2" msg="$3" lst l
  [ -d "$dir" ] || { echo "🚨 [candidate] 트리 없음: $dir" >&2; return 2; }
  if [ "$plat" = windows ]; then
    # 링크 목록을 먼저 모은다 — 치환하는 동안 find 가 트리를 걷지 않게
    lst="$(mktemp "${TMPDIR:-/tmp}/fpm-cand-links.XXXXXX")" || return 2
    find "$dir" -path "$dir/.git" -prune -o -type l -print > "$lst"
    while IFS= read -r l; do
      [ -L "$l" ] && cp -RL "$l" "$l.fpm-mat" && rm "$l" && mv "$l.fpm-mat" "$l"
    done < "$lst"
    rm -f "$lst"
  fi
  # add -f: 원본에서 추적 중인 파일이 트리 안 .gitignore 에 걸려도 빠지지 않게(트리 동일성 조건)
  # hooksPath=/dev/null: 전역 hook(graphify·tagcheck 등)이 임시 repo 에서 돌지 않게
  ( cd "$dir" && git init -q && git add -A -f . \
    && GIT_AUTHOR_NAME=fpm-remote GIT_AUTHOR_EMAIL=fpm-remote@localhost \
       GIT_COMMITTER_NAME=fpm-remote GIT_COMMITTER_EMAIL=fpm-remote@localhost \
       git -c core.hooksPath=/dev/null -c commit.gpgsign=false commit -q -m "$msg" )
}

fpm_cand_export() {
  local repo="$1" rev="${2:-HEAD}" dest="$3" sha tmp rc=0
  [ -d "$dest" ] || { echo "🚨 [candidate] 대상 폴더 없음: $dest" >&2; return 2; }
  sha="$(git -C "$repo" rev-parse --verify -q "$rev^{commit}")" || { echo "🚨 [candidate] 후보 커밋 해석 실패: $rev (repo=$repo)" >&2; return 2; }
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/fpm-cand-src.XXXXXX")" || return 2
  (
    export FPM_SRC="$repo"
    # shellcheck source=fpm-policy-lib.sh
    . "$_FPM_CAND_HERE/fpm-policy-lib.sh"
    read_policy || exit 2
    git -C "$repo" archive "$sha" | tar -x -C "$tmp" || { echo "🚨 [candidate] git archive 실패" >&2; exit 2; }
    ( cd "$tmp" && rsync -a "${EXCLUDES[@]}" . "$dest"/ ) || { echo "🚨 [candidate] 반출 트리 전개 실패(rsync)" >&2; exit 2; }
    # fpm-sync forward 와 같은 순서 — exclude → services/hub 링크를 실파일로(Issue465: 미러는 어느 플랫폼에도 링크를 내보내지 않는다) → sanitize.
    #   펴진 실파일도 치환 대상이어야 해서 sanitize 앞이다
    if [ -L "$dest/services/hub" ]; then
      [ -f "$dest/plugins/fpm-core/services/hub/server.py" ] || { echo "🚨 [candidate] 유일 실체(plugins/fpm-core/services/hub) 가 후보에 없다" >&2; exit 2; }
      rm -rf "$dest/services/hub" && mkdir -p "$dest/services/hub" \
        && rsync -a --exclude='__pycache__/' --exclude='.pytest_cache/' --exclude='.vscode/' --exclude='.DS_Store' \
             "$dest/plugins/fpm-core/services/hub"/ "$dest/services/hub"/ || { echo "🚨 [candidate] services/hub 실파일 전개 실패" >&2; exit 2; }
    fi
    bash "$_FPM_CAND_HERE/fpm-sanitize.sh" "$dest" >/dev/null || { echo "🚨 [candidate] sanitize 실패" >&2; exit 2; }
    # 무결성 매니페스트는 배송될 바이트(sanitize 뒤) 위에서 다시 만든다 — fpm-sync forward 의 미러 재생성(Issue459)과 같은 계약.
    #   정본 매니페스트를 그대로 실으면 치환된 파일이 전부 «변조/구버전» 으로 잡혀 소비자 check 가 FAIL 한다(S705 3대 실측).
    #   git_sha 는 정본 repo HEAD — 반출 트리는 아직 git 이 아니다(생성기는 비 git 대상이면 전 파일을 해시한다)
    if [ -f "$dest/plugins/fpm-core/.fpm-integrity.json" ]; then
      bash "$_FPM_CAND_HERE/../sh/gen-integrity-manifest.sh" --bundle "$dest/plugins/fpm-core" --repo "$repo" >/dev/null 2>&1 \
        || { echo "🚨 [candidate] 무결성 매니페스트 재생성 실패(sanitize 뒤)" >&2; exit 2; }
    fi
  ) || rc=$?
  rm -rf "$tmp"
  [ "$rc" -eq 0 ] && printf '%s\n' "$sha"
  return "$rc"
}

fpm_cand_market() {
  local exp="$1" mkt="$2" mf="$1/data/install_manifest.sh" mname pname ver pj
  mname="$(sed -n 's/^FPM_MKT_NAME="\(.*\)"$/\1/p' "$mf" 2>/dev/null | head -1)"
  pname="$(sed -n 's/^FPM_PLUGIN_NAME="\(.*\)"$/\1/p' "$mf" 2>/dev/null | head -1)"
  [ -n "$mname" ] && [ -n "$pname" ] || { echo "🚨 [candidate] 반출 트리에 마켓·플러그인 이름 없음: $mf" >&2; return 2; }
  pj="$exp/plugins/$pname/.claude-plugin/plugin.json"
  [ -f "$pj" ] || { echo "🚨 [candidate] 플러그인 매니페스트 없음: $pj" >&2; return 2; }
  ver="$(grep -o '"version"[[:space:]]*:[[:space:]]*"[^"]*"' "$pj" | head -1 | sed 's/.*"\([^"]*\)"$/\1/')"
  mkdir -p "$mkt/.claude-plugin" "$mkt/plugins" || return 2
  # -L: 링크를 실파일로 — 로컬 마켓은 Windows 에도 가므로 링크를 싣지 않는다
  cp -RL "$exp/plugins/$pname" "$mkt/plugins/$pname" || return 2
  cat > "$mkt/.claude-plugin/marketplace.json" <<EOF
{
  "name": "$mname",
  "owner": { "name": "fpm-candidate" },
  "plugins": [
    {
      "name": "$pname",
      "source": "./plugins/$pname",
      "description": "후보 번들 로컬 마켓 (공개·push 없이 설치 검증용)",
      "version": "${ver:-0.0.0}"
    }
  ]
}
EOF
}

fpm_cand_platform() {
  local id="$1" yml="${2:-$_FPM_CAND_HERE/../tdd/machines.yml}"
  [ -f "$yml" ] || return 0
  awk -v id="$id" '
    /^[[:space:]]*- id:/ { cur = $3; next }
    cur == id && /^[[:space:]]*platform:/ { print $2; exit }' "$yml"
}
