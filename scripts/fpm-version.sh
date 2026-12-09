#!/usr/bin/env bash
# fpm-version.sh — 버전 파일 3종 기록·정합 판정 단일 진입점 (Issue687)
#
# 왜 (2026-11-01 실측): 0.8.4 라인 개시 커밋(c46561f7)이 VERSION 만 올렸다. 3종을 함께 쓰는 함수는
#   fpm-sync.sh `write_version_files` 하나였고 deploy 안에서만 불렸다 — 라인 개시·철회 같은 손 편집은 그 길을 타지 않았다.
#   그리고 그 함수는 jq 가 없으면 VERSION 만 쓰고 넘어갔다(침묵 부분 갱신). 쓰는 길을 하나로 모으고, 부분 갱신을 없앤다.
#
# 사용:
#   fpm-version.sh set <x.y.z> [--root R]   VERSION · plugin.json(.version) · marketplace.json(.metadata.version,
#                                           fpm-core 항목 .version) 을 함께 쓴다. 없는 파일은 만들지 않는다
#   fpm-version.sh check [--root R] [--index]   3종 값이 같은가 — 판정은 version-guard.sh consistency 에 위임(단일 지점)
#   fpm-version.sh get [--root R]           VERSION 값
#   --root 기본: 이 스크립트가 든 저장소 루트
#
# 쓰기 도구: jq → 없으면 python json → 둘 다 없으면 아무 파일도 쓰지 않고 중단(fail-loud).
#   python 해석은 sh/fbot-python.sh 한 곳(Issue436·646 — 맨 python3 는 Windows 스토어 스텁·구판을 잡는다)
#   테스트용 경로 지정: FPM_VERSION_JQ · FPM_VERSION_PY (지정하면 해석기 대신 그 경로)
# 승인과 별개다: 이 명령은 파일만 쓴다. 바뀐 번호를 커밋·출고하려면 사람 승인 기록이 필요하다(version-guard.sh · Issue612).
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GUARD="$HERE/version-guard.sh"
SEMVER='^[0-9]+\.[0-9]+\.[0-9]+$'
VERSION_REL="VERSION"
MKT_REL=".claude-plugin/marketplace.json"
PLG_REL="plugins/fpm-core/.claude-plugin/plugin.json"

die() { echo "🚫 [fpm-version] $*" >&2; exit 1; }

PY_ARGV=()
resolve_py() {   # PY_ARGV 채움 — FPM_VERSION_PY 우선, 없으면 해석 단일 지점
    if [ -n "${FPM_VERSION_PY:-}" ]; then
        command -v "$FPM_VERSION_PY" >/dev/null 2>&1 && PY_ARGV=("$FPM_VERSION_PY") && return 0
        return 1
    fi
    [ -f "$HERE/../sh/fbot-python.sh" ] || return 1
    # shellcheck source=../sh/fbot-python.sh
    . "$HERE/../sh/fbot-python.sh"
    fbot_resolve_python >/dev/null 2>&1 || return 1
    PY_ARGV=("${FBOT_PY_ARGV[@]}")
}

pick_writer() {   # stdout: jq | py — 둘 다 없으면 rc 1
    if command -v "${FPM_VERSION_JQ:-jq}" >/dev/null 2>&1; then echo jq; return 0; fi
    if resolve_py; then echo py; return 0; fi
    return 1
}

# json_set <writer> <file> <kind plg|mkt> <V> <out> — 결과를 out 에 쓴다(원본은 건드리지 않는다)
json_set() {
    local w="$1" f="$2" kind="$3" v="$4" out="$5"
    if [ "$w" = jq ]; then
        local expr='.version=$v'
        [ "$kind" = mkt ] && expr='.metadata.version=$v | (.plugins[] | select(.name=="fpm-core") | .version)=$v'
        "${FPM_VERSION_JQ:-jq}" --arg v "$v" "$expr" "$f" > "$out"
    else
        resolve_py || return 1
        "${PY_ARGV[@]}" - "$f" "$kind" "$v" "$out" <<'PY'
import json, sys
f, kind, v, out = sys.argv[1:5]
with open(f, encoding="utf-8") as fh:
    d = json.load(fh)
if kind == "mkt":
    d.setdefault("metadata", {})["version"] = v
    for p in d.get("plugins", []):
        if p.get("name") == "fpm-core":
            p["version"] = v
else:
    d["version"] = v
with open(out, "w", encoding="utf-8") as fh:
    json.dump(d, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
PY
    fi
}

cmd_set() {   # cmd_set <root> <V>
    local root="$1" v="$2" w tmpd f
    [[ "$v" =~ $SEMVER ]] || die "버전 형식 아님: '$v' (x.y.z)"
    [ -f "$root/$VERSION_REL" ] || die "VERSION 없음: $root/$VERSION_REL"
    w="$(pick_writer)" || die "jq·python 둘 다 없다 — 매니페스트를 쓸 수 없어 아무 파일도 바꾸지 않았다 (VERSION 만 쓰는 부분 갱신 금지 · Issue687)"
    # 전부 임시본으로 만든 뒤 한꺼번에 옮긴다 — 중간 실패가 부분 갱신을 남기지 않게
    tmpd="$(mktemp -d "${TMPDIR:-/tmp}/fpm-version.XXXXXX")" || die "임시 폴더 실패"
    printf '%s\n' "$v" > "$tmpd/VERSION"
    if [ -f "$root/$PLG_REL" ]; then
        json_set "$w" "$root/$PLG_REL" plg "$v" "$tmpd/plg" || { rm -rf "$tmpd"; die "plugin.json 기록 실패($w) — 무변경"; }
    fi
    if [ -f "$root/$MKT_REL" ]; then
        json_set "$w" "$root/$MKT_REL" mkt "$v" "$tmpd/mkt" || { rm -rf "$tmpd"; die "marketplace.json 기록 실패($w) — 무변경"; }
    fi
    [ -f "$tmpd/plg" ] && mv -f "$tmpd/plg" "$root/$PLG_REL"
    [ -f "$tmpd/mkt" ] && mv -f "$tmpd/mkt" "$root/$MKT_REL"
    mv -f "$tmpd/VERSION" "$root/$VERSION_REL"
    rm -rf "$tmpd"
    echo "[fpm-version] $v 기록 ($w): $VERSION_REL$([ -f "$root/$PLG_REL" ] && printf ' · %s' "$PLG_REL")$([ -f "$root/$MKT_REL" ] && printf ' · %s' "$MKT_REL")"
    bash "$GUARD" consistency --root "$root"
}

main() {
    local sub="${1:-}" root="" idx="" v="" a
    [ $# -gt 0 ] && shift
    while [ $# -gt 0 ]; do
        a="$1"; shift
        case "$a" in
            --root)  root="${1:-}"; shift ;;
            --index) idx="--index" ;;
            -*)      die "알 수 없는 옵션: $a" ;;
            *)       v="$a" ;;
        esac
    done
    [ -n "$root" ] || root="$(cd "$HERE/.." && pwd)"
    root="$(cd "$root" 2>/dev/null && pwd)" || die "루트 없음: $root"
    case "$sub" in
        set)   cmd_set "$root" "$v" ;;
        check) bash "$GUARD" consistency --root "$root" $idx && echo "[fpm-version] 정합: $(tr -d ' \n' < "$root/$VERSION_REL")" ;;
        get)   tr -d ' \n' < "$root/$VERSION_REL"; echo ;;
        *)     sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; [ -n "$sub" ] && exit 2 ;;
    esac
}

main "$@"
