#!/usr/bin/env python3
"""lib/fbot-aoa-dir.py — 핀봇 원장 디렉토리 판정 단일 지점 (prj3#Issue1187)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

사고 — `fbot-state`·`fbot-lead`·`fbot-org` 가 각자 `AOA_MEMORY_DIR or ~/.claude/data/aoa` 를 복제해 두었다. 그런데
`~/.claude/data/aoa/registry.db` 는 테이블 0개짜리 4KB 스텁이고 실원장은 `AOA_MEMORY_DIR`(`~/_git/___common/data/aoa`) 쪽이다.
env 를 못 물려받은 경로(detached 러너·launchd — Issue1172 선례)는 스텁을 «정상 원장» 으로 읽는다. `fbot-org lead --prj N`
은 rc 0 으로 `lead: null` 을 냈다 — 에러가 아니라 «팀장 없음» 이라는 그럴듯한 답이 나가는 침묵 실패다.

판정 한 줄: **고른 디렉토리의 `registry.db` 가 진짜 원장(`bot` 테이블 보유)이 아니면 에러다 — 다른 곳으로 갈아타지 않는다.**
  · `AOA_MEMORY_DIR` 설정 → 그 디렉토리. `registry.db` 부재·`bot` 테이블 없음(스텁)이면 에러.
    0행 bot 은 허용한다(신설 환경·시험 격리 — 새 원장은 비어 있다)
  · 미설정 → `~/.claude/data/aoa`(Issue450 제품 중립 기본 — 별도 원장 머신 대응). **진짜 원장이고 bot 이 1행 이상일 때만**
    쓴다. 스텁·0행·부재는 «env 를 못 받은 경로» 의 증상이라 에러(스텁이 이 머신 기본 위치에 실재한다)

스텁 파일 삭제는 사람 승인 사항이다 — 이 모듈은 읽기만 한다(`mode=ro`).

`hooks/lib/` 에 두는 이유 — prj1 번들 동기(`fpm-bundle-sync.sh` Issue561)가 편입된 훅의 `lib/<x>` 참조를 자동 동반한다.
소비처는 importlib 로 싣는다(hooks 관행 — 하이픈 파일명):
    spec = importlib.util.spec_from_file_location("fbot_aoa_dir", os.path.join(HERE, "lib", "fbot-aoa-dir.py"))
"""
import os
import sqlite3

ENV_KEY = "AOA_MEMORY_DIR"
_HINT = f"{ENV_KEY} 에 실원장 디렉토리(registry.db 가 있는 곳)를 지정할 것"


class AoaDirError(Exception):
    """원장 디렉토리를 정할 수 없음 — 메시지를 그대로 stderr 에 내고 exit != 0 하는 소비처용."""


def default_dir(home=None) -> str:
    return os.path.join(home or os.path.expanduser("~"), ".claude", "data", "aoa")


def candidate_dir(env=None, home=None) -> str:
    """검증 없이 «env 우선, 없으면 기본 위치» 만 낸다 — policy.yml 처럼 registry.db 와 같은 폴더의 **다른 파일**을 찾는 자리용.

    원장을 열 때는 쓰지 않는다(그건 `resolve_aoa_dir`). 시험이 registry.db 보다 policy.yml 을 먼저 놓는 픽스처가 있다."""
    env = os.environ if env is None else env
    return (env.get(ENV_KEY) or "").strip() or default_dir(home)


_LOCKED = object()      # 쓰기 잠금·busy — 스텁도 진짜도 아닌 «판정 보류»


def _bot_rows(db_path: str):
    """`bot` 테이블 행 수. 테이블 없음(스텁)·열 수 없음은 None. 잠금(locked/busy)은 `_LOCKED` — 스텁으로 오보하지 않는다
    (쓰기 잠금을 쥔 진짜 원장이 «스텁» 으로 읽히면 호출자의 잠금 사유가 가려진다, Issue1198)."""
    def _is_lock(ex):
        return isinstance(ex, sqlite3.OperationalError) and any(k in str(ex).lower() for k in ("locked", "busy"))
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.2)
    except sqlite3.Error as ex:
        return _LOCKED if _is_lock(ex) else None
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bot'").fetchone():
            return None
        return con.execute("SELECT COUNT(*) FROM bot").fetchone()[0]
    except sqlite3.Error as ex:
        return _LOCKED if _is_lock(ex) else None
    finally:
        con.close()


def resolve_aoa_dir(env=None, home=None) -> str:
    """원장 디렉토리 — 진짜 원장이 아니면 `AoaDirError`. env·home 은 시험 주입용."""
    env = os.environ if env is None else env
    explicit = (env.get(ENV_KEY) or "").strip()
    d = explicit or default_dir(home)
    db = os.path.join(d, "registry.db")
    src = f"{ENV_KEY}={d}" if explicit else f"{ENV_KEY} 미설정 → 기본 위치 {d}"
    if not os.path.isfile(db):
        raise AoaDirError(f"레지스트리 DB 없음: {db} ({src}) — {_HINT}")
    rows = _bot_rows(db)
    if rows is _LOCKED:
        return d            # 잠금 중 — 스텁/빈 원장 판정을 보류한다. 잠금은 실제 연결이 정직하게 드러낸다
    if rows is None:
        raise AoaDirError(f"레지스트리 DB 가 스텁이다(bot 테이블 없음): {db} ({src}) — {_HINT}")
    if not explicit and rows == 0:
        raise AoaDirError(f"기본 위치의 레지스트리가 비어 있다(bot 0행): {db} ({src}) — {_HINT}")
    return d


def resolve_registry_path(env=None, home=None) -> str:
    return os.path.join(resolve_aoa_dir(env, home), "registry.db")


def guard_registry_path(path: str, env=None, home=None) -> str:
    """이미 경로가 정해진 소비처(import 시점 모듈 상수·`FBOT_REGISTRY_DB`·시험 패치)용 사용 시점 가드 (Issue1198).

    `path` 가 이 모듈 판정이 고르는 파일(`candidate_dir()/registry.db`)이면 `resolve_aoa_dir` 와 같은 기준으로 검증해
    스텁·부재·env 누락 기본 위치를 `AoaDirError` 로 막는다. 다른 파일이면 호출자가 명시로 돌린 것이라 판정하지 않고 그대로 돌려준다
    — import 시점에 raise 하면 `--help`·모듈 적재까지 죽으므로 모듈 상수는 후보로 두고 원장을 여는 자리에서만 부른다."""
    cand = os.path.join(candidate_dir(env, home), "registry.db")
    if os.path.abspath(os.path.expanduser(path)) != os.path.abspath(cand):
        return path
    return resolve_registry_path(env, home)
