#!/usr/bin/env python3
"""lib/aoa-mq-dir.py — aoa-mq 큐 디렉토리 판정 단일 지점 (prj3#Issue1210)

⚠️ 글로벌 SCAR 변경 가드 (Issue46): cwd ≠ ~/.claude 면 즉시 수정 금지 → Issue.md 등록 후 처리.

계약(Issue450) — aoa-mq 서버(`mcp/aoa-mq/server.py` 의 MQ)·`aoa-mq-enqueue.sh` 의 MQ_DIR 와 같다:
  `AOA_MQ_DIR` env 최우선 → 없으면 제품 중립 기본 `~/.claude/data/aoa/mq`.

⚠️ registry.db 폴더(`fbot-aoa-dir.py` 의 `candidate_dir()` = `AOA_MEMORY_DIR`)에서 파생하지 않는다. 둘은 **다른 계약**이다 —
Issue1198 이 원장 경로를 단일화하며 mq 경로까지 `candidate_dir()/mq` 로 덮어써, 원장을 ___common 에 둔 머신에서
`reply --needs-human --same-mq` 가 항상 거부되고 `_mq_closed` 가 항상 False 가 됐다.

`hooks/lib/` 에 두는 이유 — prj1 번들 동기(`fpm-bundle-sync.sh` Issue561)가 편입된 훅의 `lib/<x>` 참조를 자동 동반한다.
소비처는 importlib 로 싣는다(하이픈 파일명):
    spec = importlib.util.spec_from_file_location("aoa_mq_dir", os.path.join(HERE, "lib", "aoa-mq-dir.py"))
"""
import os

ENV_KEY = "AOA_MQ_DIR"


def default_dir(home=None) -> str:
    return os.path.join(home or os.path.expanduser("~"), ".claude", "data", "aoa", "mq")


def mq_dir(env=None, home=None) -> str:
    """큐 디렉토리(`queue/`·`queue_done/` 의 부모). env·home 은 시험 주입용 — 존재 여부는 검증하지 않는다."""
    env = os.environ if env is None else env
    return (env.get(ENV_KEY) or "").strip() or default_dir(home)
