---
name: Issue_public
description: "fpm 공개용 이슈 근거 요약 — Issue.md 에서 제목·목적·구현 명세만 추출한 파생본"
generator: scripts/fpm-issue-digest.sh
source_sha: d422a63b7573a74da368c57e8a40aec084680c927e14ee669d07883994bda202
---

# 안내

본 문서는 자동 생성 파생본이다. 원본 이슈 트래커(`Issue.md`)는 개인정보가 포함되어 공개하지
않으며, 여기에는 **코드 변경의 근거를 이해하는 데 필요한 필드만** 추출되어 있다.

* 포함: 이슈 제목 · `목적` · `구현 명세` · `depends`
* 제외: 상세 · Walkthrough · 진행 결과 · 커밋 해시 · plan/task 경로

## 코드 주석의 `IssueN` 을 어디까지 따라갈 수 있나 (prj3#Issue469)

소스 주석의 `IssueN` 은 **내부 트래커 번호**다. 그중 **아래 "이슈 근거" 에 실린 것만**
해소된다 — 나머지는 이 저장소에서 찾을 수 없다.

* **왜 전부가 아닌가** — 공개 대상은 화이트리스트로 고른다(개인정보·미공개 결정 제외).
  게다가 **주석은 이슈보다 오래 산다**: 종결돼 아카이브로 옮겨진 옛 번호도 코드에는 남는다
* **찾지 못해도 코드를 읽는 데 지장은 없다** — 주석 본문이 근거를 이미 담고 있고,
  번호는 원본 트래커의 상호참조용 꼬리표다
* `IssueN(비공개)` 표기는 *"의도적으로 제외된 이슈"* 라는 뜻이다(번호 오타가 아니다)

직접 편집하지 말 것 — `scripts/fpm-issue-digest.sh` 가 덮어쓴다.

# 이슈 근거

## Issue783: 0.8.4 출고 전 최종 검토 — hub 전 기능 ego-browser 실기·프로젝트 추가(111) nPTiR·mac 한정, 발견 버그 수정 (해결: 2026-12-07, commit: <commit>, <commit>, <commit>, <commit>, <commit>, <commit>, <commit>, <commit>, <commit>, <commit>) ✅
* 목적: 0.8.4 출고 전, 사용자가 받는 기능 전부를 사람 대신 브라우저로 끝까지 눌러 보고 발견 버그를 고쳐 출고 가능 상태로 만든다
* 구현 명세:
    - 발견 버그마다 재현 테스트 red → 수정 green → 재생목록 행 · 보고서 `_doc_work/report/final-review-084_issue783_report.md` · 퍼블리싱은 사람에게 안내(H:배포)

## Issue782: hub 질문 모달 머리에 질문한 세션 제목·세션 열기 버튼 (해결: 2026-12-06, commit: <commit>, <commit>) ✅
* 목적: 대시보드 인페이지 질문 모달(Issue673)에서 질문한 세션을 식별·이동할 수 있게
* depends: prj3#Issue1409
* 구현 명세:
    - `/ask-register` 선택 필드 `session_id` 수신·보관(형식 위반 400) — `ask.register_pending(..., session_id="")`
    - `server.ask_session_meta(cwd, sid)` → `{sid, title}`: live 정확 → JSONL 정확 → live 유일 접두 → JSONL 유일 접두(복수면 빈 값). 제목은 `_live_session_title`(카드와 같은 판정)
    - ask-open 송출에 `sid`·`cwd`·`session` 추가. aoa-mq 폼·해석 실패는 빈 값(송출 유지)
    - `ASK_INPAGE_JS`: 세션 칩(제목 또는 id 앞 8자, 툴팁 전체 id) + «↗ 세션» 버튼(`/open-session`, 모달 유지) · 재호출 버튼·제목 깜빡임에 세션 제목
    - 계약 [hub_htm.md](_doc_arch/hub_htm.md) «대시보드 인페이지 모달»·«POST /ask-register» 갱신
    - 검증: 신규 `test_ask_session_issue782.py` 12건 · `test_ask_inpage_modal_issue673.js` [782] 9건 (둘 다 red 확인 후 green) · 673 py 의 송출 dict 기대값 갱신 · ask 계열 회귀 전부 통과 · 실데이터 `<commit>-…-<commit>` → `prj62 강의 및 내일 준비 분석` 복원 확인

## Issue781: hub ask 모달 — 답 요약이 길어지면 카드가 모달 폭을 넘어 오른쪽이 잘림 (해결: 2026-11-28, commit: <commit>) ✅
* 목적: `..ask` 모달(a 문서 위 모달·대시보드 iframe 폼)에서 답을 길게 쓰면 질문·보기·입력칸의 오른쪽이 잘리는 문제 해결
* 구현 명세:
    - `ASK_MODAL_CSS` 의 `.fpm-ask-body fieldset` 에 `min-width:0` — 카드가 내용이 아니라 모달 폭을 따른다
    - 제목 꺾임: legend 를 `flex-wrap:wrap`, 요약을 `flex:1 1 8em` 으로 — 요약은 제목이 쓰고 남은 자리만 쓰고, 모자라면 다음 줄로 내려간다
    - 검증: `test_ask_overflow_issue781.py`(red 먼저) — 계약 2 + headless Chrome 실배치 10(모달·iframe 폼 각 5: 가로 넘침 없음·카드 폭 불변·짧은 제목 한 줄·긴 제목 카드의 요약 표시)

## Issue777: /open-session Orca 분기 — 터미널 핸들 없는 채팅 세션에 caps.orca_session_id·작업 폴더를 어댑터 2·3번째 인자로 넘기기 (등록: 2026-11-22, 출처: prj3#Issue1382 남음① (fbot-lead-claude · 야간 의뢰 마감 2026-11-22)) ✅
* 목적: Orca **채팅** 세션 문서의 세션 버튼이 대화 기록 뷰어로 떨어지지 않고 그 채팅의 작업 폴더(워크트리)를 Orca 앞으로 가져오게 한다
* depends: prj3#Issue1382
* 구현 명세:
    - 선행: 번들 사본(`plugins/fpm-core/hooks/lib` 의 `orca-adapter.sh`·`host-detect.sh`, `fpm-hub-session-register.sh`) 재동기 — Issue776 상세의 `bundle-in-sync` DRIFT 와 같은 건. 동기는 prj3 미커밋분을 끌어오지 않도록 `bash scripts/fpm-bundle-sync.sh --check` 후 진행
    - 분기: 핸들 또는 `caps.orca_session_id` 중 하나라도 있으면 `_open_on_host("orca", "open_session", [handle, orca_session_id, open_cwd], …)` — 핸들 빈 문자열도 위치 인자로 넘긴다. 둘 다 없을 때만 종전 뷰어 폴백. 원격 클라이언트 게이트는 그대로
    - 어댑터 사유(`ORCA_ADAPTER_REASON` — ex) 탭 포커스 불가·작업 폴더까지만)를 서버 로그에 남긴다
    - red: [test_open_host_issue762_4.py](plugins/fpm-core/services/hub/test_open_host_issue762_4.py) 패턴으로 `orca_terminal` 없고 `orca_session_id` 만 있는 세션 → 어댑터 인자 기록이 `["", <id>, <cwd>]` 인지 · 둘 다 없으면 뷰어
    - 검증: 실기 — Orca 채팅 세션(prj1 sid <commit>) 문서에서 버튼 → 작업 폴더 앞으로(채팅 탭 포커스 자체는 Orca 기능 요청 대기 — prj3#Issue1382 조사 결과). hub 서버 재기동이 필요하므로 도는 세션 영향 확인 후

## Issue779: 출고 게이트 native-windows 행을 0.8.4 에서 비차단(best-effort)으로 — 0.8.5 부터 차단 (Windows 공식 지원 시점 정책 반영) (해결: 2026-11-24, commit: <commit>) ✅
* 목적: «Windows 는 0.8.4 최대한 지원·비공식, 0.8.5 부터 공식» 정책([decisions.md](_doc_arch/decisions.md) "Windows 공식 지원 시점")을 출고 게이트에 기계로 반영한다 — 0.8.4 는 Windows 실패가 출고를 막지 않되 계속 돌려 기록하고, 0.8.5 부터는 막는다
* 구현 명세:
    - 행 표지: 실행 열에 `best-effort <0.8.5` 같은 «이 버전 미만은 비차단» 표지 — 출고 버전(`--version`)이 그 미만이면 fail 을 `partial`(비고 «best-effort — 0.8.5 부터 차단»)로 낮춘다. 0.8.5 이상이면 그대로 fail
    - 증거(release-test md·release-gates.yml)에 원래 결과(fail)와 낮춘 사실을 함께 남긴다 — 숨기지 않는다
    - red: 표지 행 fail + `--version 0.8.4` → partial · `--version 0.8.5` → fail · 표지 없는 행은 무변화
    - 출고 공개 문구(README·릴리스 노트의 «Windows 비공식/실험» 표기)는 prj4 의뢰 대상 — 여기서 쓰지 않는다

## Issue780: Orca 1.4.271 자동 갱신 — fpm-projects-sync --orca-only 가 «미확인 판 — 대조만» 으로 떨어져 표장 쓰기 막힘(rc 2) · 판 올림마다 재발(3번째)이라 가드를 판 목록 → 응답 모양 프로브로 재검토 (등록: 2026-11-24, 출처: 나래 의뢰 (prj6 실측 2026-11-24, 지휘 fbotdisp-<commit>-<commit>)) ✅
* 목적: Orca 가 1.4.271 로 자동 갱신돼 `fpm-projects-sync --orca-only` 가 «미확인 판 — 대조만» 으로 떨어져 표장 쓰기가 막힌 것(rc 2)을 풀고, 판이 오를 때마다 쓰기가 멈추는 재발(Issue772·774 후속, 3번째)의 원인인 «판 번호 허용 목록 가드» 를 재검토한다
* depends: Issue772, Issue774
* 구현 명세:
    - ① 즉시 해소(별도 커밋 가능): 실 Orca 1.4.271 에서 `repo.list`→`{repos}` · `repo.update`(값 그대로 no-op)→`{repo}` 값 보존 · `repo.reorder`(현재 순서 no-op)→`{status:'applied'}` 를 **실측 확인한 뒤에만** `KNOWN_VERSIONS` 에 `'1.4.271'` 추가(+ `data/editor.yml orca_versions` 가 있으면 같이). 모양이 다르면 추가하지 말고 차이를 결과에 남긴다. 확인 뒤 `fpm-projects-sync --orca-only` 쓰기 rc 0 · prj9 표장 투영·순서 맞춤·재실행 멱등 확인
    - ② 가드 재검토(팀장 판단 = 진행, C 등급·되돌릴 수 있음): 판 번호 허용 목록을 «쓰기 전 응답 모양 프로브» 로 바꾼다 — `repo.list` 응답이 `{repos:[…]}` 이고 각 항목에 `id`·`path`·`badgeColor`·`repoIcon` 키가 있는지 검사 · 통과하면 미확인 판이라도 쓰기 허용하되 «새 판 N 을 모양 프로브로 통과» 를 결과에 남긴다 · 프로브 실패면 종전처럼 대조만 + 실패한 키를 보고. `KNOWN_VERSIONS` 는 «실측으로 굳힌 판» 기록용으로 남긴다(삭제하지 않음). 프로브가 오탐으로 위험하면(쓰기가 값을 깨뜨릴 수 있는 변화) 이유를 결과에 적고 ① 만 하되 허용 목록 갱신 절차를 `_doc_arch` 에 1절로 남긴다
    - red 먼저: `test_projects_sync_orca_issue762_5.py` 에 «미확인 판 + 정상 모양 → 쓰기» · «미확인 판 + 모양 불일치 → 대조만» · «1.4.271 이 확인된 판» 사례
    - 검증: 해당 테스트 + 기존 Orca·projects-sync 회귀 전건. 번들 사본(`plugins/fpm-core/`)에 같은 파일이 있으면 재동기 · drift 0
    - 금지: push·배포·태그·rm·reset --hard · 전체 `fpm-projects-sync`(Identity.md 무접촉 — `--orca-only` 만). 커밋은 `issue-tx.py commit --issues Issue780` 로 내 변경 경로만

## Issue776: Linux 네이티브(host) 전건 재생목록 18행 추가 비통과 — 러너 변경이 전건 판정을 일으켜 드러난 소비자 머신 결손 (release-gate base64·hub-fbot-org-snapshot·bundle-sync-lib-deps·version-guard 외) (등록: 2026-11-22, 출처: Issue769 host 전건 실측(fbot-developer-issue588) · 2026-11-22) ✅
* 목적: host(`gpu-server`, Linux)에서 `tdd/playlist.md` 전건(192행)을 돌리면 Issue769 4행 외에 소비자 머신 결손 행이 더 있다 — 재생목록을 3 OS 출고 게이트에 «전건» 으로 올릴 수 있게 하나씩 원인을 실측해 수정하거나 저작 머신 전용으로 표기한다(Issue769 가 만든 `저작 머신 전용` 표지·`--authoring-only` 재사용)
* 구현 명세:
    - 행별 원인 실측 → 소비자 가정(`~/.claude` 하드코딩·GNU/BSD 도구 차·저작 전용 파일) 수정 또는 저작 머신 전용 표기 → 위 명령 재실행에서 playlist 전부 pass(또는 정당한 제외 표기)
    - 한 행씩 `tdd/results/remote-20261122_004027-gpu-server/playlist-rows.tsv` 로 증거 확인
    - **진행 기록(2026-11-23, fbot-developer-issue663-11)** — 커밋 <commit> · <commit>. TDD: 새 테스트 `scripts/test_run_tdd_stdin_issue776.sh`(재생목록 행 `run-tdd-stdin`) red → green 6/6. 검증: `FPM_RELEASE_CANDIDATE=<commit> bash tdd/run-remote.sh --machine gpu-server --gate --changed-base <commit>` → **host 52/52 pass**(release-gate 70s 포함) · 맥 `bash tdd/run-playlist.sh --changed` pass 10 + 내 행 8종 pass
    - 수정한 행(원인 → 처방): ① `release-gate` — ⓐ `tdd/run-tdd.sh` 케이스 루프의 자식이 `while read <<<` 의 stdin 을 먹어 뒤 케이스(base64 입력)가 잘림 → `</dev/null` ⓑ release-check 스테이지1 의 hub 테스트가 prj3 분류기·tick·judge·progress·aoa-topic 엔진을 못 찾음 — `HUB_REPO_ROOT` 는 `plugins/fpm-core`(플러그인 루트)라 repo 루트 `mcp/aoa-mq/` 가 후보에 없었음 → `mq.py`(분류기·tick)·`topics.py`(엔진)에 repo 루트 후보를 **정본(`~/.claude`) 뒤 마지막**에 추가(저작 머신 동작 불변) ② `version-guard`·`version-consistency`(`sed -i` 인자 차 → `sedi()`)·`version-guard` pty(`script` 인자 차 → `pty_run()`) ③ `bundle-sync-lib-deps`(rsync `+` 표기 정규식) ④ `hub-fbot-org-snapshot`(`~/.claude` 하드코딩 → `server._ORG_MOD_PATH`) ⑤ `python-resolve-callers`(UTF-8 로캘 GNU grep `.*` → `LC_ALL=C`) ⑥ `ship-verify-gate`·`deploy-lockstep`(호스트 목록 `--host` 명시 — 기본 호스트가 소비자 머신에 없음) ⑦ `ui-smoke`·`fbot-map-sub-endpoints`(핀봇 원장 없는 머신의 `/fbot-map` 404 안내를 정상으로 허용) ⑧ `python-local-bin-order`(`pm-group-contract` — 예시본 `Projects.md`(소비자 clone)면 ④단계 생략)
    - 저작 머신 전용 표지(`--authoring-only`, 원격 `--changed`·`--gate` 에 안 실음): `platform-macos`·`bundle-fbot-hooks-wired`·`mirror-ledger-tools`·`mirror-path-allow` — 4행 · (`mq-class-split`·`topics-ui-server` 는 처방 ①ⓑ 뒤 host 에서 통과해 표지를 철회했으나 playlist.md 반영은 아래 [세션] 참조)
    - 대조(중복 회피): `mq-judge-human-waiting` 은 prj1#Issue768(<commit>, 픽스처 `ack_ts` 상대화)이 이미 고침 — host 잔여 실패는 분류기와 같은 «repo 루트 mcp 후보 부재» 라 처방 ①ⓑ 로 함께 해소. `hub-extract-tools`(Issue767 <commit>·<commit>)는 host 에서 pass 확인(29s). Issue770 은 `playlist.md` 행 68·83·141 · `tdd/playlist-run.py` · `scripts/test_run_remote.sh`·`fpm-board-*` 를 미커밋으로 들고 있어 건드리지 않음
    - `bundle-in-sync`: `bash scripts/fpm-bundle-sync.sh --check` → 표류 없음(번들 = prj3 HEAD, rc 0 · prj3 미커밋 21건은 원본에서 제외) — **동기 실행 없음**
    - 커밋 시 `SKIP_INTEGRITY=1` 사용 사유: 사전 훅이 작업트리 전체로 `.fpm-integrity.json` 을 대조해 Issue770 의 미커밋 번들 파일(`fpm-board-*`)에서 거부 → `git archive HEAD` + 내 파일만 얹은 임시 트리에서 매니페스트를 생성·`--check` 일치 확인한 뒤 커밋(내 번들 변경 `mq.py`·`topics.py`·hub 테스트 3종의 해시만 갱신)
    - **종결 진행(2026-11-23, fbot-developer-issue589)** — 커밋 <commit>. 사용자 승인(Req14 결정)으로 «host 에 Claude Code CLI 설치» 를 착수했으나 실측 결과 **이미 설치돼 있었다**(`~/.local/bin/claude` → 2.1.326, 11/17 설치). 러너의 `ssh host 'bash -s'` 는 비로그인 셸이라 `~/.profile` 의 `PATH=$HOME/.local/bin:…` 를 못 읽어 `command -v claude` 가 실패 → rc 3 «claude CLI 없음». **설치·로그인 불요 — 러너 PATH 결손이 원인.** 처방: `tdd/run-remote.sh` 원격 페이로드 앞머리에 `$HOME/.local/bin` 을 PATH **뒤**에 추가(시스템 도구 비가림·디렉토리 있을 때만).
    - TDD(종결): 해당 항목 · authoring(host) — red `scripts/test_run_remote.sh` ㉞(HOME 을 fixture 로, `~/.local/bin` 프로브 도구) FAIL 2 → green PASS 86/0. 회귀: `bash tdd/run-playlist.sh --changed` pass 9·fail 0
    - 실측 증거(host 네이티브): `bash tdd/run-remote.sh --machine gpu-server --candidate <commit> --only release-marketplace-install` → `result=pass playlist=1/1`, 행 `release-marketplace-install pass rc 0 (9s)`(내부 8/8) — `tdd/results/remote-20261123_231546-gpu-server/playlist-rows.tsv`. 앞선 host 게이트 52/52 + 이 행 pass = 전건 비통과 18행 전부 해소(수정 또는 저작 머신 전용 표기)
    - 정리: 행 84(`mq-class-split`)·169(`topics-ui-server`)의 «저작 머신 전용» 문구 제거분은 Issue770 종결 커밋(<commit>)에 이미 반영돼 HEAD 에 없음 확인 — 후속 불요. 자격증명·토큰은 다루지 않음(로그인 불요)

## Issue770: Windows 네이티브(jpc1) 재생목록 행 16건 선재 실패 + release-gate-r2 partial — Issue766 --gate 가 처음 드러낸 Windows 재생목록 결손(Git Bash 가정 불일치) (등록: 2026-11-17, 출처: Issue766 jpc1 실기 검증(fbot-developer-issue589) · 2026-11-17) ✅
* 목적: 출고 게이트(Issue766 `run-remote.sh --gate`)가 Windows 원격에 싣는 재생목록 행의 Windows 네이티브 결손을 해소한다 — 안 고치면 출고 6행 `native-windows` 가 `--gate` 도입 뒤 영구 fail
* 구현 명세:
    - 행별 원인 실측 → Windows 가정 수정 또는 «저작 머신 전용» 표기. 검증: 같은 명령 재실행 playlist 전부 pass
    - TDD: win-pc 실패 = red(행별 실측 — 아래 표). 수정 뒤 같은 행 green. 호스트 무관 로직(`_issue_map_within`·`_htm_resolve_moved`·`_vscode_file_uri`)은 macOS 에서도 회귀 확인
    - 원인 분류(고침): ① MSYS 경로 변환(`/tmp`→`C:/…`·«/x/y»→«X:/y») — 비교 전 정규화·`MSYS2_ENV_CONV_EXCL` ② `os.sep`/`altsep` 혼용(`_issue_map_within`·`_htm_resolve_moved`) ③ Windows `expanduser` 는 `USERPROFILE` ④ `os.killpg` 부재(`IsolatedHub._kill` 폴백) ⑤ Git Bash ko_KR grep 의 4바이트 이모지 불일치(`LC_ALL=C`) ⑥ `cygpath -m` 픽스처 ⑦ 존재하지 않는 경로는 변환 안 됨(`/dev/null` 하위)
    - 표지(정당한 제외 — «저작 머신 전용»): 번들 사본 3행(`board-supervisor-judge`·`board-runner-pid-guard`·`board-policy-precedence` — prj3 `~/.claude/agents/` 원본의 복제라 여기서 고치면 번들 drift(통합테스트 T7)·재동기 덮어쓰기. 보정 패치는 `_doc_work/issue770/board-tests-windows.patch` 로 보존) · mmdc 2행(`hub-issue-map-bootstrap`·`hub-badge-issue-map-count`) · fcntl 1행(`ledger-close-approve`) · `release-gate-r2`(Issue769 기존 표지)

## Issue775: pm-new 스캐폴드에 프로젝트 검증 스킬(Launch·Doctor·Drive·Evidence·Cleanup) 생성 단계 검토
* 목적: «고쳤을 겁니다» 식 추측 완료 보고를 줄이려고, 신규 프로젝트 초기화(`fpm-pm-new`) 때 그 저장소의 실행·점검·조작·증적·정리 5요소를 담은 프로젝트 검증 스킬을 만들어 두는 단계가 값어치가 있는지 판정한다

## Issue778: hub 문서 헤더 세션 버튼이 레지스트리에서 빠진 Orca 채팅 세션 문서에서 VSCode 로 표시 — 트랜스크립트 entrypoint 로 Orca 판정 (Issue771 후속) (등록: 2026-11-22, 출처: 사용자 지시 2026-11-22 (캡처: Orca 브라우저 칸 prj6 문서 «열기» 버튼이 VSCode)) ✅
* 목적: Orca 세션이 만든 hub 문서를 Orca 브라우저에서 열면 헤더 세션 버튼이 VSCode 가 아니라 Orca 로 안내되게 한다 — 세션이 끝나 hub 레지스트리에서 빠진 뒤에도
* depends: Issue771
* 구현 명세:
    - `_session_host(sid)`: 레지스트리에 없으면 트랜스크립트 머리 기록(`_transcript_head` — 기록된 값)의 `entrypoint == "orca"` 일 때 `"orca"`. 그 외 entrypoint 는 종전(빈 문자열) — VSCode·Zed 미등록 판정 불변
    - 효과: 헤더 표시(`_session_face`)와 `/open-session` Orca 분기가 같은 판정을 본다(표시·동작 단일 지점)
    - red: 미등록 + transcript entrypoint orca → `_session_face` = orca · 미등록 + claude-vscode/sdk-cli → 종전값 · 등록 caps 가 transcript 보다 우선
    - 검증: 회귀 `test_session_face_issue771`·`test_session_button_issue542`·`test_host_caps_issue762_3`·`test_open_host_issue762_4` · hub 재기동 뒤 실기(<commit> 문서 헤더 Orca 아이콘)

## Issue769: Linux 네이티브(host) 재생목록 행 3건 선재 실패 — tagcheck-block-touched·hub-issue-map-bootstrap·hub-badge-issue-map-count + release-gate-r2 partial(소비자에 R2 도구 없음): Issue766 --gate 가 처음 드러낸 3 OS 재생목록 결손 (등록: 2026-11-17, 출처: Issue766 host 실기 검증(fbot-developer-issue589) · 2026-11-17) ✅
* 목적: 출고 게이트(Issue766 `run-remote.sh --gate`)가 원격 3 OS 에 재생목록 행을 싣게 되면서 드러난 Linux 네이티브 결손을 해소해, 출고 «3 OS 통과» 가 재생목록 포함으로도 green 이 되게 한다 — 안 고치면 `--gate` 도입 뒤 출고 4~6행이 영구 fail/partial
* 구현 명세:
    - 행별 원인 실측(왜 Linux 에서만 안 되나) → 플랫폼 가정 수정 또는 저작 머신 전용 표기 → 재실행 `bash tdd/run-remote.sh --machine gpu-server --gate --changed-base HEAD~1` 의 playlist 가 전부 pass
    - **실측 원인(행별)**: ① `tagcheck-block-touched` — 테스트가 `~/.claude/sh/issue-tx.py`(prj3 소유)를 하드코딩, 소비자 머신엔 없음 → 번들 `plugins/fpm-core/sh/issue-tx.py` 폴백. ② `hub-issue-map-bootstrap`·③ `hub-badge-issue-map-count` — 같은 뿌리: `project_maps._ISSUE_MAP_BUILDER_CANDS` 에 **플러그인 설치 루트 배치**(`HUB_REPO_ROOT/skills/fpm-issue-map/build_issue_map.py`) 후보가 없어 글로벌 SCAR 없는 머신에서 생성기를 못 찾음(소비자에서 이슈맵 생성 실패는 실제 결함) + `[원본] 생성기 존재` 단언이 `~/.claude/skills/issue-map` 폴더 부재를 FAIL 처리 → 폴더 부재 시 skip. ④ `release-gate-r2` — R2 도구(`~/.claude/sh/release-test-audit.py`)가 저작 머신 전용 → playlist 행에 «저작 머신 전용» 표지 + `playlist-run.py --authoring-only` · `run-remote.sh` 가 원격 선택에서 제외·사실 출력.
    - **TDD(red→green)**: `test_issue_map.py` 신규 2 check(글로벌 SCAR 없이 저작 repo 루트·플러그인 설치 루트 배치에서 생성기 탐색) red 확인 후 `project_maps.py` 수정 → green; `test_run_remote.sh` 케이스 ㉚㉛㉜ 추가 82/82; `test_tagcheck_block_touched_issue584.py` 35/35. 무결성 매니페스트 재생성(내 번들 2파일).
    - **회귀 메모**: `run-playlist.sh --changed`(러너 변경이라 전건) pass 189 · fail 3 → 매니페스트 재생성 후 `release-gate` 해소. 잔여 `deploy-chain-integrity`·`market-integrity-post-sanitize` 는 `bundle-in-sync` 1건(prj3 라이브 훅 `host-detect.sh`·`orca-adapter.sh`·`fpm-hub-session-register.sh` 의 번들 미동기 — 타 세션 Orca 호스트 작업 기인 선재, 내 변경 무관. 동기는 타 세션 미커밋분을 끌어오므로 이 이슈 범위 밖).
    - **추가 결함(실측)**: `run-remote.sh` 원격 페이로드가 `bash -s` 로 stdin 에서 읽히는 동안 자식(run-tdd·run-playlist)이 stdin 을 소비해 뒤쪽 샌드박스 단계가 `SBX: unbound variable` 로 잘림 → `sandbox_fail=?`·`result=fail`(행이 전부 pass 여도). 자식에 `</dev/null`(커밋 <commit>) + 회귀 ㉝(수정 제거 시 red, 복원 시 84/84).
    - **host 재검증**: ① `--only tagcheck-block-touched,hub-issue-map-bootstrap,hub-badge-issue-map-count` → `result=pass playlist=3/3 sandbox_fail=0`. ② `--gate --changed-base <commit>~1` → `playlist=6/6 result=pass`. ③ release-gate-r2 는 `저작 머신 전용` 으로 게이트 선택에서 제외(출력에 사실 남김). ④ 러너 변경 범위 전건(192행)은 173 pass — 나머지 18행은 이번 4행과 무관한 별개 결손이라 Issue776 으로 분리.
    - **TDD(종결)**: 해당 항목 · host(local)+host(gpu-server) — red(㉝ 수정 제거 시 FAIL·`test_issue_map` 신규 2 check red·대상 3행 host fail) → green(`test_run_remote.sh` 84/84 · host `--only` 3행 pass · `--gate` 6/6 pass · 로컬 `run-playlist.sh --changed` 전건 pass 190/192 — release-gate 는 매니페스트 재생성으로 해소). 기존 실패: `deploy-chain-integrity`·`market-integrity-post-sanitize`(bundle-in-sync, Issue776)
    - 외부 엔진 미사용 — 소규모 직접 수정(outer-exempt 기록).

## Issue773: prj2 신규 문서 4건(pstack·BestPractices_Rethinking·CodeMode·gStack 갱신분) 기반 prj1 개선 — 후보 도출 → 기준선 → 반영 → 재측정 → 성과 없으면 revert (등록: 2026-11-22, 출처: prj6 야간 의뢰 2026-11-22 (fbotreq-<commit>-<commit>)) ✅
* 목적: 사용자 지시 «오늘 prj2에 추가된 문서 기반으로 prj3과 prj1이 업데이트 되어야 하는데 이를 반영하고 테스트하고, 성과 없으면 롤백» 의 prj1 몫
* 구현 명세:
    1. 후보 표(`_doc_work/report/2026.11.22_Issue773_prj2-docs-candidates_report.md`) — 후보마다 무엇을·왜·기대 성과·측정 방법·소유(prj1/prj3)
    2. prj1 후보별 서브 이슈(`Issue773_<k>`) 등록 → 기준선 측정 → 반영 → 시험 → 재측정
    3. 성과 없음·회귀 → 자기 커밋 `git revert` + 서브 이슈에 «반영 → 측정 → 롤백» 수치. 성과 있음 → 유지·종결
    - 안전(야간): 원장·인박스·배분·hub·hook 의 가동 중 동작을 바꾸는 변경은 shadow·설계+시험까지만 하고 «아침 승인 대기» · 번들 재동기·`fpm-projects-sync` 금지 · push·태그·rm·reset --hard 금지 · `Identity.md`·`_doc_work/metrics/s0g/m10a_snapshots.jsonl`·`data/releases/release-gates.yml` 등 타 세션 미커밋분 커밋 금지 · Issue769·708·709 와 파일 겹침 금지
    - 기한: 2026-11-22 09:30. 못 끝내면 끝난 데까지 커밋 + «어디까지·다음 한 걸음» 을 이 이슈에 기록
    - 후보 표(전수 14건) → [`_doc_work/report/2026.11.22_Issue773_prj2-docs-candidates_report.md`](_doc_work/report/2026.11.22_Issue773_prj2-docs-candidates_report.md) — prj1 채택 3건(아래 서브)·승인 대기 1건(P4 `permissions.deny`)·prj3 이관 8건·기각 2건
    - 측정기: `scripts/measure_context_load_issue773.py` — prj1 몫 상시 로드 바이트(`CLAUDE.md`+`.claude/rules`+모델 노출 로컬 SCAR 목록). **기준선(반영 전) 14,404 B ≈ 4,365 토큰** (CLAUDE.md 9,342 · rules 1,399 · SCAR 목록 3,663)

## Issue773_1: prj1 CLAUDE.md 다이어트 — `ls`·파일 헤더로 복원되는 서술 제거 (BestPractices ①, 후보 P1) (해결: 2026-11-22, commit: <commit>) ✅
* 목적: 코드를 읽으면 아는 내용은 상시 로드 비용만 낸다 — 매 세션 로드되는 `CLAUDE.md` 를 줄인다
* 구현 명세:
    1. 기준선: `CLAUDE.md` 9,342 B · 105줄 · 굵게 17
    2. 반영: `sh/` 파일별 설명 중 `ls sh/`·파일 헤더로 복원되는 것을 줄이되 **제약·함정·SSOT 링크는 남긴다**(정보 손실 0 기준)
    3. 성과 기준: `CLAUDE.md` −20 % 이상 + `bash tdd/run-tdd.sh --only deploy`·`--only core` 가 반영 전과 동일 결과. 미달·회귀 → `git revert`
    - TDD 해당 없음: 문서(상시 로드 문서) 편집 — 회귀 판정은 측정기 수치 + 배포·core 재생목록으로 대체

## Issue773_2: 사용자 전용 `fapp-*`·`cdf-fapp*` 13개 커맨드 `disable-model-invocation: true` (pstack 명시 호출 전용, 후보 P2) (해결: 2026-11-22, commit: <commit>) ✅
* 목적: 모델이 부르지 않는 커맨드의 설명이 세션 시작 스킬 목록에서 빠지게 한다 — 사용자 `/fapp-build` 호출은 그대로
* 구현 명세:
    1. 기준선: 모델 노출 로컬 SCAR 목록 3,663 B · 32개
    2. 반영: `.claude/commands/fapp-*.md`(11)·`cdf-fapp*.md`(2) frontmatter 에 `disable-model-invocation: true` — `issue-*`·`peacock-sync`·`vscode-projects-update` 는 타 SCAR 가 모델 호출 가능성이 있어 제외
    3. 시험: 측정기 노출 수 32 → 19, 바이트 감소. 모델이 부른다는 흔적 grep 0건 확인. 성과 미달·회귀 → `git revert`
    - TDD: frontmatter 가시 계약을 `tdd/cases/test_context_load_issue773.py` 로 고정(red 먼저)

## Issue773_3: 등록 훅 «차단 의도 exit 1» 정적 점검 시험 (BestPractices ⑤ hook `exit 2` 계약, 후보 P3) (해결: 2026-11-22, commit: <commit>) ✅
* 목적: `exit 1` 은 Claude 가 실패를 그냥 통과로 읽는다 — 훅 종료코드 계약을 층위 2(정적 분석)로 고정한다. 번들 훅 수정이 아니라 시험 추가라 가동 중 동작은 불변
* 구현 명세:
    1. 기준선: `plugins/fpm-core/hooks/hooks.json` 등록 훅 12종의 문장 수준 `exit 1`·`sys.exit(1)` 위반 수 (사전 측정 0 — `exit 1` 은 모두 지시문 문자열 안)
    2. 반영: `tdd/cases/test_hook_exit_contract_issue773.py` + 재생목록 행 1건. 변이 주입(`exit 1` 을 넣은 훅 사본)을 100 % 검출해야 한다
    3. 성과 기준: 위반 0 유지 + 변이 검출 100 %. 시험이 거짓 양성(지시문 문자열)을 내면 회귀 → `git revert`
    - TDD: red = 변이 주입 검출 시험이 구현 전 실패

## Issue774: fpm-projects-sync 에 Orca 단계만 도는 진입(--orca-only · --orca-only --check) — prj6#Issue52 의 마지막 선행 (등록: 2026-11-22, 출처: prj6 의뢰 fbotreq-<commit>-<commit> (사용자 야간 지시 2026-11-22)) ✅
* 목적: 새로 등록한 repo 에 Orca 표장(색·이모지·순서)만 바로 입힐 공개 진입을 만든다 — 지금은 `fpm-projects-sync` 통째(역방향 동기·projects/ 재생성·에디터·iTerm·Identity.md·attr)뿐이라 prj6 이 부를 수 없고, 모듈 직접 import 는 prj1 내부 의존이라 금지
* depends: Issue762_5, Issue772
* 구현 명세:
    - `sh/fpm-projects-sync --orca-only` = Orca 단계만 쓰기(apply=True) · `--orca-only --check` = 대조만(apply=False), 미등록·불일치가 있으면 rc 2, 없으면 rc 0. 다른 단계는 일절 돌지 않는다
    - `enabled_editors` 에 orca 가 없으면 사유 1줄 + rc 0. `--check` 단독(--orca-only 없이)은 모르는 인자로 rc 2 유지
    - 출력은 기존 `[orca] …` 요약 줄 그대로 — 미등록·불일치 건수가 기계로 읽혀야 한다
    - 검증: 테스트(가짜 rows · `--check` 에서 쓰기 0 · 다른 단계 미호출 · orca 비활성 rc 0 · `--help` 부작용 0 회귀) · USAGE 갱신 · [host-contract.md](_doc_arch/host-contract.md) «표장 투영» 절에 진입 1줄 · tdd 재생목록 행 등록
    - 완료 회신: 플래그 이름·rc 규약·커밋 해시를 prj6(요청 fbotreq-<commit>-<commit>)에 회신
    - 구현 결과(2026-11-22): 플래그 `--orca-only`(쓰기) · `--orca-only --check`(대조만, 플래그 순서 무관) · `--check` 단독은 모르는 인자 rc 2. rc 규약 — 0 일치·쓰기 완료·orca 비활성(사유 1줄)·앱 없음(skip) / 2 어긋남(색·이모지·순서·worktree)이 남음(`--check` 또는 미확인 판) / 1 Orca 호출 실패. `[orca] …` 요약 줄 그대로, 대조만 줄에 `미등록 N` 추가
    - 판단: 명세의 «미등록» 은 Orca 에는 있고 Projects.md 에 없는 repo(scratch 등) — 항상 존재할 수 있어 rc 2 에 넣으면 `--check` 가 영구 실패하므로 건수만 표기하고 rc 에서 제외(어긋남 = 불일치·순서·worktree). 실 Orca 1.4.266 대조 실측: 불일치 0·미등록 0·순서 같음 · rc 0
    - 변경: `sh/fpm-projects-sync`(parse_args·run_orca apply·orca_only_rc·USAGE) · `sh/fpm_orca_sync.py`(대조만 줄에 미등록) · `scripts/test_projects_sync_orca_only_issue774.py`(신규) · [host-contract.md](_doc_arch/host-contract.md) «표장 투영» 1줄 · tdd/playlist.md 행 193
    - TDD(종결): 해당 항목 · host(local) — red 13 FAIL(2026.11.22, 구현 전) → green 25/25 · 회귀 `test_projects_sync_orca_issue762_5.py` 58/58 (`--help` 부작용 0 회귀 포함)

## Issue772: Orca 1.4.266 회귀 — fpm-projects-sync Orca 단계가 runtime 모듈 경로 이동으로 MODULE_NOT_FOUND · --help 가 실제 동기를 돈다 (등록: 2026-11-22, 출처: prj6 oracle 야간 의뢰 2026-11-21 (fbotreq-<commit>-<commit>)) ✅
* 목적: Orca 자동 갱신(1.4.258 → 1.4.266, 2026-11-20 08:05)으로 죽은 `fpm-projects-sync` 의 Orca 표장 투영 단계를 되살리고, 판이 오를 때마다 같은 방식으로 조용히 깨지지 않게 한다. 덤으로 `--help` 가 도움말 대신 실제 동기를 도는 결함을 없앤다
* depends: Issue762_5
* 구현 명세:
    - red 먼저: `test_projects_sync_orca_issue762_5.py` 에 «새 경로(`out/cli/runtime/client.js`)만 있는 앱 번들» 사례 · `fpm-projects-sync --help`(·`-h`) 가 동기를 돌지 않고 usage 만 출력하는 사례
    - ① `sh/orca-badge-rpc.js` 30행 경로 고정 → 신·구 두 경로 중 존재하는 것을 고른다(둘 다 없으면 시도한 경로·판 번호를 담은 실패 문구 — «판 번호를 보라»)
    - ② `sh/fpm_orca_sync.py` `KNOWN_VERSIONS = ('1.4.258',)` 에 1.4.266 추가는 **실측(repo.list·repo.update·repo.reorder 응답 모양) 확인 뒤에만**. 확인이 안 되면 ①만 고치고 1.4.266 은 «대조만» 으로 두고 사유를 결과에 남긴다
    - ③ `fpm-projects-sync` 인자 파싱: `--help`/`-h` 는 부작용 0 으로 usage 출력 후 종료
    - 실기: 수정 뒤 대조 결과가 prj6 `orca-open --check`(현재 일치 23 · 불일치 1 = prj10 finfraHome 표장 미투영)와 같은 답인지 · 1.4.266 이 확인된 판이면 prj10 표장 투영까지
    - 검증: 해당 테스트 + 기존 Orca·projects-sync 회귀 전건. 번들 사본(`plugins/fpm-core/`)에 같은 파일이 있으면 재동기 · drift 0
    - 금지(야간 무인 조건): push·배포·태그·rm·reset --hard. 커밋은 `issue-tx.py commit --issues Issue772` 로 내 변경 경로만 — `Identity.md`·`Identity_map.htm` 제외

## Issue707: S4-c ⑤ Graph 주장 — M9a·M9b·M9c 표지 기반 재측정(P3-d·e 착지분)·v2 부칙 고정 (해결: 2026-11-22, commit: <commit>) ✅
* 목적: plan S4-c — ⑤ Graph 주장의 근거 M9a·M9b·M9c 를 P3-d·e 착지 뒤 **표지 기반**으로 재측정하고, 미고정 지표(M9b·M9c)를 «v2 부칙» 으로 측정 전 고정한다
* depends: Issue706
* 구현 명세:
    - 측정값·판정을 보고서와 벤치 문서 M9 행에 기록. 표지 부족이면 «⑤ 고유 능력» 문구 미사용 + H7 상신 항목
    - TDD(종결): 해당 없음(코드 변경 없는 측정·문서 이슈) · local(host) — 측정기 회귀 `test_graph_bot_metrics_issue707.sh` 33/33 · `bash tdd/run-playlist.sh --changed` pass 33·fail 0 (2026-11-22)

## Issue771: hub 문서 헤더 세션 버튼이 Orca 세션에서도 VSCode 아이콘 — Orca 아이콘으로 표시하고 클릭하면 그 Orca 세션(채팅)으로 이동 (등록: 2026-11-20, 출처: 사용자 지시 2026-11-20 (캡처: Orca 브라우저 칸의 hub 문서 «열기» 버튼 → 해당 Orca 채팅 세션)) ✅ — 헤더 표시 완료 · 채팅 탭 포커스는 prj3#Issue1382 로 이관
* 목적: Orca 세션이 만든 hub 문서의 헤더 세션 버튼이 VSCode 아이콘이 아니라 Orca 아이콘으로 보이고, 누르면 그 문서를 만든 Orca 세션(채팅 탭)이 열리게 한다
* depends: Issue762_4
* 구현 명세:
    - 원인 확정: md 셸 serve 경로가 `render_header` 에 넘기는 `editor`·`can_open` 이 세션 host(Issue762_2 의 host 칸)를 반영하는지 · Orca 세션 sid 의 `/open-session` 이 어디로 가는지(가짜 `orca` 로 인자 기록)
    - red: Orca host 세션 sid → 헤더가 Orca 아이콘(`/editor-icon/orca.png`, 404 면 `HOST_FACE` 배지 폴백) + «Orca 에서 이 세션 열기» · 능력표 `open_session` 칸이 native 가 아니면 종전 규칙(아이콘만·앱 포커스) · VSCode/Zed 세션 헤더 불변(`test_session_button_issue542.py`·`test_host_caps_issue762_3.py` 유지)
    - 표시는 `HOST_FACE` 단일 출처에서 — 에디터 한정 필터를 «세션 버튼 대상 호스트» 로 넓히되 `terminal` 처리 규칙을 정해 기록
    - Orca 채팅 세션 열기: 어댑터가 채팅 세션(Orca native chat)을 지목해 여는지 확인 · 못 하면 사유를 서버 로그에 남기고 Orca 앱 포커스로 폴백 — 어댑터(`hooks/lib/orca-adapter.sh`)가 prj3 소유 번들 사본이면 고치지 말고 prj3 이슈로 넘긴다
    - 검증: 회귀 전건 · 실기 — 이 세션(<commit>, Orca 채팅)의 hub 문서에서 버튼을 눌러 해당 채팅 탭이 앞으로 오는지

## Issue768: mq 판정 테스트 test_mq_judge_issue738_1 3건 선재 실패 — mq-judge-human-waiting(#177)·release-gate(#6, release-check 스테이지1) 연쇄: auto-closed JSON·_auto_closed 근거 note·판정 요약(human_waiting·auto_closed_count) (등록: 2026-11-17, 출처: Issue766 착수 재현(fbot-developer-issue589) · 2026-11-17) ✅
* 목적: hub 의 «결정 대기» 집계 테스트(`plugins/fpm-core/services/hub/test_mq_judge_issue738_1.py`)가 3건 실패하는 원인을 확정해 고친다 — 같은 테스트가 재생목록 #177 `mq-judge-human-waiting` 과 release-check 스테이지1(→ #6 `release-gate`, `tdd/run-tdd.sh --only release`)에 물려 있어 둘이 함께 빨갛다
* 구현 명세:
    - 원인 실측(왜 전에는 통과했나) → 판정·계약 단일 지점 통일. 검증: `bash tdd/run-playlist.sh --only mq-judge-human-waiting,release-gate` green
    - [v] 원인 확정: 판정기 `auto-closed` 의 실시간 `--days 7` 창 vs 픽스처 `ack_ts=2026-11-08` 고정(9일 경과) — 시한폭탄. 격리·계약 변경 아님(prj3 무관)
    - [v] red: 수정 전 `28 passed, 3 failed` · green: 픽스처 `ack_ts` 를 실행 시각 −1h 상대값으로 → `31 passed` · `tdd/run-playlist.sh --only mq-judge-human-waiting,release-gate` pass 2 · `--changed` pass 6
    - [v] #6 release-gate 는 스테이지1 이 아니라 스테이지3(설치후 check) 일시 FAIL 1회 관찰 → 재실행 4회 green(재현 안 됨, 동시 세션 영향 추정)
    - 커밋: <commit> · 진단 기록 `_doc_work/debug_TECH.md`

## Issue767: hub 분해 도구 hub-patch-check 위반 2건 — hub-extract-tools(재생목록 #140) 선재 실패: open_handlers·ask 모듈 분리 뒤 테스트 재바인딩 패치(_open_cmd·load_registry)가 읽기에 닿지 않음 (등록: 2026-11-17, 출처: Issue766 착수 재현(fbot-developer-issue589) · 2026-11-17) ✅
* 목적: 재생목록 #140 `hub-extract-tools`(`bash scripts/test_hub_extract_tools_issue696.sh`)의 마지막 단언 «실제 hub 테스트의 패치 지점 위반 0» 이 깨진 원인을 해소한다
* 구현 명세:
    - 위반 2건이 진짜 회귀(패치가 헛돎)인지 도구 기준선 문제인지 실측 → 수정. 검증: `bash scripts/test_hub_extract_tools_issue696.sh` ok · `bash tdd/run-playlist.sh --only hub-extract-tools` green
    - 실측(원인): 위반 2건은 Issue762_4 가 추가한 `test_open_host_issue762_4.py` 의 재바인딩(`server._open_cmd`·`server.load_registry`). 진짜 회귀 아님 — `_open_cmd` 의 open_handlers 읽기 5곳(`_open_target`·`_open_editor_then_uri`/`_later`·`_file_manager_cmd`·`_focus_editor_cmd`)은 같은 테스트가 호출자(`_open_target`·`_open_editor_then_uri`·`_reveal_in_file_manager`·`_focus_editor_cmd`)를 패치해 가려지고, 패치가 닿아야 하는 server 핸들러 읽기는 server 안이라 유효. `load_registry` 는 `/open-simple-browser` 의 server 안 문서 레지스트리 조회용이고 ask 모듈 읽기는 단언 밖. 도구가 «다른 모듈의 읽기 존재» 만으로 위반 처리해 호출자 패치로 가려지는 경우를 표현할 수 없었음
    - 수정: 도구에 `# hub-patch-ok: <이름> — <사유>` 면제 주석 도입(`scripts/hub-patch-check.py` — 사유 필수·선언 파일의 재바인딩에만·이름 단위·server 에 없는 이름은 면제 불가) + 762_4 테스트에 면제 2건(근거 주석 포함). 번들 `.fpm-integrity.json` 갱신(그 안의 `test_mq_judge_issue738_1.py` 해시는 동시 세션 Issue768 의 작업트리 변경분)
    - TDD(종결): 해당 항목 · host(local) — red `scripts/test_hub_extract_tools_issue696.sh` 면제 단언 1 FAIL + «실제 hub 테스트 위반 0» FAIL(ok=28 fail=2) → green 30/30 · `hub-patch-check.py` 위반 0건(76종) · `tdd/run-playlist.sh --only hub-extract-tools` pass · `--changed` pass 3 · `test_open_host_issue762_4.py` 38/0

## Issue766: 출고 3 OS 게이트가 run-remote.sh 재생목록 행을 포함하도록 배선 — 현재는 --changed/--only 를 줘야만 돌아 «3 OS 통과» 가 재생목록 테스트를 빼고 성립 (등록: 2026-11-17, 출처: Issue764 qa 판정 후속(fbotdisp-<commit>-<commit>) · 2026-11-17) ✅
* 목적: 출고 때 «3 OS 통과» 주장이 재생목록(playlist.md) 행까지 포함하게 한다 — Issue764 는 원격 실행 경로만 열었고, 플래그 없는 기본 실행은 여전히 재생목록을 뺀다(테스트 ㉒ 가 그 계약을 고정)
* 구현 명세:
    - 출고 게이트가 원격 3 OS 실행에 재생목록 행을 싣는 방식을 정한다(`--changed --changed-range <직전 출고 태그>..<후보>` 기본 부착 또는 출고 전용 행 묶음 `--only`) — 결정은 `_doc_arch/fpm-release-test.md` 에 기록
    - red: 출고 게이트 실행 경로가 재생목록 행을 원격에 넘기지 않음을 잡는 테스트 → 배선 → green
    - 검증: jpc1 · host 결과의 `playlist-rows.tsv` 에 재생목록 행이 찍히는지 확인 · 플래그 없는 일반 `run-remote.sh` 계약(㉒)은 유지

## Issue762: 호스트 계약 — fpm 을 Orca 와 함께 쓰는 장기 설계 (호스트 판정 단일 지점 · 능력표 · Orca 어댑터 · 위임 계약 분리 · 핀봇 경계) (해결: 2026-11-17, commit: <commit>, <commit>, <commit>, <commit>, <commit>, <commit>, <commit>) ✅
* 목적: Orca 를 경쟁 상대가 아니라 **호스트**(사람이 세션을 보는 장소)로 재분류하고, fpm 의 고유 축(원장 · 완료 계약 · 이슈 · mq · 프로젝트 명부)이 어느 호스트에서든 같게 돌도록 호스트 계약을 짓는다 — Orca 세션에서 누른 버튼이 VSCode 를 띄우고, Orca 창으로 맡긴 일에서 완료 계약이 빠지는 것을 없앤다
* 구현 명세:
    - 서브 이슈 9개(Issue762_1 ~ _9)로 진행 — _9 는 _7 의 Windows 검증에서 나왔다(2026-11-16). 순서 · 검증은 plan «절차», 진행 상태는 task
    - _9 는 2026-11-16 사용자 지시로 본 이슈 범위에서 뺐다 — 향후 Orca 업데이트 뒤 host 와 한 번에 처리(⏸️ 보류). 762 종결 조건에 들지 않는다
    - 번들 편입(매니페스트 선언 · 재동기)은 그 부품을 처음 쓰는 서브 이슈의 첫 걸음이다(_2 판정기 · _3 능력표 · _4 어댑터 · _8 계약 명령). Issue762_7 은 마지막 drift 0 확인만 한다
    - 완료 조건: 환경 신호를 직접 읽는 파일이 판정기 · Orca 어댑터 둘뿐(재현 grep) · Orca 세션에서 열기 4항이 Orca 로 감(실기) · Orca 창 위임 1건이 완료 hash 로 회수됨 · 판정기 · 능력표 · 계약 명령 3 OS PASS · Orca 없는 기기에서 기존 회귀 전건 통과
    - 출고 라인 배정 · 출고는 사람 결정

## Issue762_1: 방침 개정 — Orca 를 «경쟁» 에서 «호스트» 로 (결정 기록 · 정체성 · 경쟁 비교 · 출고 게이트의 접점 감시 · 에디터 추상화 문서 rename · 방향 메모) (해결: 2026-11-16, commit: <commit>, <commit>) ✅
* 목적: 2026-11-15 사용자 결정(경쟁 → 장소 재분류)을 방침 문서에 반영해 설계 · 출고 판단이 옛 전제(Orca 추월 감시)로 돌아가지 않게 한다
* 구현 명세:
    - `_doc_arch/decisions.md` 새 절 «Orca 는 경쟁 상대가 아니라 호스트다 (2026-11-15)»(근거 · 적용 · 되돌릴 조건) + 옛 절 «Orca 는 실측 비교 대상에서 뺀다» 대체됨 표시 · 본 파일 🤔 결정사항 표의 Orca 행 교체
    - `fpm-identity.md`(계보 평가 틀에서 Orca 제외 · «호스트» 문단) · `fpm-competitive-benchmark.md`(«실행 계층 경쟁» Orca 행 → 호스트 표) · `fpm-release-gate.md`(추월 감시는 Claude Code 네이티브에만, Orca 는 **접점 감시** — 출고를 막지 않는 사인오프 기록)
    - `editor-abstraction-design.md` 머리에 «호스트 계약의 열기 면» + `-design` 접미사 제거(rename 절차 5단계 · 참조 갱신) · 방향 메모(세션 기억) 문구 교체
    - 검증: 링크 실재 대조 죽은 링크 0 · 표 정렬 검사 · `selection.py verify-need --kind design` 판정에 따라 `codex-arch-checker`

## Issue762_2: hub 서버가 세션 기록의 host 칸을 읽는다 — 옛 hook 세션과 혼재 허용 · Orca 출처 표시 (해결: 2026-11-16, commit: <commit>) ✅
* 목적: 서버가 호스트를 스스로 판정하지 않고 등록 때 정해진 값을 조회만 하게 한다 — hub 가 Orca 세션을 Orca 로 표시한다
* depends: prj3#Issue1372_1
* 구현 명세:
    - 첫 걸음: 판정기 · 바뀐 세션 등록 hook 을 `data/scar-manifest.yml` 에 선언하고 `scripts/fpm-bundle-sync.sh` 재동기(매니페스트는 hook 을 파일 단위로 나열한다)
    - red: `host` 칸이 있는 세션 · 없는 세션 · 둘이 섞인 목록에서 출처가 맞게 갈린다 — `plugins/fpm-core/services/hub/` 에 테스트 신설. «서버 코드에 Orca 환경 변수 직접 읽기 0» 은 지금도 참이라 red 가 아니라 회귀 가드로 둔다
    - 세션 기록 읽기를 함수 하나로 모은다 · 세션 출처 표시에 `orca`(이름 · 배지) 추가
    - 검증: 기존 hub 회귀 전건 통과 · 운영 hub 재기동 뒤 Orca 세션 표시 화면 확인

## Issue762_3: hub 서버가 호스트 능력표를 읽는다 — 에디터별 상수를 능력표의 열기 면으로 이관 (해결: 2026-11-16, commit: <commit>, <commit>) ✅
* 목적: 호스트마다 «할 수 있는 것 · 대신하는 것 · 못 하는 것» 을 서버 코드의 흩어진 상수가 아니라 능력표 한 곳에서 읽게 한다
* depends: prj3#Issue1372_2
* 구현 명세:
    - 첫 걸음: 능력표 파일 · 읽기 함수를 `data/scar-manifest.yml` 에 선언하고 재동기
    - red: 능력표 값과 화면의 버튼 유무가 일치한다 · 능력표가 없을 때 기존 화면과 같다
    - 능력표 읽기 함수 하나(부재 시 지금 상수로 폴백 + 사유 기록) · `md_shell.py` `_EDITOR_META` 등 에디터별 상수(앱 이름 · 실행 파일 · 세션 열기 가능 여부 · 배지)를 «열기 면» 으로 이관
    - 에디터 어댑터 문서(`_doc_arch/editor-abstraction-design.md`)의 «에디터 능력 매트릭스»(지원 · 대체 · 미지원)를 능력표로 옮기고 어휘를 `native` · `fallback` · `none` 으로 맞춘다
    - 검증: 기존 hub 회귀 전건 통과

## Issue762_4: 열기 분기 네 자리를 세션 호스트로 가른다 — 문서 주소 열기의 Orca 분기 이관 · 파일 열기 주소에 세션 식별자 싣기 (해결: 2026-11-16, commit: <commit>, <commit>, <commit>) ✅
* 목적: Orca 세션에서 누른 세션 버튼 · 파일 링크 · 프로젝트 열기 · 문서 주소가 VSCode 가 아니라 Orca 로 가게 한다 — 메모리 부담을 되돌리는 «VSCode 로 열림» 을 없앤다
* depends: Issue762_2, Issue762_3, prj3#Issue1372_3
* 구현 명세:
    - 첫 걸음: Orca 어댑터 lib 를 `data/scar-manifest.yml` 에 선언하고 재동기
    - red: 호스트별 열기 경로 표(인자를 받아 적는 가짜 `orca` 로 확인) · Orca 실패 시 대체 경로 · `sid` 없는 문서는 기본 에디터 · Issue758 회귀 14건 유지
    - `server.py` 열기 핸들러(`_handle_open_session` · `_handle_open_local` · `_handle_open_project` · `_handle_open_prj` · `_handle_open_simple_browser`)를 세션 호스트 + 능력표 칸(`native` → 어댑터, `fallback` → 적힌 경로)으로 분기. `open_handlers.py` 는 에디터 어댑터 헬퍼
    - 기존 `/open-local` 주소에 문서의 `sid` 를 실어 세션의 호스트로 연다(이미 써 둔 문서는 고치지 않는다)
    - `fpm-browser-open.sh` 의 Orca 분기를 어댑터 호출로 교체(동작 불변) · 환경 변수 직접 읽기를 **판정기 호출**(세션별 캐시)로 교체 — hub 가 꺼져 있으면 세션 기록이 없다
    - 원격 열람은 엔드포인트마다 다르다 — `/open-local` 은 `_client_is_self` 게이트라 원격이면 403, `/open-prj` · `/open-session` 은 `_ip_allowed` 게이트 + 원격이면 클라이언트 쪽 URI 를 돌려준다. 원격 클라이언트가 Orca 세션을 열 때의 동작은 착수 때 정한다(plan Q8 · Q10)
    - 검증: Orca 세션 실기 확인 4항 · VSCode/Zed 세션 기존 동작 불변

## Issue762_5: 표장 투영 — Projects.md 의 색 · 이모지 · 순서를 Orca 사이드바로 (fpm-projects-sync 의 쓰는 대상 추가 · 판 가드) (해결: 2026-11-16, commit: <commit>, <commit>) ✅
* 목적: prj6 로컬 스킬이 손으로 하던 Orca 표장 맞추기를 프로젝트 동기 도구의 대상 하나로 옮겨 VSCode · Zed · iTerm 과 같이 저절로 맞게 한다
* depends: prj3#Issue1372_2
* 구현 명세:
    - red: 확인된 Orca 판에서의 호출 문장 · 미확인 판에서는 쓰지 않고 대조 결과만 보고 · Orca 실패가 다른 대상의 동기를 막지 않음 · 실패가 동기 결과에 적힘 — 지금 `scripts/test_projects_sync_*` 는 JSONC 하나뿐이라 Orca 테스트를 신설한다
    - `sh/fpm-projects-sync` 에 쓰는 대상 «Orca» 를 모듈로 분리해 추가 · 판 가드. 대상 선택은 기존 `data/editor.yml` `enabled_editors` 모델을 따르고, `--index-only` 에서는 Orca 를 건너뛴다
    - 검증: host 에서 색 · 이모지 · 순서 실기 확인

## Issue762_6: worktree 경계 양방향 — fpm 격리 worktree 를 Orca 사이드바에 보이기 · worktree 폴더의 세션을 본 프로젝트로 묶기 (해결: 2026-11-16, commit: <commit>, <commit>, <commit>) ✅
* 목적: worktree 를 만드는 쪽은 fpm 으로 두되, Orca 에서 보이고 hub 가 알아보게 한다
* depends: Issue762_2
* 구현 명세:
    - red: worktree 폴더의 세션이 본 프로젝트에 묶인다 · worktree 가 아닌 미등록 폴더는 지금처럼 미등록 · git 이 없는 폴더에서 오류 없이 넘어간다
    - 세션 작업 폴더가 등록 프로젝트의 git worktree 인지 `git worktree list` 로 판정해 묶는다(Orca 가 만든 것 · Claude Code 가 만든 것 구분 없음) · 보이기 설정 키 하나
    - 검증: 실기 확인 결과를 `_doc_arch/host-contract.md` «worktree 경계» 에 반영(검증 필요 마커 해소)

## Issue762_7: 번들 drift 0 · 3 OS 통과 · 실기 확인 · 접점 감시 첫 사인오프 (해결: 2026-11-17, commit: <commit>, <commit>, <commit>, <commit>, <commit>) ✅
* 목적: prj3 · `~/.bin` 에서 지은 부품이 번들에 빠짐없이 실려 번들 사용자도 같은 동작을 받는지, 호스트 무관 부품이 세 OS 에서 도는지 마지막으로 확인한다
* depends: Issue762_1, Issue762_4, Issue762_5, Issue762_6, Issue762_8, prj3#Issue1372_5, prj3#Issue1372_7
* 구현 명세:
    - `scripts/fpm-bundle-sync.sh` 로 drift 0 확인(신규 파일 판정기 · 능력표 · Orca 어댑터 · 표식 hook · 계약 명령이 모두 선언돼 있음)
    - 판정기 · 능력표 · 계약 명령 테스트를 재생목록(`tdd/playlist.md`)에 올리고 macOS · Linux · Windows PASS(원격은 `tdd/run-remote.sh` 증거 경로) · 재현 grep 으로 환경 신호 직접 읽는 파일이 판정기 · 어댑터 둘뿐임을 확인
    - 출고 점검표에 실기 확인 항목(Orca 탭 · 창 전환 · 위임 1건 회수) 추가 · 접점 감시 첫 사인오프(기준 판 Orca 1.4.258 의 명령 · 환경 변수 · 표장 내부 호출 목록)
    - 설계 문서의 미해결 마커를 구현 파일 링크로 교체 · `codex-completion-auditor`

## Issue762_8: 위임 계약의 prj1 접점 — 기동자 handoff · 지시문 표식 hook 등록 · 계약 명령 번들 편입 (해결: 2026-11-16, commit: <commit>) ✅
* 목적: Orca 창으로 맡긴 몸체를 hub 가 «위임받은 몸체» 로 알아보게 하고, prj3 에서 지은 계약 명령 · 표식 hook 이 번들 사용자에게도 실리게 한다
* depends: prj3#Issue1372_4
* 구현 명세:
    - 첫 걸음: 계약 명령 · 표식 hook 을 `data/scar-manifest.yml` 에 선언하고 재동기
    - red: 표식이 있는 첫 지시 → 기동자 `handoff` · 표식이 없는 첫 지시 → 지금 값 그대로 · 옛 세션(기동자 칸 없음)에서 오류 없음
    - `_CANONICAL_LAUNCHERS` 에 `handoff` 추가 · hub 화면의 기동자 표시 · `hooks.json` 에 표식 hook 등록
    - 검증: 기존 hub 회귀 전건 통과 · Orca 창으로 맡긴 몸체가 hub 에 `handoff` 로 표시되는지 실기 확인

## Issue764: tdd/run-remote.sh 가 재생목록 행(playlist.md)을 원격에서 돌리지 않음 — 3 OS 검증 누락 (등록: 2026-11-16, 출처: Issue762_7 jpc1 재확인(qa fbotdisp-<commit>-<commit>)) ✅
* 목적: 원격 3 OS 검증이 재생목록에만 있는 테스트까지 돌게 해, «3 OS 통과» 주장이 실제로 그 테스트를 포함하게 한다
* 구현 명세:
    - red: 재생목록 전용 행 1개를 원격 실행 결과에서 찾는 테스트 — 지금은 빠져 실패
    - `run-remote.sh` 에 재생목록 행(`--only`/`--changed` 대응)을 원격에서 돌리는 경로 추가 · 결과를 `tdd/results/remote-*` 에 같은 형식으로
    - 검증: jpc1 · host 에서 189 행이 원격 결과에 잡힘

## Issue763: Windows(jpc1) 에서 scn-topics-ui · scn-job-subscribe 가 빈 출력으로 rc=1 (등록: 2026-11-16, 출처: Issue762_7 jpc1 재확인(qa fbotdisp-<commit>-<commit>)) ✅
* 목적: Windows 에서만 실패하는 두 시나리오의 원인을 밝혀 원격 러너 결과를 green 으로 되돌린다
* 구현 명세:
    - 진단: jpc1 에서 두 테스트를 출력 포착(stderr 포함)으로 재실행 — 원격 임시 폴더는 만들기 전 경로 보고 · 끝나면 삭제
    - 원인별 red → 수정 → jpc1 재실행 green · host 회귀 통과

## Issue757: hub ⏳ 응답 대기 칩 오발화 — 묻는 것 없는 idle_prompt Notification(터미널·Orca)을 R2 가 응답 정체로 판정 (해결: 2026-11-15, commit: <commit>, ~/.bin <commit>) ✅
* 목적: hub 헤더 ⏳ «응답 N분 대기, 요청 필요» 칩이 ask 가 없는 터미널·Orca 세션에 뜨는 오알림 제거 (사용자 신고 2026-11-14 — common 316분·fBoard·fGoogleSheet·fSnippet 101분, 전부 origin=terminal)
* 구현 명세:
    - 서버: `_feed_is_response_wait()` 판정 단일 지점 — AskUserQuestion 은 대기, Notification 은 `IMPORTANT_WAIT_NOTIFICATION_TYPES`(permission_prompt·elicitation_dialog·elicitation_url_dialog·agent_needs_input)만 대기, 타입 없음·idle_prompt 는 유휴. `/hook-event` 가 `notification_type` 을 피드 항목에 보존
    - 생산 짝(`~/.bin` 별도 repo, 2026-11-15 사용자 승인): `feed()` 에 `notification_type` 동봉(있을 때만) — 없으면 permission_prompt 대기도 칩이 안 뜬다(오알림보다 안전한 쪽으로 기움)
    - 검증: `test_important_wait_type_issue757.py` red 6 → 11/11 · Issue486 테스트 9/9 · 운영 hub 재기동 후 `/boards` important_events 0건
    - 결과(2026-11-15): 서버 <commit> · 생산 짝 ~/.bin <commit>(push 안 함)
    - 실측: Issue757 11/11 · Issue486 9/9 재실행 통과 · 운영 hub 기동(21:27:04)이 server.py 최종 수정(21:27:01) 이후 → 수정본 가동, `/boards` important_events 0 · 생산 짝 jq 추출 검사 red 3 → 5/5 · 실 hook E2E(idle_prompt) → `data/hub/hook-feed.json` 항목에 notification_type 보존

## Issue758: hub 문서를 Orca 세션에서는 프로젝트별 오른쪽 브라우저 칸의 탭으로 연다 — fpm-browser-open.sh Orca 분기 (해결: 2026-11-15, commit: <commit>) ✅
* 목적: Orca 터미널 세션에서 hub 문서·질문 폼이 외부 Firefox 로 따로 뜨는 대신, 그 프로젝트(Orca worktree)의 오른쪽 브라우저 칸에 탭으로 열리게 한다
* 구현 명세:
    - 판정 `ORCA_WORKTREE_ID` 존재 + `orca`·`python3` 있음 + `FPM_OPEN_NO_ORCA≠1` (`TERM_PROGRAM` 은 tmux 가 덮어써 판정에 안 씀)
    - 같은 URL 탭 → `tab switch --page` · 브라우저 탭 있음 → `tab create --url` · 없음 → `tab create --url --split right` · 실패는 종전 경로 폴백(fail-open)
    - `/live-route`(Issue532) 판정 뒤·`-a none` 종료 뒤에 둬서 기존 규칙을 그대로 따른다
    - 검증: `scripts/test_browser_open_orca_issue758.sh` red 5 → 14/14 · 실 Orca E2E(첫 호출 칸 신설, 재호출 같은 탭 재사용 — 탭 1개 유지) · `.fpm-integrity.json` 재생성 --check OK · playlist #184

## Issue760: howTo 결과 폴더 이관 — _howTo/ → _doc_base/howto/ 한 커밋(폴더 이동·공개 정책 _howTo 제거·INSTALL 링크 14건·옛 참조 정합) (prj6 howTo 통일 Q1·Q11) (등록: 2026-11-15, 출처: prj7#Issue133 Q1·Q11 — 사용자 결정 2026-11-15(prj6 세션), prj1#Issue759 후속) ✅
* 목적: 전 prj howTo 결과 폴더를 `_doc_base/howto/{이름}/` 로 통일하는 결정(prj7#Issue133 Q1)에 따라 prj1 `_howTo/`(fpm-install-mac·win 2건)를 옮기고, 공개 미러에서 설치 이미지가 깨지지 않게 정책·설치 문서를 **한 커밋**으로 맞춘다
* 구현 명세:
    - 이동: `python3 ~/.claude/skills/howto/scripts/migrate-howto.py`(prj3 <commit>) — 사본 `/tmp/howto-backup-1-<commit>/`(156파일·100908KB·diff -r 동일) 확보 뒤 `--apply` · 구조 변환 `img/NN_x-annot.png` → `out/v1_{날짜}/NN_x-annot_v1.png`, `_work/{steps,readme}.yml` → `design/`
    - 정책: `mirror_dir_allow` `_howTo` 제거 · `mirror_path_allow` 주석 갱신 · `scripts/test_mirror_path_allow_issue759.sh` E절 단언을 «이관 후 상태» 로 교체
    - 문서: `INSTALL_mac_ko.md`·`INSTALL_win_ko.md` 링크 14곳을 새 경로(`_doc_base/howto/…/out/v1_…/…_v1.png`·`README.md`)로
    - 검증: 테스트 3종(mirror_path_allow·publish_gates·policy_crlf) · 실 정책 dry-run 미러에서 `_doc_base/howto/` 만 열림·설치 문서 링크 14곳 해석
    - 범위 밖: push·공개 미러 게시·배포 · 빈 `_howTo/` 루트 삭제(rm 금지 — 보고만)

## Issue759: 공개 정책 하위 경로 허용(mirror_path_allow) — _doc_base/howto 만 공개 미러에 여는 가산 변경 (prj6 howTo 통일 Q11) (등록: 2026-11-15, 출처: prj6 세션 사용자 결정 2026-11-15 (cg-howto-unify_plan Q11)) ✅
* 목적: 전 prj 의 howTo 결과 폴더가 `_doc_base/howto/{이름}/` 로 통일되는 결정(prj6, 2026-11-15 Q1)에 맞춰, 공개 미러가 `_doc_base/` 전체는 계속 닫고 `_doc_base/howto/` 하나만 열 수 있게 한다 — prj1 `_howTo/` 이관(별도 커밋) 전에 «정책·도구» 를 가산으로 먼저 깐다
* 구현 명세:
    - 정책 신규 선택 키 `mirror_path_allow[]`(슬래시 구분 상대 경로) — 실 정책에 `_doc_base/howto` 1건
    - `fpm-policy-lib.sh` `_path_allow_filters`: 허용 경로의 조상을 anchored `--include`(`/_doc_base/` `/_doc_base/howto/`)로 열고 조상의 나머지 직계 자식을 anchored `--exclude`(`/_doc_base/*`)로 닫아 EXCLUDES **맨 앞**에 붙인다(rsync 첫 일치 우선). 허용 경로 안쪽은 일반 exclude 가 그대로 적용. 선행 `/`·`..`·글롭·빈 항목은 fail-loud
    - `fpm-dir-gate.sh`: 허용 경로의 최상위 디렉토리는 «부분 허용» — 허용 경로(와 조상) 밖 항목(파일 포함)이 섞이면 차단(exclude 가 깨져도 내부 분석자료가 새지 않는 2중 방어). `mirror_path_allow` 가 없으면 종전 동작
    - 설계 SSOT `_doc_arch/publishable-policy.md` 스키마·게이트 표·이력 갱신
    - 검증: `scripts/test_mirror_path_allow_issue759.sh` red 6 → 29/29(fixture 정책 + 실 정책 · yq 경로·python3 fallback 둘 다) · 기존 `test_publish_gates.sh` 18/18·`test_policy_crlf_issue692.sh` 14/14 무회귀 · 실 정책 dry-run(작업 복사본에 `_doc_base` 실물 + 가짜 howto 주입): `_doc_base` 파일 14 → 미러 3(howto 만), dir-gate rc=0, 분석자료 혼입 시 rc=1 · playlist #185
    - 범위 밖(별도 커밋 — 이관 커밋에 묶는다): `_howTo/` → `_doc_base/howto/` 이동 · 정책 `mirror_dir_allow` `_howTo` 제거 · INSTALL_mac_ko·INSTALL_win_ko 링크 14건 갱신 · 공개 미러 push 는 하지 않는다

## Issue756: 상시 룰 개명 동기 — opus-4-8-execution-rules → execution-rules (prj3#Issue1354) (등록: 2026-11-14, 출처: prj3#Issue1354 (prj3 rename 커밋 <commit>, 사용자 승인 «prj1 까지»)) ✅
* 목적: prj3 가 상시 룰 파일명에서 모델 버전을 뺐으므로(`rules/opus-4-8-execution-rules.md` → `rules/execution-rules.md`) prj1 의 배포 매니페스트·평면 사본·fpm-core 번들·살아 있는 문서 참조를 새 이름으로 맞춘다
* depends: prj3#Issue1354

## Issue755: fbot-bootstrap 재설치 후 머신 총괄 핀봇 0명 — 머신 매핑 기반 멱등 등재 (해결: 2026-11-14, commit: <commit>) ✅
* 목적: 2026-11-14 실측 — host·host 은 재설치 때마다 `~/.claude/data/aoa/registry.db` 가 빈 스키마로 다시 생겨 `bot` 0행(총괄 없음). `sh/fbot-bootstrap.sh` 는 스키마·정책만 만들고 총괄을 등재하지 않으며, 머신→개체명 대응은 문서 표(prj3 `fbot-arch/01-terms-org.md`)에만 있어 기계가 읽을 곳이 없다. 총괄 조회(`resolve_bot_id`)는 0건 fail-loud
* 구현 명세:
    - `sh/fbot-bootstrap.sh` 5단계 «총괄 개체 seed»: 매핑 `${FBOT_MACHINES_FILE:-~/.config/fpm/fbot-machines.txt}` 의 `<host> <bot_id> <호칭>` 행(호스트 = `FBOT_MACHINE` 또는 `hostname -s`, fbot-outbox `this_machine()` 과 같은 판정)
    - 원장에 상비 총괄(role=chief·parent NULL) 0명 + 매핑 있음 → `fbot-state.py register --role chief --state checkout` · 같은 id 이미 있음 → no-op · 다른 id 가 있음 → 경고만(갈림, 무변경) · 매핑 없음 → 경고(설치는 rc 0 유지)
    - 검증: `scripts/test_bootstrap_chief_seed_issue755.sh`(TDD red 먼저) + 기존 `test_bootstrap_policy_shadow_issue576.sh` 회귀 · `tdd/playlist.md` 등재

## Issue754: hub /mq 묶음 보기 — 묶음 안 항목 행 들여쓰기 (등록: 2026-11-14, 출처: 사용자 지시 2026-11-14 (캡처: 리마인드·예약·대기·오래됨 행이 머리와 같은 열)) ✅
* 목적: /mq «할 일 묶음» 보기에서 박스 그루핑은 됐지만 항목 행 체크박스(좌측 .7rem)가 묶음 머리 ▾ 와 같은 열이라 머리·항목 위계가 안 읽힌다 — 항목 행을 한 단계 들여쓴다
* 구현 명세:
    - 검증: `node plugins/fpm-core/services/hub/test_mq_group_indent_issue754.js` — 2026.11.14 red(3/3 실패: margin 부재) → 3/3 · 재생목록 181 `mq-group-indent` · 회귀 702(49/49)·703(19/19) 통과
    - 실측: hub 재기동(launchd kickstart, PID 1028→46159, healthz·/mq·/hub 200) 후 ego-browser — 머리 체크박스 x 53.8px · 행 체크박스 x 74.6px

## Issue753: Projects.csv 프로젝트 운영 속성 장부 신설 — 선언 속성 9종·정렬 포매터·선언↔실태 대조 + 프로젝트 추가·삭제·속성 변경 전 경로 배선 (등록: 2026-11-12, 출처: 사용자 지시 2026-11-12 (세션 <commit> 속성 설계 논의)) ✅
* 목적: 프로젝트별 운영 속성을 `Projects.md` 각주 산문에서 꺼내 기계가 읽는 장부 `Projects.csv`(폭 정렬·텍스트로도 읽힘)로 모으고, **프로젝트 추가·삭제·운영 중 속성 변경** 세 경로가 전부 이 장부를 거치게 한다
* 구현 명세:
    - **장부** — 루트 `Projects.csv`. 컬럼 `id, name, kind, life, request, tdd, index, remote, release, license, parent`. 값은 **ASCII enum 만**(한글·이모지는 2칸 폭이라 정렬이 깨진다) · 미정은 `?` · 해당 없음은 `-`. `name` 은 읽기용 사본이며 정본은 `Projects.md`
    - **스키마** — `data/projects-attr-schema.yml`: 컬럼별 enum·기본값·`kind` 별 기본값(ex) `content` → `tdd=na`)·파생 대조 규칙. enum 을 코드에 박지 않는다(prj6 기준 문서가 이 파일을 가리킨다)
    - **도구 `sh/projects-attr`**(단일 진입점, `$FPM_BASE` 기반) — `get <id> [col]` · `set <id> <col>=<val>…`(스키마 검증·잠금·재정렬) · `add <id>`(kind 기본값으로 행 생성) · `rm <id>` · `list --where col=val`(fanout·`/git-status` 필터용) · `fmt`(폭 재정렬, 멱등) · `check`. 파서는 셀 양끝 trim. 직접 편집해도 `fmt`+`check` 로 수렴
    - **선언↔실태 대조 `check`**(`doc-base-check.sh` 방식, 읽기 전용) — `request=Y`↔`Request.md` 유무 · `tdd=have|new`↔`tdd/` · `index=graphify`↔`graphify-out/` · `remote=-`↔`git remote` · `parent`↔경로 포함 관계·id 접미 · `Projects.md` 행 집합과 id·name 일치(고아 행·누락 행). `?` 잔존은 WARN
    - **3경로 배선** — ① 추가: `fpm-pm-new`(pm 스킬)가 스캐폴드 뒤 `projects-attr add`, `request=Y` 일 때만 `Request.md` 생성 ② 삭제: `pm-del` 이 `rm` 또는 `life=archive`(판정은 prj6#Issue50) ③ 변경: `pm-update` 와 번호 교환·rename 절차(Issue303·528 선례)가 `set`/id 갱신. `fpm-projects-sync` 끝에 `check` 를 [4/4] 로 추가 → **확정**(2026-11-12): 삭제는 3모드 모두 `rm`(prj6 §3 폐기 — 명부에 남길 땐 `pm-del` 없이 `set life=archived --approved`) · rename 은 `fmt`(name 사본 갱신) · 번호 변경·교환은 신설 `mv <old> <new>`(parent 참조 동반) · sync 는 `[attr]` 단계(rc 무영향). 절차 정본 pm 스킬 «운영 속성 장부 배선»
    - **이관** — `Projects.md` 의 `tdd`·`license` 컬럼과 각주 3종(llm wiki 2줄·포함 관계 블록)을 csv 로 옮기고 원문 삭제. 착수 전 소비처 전수 조사(`Projects.md` 를 읽는 SCAR·스크립트 22개 중 해당 컬럼 파싱처)·`Projects_map` 생성기 영향 확인
    - **공개 정책** — `data/publishable-policy.yml` 에 `Projects.csv` 를 `Projects.md` 와 같은 비공개 분류로 등재, 공개 미러(prj3a)에는 예제 csv 만. `sh/projects-attr`·스키마는 공개 대상
    - **설계 문서** — `_doc_arch/projects-attr.md` 신규(채택 기준·제외 목록·컬럼 추가 절차), `CLAUDE.md` «프로젝트 추가/변경» 절에 1줄
    - **짝 문서 포인터**(2026-11-12 사용자 지적) — `tdd`·`license` 를 빼면 `Projects.md` 독자가 속성을 어디서 찾을지 잃는다. ① `Projects.md` «# Info» 와 «📋 프로젝트» 표 바로 위에 «운영 속성 정본 = [Projects.csv](Projects.csv)» 1줄(역으로 csv 는 이름·경로 정본이 `Projects.md` 임을 스키마 주석에) ② 공개 템플릿 `Projects_org.md` 에도 같은 1줄 — 가리키는 대상은 예제 `Projects_org.csv` ③ 설치 짝 등재: `data/install_manifest.sh` `FPM_ORG_FILES` 와 `data/scar-manifest.yml` `org_files` 에 `Projects.csv:Projects_org.csv` 추가(부재 시 복사 — `Projects.md` 와 같은 패턴) ④ 포인터는 csv 를 실제로 만드는 커밋에 같이 넣는다(먼저 넣으면 죽은 링크) → **③ 변경**(2026-11-12 구현 중): 예제 복사는 설치본에서 예제 id 가 전부 고아 행 FAIL 이 되므로 버리고, `projects-attr init`(첫 `add`·sync 첫 실행 포함)이 사용자 `Projects.md` 에서 장부를 파생한다. `Projects_org.csv` 는 형식 예시 문서로만 공개, manifest 무변경 — 근거 `_doc_arch/projects-attr.md` «공개·설치본»
    - 검증(TDD red 먼저): `fmt` 멱등 · `set` 이 enum 밖 값 거부 · `add`→`rm` 왕복 · `check` 가 위 실측 불일치 4건을 실제로 검출 · `fpm-pm-new` 로 만든 샌드박스 프로젝트에 행이 생기고 `pm-del` 로 사라짐 · 이관 뒤 `fpm-projects-sync` 3단계 산출물 무변화

## Issue749: hub fbot-map 결정 카드·받은 일 표시 보정 — 결정 카드 title 우선·접기·상한, 레거시 anchor 버튼 «종결만» 라벨, «받은 일» 최근 창 + «인박스» 와 같은 술어 (prj3#Issue1341·1342 의 prj1 몫) (등록: 2026-11-11, 출처: prj3 세션(나래) — hub_htm_20261111_010026_a_fbot-map-retention.htm 원인 3겹 진단, prj3#Issue1341·1342) ✅
* 목적: hub /fbot-map 의 나래 «사람 결정대기»·«받은 일» 카드가 길고 줄줄이 늘어서 «링크만 나와 거기 가서 해결» 하게 만드는 표시 문제를 고친다. 데이터 쪽 원인(레거시 anchor·accepted 적체)은 prj3#Issue1341·1342 가 고치고, 이 이슈는 hub 화면 몫만 맡는다
* depends: prj3#Issue1341, prj3#Issue1342
* 구현 명세:
    - 결정 카드: `title` 이 있으면 제목 우선 표시, 본문은 접기(기본 접힘)·표시 상한(ex. 200자 + «더보기»). title 이 없으면 message 첫 줄을 제목으로
    - 레거시 anchor(Req 아님) 항목의 버튼 라벨을 «종결만» 임을 분명히(결정 버튼과 혼동 금지) — 결정 Req 소급(Issue1341) 뒤에는 자동으로 결정 버튼이 뜨는지 확인
    - «받은 일» 요청 목록에 최근 창(ex. 14일) 추가, «인박스» 와 같은 술어를 쓰도록 판정을 한 곳으로 모은다(prj3 판정 JSON 이 있으면 재구현 금지 — Issue738 원칙)
    - 검증: 픽스처 `queue/`·요청 원장 사본만(실데이터 무접촉) · `tdd/playlist.md` 행 추가 · 화면 캡처 전후 비교
    - 번들: fpm-core 번들 재동기는 정례 재동기 이슈로(prj3 단계 종결마다)
    - 선행: prj3#Issue1341·1342 가 결정 Req 소급·accepted→done 연동을 마친 뒤 실데이터로 화면 확인(픽스처 단계는 선행 없이 착수 가능)

## Issue746: 릴리스 게이트 잔여 FAIL 2건 — issue-tx.py:608 sanitize 누락(`~/_git/___pm/projects`) · 미러 dir-gate 미등록 `_howTo/` (등록: 2026-11-10, 출처: Issue745 종결 시 playlist --changed 잔여 (깨끗한 HEAD 에서도 재현)) ✅
* 목적: Issue745 재동기 뒤 `tdd/run-playlist.sh --changed` 에 남은 FAIL 2건(#6 `release-gate`·#33 `mirror-ledger-tools`)을 푼다. 둘 다 번들 표류와 무관하고 **커밋 전 깨끗한 HEAD worktree 에서도 재현**되는 별개 원인이다

## Issue738: hub fbot-map·/mq 를 mq 이벤트 수명에 맞춤 — 결정 집계 공통 판정(due 만) · 대기 사유(anchor·wait_on) 표시 · [컨펌] 결정 버튼 → decide helper (등록: 2026-11-07, 출처: prj1 세션 <commit> mq 적체 진단(v1)·이벤트 설계(v2) + 사용자 결정 2026-11-07 «1a 2a 3a 4a,b · 각각 프로젝트에 nPTiR») ✅
* 목적: prj3#Issue1322 가 mq 항목에 anchor·wait_on 을 넣고 «사람 결정 대기» 판정을 하나로 모은다. hub 는 그 판정을 소비하는 화면이라 함께 맞춘다 — fbot-map 결정 수가 waiting 까지 세고(나래 17), /mq `[컨펌]` 의 [진행] 이 결정으로 기록되지 않는 문제
* depends: prj3#Issue1322
* 구현 명세:
    - 부모: fpm-core 번들 재동기는 정례 재동기 이슈로(prj3 단계 종결마다)
    - 검증: 픽스처 `queue/` 만(실큐 무접촉) · `tdd/playlist.md` 재생목록 행 · 화면 캡처

## Issue738_1: /fbot-map 결정 집계를 prj3 판정 JSON 으로 교체(due 만 «결정», waiting 은 «대기») · /mq 카드에 anchor·wait_on·자동 정리 이력 표시 (해결: 2026-11-08, commit: <commit>) ✅
* 목적: 사람 차례인 결정만 «결정 N» 으로 세고, 무엇을 기다리는지·왜 자동으로 닫혔는지 화면에서 보이게 한다
* depends: prj3#Issue1322_2
* 구현 명세:
    - red: 픽스처 `queue/`(due `[컨펌]` 2 · `waiting:event` 1 · `waiting:time` 1 · 다른 봇 1) → `/fbot-map` 결정 2 · 대기 2 — `plugins/fpm-core/services/hub/test_fbot_decisions_issue570.py` 확장
    - `server.py` `_fbot_mq_decision_owner`·board payload → prj3 판정 JSON 소비 · `/mq` 카드에 anchor 링크·`wait_on`·`auto:source-closed` 이력

## Issue738_2: /mq [컨펌] 의 [진행] 을 결정 버튼(승인·거부·선택지)으로 — decide helper 호출 · 결정 기록 뒤에만 launch (해결: 2026-11-08, commit: <commit>) ✅
* 목적: hub 에서 누른 결정이 Req ✅ · fbotreq 회신 · mq close 로 한 번에 이어지게 한다 — [진행] 을 결정으로 착각해 몸체가 다시 묻는 낭비를 없앤다
* depends: prj3#Issue1322_3
* 구현 명세:
    - red: `[컨펌]` 카드에 [진행] 없음 · 결정 버튼 클릭 → `decide` 스텁 호출 인자(anchor·result) 단언 + 실제 helper(격리 큐)로 «승인 후 실행 성공·거부 후 무실행» — `launch` 는 종결 항목을 거부하므로 순서 검증 필수
    - 구현 후 화면 확인(ego-browser 캡처)

## Issue738_3: 결정 묶음 폼 계약 — ..ask 폼 경로로 due 결정 묶음 폼을 만드는 입력·회수·decide 연결 확정 (선행 없음) (해결: 2026-11-08, commit: <commit>) ✅
* 목적: prj3#Issue1322_5(`human.awake` → 깨어날 때 묶음 폼 1회)가 쓸 폼 계약을 먼저 정한다 — 폼은 hub 몫이라 여기서 확정하고 prj3 가 이것을 depends 로 건다
* 구현 명세:
    - 계약: 입력(due 결정 목록 JSON — anchor·title·ask·선택지) · 회수 경로(`/answer`) · 결정 1건마다 `decide` 호출
    - `..ask` 폼 생성기가 여러 결정을 한 폼에 담을 수 있는지 확인, 필요 시 보강 · 10분 폴링 만료 뒤 회수(지난 v1 폼이 만료로 끝난 사례)도 계약에 포함

## Issue738_4: 결정 묶음 폼 렌더러 — POST /mq-decision-form + (선택) /answer?sid=aoa-mq 즉시 consume (등록: 2026-11-08, 출처: Issue738_3 계약 «다중 결정 판정» 보강 B1·B3) (해결: 2026-11-08, commit: <commit>) ✅
* 목적: prj3#Issue1322_5 의 `human.awake` 구독자가 JSON 만 보내면 hub 가 `..ask` 폼 경로(카드·템플릿 JS·`/answer`·ask-pending)로 결정 묶음 폼을 만든다 — 현행 생성기 `fpm-ask-intercept.sh` 는 Claude 손 렌더·질문 4개 상한·세션 10분 폴링 회수라 headless 생산자가 쓸 수 없다
* 구현 명세:
    - red: 계약 «검증 계약» B1 2행 — 픽스처 `queue/`(`AOA_MQ_DIR`)·`?dry=1`·`ask.ASK_PENDING` 임시 경로, 실큐 무접촉 · `tdd/playlist.md` 행
    - `mq.py` 렌더 함수 + `server.py` 라우트(localhost only) · 템플릿 JS 는 정본 → 번들 사본 순 해석
    - (선택 B3) `ask.py` `handle_answer` 가 `sid == aoa-mq` 일 때 `AskHooks` 경유로 `--consume-only` — 하면 계약 문서 🚧 B3 해소
    - `sid == aoa-mq` 일 때 `/answer` 의 `claude-htm-ask-*` answered 표시를 건너뛰는 가드(계약 «회수 경로» 부수효과) · 큐 소유 cwd 공통 해석 규칙(prj3 와 합의)
    - 종결 시 계약 문서 🚧 [TODO] «엔드포인트» 제거
    - TDD(종결): 해당 항목 · local(host) — red `AttributeError: mq.queue_owner_cwd` → green `test_mq_decision_form_issue738_4.py` 전건 통과(playlist 175 `mq-decision-form`). 회귀: ask 452·701·673 / mq 703·700 전건 · `hub-patch-check` 위반 0 · 매니페스트 `--check` 일치. `run-playlist.sh --changed` pass 84 · fail 2 — `deploy-chain-integrity`(번들 표류 30건, prj3 HEAD 선행 기존 상태·`services/hub` 파일 없음 → Issue739 몫) · `hub-extract-tools`(내 테스트의 `server.X =` 패치가 원인이던 위반 1건 → `mq.AOA_MQ_TICK` 스텁으로 고쳐 0)

## Issue742: cdf 첫 실행은 예제 Projects.md 를 동기화하지 않는다 — stamp 부재 시 projects/0 대비 판정 (등록: 2026-11-08, 출처: 사용자 결정(2026-11-08, Issue737 후속 '1. ok')) ✅
* 목적: 설치 직후 첫 `cdf` 목록에 예제 `Projects.md` 항목(`11 ~/_git/myproj-web` 등)이 끼지 않게 한다 — 신규 사용자에게 0·1 만 보인다
* 구현 명세: `sh/fpm_function.sh` `_pm_manager` lazy sync · INSTALL_mac_ko·INSTALL_win_ko 의 첫 `cdf` 문구(win 05 스크린샷은 0.8.3 실측이라 유지하고 버전 차이를 명시)

## Issue740: cdf lazy sync 첫 실행 판정이 셸마다 갈림 — zsh 는 stamp 없을 때 -nt 가 거짓이라 동기화가 영영 안 돈다 (등록: 2026-11-08, 출처: Issue737 설치 안내 촬영 실측 2026-11-08 (host zsh vs jpc1 Git Bash)) ✅
* 목적: 새로 설치한 뒤 첫 `cdf` 가 macOS(zsh)와 Linux·Windows(bash)에서 같은 목록을 내게 한다 — 판정을 한 지점으로 통일
* 구현 명세:
    - 판정을 `[[ ! -e "$_stamp" || "$_ssot" -nt "$_stamp" ]]` 처럼 셸 무관하게 쓴다(또는 «첫 실행은 동기화 안 함» 으로 정하고 bash 쪽을 맞춘다 — 위 «함께 정할 것» 결정 뒤)
    - 검증: tdd 케이스 — stamp 없는 상태에서 zsh·bash 각각 `_pm_manager list` 뒤 `projects/` 결과가 같다(red 먼저)
    - 설치 안내([INSTALL_mac_ko.md](INSTALL_mac_ko.md)·[INSTALL_win_ko.md](INSTALL_win_ko.md))의 `cdf` 기대 출력 문구를 함께 고친다

## Issue736: hub 라이브 뷰 채팅 텍스트의 상대 링크가 /s/{h}/{sid}/<경로> 로 풀려 401 invalid token — 세션 cwd 기준 링크 정규화 + 세션 라우트 모르는 하위 경로 404 (등록: 2026-11-07, 출처: 사용자 실측 2026-11-07 (prj6 oracle 세션 라이브 뷰의 `Request.md` 링크 클릭)) ✅
* 목적: 라이브 뷰(`/s/{h}/{sid}/live`)에서 세션 응답의 워크스페이스 상대 링크(ex) `[Request.md](Request.md)`)를 누르면 md-doc 과 같은 대상(`/open-local`)으로 열리게 하고, 세션 라우트의 모르는 하위 경로가 «토큰 오류» 로 위장되지 않게 한다
* 구현 명세:
    - TDD red 먼저: `test_live_links_issue736.py` — ① `localHref` 가 `opts.base`(디렉토리)로 상대 링크를 정규화 ② 라이브 셸 cfg 에 `base`(프로젝트 cwd)·`home` ③ LIVE_JS 텍스트 블록이 `hubRenderMd` 에 base·home 을 넘김 ④ `/s/{h}/{sid}/<모르는 하위 경로>` → 토큰 유무 무관 404 · 알려진 `/data` 의 잘못된 토큰은 401 유지
    - 수정: `localHref` 에 `opts.base` — `docAbs` 가 없을 때만 기준 디렉토리로 쓴다(판정 단일 지점 유지, base 도 없으면 종전대로 원형 유지) · `render_live_shell` cfg 에 `base`·`home` · `applyBlock` 텍스트 블록이 cfg 를 넘김 · `_handle_session_get` 하위 경로 화이트리스트(``·`data`·`mail`·`live`) 밖은 404 `unknown session subpath`
    - 기준 = 세션 프로젝트 cwd — VSCode 채팅 링크 규약이 «워크스페이스 루트 상대» 라서. 라이브 블록엔 서버의 `mdOpen` 판정 목록이 없으므로 `.md` 도 `/open-local`(VSCode 에서 열기 — VSCode 채팅과 같은 동작)로 간다. 이미지(`rewriteImgs`)는 범위 밖
    - 검증: 신규 테스트 green · `test_md_links_issue721.js`·`test_single_window_issue532.py`·`test_session_ended_transcript_issue737.py` 무회귀 · `bash tdd/run-playlist.sh --changed` · hub 재기동 후 원 신고 URL 이 404, 라이브 뷰의 `Request.md` 링크 href 가 `/open-local?path=…___oracle/Request.md`

## Issue735: hub md 셸 mermaid 밝은 배경 테마 neutral → default — 색 미지정 다이어그램(pie 등) 흑백 렌더 해소 + fpm-hub.md 번들 재동기 (등록: 2026-11-07, 출처: prj3#Issue1314 · 사용자 지시 2026-11-07 «prj1에도 등록하고 나래로 해결까지» (prj3 세션 <commit>, C 등급 접수)) ✅
* 목적: hub md-doc·htm 의 색 미지정 mermaid 다이어그램(pie 등)이 흑백으로 렌더되는 원인을 제거한다 — 밝은 배경 테마를 `neutral`(mermaid 공식 정의상 인쇄용 흑백) 대신 `default` 로
* depends: prj3#Issue1314
* 구현 명세:
    - TDD red 먼저: md 셸 `MERMAID_JS` 의 밝은 배경 테마가 `'default'` 이고 `'neutral'` 이 없음을 단언하는 테스트 → red 확인 후 수정
    - 수정: `md_shell.py:381` `'neutral'` → `'default'` (어두운 배경 `dark` 판정 Issue245 는 유지) · `html_text.py:126` 주석의 `neutral(밝음)` 문구 정합
    - 번들 재동기: prj3 HEAD(`<commit>` 이후) 대비 `plugins/fpm-core/commands/fpm-hub.md` 표류를 `fpm-bundle-sync.sh` 로 반영 — 사본 직접 편집 금지. bundle-in-sync green
    - 검증: hub 서버 재기동 후 md-doc 에 테마 미지정 pie·flowchart 를 렌더해 컬러 확인(스크린샷) · 기존 mermaid 관련 재생목록 무회귀
    - 종결 시 prj3#Issue1314 에 완료 hash 통지(그쪽 종결 트리거)

## Issue732: 0.8.4 이벤트 기반·발행·채널·구독·회의 체계 TDD 누락 점검·반영 + 3 OS 시나리오 갱신 + 종합 리포트 (해결: 2026-11-07, commit: <commit>, <commit>, <commit>, <commit>, <commit>) ✅
* 목적: 0.8.4 라인에 들어온 이벤트 발행·구독 층(prj3#Issue1287 4등급 채널·1292 보류 재개 토픽·1293 잡·루틴 결과 발행·1297·1299)·회의 원장(prj3#Issue1290·1298)과 prj1 화면(Issue704·725·726·728·729)이 **출고 후보·소비자 머신·재생목록**에서 TDD 로 지켜지는지 점검하고, 빠진 곳을 red 먼저로 메운 뒤 3 OS 시나리오와 종합 리포트를 남긴다
* 구현 명세:
    - ① `bash scripts/fpm-bundle-sync.sh` → 커밋 → `--check` rc 0 · `sh/gen-integrity-manifest.sh --check --bundle plugins/fpm-core` OK · `run-tdd.sh --only deploy` FAIL 0
    - ② red 먼저 — `test_topics_ui_issue726.py` 에 «홈 엔진 없음 + 동거본 있음 → 동거본» · «엔진 호출 env 에 hub `MQ_DIR` 가 `AOA_MQ_DIR` 로 실림» 단언 → `engine_path()` 후보 순서 env → `$CLAUDE_DIR`(정본) → repo 동거본, `_cli` 가 `AOA_MQ_DIR` 미설정 시 hub 큐 폴더를 넘김
    - ③ red 먼저 — 새 `scripts/test_issue_trigger_tokens_issue732.sh`: 이 repo `Issue.md` 의 토큰이 평가기 오류 0 · 망가진 토큰 픽스처는 rc 1 · 평가기 부재는 fail-loud → 재생목록 행 등재
    - ④ `cases/scenario.yml` scn-* 래퍼 + `os-matrix.yml` 기능 행 → `run-tdd.sh --only scenario`·`os-matrix.py` 검증·`test_tdd_registry` 통과
    - 종합 리포트 `_doc_work/report/` 1편 — 기능 × TDD 행 × 출고 후보 × OS 매트릭스

## Issue731: hub 인페이지 질문 모달 — iframe 폼 상단 잘림 (해결: 2026-11-06, commit: <commit>) ✅
* 목적: 대시보드 인페이지 질문 모달(Issue673)에서 긴 질문 폼의 위쪽이 잘려 보이지 않는 문제 해결
* 구현 명세:
    - 덮어쓰기 선택자 특이도를 올려(`html body` 접두) 순서와 무관하게 이기도록 한다
    - 검증: `test_ask_inpage_modal_issue673.py` 에 회귀 단언 추가(red 먼저) + headless Chrome 으로 긴 질문 렌더 확인
    - 추가: 여러 줄 legend 가 fieldset 위 테두리에 걸쳐 글자를 가르던 것 — `ASK_MODAL_CSS` 에서 legend 를 float 로 상자 안 첫 줄로(a 문서 우하단 모달에도 적용)

## Issue726: 토픽 구독 화면 — hub 구독 편집·issue-map 구독 표시·Project Map 구독 오버레이 (prj3#Issue1287 S5) (해결: 2026-11-05, commit: <commit>) ✅
* 목적: prj3#Issue1287 의 토픽 발행·구독 층(엔진 `~/.claude/mcp/aoa-mq/aoa-topic.py`·등록부 `~/.claude/data/aoa/mq/topics.yml`)을 사람이 보고 고칠 수 있게 hub 화면을 붙인다 — 지금은 CLI 뿐이다
* depends: prj3#Issue1287
* 구현 명세: nPTiR — 착수 시 plan·task 작성
    - ① hub 구독 편집: `aoa-topic.py list --json`·`check --json` 표시, subscribe·unsubscribe 는 엔진 CLI 를 부른다(등록부 직접 쓰기 금지 — 검증이 엔진 한 곳)
    - ② issue-map 구독 표시: `* on-unlock:` 후행과 그 허가 여부(`subscribers --json` 의 grade·body «미승인»)를 엣지에 표시
    - ③ Project Map 오버레이: prj 간 구독(채널 prj ↔ 토픽 소유 prj)을 선으로
    - 검증: hub 회귀 test — 등록부 有·無·check 오류 3경우

## Issue729: hub fbot-map 에 회의(fbot_event type=meeting) 표시·필터 — v2 EVENT_TYPES 닫힌 목록에 meeting 부재 (prj3#Issue1290 후속) (해결: 2026-11-05, commit: <commit>) ✅
* 목적: prj3#Issue1290 으로 핀봇 간 협의(SendMessage)가 원장에 `fbot_event type=meeting` 으로 남게 됐다(지시는 배분, 회의는 이벤트). hub `/fbot-map` 이 그것을 «회의» 로 읽히게 보여 주고, 회의만 골라 볼 수 있게 한다
* 구현 명세:
    1. `EVENT_TYPES` 에 `meeting` 추가 · `LABELS_EXTRA.event_type` `"meeting": "회의"` · form 라벨(협의·보고·지시(미기록)) — 화면에 상수 두지 않음(R2)
    2. 활동 스트림·봇 카드 events 에서 회의 표시(상대 bot_id → 호칭 치환은 기존 `clean`) · 회의만 보기 필터(칩 1개)
    3. `isolation-resolved`·`isolation-conflict` 도 목록·라벨 등재
    4. 검증: 회의 이벤트가 든 픽스처로 `validate`·`validate_sub("bot")` == [] · 라벨 «회의» · 필터 on 시 회의만 — red→green
* depends: prj3#Issue1290

## Issue728: Issue707·708 trigger 를 기계 판정형으로 전환 — prj3#Issue1292 이후 mq 리마인드 대체 (해결: 2026-11-05, commit: <commit>) ✅
* 목적: ⏸️ 보류 Issue707·708 의 재개 조건(«Issue706 완료 그리고 2026-11-17 이후 + 표본 판정 가능»)은 지금 자유 문장이라 aoa-mq `pre` 리마인드 `<commit>-233158-001`(사람 ACK)만 재개 신호다. prj3#Issue1292 가 trigger 토큰 평가기·`issue.unhold-ready` 를 내면 그 형식으로 바꿔 기계가 재개 시점을 알리게 한다
* depends: prj3#Issue1292
* 구현 명세:
    - trigger 2줄 수정 + 평가기 dry-run 으로 707·708 이 «미충족(after)» 로 읽히는지 확인 · 완료: dry-run 출력 보고
    - 결과: 707·708 `* trigger:` 앞에 `[after=2026-11-17; done=Issue706]` — 표본 조건은 자유 문장으로 남김(사람 판정 · `metric=` 은 prj3#Issue1292 에서 예약만)
    - mq 리마인드 `<commit>-233158-001` dismissed(사유 기록) — 그 안의 재개 절차 ①②③ 은 707·708 블록 «재개 절차» 줄로 이관(정보 손실 없음)
    - dry-run: `issue-trigger.py eval --prj 1` → 2건 ⏳(✗ after=2026-11-17 · ✓ done=Issue706) · 실원장 `run --prj 1` 발행 0·상태 ok=false 기록 · `AOA_TOPIC_TODAY=2026.11.17 eval` → 2건 ✅. 11-17 07:03 잡이 act 1건씩 낸다
    * TDD(종결): 해당 없음 — Issue.md 필드·mq 항목만 바뀜(코드 변경 없음). 대신 실데이터 dry-run 판정 확인 · 기계 판정 동작 자체는 prj3#Issue1292 회귀(707·708 모의 시계 act 1건씩)

## Issue727: scripts/test_hub_extract_tools_issue696.sh 패치 지점 위반 1건(_default_editor) — HEAD 에서도 fail (hub-extract-tools 행) (해결: 2026-11-04, commit: <commit>) ✅
* 목적: `tdd/playlist.md` 139행 `hub-extract-tools`(`bash scripts/test_hub_extract_tools_issue696.sh`)가 «실제 hub 테스트의 패치 지점 위반 0» 단언에서 fail(위반 1건: `_default_editor` 재바인딩 패치가 `open_handlers` 의 읽기 `_editor_app_name` 에 닿지 않음). 원인 후보 = `test_md_doc.py`(Issue721) 등이 `_default_editor` 를 server 쪽에서 패치. 패치 대상을 소유 모듈로 옮기거나 도구 예외를 정당화해 행을 green 으로 되돌린다
* 구현 명세: 원인 = Issue722 가 `test_md_doc.py` 에서 `server._default_editor = lambda: "vscode"` 로 재바인딩 — 읽기는 server(`_handle_open_local`) 뿐 아니라 open_handlers(`_editor_app_name` 기본 인자)에도 있어 hub-patch-check 가 위반으로 봄(Issue699 U4 이동 뒤 구조). 해결(단언 약화 없음·도구 무변경): 재바인딩 대신 소유 모듈의 설정 경로 `open_handlers.EDITOR_SETTING_FILE` 를 부재 파일로 패치(→ 기본 vscode, 양쪽 읽기에 모두 닿음, Issue699 test F 와 같은 방식)하고 finally 에서 복원
    - TDD: red = `bash scripts/test_hub_extract_tools_issue696.sh` ok=25 fail=1(위반 1건) → green ok=26 fail=0. 회귀: `test_md_doc.py` 116/0 · `test_open_handlers_issue699.py` 74/0 · `test_session_button_issue542.py` 14/0 · `tdd/run-playlist.sh --changed` 6/0

## Issue725: hub 스케줄 탭에 Cloud 루틴(/schedule) 읽기 전용 구획 — 로컬 잡과 한 화면 (흡수 아님 · nPTiR) ✅ (등록: 2026-11-04, 출처: 사용자 지시 2026-11-04 «/schedule 결과까지 같이 보게 · nPTiR 로 구현 · 세션 <commit> 검토 후 진행» · 검토 문서 _doc_work/htm/hub_htm_20261104_003400_a_routine-vs-schedule.md)
* 목적: Claude Code Cloud 루틴(구 routines → «Cloud scheduled tasks», `/schedule`)을 hub 스케줄 탭에서 로컬 잡(prj3 `schedule.sh`)과 **함께 본다**. 지금 계정에 루틴이 있어도 hub 에 안 보여 스케줄이 두 벌로 갈려 있다. hub 스케줄 엔진을 루틴으로 **흡수하지 않는다** — 결정 근거는 아래
* 구현 명세: nPTiR — 착수 시 plan·task 를 쓴 뒤 구현(`_doc_work/plan/`·`_doc_work/task/`, 이 블록에 `* plan:`·`* task:` 기재)
    - 단계 0 (먼저 실측): hub(Python 서버)가 루틴 목록·최근 run 을 얻는 경로. 관리 API `/v1/code/triggers` 는 claude.ai OAuth 라 hub 가 직접 못 부를 수 있다 — 불가면 차선 «Claude 세션이 `RemoteTrigger list`·`list_runs` 스냅샷을 파일로 떠 두고 hub 는 렌더만»(스냅샷 시각 표시). 결과를 plan 에 기록
    - 단계 1: 스케줄 탭 «☁️ Cloud 루틴» 구획 — 이름·트리거(schedule/api/github)·enabled·다음 실행·최근 run 상태·claude.ai 세션 링크. 읽기 전용(생성·편집·발화 버튼 없음 — 정본은 claude.ai)
    - 실패는 숨기지 않는다 — 수집 실패·스냅샷 없음·낡음은 구획에 사유 표시(`_schedule_collect` 와 같은 원칙)
    - 검증: hub 회귀 test(스냅샷 有·無·손상 3경우) · 실계정 루틴 2건(m2slide-deck PR 재확인, 종료 상태)이 구획에 보임 · 기존 스케줄 탭 회귀 PASS
    - **구현 결과 (2026-11-04, commit <commit>)**
        - 단계 0 실측: hub(Python)는 `/v1/code/triggers` 직접 호출 불가(OAuth 가 Claude 프로세스 안에서만 붙음) → 스냅샷 방식 채택. 근거·응답 형태는 plan 기록
        - `hub_schedule.py` — `_cloud_routines_{path,normalize,ingest,collect}` + CLI `python3 services/hub/hub_schedule.py ingest [파일]`(RemoteTrigger list 원본 → `hub_data_dir()/cloud-routines.json`, 계정 uuid·프롬프트 전문 제외, 원자적 저장, 거부 시 기존 스냅샷 보존) · `server.py` GET `/cloud-routines` · `hub_page_mq.py` «☁️ Cloud 루틴» 구획(버튼·onclick 0, 스냅샷 시각 표시, 없음/손상/낡음 사유 배너). 꺼진 루틴의 잔여 `next_run_at` 은 숨김
        - 실계정 루틴은 지시서의 «2건» 이 아니라 10건(m2slide-deck PR #1~#10 재확인, 전부 run_once 종료·enabled=false) — 운영 `data/hub/cloud-routines.json` 에 ingest 완료(gitignore). 운영 hub 는 재시작 후 반영(재시작은 이 세션에서 하지 않음)
        - 정렬 3항 준수: `/fire`·`run` 호출 0 · mq 항목/알림 0 · `project_maps.py`·issue-map·schedule.sh 무접촉
        - 번들 `.fpm-integrity.json` 재생성(신규 테스트 파일 포함) 동반
    - TDD(종결): 해당 항목 · host(local) — red(`_cloud_routines_ingest` 부재 AttributeError → 화면 5항 FAIL) → green `test_cloud_routines_issue725.py` 43/43 · 재생목록 167행 등재 · `run-playlist.sh --changed` pass 77 / fail 2 · hub `test_*.py` 전건 rc0 · deploy 29/29
    - 기존 실패: `hub-extract-tools`(`scripts/test_hub_extract_tools_issue696.sh` — `_default_editor` 패치 지점 위반, test_md_doc.py/Issue721 계열) — HEAD 클린 worktree 에서도 동일 ok=25 fail=1 로 재현, 본 변경 무관. 추적 이슈 Issue727
    - 외부 엔진: 미사용(`outer-exempt` 기록 — 소규모 읽기전용 구획·판단 비중)

## Issue722: hub md-doc 로컬 링크를 소속 프로젝트 VSCode 창에서 열기 — 폴더·파일 클릭 시 새 창 방지 (해결: 2026-11-04, commit: <commit>, <commit>) ✅
* 목적: Issue721 이 로컬 링크를 `vscode://file<abs>` 로 바꾼 결과 폴더 링크는 VSCode 가 **항상 새 창**으로 연다(URL 로 «현재 창» 지정 불가). 링크 대상이 속한 등록 프로젝트 창을 먼저 보장·전면화한 뒤 그 창에서 파일을 연다(사용자 제안)

## Issue724: bundle-in-sync 케이스 미러 가드 누락 — 미러 clone 에서 상시 DRIFT (저작 트리 판별자 fpm-sync.sh 추가) (해결: 2026-11-04, commit: <commit>) ✅
* 목적: 미러(prj3a fpm)에서 deploy 재생목록 `bundle-in-sync` 가 구조적으로 상시 FAIL 한다 — 케이스가 «저작 트리» 를 `scripts/fpm-bundle-sync.sh` 존재(`-x`)로만 가르는데 미러에도 그 스크립트가 반출되기 때문. 판별자를 같은 파일 `hub-single-source`(Issue604)와 같은 `scripts/fpm-sync.sh` 로 통일해 미러에서 skip 한다
* 구현 명세:
    - 수정(`tdd/cases/deploy.yml` `bundle-in-sync.run` — `[ -x "$s" ]` 줄 바로 아래 1줄):
        ```
        [ -f "$REPO_DIR/scripts/fpm-sync.sh" ] || { echo "skip(저작 머신 전용 — 미러는 번들 동기 대상 아님)"; exit 0; }
        ```
    - TDD(red 먼저): `scripts/test_run_remote.sh` ⑭ 처럼 실 repo 의 케이스를 그대로 돌리는 회귀 1건 추가 — `scripts/fpm-sync.sh` 가 없는 임시 트리(`REPO_DIR`)에서 케이스 `run` 이 `skip*` 으로 시작하는가. 현재 코드에서 red(DRIFT 출력) → 수정 후 green
    - 시뮬레이션 증적(2026-11-04): 수정안 적용 시 미러 → `skip(...)`, prj1 → `DRIFT`(표류 해소 전) 유지
    - 검증: 위 회귀 green · `bash tdd/run-tdd.sh --only deploy` prj1 에서 회귀 없음 · forward 후 미러 `--only deploy` FAIL 0(prj3a#Issue6 종결 조건)
    - TDD(종결): 해당 항목 · local(host) — red `test_run_remote.sh` ⑮ 미러 → 'DRIFT'(34/1) → green 35/35. `--only deploy` PASS 28·FAIL 1(`bundle-in-sync` = prj1 번들 표류, Issue723 몫 — 의도된 잔존, 가드가 가리지 않음을 ⑮ 대조군이 증명) · `run-playlist.sh --changed` 38 pass·2 fail(행 5 `deploy-chain-integrity`·행 22→77 `market-integrity-post-sanitize` — 둘 다 `--only deploy` 를 부르므로 동일 원인, 기존 실패: bundle-in-sync (Issue723)). 외부 엔진: 기계적 소규모 수정이라 직접 수행
    - 구현: `tdd/cases/deploy.yml` bundle-in-sync.run 에 `scripts/fpm-sync.sh` 부재 시 skip 1줄 · `scripts/test_run_remote.sh` ⑮(미러 skip + 저작 트리 표류 DRIFT 대조군) 추가(재생목록 43행 소관). 미러 도달은 다음 forward

## Issue706: S1-c 공용 과제 v2 실측 — CC 네이티브·Orca·fpm 세 도구 구간1(A·B)·구간2(C1→C2) 각 3회, M1·M2·M3a·M3b·M6·M7·M8 (해결: 2026-11-04, commit: <commit>) ✅
* 목적: plan S1-c — 공용 과제 v2(Issue694 고정본)를 세 도구(CC 네이티브·Orca·fpm)로 **새로** 측정해 비교 지표 M1·M2·M3a·M6·M7 과 고유 능력 M3b·M8 실측값을 낸다(B6)
* depends: Issue697
* 구현 명세:
    - 회차별 기록 양식(단계 ①~⑥·오케스트레이션) 보고서 `_doc_work/report/2026.11.01_S1-c_v2-measure_report.md`
    - 완료: 세 칸 동일 조건 실측(미측정 칸은 사유 명시) + M3b·M8 fpm 실측

## Issue721: hub md-doc 로컬 파일 링크 오동작 — 상대 링크·file://·vscode://file/~ 미변환, 프로젝트 밖 상대 이미지 403 (해결: 2026-11-03, commit: <commit>, <commit>, <commit>) ✅
* 목적: md 에 적은 로컬 파일 링크가 VSCode 프리뷰에서는 열리는데 hub `/md-doc` 에서는 깨진다 — 같은 md 가 두 표면에서 갈리지 않게 hub 렌더 단계에서 로컬 링크를 정규화한다
* 구현 명세:
    - `RENDER_JS` 에 `rewriteLinks(frag, docAbs)` 추가 (`rewriteImgs` 와 같은 자리·같은 판정 규칙) — sanitize **전** 원문 href 기준으로 변환해야 D 가 살아난다(sanitize 뒤에는 이미 제거됨)
        - 상대 href(스킴·`/`·`//`·`#` 아님) → `docAbs` 디렉토리 기준 절대경로 → `.md` 이고 serve root 안이면 `/md-doc?path=<abs>`, 그 외 `vscode://file<abs>`
        - `file:///abs` → `vscode://file/abs` · `vscode://file/~/…`·`~/…` → 홈 확장 (홈 경로는 서버가 셸 cfg 로 주입 — JS 하드코딩 금지)
        - `ALLOWED_URI_REGEXP` 에 `file:` 은 **추가하지 않는다** — 브라우저가 http→file 이동을 막아 어차피 무반응
    - F: `/htm-res` rel 모드도 `abs` 모드와 같은 `$HOME` jail 로 판정하거나, 클라 `rewriteImgs` 가 프로젝트 밖 rel 을 `abs=` 로 넘긴다 — 둘 중 택1, 민감 경로 게이트(`path_is_sensitive`)는 유지
    - TDD: [test_md_doc.py](plugins/fpm-core/services/hub/test_md_doc.py) 에 A·C·D·F 4건 red 먼저 — 변환 결과 href/src 문자열 단언 + `javascript:` href 는 여전히 제거됨(회귀 가드)

## Issue673: hub 대시보드 인페이지 질문 모달 — ..ask 를 새 탭 대신 떠 있는 /hub 위 iframe 모달로 (fpm-intro-hybrid 영상 18~25초 연출의 실구현) (등록: 2026-10-31, 출처: 사용자 지시 2026-10-31 — 세션 <commit> 복잡도 검토(hub_htm_20261031_213041_a_ask-inpage-modal)) ✅
* 목적: `..ask` 질문이 새 탭을 열지 않고 **이미 떠 있는 `/hub` 대시보드 위**에 모달로 얹히고, 제출 → 응답 회수 → 세션 전달 → 활동 피드 반영까지 한 화면에서 끝나게 함 (`___cg/tdd/_mg/motion-direct/evidence/2026.10.28_fpm-intro-hybrid/fpm-intro-hybrid.mp4` 18~25초 개념 연출의 실구현)

## Issue717: 0.8.4 전체 재생목록 red 잔여 4건 — 번들 표류 28건·prj102·103 팀장 미배치·release-check 인페이지 모달/locales (Issue715 전체 실행 실측) (등록: 2026-11-02, 출처: Issue715 전체 재생목록 실행 2026-11-02 (HEAD worktree 150/9 → 메인 작업트리 재실행 잔여)) ✅
* 목적: Issue715 종결 검증으로 돈 전체 재생목록(159행)에서 이 변경과 무관한 red 가 남았다 — 출고 R1(`dev-playlist-green`) 전에 해소한다
* 구현 명세:
    - ① 재동기 후 `--check` 표류 0 · #5·#78·#137 green ② 102·103 팀장 배치(또는 샌드박스 prj 를 staffing 대상에서 제외하는 근거 결정) 후 #119 green ③ release-check 실패 스테이지 특정 → 원인 수정 후 #6 green
    - 끝에 전체 재생목록 1회 green(`bash tdd/run-playlist.sh`)

## Issue718: 전체 재생목록 부하 시 타임아웃 flaky 3행 — release-gate·fbot-map-sub-endpoints·fbot-map-ui2-screen (단독 green) (등록: 2026-11-03, 출처: Issue717 전체 재생목록 1회 실행 2026-11-03 (load average 47~49)) ✅
* 목적: 전체 재생목록 1회(163행 직렬 ~13분)에서 단독으론 green 인 3행이 부하 구간에 fail 한다 — 출고 R1(`dev-playlist-green`)이 «전체 1회 green» 을 요구하므로 타임아웃 여유 또는 부하 격리를 정한다
* 구현 명세:
    - 실패 재현: 부하(CPU 포화) 아래에서 3행 반복 실행해 타임아웃 지점 특정(어느 호출이 몇 초 걸리는지)
    - 조치 후보: 서버 응답 대기 타임아웃을 부하 여유 있게 상향 · 또는 재생목록 러너가 fail 행을 1회 재실행(flaky 판정 기록) — 선택은 구현 시 근거로
    - 종결 기준: 부하 하에서도 전체 재생목록 1회 green

## Issue692: S1-0·S2-b 배송 구현 — fpm-do(~/.bin 원본 복사)·issue-tx·issue-closer-g 번들·공개 미러 편입 + fpm-do Windows 지원 (P1~P8) (등록: 2026-11-01, 출처: Issue690 설계 · 사용자 결정 2026-11-01 Q1(~/.bin 유지·복사 배송)·Q2(Windows 지원)) ✅
* 목적: Issue690 설계를 사람 결정(Q1·Q2)대로 구현해 fpm-do·원장 도구를 fpm-core 번들과 공개 미러로 배송하고, fpm-do 를 3 OS(Windows 포함)에서 동작시킨다
* depends: Issue690
* 구현 명세:
    - 순서: P2(prj3 의뢰)·P1 병렬 → P3 번들 선언·동기(`bin` 키, 원본 dirty 가드) → P4 설치 경로(a)+(c) → P5 tdd 4케이스·빈 HOME 진입점 → P6 → P8 Windows → P7 공개 미러 sanitize
    - TDD: 각 단계 red 먼저(`scripts/test_*_issue692.sh`), `tdd/playlist.md` 등재
    - 검증: `fpm-bundle-sync.sh --check` rc=0 · 빈 HOME 스모크 · `run-remote` macOS·Linux·win-pc PASS · 공개 사본 개인 경로 grep 0건

## Issue705: S2-c 3 OS zero-base 실측 — 소비자 3대(host·host·jpc1) fPM 완전 제거·~/.claude 정리(로그인 보존) 후 0.8.4 후보 설치 → 첫 기능 → 세션 시작·질문·Stop, M4 기록 (해결: 2026-11-03, commit: <commit>, <commit>, <commit>, <commit>, <commit>) ✅
* 목적: plan S2-c — 비저작 계정 zero-base 설치를 3 OS 에서 실측한다. H4(기존 머신 새 사용자)를 사용자 지시(2026-11-01)로 대체 — **소비자 3대(laptop=host macOS · gpu-server=host Linux · win-pc=jpc1 Windows)의 기존 계정에서 fPM 을 완전히 제거하고 `~/.claude` 를 로그인 정보만 남기고 정리**한 뒤 진행
* depends: Issue692
* 구현 명세:
    - `scripts/os-test-payload.sh`·`os-test-ctl.sh` 에 후보 번들 설치 모드 + **세션 e2e 단계**(빈 프로젝트에서 `claude -p` 1회 — SessionStart·질문(AskUserQuestion 가로채기)·Stop hook 발화 판정) 추가, TDD(red 먼저)
    - 3 OS 각 1회 PASS · `FPMT stage=…`/`total … interventions=` 로 M4(명령·초·개입) 기록 · hook 스모크 23/23
    - 결과는 `_doc_work/report/` 보고서 + 벤치 문서 M4 칸

## Issue710: fpm-pm-new 1-4a 신규 prj 초기화에서 Request.md 자동 생성 제거 — 사용자 허락 시만 (prj3#Issue1261 명세 5) (해결: 2026-11-03, commit: <commit>) ✅
* 목적: 글로벌 장부 원칙이 «소스 수정은 Issue! 프로젝트 활용은 Request!» + «Request.md 가 없는 repo 에는 사용자 허락 없이 Request.md·Req 를 만들지 않는다» 로 바뀌었다(prj3#Issue1261 — issue-g·request-rules·input-interpretation·aoa-mq-handoff 개정 완료). 남은 자동 생성 지점은 fpm 번들 정본 `plugins/fpm-core/commands/fpm-pm-new.md` 1-4a «미존재 시만 생성» 하나다
* depends: prj3#Issue1261
* 구현 명세:
    1. `plugins/fpm-core/commands/fpm-pm-new.md` 1-4a — 기본 생성에서 빼고 «사용자가 허락할 때만(활용 창구로 쓸 prj)» 으로 개정. 스캐폴드 스크립트(`fpm-scaffold-fill.py` 등)에 Request.md 생성이 있으면 같이 제거
    2. 번들 동기로 `~/.claude/commands/fpm-pm-new.md` 반영
    3. 검증: general·web·mac 스캐폴드 스모크에서 Request.md 0건

## Issue714: 격리 hub(FPM_TMP_ROOT)가 htm-registry 를 번들 폴더 plugins/fpm-core/data/hub 에 기록 — 격리 누수 (해결: 2026-11-03, commit: <commit>) ✅
* 목적: `FPM_TMP_ROOT` 로 격리 기동한 hub 가 문서 등록부를 임시 루트가 아니라 실행 위치 기준 `data/hub/` 에 쓴다. 번들 경로(`plugins/fpm-core/services/hub/server.py`)로 띄우면 `plugins/fpm-core/data/hub/htm-registry.json` 이 생겨 작업트리를 오염시키고 번들에 섞일 수 있다
* 구현 명세:
    - `FPM_TMP_ROOT` 가 있으면 `DATA_HUB_DIR`(htm-registry 등 hub 상태 파일)도 그 아래로 — 판정은 `_tmp_root()` 와 같은 단일 지점
    - 검증: red — 격리 기동 후 md-doc 열람 시 `REPO_ROOT/data/hub` 무변화 테스트(`hub-state-isolation` 확장 또는 신규 행)

## Issue715: 핀봇 TDD 절차 prj별 회귀 명령 — prj1 재생목록 러너 --changed(영향 행만) + playlist.md regress_changed 선언 (등록: 2026-11-02, 출처: 사용자 지시 2026-11-01 «핀봇 TDD절차 업데이트 후 테스트 진행» · 폼 회수 Q1 «회귀 명령 prj별 해석» · v0.8.4 plan 열린 질문(prj1 에 tdd/run.sh --changed 없음)) ✅
* 목적: 핀봇 배분 지시서의 기본 완료 조항(prj3 `hooks/fbot-lead.py` `BRIEF_DEFAULT_CLAUSE`)이 모든 prj 에 `bash tdd/run.sh --changed` 를 강제하는데 prj1 에는 그 러너가 없다 — prj1 워커가 «영향 행 회귀» 를 지킬 수단을 만들고, 대상 repo 가 자기 회귀 명령을 선언하는 계약(prj별 해석)의 prj1 몫을 놓는다
* 구현 명세:
    - TDD: `scripts/test_playlist_changed_issue715.sh` — 임시 git repo fixture(행 3개: A 는 a.sh 를 부름·B 는 b.sh·C 는 c.sh)에서 ① 변경 없음 → 0행 ② a.sh 수정 → A 만 ③ playlist.md 에 새 행 추가 → 그 행만(+닿는 행) ④ 러너 변경 → 전건 ⑤ `--changed --list` 는 대상 행만 나열. red 먼저
    - 검증: 새 테스트 green · `bash tdd/run-playlist.sh --changed` 실작업트리 1회 · 재생목록 행 등록

## Issue703: hub /mq 일괄 처리 UI — 체크박스·«오래됨» 필터·일괄 확인/취소/연기 (해결: 2026-11-02, commit: <commit>) ✅
* 목적: 오래된 항목을 하나씩 눌러야만 비울 수 있다. 만료 정책(prj3#Issue1256)이 «오래됨» 을 분류하면 화면에서 한 번에 정리한다
* depends: prj3#Issue1256
* 구현 명세:
    - 행 체크박스 + 묶음 머리 «전체 선택» → 일괄 [확인]·[취소]·[연기 +7d]
    - 필터 칩 «오래됨»(prj3 `aoa_mq_expire_class` 결과) 1클릭
    - 일괄 요청은 항목별 inbox 1파일(`aoa-mq-ack:<id>:<action>`) — tick 계약 변경 0
    - `[컨펌]` 일괄 취소는 확인 대화상자 1회
    - 검증: 다건 선택 → inbox 파일 N개 생성·tick 소비 후 종결 테스트

## Issue713: md 문서 헤더 ✕ 닫기 버튼 무동작 — 인라인 onclick 이 nonce CSP 에 차단 (해결: 2026-11-02, commit: <commit>) ✅
* 목적: md 문서(`/md-doc`) 헤더의 ✕ 닫기 버튼이 눌러도 아무 일도 하지 않는다. 클릭이 탭 닫기(단독 탭) 또는 hub 쉘 탭 닫기(iframe, Issue216)로 이어지게 한다
* 구현 명세:
    - `render_header` 의 닫기 버튼에서 `onclick` 제거, `HEADER_JS`(nonce)가 `.close-btn` 클릭에 `window.close()` 를 붙인다 — CLOSE_SHIM 이 override 한 close 를 그대로 탄다
    - red: 542 테스트의 `window.close()` 예외 제거 + 닫기 바인딩 존재 검사 → 현행 FAIL 확인
    - 검증: hub 재생목록 회귀 · 운영 hub 재기동(PID·healthz) · ego-browser 로 단독 탭 ✕ → 닫힘 또는 `/hub` 착지

## Issue704: hub 잡 탭 구독 표시 — 🔕 구독 미선언 배지·subscribe 편집 (해결: 2026-11-02, commit: <commit>) ✅
* 목적: 잡 탭에서 그 잡의 결과·실패를 누가 받는지 보이지 않는다. prj3 `subscribe:` 선언을 화면에 드러내 «구독 미선언» 을 즉시 구분한다
* depends: prj3#Issue1258
* 구현 명세:
    - 잡 행에 받는 곳 요약(`schedule.sh subscribers <잡> --json` 결과) · 미선언이면 «🔕 구독 미선언» 배지
    - ✎ 수정 폼에 subscribe 편집(이벤트 × 채널) — 쓰기는 `schedule.sh user` 경유(직접 yml 쓰기 금지)
    - 큐 탭 행 펼침에 mq 항목의 «받는 곳»(prj3 `aoa_mq_subscribers`) 표시
    - 검증: 배지·편집 왕복 테스트

## Issue702: hub /mq 기본 뷰 단순화 — 할 일 묶음(결정·알림·리마인드·진행·예약/대기)·행 1줄·버튼 1+⋯·사람말 상태 (해결: 2026-11-02, commit: <commit>) ✅
* 목적: hub `/mq` 가 내부 상태(`due`·`pending`·`done_unacked`)를 그대로 나열해 62행 × 버튼 319개 · 세로 약 7화면으로 «지금 내가 뭘 해야 하나» 를 읽기 어렵다(2026-11-01 실측). 상태별이 아니라 사람의 행동별로 보여준다
* 구현 명세:
    - 기본 뷰 묶음 5개 — 🙋 결정(`[컨펌]`·`[사람]`·`needs_human`) · 🔔 알림(alert, source+dedup 키로 접어 ×N) · ⏰ 리마인드(기한 지난 scheduled) · 🔨 진행 중(접힘) · 📅 예약·⏳ 대기(접힘). 분류는 prj3 lib 분류(`AOA_MQ_JQ_CLASS`/`_mq_class`)를 따른다 — hub 자체 판정 금지
    - 행 1줄: 제목(구조 필드 `title` 우선, 없으면 «⚠️ 제목 없음 — 원 요청 보기») + 경과일 + 대상 prj 배지. 본문·진행·claim·ID 는 펼침
    - 묶음별 주 버튼 1개 + ⋯ 메뉴(연기·취소·대기로)
    - 상태 칩 사람말 — «기한 지남 N일»·«알림»·«MM-DD 예정»
    - «질의 N» 열 제거
    - 검증: 묶음 분류·접힘 기본값·주 버튼 매핑 테스트 + ego-browser 화면 확인

## Issue701: S3-b 5단위 — hub U7 ask 군집(ask.py) 추출 (S3-c Issue673 재개 위치) (등록: 2026-11-01, 출처: Req8 plan 0.8.4 · 사용자 지시 2026-11-01 «claude agent team 으로 구현(핀봇 미사용)» 5차) ✅
* 목적: ask 라우트 군집을 `ask.py` 로 떼어 Issue673(대시보드 인페이지 질문 모달)을 새 모듈 위에서 구현할 자리를 만든다
* depends: Issue700
* 구현 명세:
    - Issue700 과 같은 검증(hub py 전부·인벤토리 diff 0·패치 점검 위반 0·추출 도구 26/26·core 스위트·격리 포트 GET/POST 해시·importtime) + 이동 전 보존 테스트 red
    - 묶음 검증: hub 재기동·win-pc 원격

## Issue700: S3-b 4단위 — hub U5 mq·mq_routes · U6 schedule 추출 (U7 ask·S3-c 재개 직전) (등록: 2026-11-01, 출처: Req8 plan 0.8.4 · 사용자 지시 2026-11-01 «claude agent team 으로 구현(핀봇 미사용)» 4차) ✅
* 목적: hub server.py 분해(S3-b)를 U7 ask 군집(S3-c Issue673 재개 위치) 직전까지 진행한다 — 이번 묶음은 U5·U6
* depends: Issue699
* 구현 명세:
    - 단위마다 Issue699 와 같은 검증(hub py 전부·인벤토리 diff 0·패치 점검 위반 0·추출 도구 26/26·격리 포트 GET 해시·importtime) + 이동 전 보존 테스트 red 기록
    - tick·락 등 스레드 상태는 홀더화 선행 · `_resolve_aoa_mq_tick` 은 `tdd/cases/core.yml` 이 server.py 본문을 grep — 옮기면 같은 변경에서 대상 확장
    - 묶음 검증: hub 재기동 PID·healthz·/mq · deploy · win-pc 원격

## Issue699: S3-b 3단위 — hub U2 project_maps · U3 settings · U4 open_handlers 추출 (U7 ask·S3-c 재개 선행) (등록: 2026-11-01, 출처: Req8 plan 0.8.4 · 사용자 지시 2026-11-01 «claude agent team 으로 구현(핀봇 미사용)» 3차) ✅
* 목적: hub server.py 분해(S3-b)를 U7 ask 군집(S3-c Issue673 재개 위치) 앞까지 진행한다 — 이번 묶음은 U2·U3·U4
* depends: Issue698
* 구현 명세:
    - 단위마다: hub py 전부 · `hub-route-inventory` diff 0 · `hub-patch-check` 위반 0 · `test_hub_extract_tools_issue696.sh` 26/26 · 격리 포트 GET 해시 일치(`_doc_work/hub-u698/get_hash.py` 재사용) · importtime ±10%
    - 재바인딩 전역·`main()` 재설정 이름은 홀더화를 해당 단위 앞에 분리. 테스트가 `server.X` 로 패치하는 이름은 읽는 쪽과 같은 모듈에 둔다
    - 묶음 검증: hub 재기동 PID·healthz · deploy · win-pc 원격

## Issue698: S3-b 2단위 — hub U0-b 인라인 라우트 함수화 + hub_core(상태·로그·SSE 재노출) + U1 html_text 추출 (등록: 2026-11-01, 출처: Req8 plan 0.8.4 · 사용자 지시 2026-11-01 «claude agent team 으로 구현(핀봇 미사용)» 2차) ✅
* 목적: hub server.py 분해(S3-b)의 다음 단위를 U0-a 와 같은 3단 검증으로 진행한다
* depends: Issue696
* 구현 명세:
    - 도구 `scripts/hub-route-inventory.py`·`hub-patch-check.py`(재생목록 #140) 로 단위마다 전후 비교
    - 재노출 이름 유지 · 재바인딩 전역은 홀더 객체화를 해당 단위 앞에 분리

## Issue697: S1-a main 승격 + D-R2 원장 종결 — approve 이후 main 승격 경로 연결·ledger_skipped 를 issue-tx 경유 완료 이동·hash 기록 (판정 fbot_review.finalize 단일 지점) (등록: 2026-11-01, 출처: Req8 plan 0.8.4 · 사용자 지시 2026-11-01 «claude agent team 으로 구현(핀봇 미사용)» 2차) ✅
* 목적: 격리 배분 결과 승인(approve)이 작업 브랜치 반영에서 멈추지 않고 main 승격과 원장 종결(Issue.md 완료 이동·hash)까지 이어지게 한다 — M3a·M3b 측정의 전제
* depends: Issue692
* 구현 명세:
    - TDD red 먼저: 승인 → main 도달 → Issue.md 블록 완료 이동·hash 기록, 타 세션 미커밋분 무접촉(issue-tx 회귀)
    - 번들 `sh/issue-tx.py`(Issue692) 를 소비자에서도 해석

## Issue696: S3-b 1단위 — hub server.py U0-a 상수 모듈 추출 + 3단 검증 도구(라우트 인벤토리·패치 해석 점검) (등록: 2026-11-01, 출처: Req8 plan 0.8.4 · 사용자 지시 2026-11-01 «claude agent team 으로 구현(핀봇 미사용)») ✅
* 목적: hub server.py 분해(S3-b)의 첫 단위 U0-a(문자열 상수 약 6,000줄)를 동작 불변으로 떼어내고, 이후 단위가 재사용할 3단 검증 도구를 만든다
* 구현 명세:
    - 신규 상수 모듈 + server.py 재노출(이름 유지) · 바이트 동일성 검사
    - 도구: 라우트 인벤토리 스냅샷·diff, 이동 함수 `self.` 잔존·패치 대상 해석 점검 — `tdd/` 케이스 등록
    - 검증: playlist hub 행 green · `gen-integrity-manifest --check` 0 · hub 재기동 PID 변경 + `/healthz` 200 · 라우트 인벤토리 diff 0 · 주요 GET 응답 해시 일치

## Issue695: S2-a 미배송 실행 자산 의존 집계·제거(prj1 몫) + 누출 가드 검사 추가 (등록: 2026-11-01, 출처: Req8 plan 0.8.4 · 사용자 지시 2026-11-01 «claude agent team 으로 구현(핀봇 미사용)») ✅
* 목적: 공개 미러에서 «번들에 없는 실행 자산(~/.claude/hooks·sh·skills·commands·rules 의 .sh·.py·.js)» 을 실행·source 하는 의존을 0 으로 만들고, 누출 가드가 재발을 막게 한다
* 구현 명세:
    - 고정 집계 명령을 스크립트화(red 먼저) → 결과 0 · publishable 누출 가드에 같은 검사 · S0-e 스모크 green 유지

## Issue685: S4-0 번들 재동기 2차 — prj3 <commit>(fbot-agent-map.sh·fbot-agent-done.sh 팀원 대응) + P3-b·d 산출물을 fpm-core 번들에 반영 (Req8 plan) ) (해결: 2026-11-01, commit: <commit>, <commit>, <commit>) ✅
* 목적: prj3 이 바꾼 fbot 번들 구성원을 fpm-core 번들에 받아 원본과 사본을 다시 맞춘다 (Req8 plan S4-0 2차 — 1차는 Issue681)
* depends: prj3#Issue1234, prj3#Issue1236, Issue691
* 구현 명세:
    - 대상: `hooks/fbot-agent-map.sh`·`hooks/fbot-agent-done.sh`·`hooks/fbot-org.py`·`hooks/fbot-writeguard.sh`·`hooks/lib/perm-relax-guard.py` + **신규 데이터 `data/fbot/body-settings/*.json`**(floor·bypass·bypass-wf — 빠지면 소비처에서 floor 수신·Workflow 정책이 조용히 꺼진다) + P3-b·d 산출물 중 번들 대상(`fbot-lead.py`·`fpm-issue-map` 사본 등) — 핀을 prj3 최신 종결 hash 로 갱신
    - 데이터 동반 점검: 번들 사본에서 `fbot-org.py launch-flags` 를 봇 id 로 1회 실행해 `--settings …/body-settings/…json` 이 실제로 붙는지 확인(fail-open 이라 diff 일치만으로는 누락이 안 잡힌다)
    - 검증: 번들 사본 `diff -q` 일치 · 무결성 매니페스트 갱신 · hub 테스트 fail 0 · **3 OS 각 1회** 관련 playlist·S0-e 스모크 green(plan S4-0 D4)
    - TDD: red 먼저 — `scripts/test_bundle_sync_body_settings_issue685.sh`(동기 스크립트가 번들에 없는 신규 값 파일을 못 싣는 결함) 9 FAIL → `fpm-bundle-sync.sh` 에 라이브 기준 `*.json` 스윕 추가 후 13/13 · 기존 `test_bundle_sync_*` 11종 green · playlist #135 등재

## Issue691: S0-e·S0-d·S0-g Windows 기존 결함 3건 — hook-smoke-empty-home(23 hook rc=1)·graph-bot-metrics-synthetic(2/13)·os-test-payload-issue688 win-pc FAIL 수정 (Req8 plan D4) (해결: 2026-11-01, commit: <commit>) ✅
* 목적: 이미 종결된 S0-e(Issue682)·S0-g(Issue683)·S0-d(Issue688) 산출물이 Windows(win-pc)에서 실패한다 — plan D4 «3 OS PASS = 기능 완료» 기준으로는 세 이슈 모두 Windows 칸이 미달이다. 고쳐서 Issue685(S4-0 2차)의 3 OS 검증 조건을 연다
* 구현 명세:
    - 원인부터 실측으로 확정(왜 Windows 에서만 실패하는가) — 3건이 공통 원인을 공유하는지 먼저 판정
    - TDD: 현재 win-pc red 가 곧 red 증거. 수정 후 `run-remote` win-pc 에서 3건 green, macOS·Linux 회귀 없음
    - 범위 밖: Issue685 번들 재동기 자체·prj3 원본 hook 수정(원인이 prj3 원본이면 prj3 Issue.md 등록 + 인박스 의뢰로 넘긴다)
    - 진단 기록 트리거(환경·플랫폼 원인)에 해당하면 `_doc_work/debug_TECH.md` 에 남긴다

## Issue690: S1-0·S2-b 배송 설계 — 원장 도구(issue-tx.py·issue-closer-g)·fpm-do 공개 미러 편입 경로 (Req8 plan H3·H8 확정 후속) ✅
* 목적: H3(fpm-do 미러 편입)·H8(원장 도구 미러 편입) 확정에 따라 세 실행 자산을 fpm-core 번들·공개 미러로 배송하는 경로를 설계한다 (구현은 별도 이슈)
* 구현 명세: `_doc_arch/` 설계 문서 1건 — 원본 위치·소유(`~/.bin` repo·prj3)·의존 자산 목록, 번들 편입 방식(fpm-bundle-sync 매니페스트·lockstep), 설치 경로·PATH, 개인 경로·결합 제거 항목, 테스트(빈 HOME 스모크·3 OS). 타 repo 수정 없음

## Issue689: S3-a hub server.py 모듈 경계 설계 — 라우트 테이블 단위 추출 순서·불변 조건 (Req8 plan A4·B10) ✅
* 목적: 23k 줄 `services/hub/server.py` 를 라우트 테이블 단위로 나누는 순서와 불변 조건을 설계로 고정한다 (구현은 S3-b)
* 구현 명세: `_doc_arch/` 설계 문서 1건 — 라우트·공유 상태·전역 의존 지도, 추출 단위와 순서(ask 라우트 단위는 Issue673 재개 위치 S3-c), 불변 조건(진입점·경로 유지, 3단 검증 B10), 위험. 코드 변경 없음

## Issue688: S0-d os-test-payload.sh 확장 — zero-base 단계별 타임스탬프(M4) + 빈 HOME hook 스모크 편입 (Req8 plan B2) ✅
* 목적: 3 OS zero-base 검증(S2-c, H4 = 기존 머신 새 사용자)이 쓸 페이로드에 단계별 타임스탬프(M4)와 빈 HOME hook 스모크(S0-e)를 넣는다
* 구현 명세: `scripts/os-test-payload.sh` 확장(신설 아님) — 단계별 시작·끝 epoch 와 경과 초를 결과에 남김 · 검증 항목에 `scripts/hook-smoke-empty-home.py` 편입 · 3 OS(macOS·Linux·Git Bash) 이식성 유지 · 회귀 테스트 동반

## Issue687: VERSION 3종 정합 가드 — version-guard 커밋 시 3종 일치 검사 + 단일 기록 진입점 fpm-version.sh + jq 부재 fail-loud + 0.8.4 정합 ✅
* 목적: VERSION·plugin.json·marketplace.json 3종이 갈라진 채 커밋되는 재발(0.8.4 라인 개시 <commit> 이 VERSION 만 올림)을 커밋 시점에 막고, 3종을 함께 쓰는 단일 진입점을 둔다
* 구현 명세:
    - `scripts/version-guard.sh check-commit`: 버전 파일 하나라도 staged 면 인덱스 기준 3종 값 일치 검사, 불일치면 거부 + `fpm-version.sh set <V>` 안내 (기존 승인 계약 불변)
    - `scripts/fpm-version.sh set <V> | check`: 3종 기록·일치 판정 단일 지점. `fpm-sync.sh` 의 `write_version_files` 는 이 스크립트를 부른다. jq 없으면 python3 json 으로 쓰고, 둘 다 없으면 중단(fail-loud)
    - 검증: red 먼저 — «VERSION 만 바꾼 커밋 거부» · «3종 함께 통과» · «jq 없음 경로» 회귀. 마지막에 `fpm-version.sh set 0.8.4` 로 현 불일치 해소 → deploy tdd version-consistency PASS

## Issue683: S0-g Graph·Bot 계측 사양 고정 — 1-5-0 재현 쿼리 측정 스크립트·층화 기준선 (Req8 plan G7·G9) ✅
* 목적: Graph·Bot 지표(M9·M10)의 읽기 전용 측정 스크립트를 plan 1-5-0 사양으로 고정하고 층화 기준선을 기록한다 (plan S0-g ①②)
* 구현 명세: python3 `sqlite3` 만 · 같은 고정 종료로 두 번 돌려 같은 값 · 층화(전체·`9t` 제외·총괄 제외·역할·형태)

## Issue682: S0-e 빈 HOME 등록 hook 스모크 — red 먼저 (Req8 plan B1) (해결: 2026-10-31, commit: <commit>) ✅
* 목적: 첫 설치 사용자(빈 `~/.claude`)에서 등록 hook 이 형제 자산 누락으로 조용히 실패하는 것을 rc+stderr 판정 회귀로 고정한다 (S2 «설치 성립» 의 거짓 PASS 차단)
* 구현 명세: `scripts/hook-smoke-empty-home.py`(표준 라이브러리 · HOME/TMPDIR 임시 · hub 포트 닫힘 · say 억제) + `lib_refs` 보강(red 테스트 `scripts/test_bundle_sync_lib_bashsource_issue682.sh` 먼저) + `tdd/cases/deploy.yml` `hook-smoke-empty-home` 등재. 검증 = 정본 번들 23/23

## Issue678: hub CliRunner 가 fbot-lead 자식 env 에 AOA_MEMORY_DIR 명시 — env 없이 뜬 hub 에서도 같은 원장 (해결: 2026-10-31, commit: <commit>) ✅
* 목적: hub 는 `FBOT_AOA_DIR`(env 없으면 `~/.claude/data/aoa`)로 원장을 읽지만 `fbot_review_exec.CliRunner.run` 은 자식 env 에 `FBOT_REVIEW_DIR` 만 넣고 `AOA_MEMORY_DIR` 는 상속에 맡긴다. env 없이 뜬 hub(launchd 등)에서 prj3 `fbot-lead.py isolation …` 이 prj3#Issue1187 fail-loud 로 «AOA_MEMORY_DIR 지정할 것» 오류를 낸다 — hub 가 읽는 원장 경로를 자식에 명시해 hub·CLI 가 같은 원장을 보게 한다
* 구현 명세: `CliRunner(cli, review_dir, python=None, aoa_dir=None)` — `aoa_dir` 가 있으면 자식 env `AOA_MEMORY_DIR` 로 명시(부모 env 값보다 우선). server.py 호출부가 `FBOT_AOA_DIR` 전달
    - 검증: 회귀 `test_cli_runner_aoa_env_issue678.py` — 부모 env 에 AOA_MEMORY_DIR 없음/다른 값 두 경우 모두 자식이 `aoa_dir` 를 받음 · 신원 env 제거 유지

## Issue679: bash-resolve.py argv_for 추가(prj3#Issue1225) 번들 재동기 (해결: 2026-10-31, commit: <commit>) ✅
* 목적: prj3#Issue1225(`<commit>`)로 번들 구성원 `hooks/lib/bash-resolve.py` 에 `argv_for` 가 생기고 `hooks/fbot-inbox.py`·`hooks/fbot-chief-report.py`·`hooks/lib/fbot-cost-guard.py` 가 그 경유로 바뀌었다. 번들 사본이 옛 bash-resolve 와 섞이면 호출 시 AttributeError — 내용 재동기
* 구현 명세: `scripts/fpm-bundle-sync.sh` 재동기 → `--check` rc 0 · 번들 사본에 `argv_for` 존재 확인

## Issue676: hub 라이브 뷰: HTML 문서 턴의 펼침 아이콘을 로그(▸/▾)와 다른 문서 아이콘(📄/📖)으로 (해결: 2026-10-31, commit: <commit>) ✅
* 목적: Issue674 에서 붙인 턴 머리 아이콘이 로그 단위의 ▸/▾ 와 같아 «HTML 본문 턴» 이 구별되지 않음 — 사용자 지적(스크린샷)
* depends: Issue674
* 구현 명세:
    - `.turn.has-doc > .turn-head::before` 를 📖(펼침)·📄(접힘)으로 교체 — 로그 단위 삼각형과 겹치지 않게
    - 검증: `test_single_window_issue532.py` G1·G2 를 새 아이콘 기준으로 바꿔 red → green, G3(삼각형 미사용) 추가

## Issue674: hub 라이브 뷰: 접힌 턴 카드에 HTML 문서가 있으면 펼침 아이콘(▸/▾) 표시 (해결: 2026-10-31, commit: <commit>) ✅
* 목적: 라이브 뷰(`/s/<prj>/<sid>/live`)에서 이전 턴은 자동으로 접히는데, 그 안에 로그뿐 아니라 hub 문서(HTML 렌더 본문)가 있어도 겉으로 구분이 안 돼 펼칠 가치가 있는지 알 수 없음 — 사용자 스크린샷 지적(첫 카드 좌측)
* 구현 명세:
    - `applyDoc` 가 문서를 받은 턴 카드에 `has-doc` 클래스 부여
    - CSS `.turn.has-doc > .turn-head::before` 로 ▾(펼침)·▸(접힘) 표시 — DOM 자식 구조는 그대로(기존 테스트 F1 의 `children[0]` 가정 보존)
    - 로그만 있는 턴은 아이콘 없음
    - 검증: `test_single_window_issue532.py` F5(문서 턴만 `has-doc`)·G1·G2(CSS 규칙 존재) red → green

## Issue762_9: 표장 투영 Windows 배치 — Orca Windows 판의 실행 파일 · 판 번호 · 내부 RPC 경로 해석
* 목적: 표장 투영(Issue762_5)이 Windows 에서도 돌게 한다 — 지금은 macOS 배치(`<Orca.app>/Contents/MacOS/Orca` · `Contents/Info.plist`)만 알아 Windows 에서는 «Orca 앱 없음 → 건너뜀» 이다. Windows 에서 안 되면 그 기능은 성립하지 않는다
* depends: Issue762_5
* 구현 명세:
    - 첫 걸음: Windows 11 기기에 Orca 를 설치해 배치 실측(설치 · 기기 선택은 사람 결정)
    - red: `sh/fpm_orca_sync.py` 의 앱 해석을 OS 별 배치 표(실행 파일 · 판 번호 · 리소스 경로)로 — 가짜 Windows 배치로 해석 결과 확인. `scripts/test_projects_sync_orca_issue762_5.py` 의 Windows SKIP 절(B · C · D · D' · E 일부 · G 호출)을 Windows 에서 실행 가능한 가짜 실행 파일로 바꿔 SKIP 0
    - 검증: Windows 11 실기에서 색 · 이모지 · 순서 대조만 모드 일치

## Issue708: S4-d ⑥ Bot 주장 — M10a~d 표지 기반 실측·상한 대비 판정·홉 사유 분류·측정 스크립트 3 OS
* 목적: plan S4-d — ⑥ Bot 주장의 M10a~d 를 P3-a·b·c 착지 뒤 표지 기반으로 실측하고 고정 상한(M10c ≤5.0%/6.0% · M10d 총괄 ≤7.0%/그 외 ≤1.5%) 대비 판정한다
* depends: Issue706
* 구현 명세:
    - 측정값 4개 + 상한 판정 + 홉 사유 분류를 보고서·벤치 문서 M10 행에 기록
    - TDD 해당 없음: 측정 산출물(JSON)·문서 기록뿐, 측정기 코드 무변경(기존 재생목록 #153 `graph-bot-metrics-marker` 가 계산 경로 보증 — 재실행 green)

## Issue604: v0.8.4 재출고 — prj1·prj3 동반 출고 + 3 OS(host·host·jpc1) 배포·hub 점검·네이티브 TDD·종합 리포트 (해결: 2026-10-05, commit: <commit>, <commit>, <commit>, <commit>, <commit>, <commit>, <commit>, prj3 <commit>) (철회: 2026-10-05) 🚫
* 목적: 15:20 v0.8.4 출고가 prj1 단독으로 나가 prj3(release/0.8.4)와 라인이 갈라졌다. 사용자 결정(2026-10-05 *"0.8.5로 브랜치가 올라갔다 … prj3과 같이 가야 하고 0.8.4는 아직 deploy도 되지 않았음"* → «재출고» 선택)으로 v0.8.4 를 prj1·prj3 동반으로 다시 내보내고, 소비자 3 OS 를 실측 증거로 판정한다
* depends: Issue605, Issue606
* 구현 명세:
  - Issue605·606 수정(TDD red 먼저) → R1(`tdd/run-release.sh --version 0.8.4`) → main merge → 원격 태그·GitHub Release 정리 → `deploy 0.8.4 --with-marketplace`
  - prj3 동반: prj3 release/0.8.4 → main merge · 태그 v0.8.4 · 다음 라인은 prj1·prj3 동시 개시
  - 소비자: host·host·jpc1 갱신 + hub 재기동 + ego-browser 점검 + 네이티브 TDD(run-remote laptop·gpu-server, GitHub 태그 clean clone 3 OS)
  - 산출: 종합 판단 리포트 `_doc_work/report/` (증거 host·host·jpc1) · 재사용 plan · deploy 절차 갱신

## Issue238: 원격 브라우저에서 Remote-SSH 연결된 VSCode 에디터 열기 (open-project/open-session 클라이언트측 URI 분기) 🚫
* 목적: host 브라우저에서 host hub 에 접속(Remote-SSH 로 VSCode 는 이미 host 연결됨)한 상태에서, hub 의 `📁 open-project`·`🆚 open-session` 버튼을 눌러도 VSCode 에디터가 열리지 않는다. Issue167 이 헤더 endpoint URL 을 `advertise_host` 로 전파해 원격 브라우저 → host 서버 POST 자체는 도달하나, 서버가 `open -a "Visual Studio Code"` 를 **host(서버)에서** 실행 → 창은 host 화면에 뜨고 host 사용자 화면엔 안 뜸. 창을 띄우는 주체가 서버가 아니라 **브라우저 머신(host)** 이어야 한다.
* 구현 명세:
  - 분기: `_handle_open_project`/`_handle_open_session` 에서 `client_ip in LOOPBACK_IPS` → 기존 `open`(서버==클라이언트, 로컬 폴더) 유지 / 원격 IP → `open` 대신 `{status:"remote", uri:"vscode-remote://ssh-remote+<alias><cwd>"}` JSON 반환.
  - alias 소스: `hub_setting.yml` 신규 키 `ssh_remote_alias`(예: `gl`) 또는 `Servers.md` self 행 `ssh alias` 컬럼 보존·노출. 미설정 시 원격 분기 비활성(기존 동작 폴백).
  - onclick JS(canonical 헤더 + hub UI 카드 핸들러): fetch 응답에 `uri` 존재 시 `window.location.href = uri` 로 분기, 없으면 기존 무음 처리.
  - 파일 단위 열기(선택): 경로가 파일이면 에디터 탭, 폴더면 워크스페이스. open-session 은 워크스페이스 보장 후 세션 URI — Remote 권한 창에서 동작 검증 필요(리스크 약간 ↑).
  - 보안: URI 자체엔 권한 없음(접속권은 클라이언트 SSH 키). 기존 cwd 화이트리스트 유지 — 공격면 불변.

## Issue115: Hub 자동 리프레쉬 (tmux 백그라운드 프로세스 제거)
* 목적: dashboard 데이터 파일 변경 시 hub 페이지 자동 리프레쉬 (수동 새로고침 제거). tmux 환경에서는 별도 백그라운드 프로세스 대신 window 내부 폴링으로 구현.
* 구현 명세:
  - dashboard 데이터 파일 감시 (mtime 폴링)
  - 변경 감지 시 페이지 reload (js: location.reload 또는 fetch + DOM 업데이트)
  - 간격: 5초 (hub 페이지 로드 시 자동 시작)
  - 중지: 탭 닫기 또는 명시적 중지 버튼

## Issue632: projects-map 다이어그램 박스·미할당·숨김·텍스트 트리를 각각 접고 펼치며 상태를 유지 (해결: 2026-10-10, commit: 대기) ✅
* 목적: 프로젝트 다이어그램과 그 아래 모든 절을 개별로 접을 수 있게 하고, 접힘·펼침 상태를 새로고침 뒤에도 유지한다
* 구현 명세: 맵 박스(`section`→`details`, Main Map 은 «프로젝트 다이어그램»)·미할당을 `details` 로, 페이지의 모든 `details` 상태를 localStorage(`pmap.details.v1`)에 저장. mermaid 가 닫힌 상자 안에서 크기를 못 재므로 렌더 완료 뒤(최대 8초)에 저장 상태를 적용

## Issue631: /projects-map 에 프로젝트 그룹(`data/groups.yml`) 패널 + 추가·수정·삭제 팝업 (해결: 2026-10-10, commit: <commit>) ✅
* 목적: `/fpm-group --list` 로만 보던 그룹 현황을 projects-map 에서 보고, 팝업으로 추가·수정·제거까지 한다
* 구현 명세:
    - ① `sh/pm-group`: `--json`(그룹+프로젝트 레지스트리) 추가, `set` 이 구성원 없이 `--desc` 만으로도 설명 수정 가능
    - ② hub `server.py`: `GET /projects-map/groups`(JSON) · `POST /projects-map/groups`(op=add|set|rm → pm-group 호출, 실패 시 stderr 사유 400)
    - ③ `build_projects_map.py`: «프로젝트 그룹» 패널(동적 fetch — 재빌드 불요) + 모달(이름·설명·구성원 체크/순서) + 삭제 확인
    - 검증: red 먼저 — pm-group `--json`·set desc 단위 테스트, 서버 핸들러 테스트, ego-browser 로 팝업 실조작

## Issue630: fbot-map «미종결 원장» 에서 «자동 재기상 대기» 건을 분리 — 사람이 닫을 일과 시스템이 알아서 깨울 일을 가른다 ✅
* 목적: prj3#Issue1085 로 tick 이 퇴근 대상의 열린 배분을 `watch --wake` 로 재기상시키고 상한(2회) 뒤 mq 로 올리므로, 그 자동 경로 안에 있는 건은 «미종결 원장» 경고에서 빼고 사람 개입이 필요한 건만 남긴다
* 구현 명세:
    - ① `_fbot_deadlocks`: «대상이 퇴근함» 중 `attempts < RETRY_LIMIT(2, prj3 상수와 같은 값 — 주석으로 출처 명시)` 이고 «tick 이 살아 있다» 로 볼 근거가 있으면 새 버킷 `auto_wake` 로 뺀다. 근거 = `attempts >= 1`(tick 이 이미 만졌다) 또는 퇴근 후 경과 < 1시간(첫 tick 전). 근거 없이 오래된 attempts 0 건(자동 경로 미작동)은 종전대로 soft_orphans — 사람 몫으로 남긴다
    - ② `auto_wake` 는 `soft_count`·`summary.unsettled`·`count` 에 넣지 않는다. 별도 얇은 줄 «🔁 자동 재기상 대기 N건 (시도 k/2 · 약 30분마다)» 을 details 접힘으로 두고 «원장 종결» 버튼은 내지 않는다
    - ③ `attempts >= RETRY_LIMIT` 이거나 `status=blocked`(mq 발송됨)인 건은 «사람 개입 — mq 로 올라감» 문구로 soft 에 남긴다(종결 버튼 유지). 기존 안내문 «봇은 초 단위로 재출근할 수 있어 교착이 아닙니다» 는 auto_wake 줄로 옮긴다
    - ④ `fbot-hub-ui.md`(prj3 `_doc_arch`) 해당 절 1줄은 prj3 가 맡는다 — 이 이슈는 prj1 코드·테스트만
    - 검증: red 먼저 — `test_fbot_map_issue402.py` 에 (a) attempts 1 → auto_wake·unsettled 불포함 (b) attempts 0·퇴근 후 3시간 → soft_orphans (c) attempts 2 → soft·문구 (d) 기존 waiting_child/child_held 불변. `tdd/playlist.md` 행 추가. ego-browser 로 `/fbot-map` 접힘 줄 확인
    - 범위 밖: 재기상 로직(prj3#Issue1085 완료) · 원장 필터링

## Issue627: Project Group 기제 — `data/groups.yml` 정본 + `pm-group` 해석기 (해결: 2026-10-10, commit: <commit>) ✅
* 목적: 프로젝트 그룹(ex) `fapp`·`f2x2`)을 **이름 하나로 정의**하고 모든 소비처가 번호 사본 대신 그 정의를 참조하게 한다 — 지금은 같은 «fApp» 이 자리마다 구성원 6·8·9개로 갈려 있다
* 구현 명세:
    - `data/groups.yml` — 그룹별 `desc` + **순서 있는** `members`. 순서 계약: `cdf-fapp` 이 `fapp.txt` 의 1-based 인덱스(1=fBanner…)로 대상을 고르므로 순서가 의미를 가진다
    - `pm-group <name>`(줄당 번호) · `--of <id>`(소속 그룹) · `--list` · 없는 그룹명·없는 prj id 는 **비0 종료**(침묵 실패 금지)
    - `fapp.txt` 는 해석기 전환 전까지 같은 순서로 유지 — 소비처 전환 후 생성물화 또는 폐기는 설계 §2 에서 결정

## Issue629: fbot-map «미종결 원장» 배너가 원장 본문을 전부 펼쳐 길다 — 제목 한 줄만 보이고 클릭하면 원장 본문 (해결: 2026-10-10, commit: <commit> · ④ 설계 문서는 prj3#Issue1135 로 이관) ✅
* 목적: 미종결 원장이 늘어도 배너가 화면을 점령하지 않게, 건마다 제목(누가→누구에게·한 줄 요지·경과)만 보이고 클릭하면 원장 본문이 펼쳐지게 한다
* 구현 명세:
    - ① 건마다 `<details>`: `<summary>` = 상태 칩(미종결·하위 보류 등) + `발신 → 수신` + 배분 본문 첫 줄(약 80자 말줄임) + 경과 시간. 펼치면 본문 전문(줄바꿈 보존·`white-space: pre-wrap`)과 «원장 종결» 버튼·안내 문구
    - ② 기본은 전부 접힘. 종결 버튼은 `<summary>` 안에 두지 않는다(클릭이 펼침 토글과 겹침) — 펼친 본문 하단
    - ③ 자동 갱신(폴링) 때 사람이 펼쳐 둔 항목이 접히지 않게 job id 기준으로 열림 상태 유지
    - ④ 설계 문서(`fbot-hub-ui.md` 해당 절) 1줄 갱신 — 2원 구조
    - 검증: red 먼저 — 배너 렌더 단위 테스트(제목 줄 길이 상한 · 본문은 details 안 · 종결 버튼 존재). ego-browser 로 `/fbot-map` 캡처해 접힘/펼침 확인
    - 범위 밖: 원장 필터링·정렬 변경 · 기상 로직(prj3#Issue1085)

## Issue628: 영숫자 prj id(`9t`) 후속 — prj1 번들 동기·hub `/fbot-map`·조직 해산 API `norm_prj` 통일 + pm-new 1-13a 번들 반영 (해결: 2026-10-10, commit: <commit>) ✅
* 목적: prj9t 핀봇 조직이 hub 보드·해산 API·번들 hooks 에서도 동작하게 한다 (prj3 가 `hooks/lib/fbot-prj.py` 로 판정 단일화 — 이 repo 의 번들·hub 가 옛 `int(prj)`·isdigit 판정에 남음)
* depends: prj3#Issue1072, prj3#Issue1071
* 구현 명세:
    - ② `bash scripts/fpm-bundle-sync.sh` 로 번들 동기(`hooks/lib/fbot-prj.py` 동반) → `bash sh/gen-integrity-manifest.sh --check` OK · 번들 `resolve --prj 9t` rc 0
    - ③ hub `/fbot-map.json?prj=` isdigit · 조직 해산 API `int(prj)` 지점 특정 → `norm_prj` 판정으로 통일, `/fbot-map` 에 9t 조직 표시. TDD red 먼저
    - 1071: 번들 `plugins/fpm-core/commands/fpm-pm-new.md` 에 1-13a 반영 확인
    - 종료 조건: 테스트 green + 커밋 hash. push 금지
    - 보고서: `_doc_work/report/2026.10.10_prj3-1071-1072-bundle_report.md` 작성 필수 · 커밋은 `issue-tx.py commit --issues 628 …`(타 세션 미커밋분 Identity.md·deploy-state.yml 등 쓸어담기 금지) · 완료 시 `fbot-inbox.py defer --status done`

## Issue626: `pm-new` 생성 시 트리 위치 반영 — 기반 prj 가 있으면 그 항목 아래 한 곳 · `goal_parent` 와 분리 ✅
* 목적: 생성 직후 projects-map 이 곧 최종 모습이 되게 한다. 사용자 확정 2026.10.09 *"projects-map 최종 모습임. prj 생성 시 적용되게 해줘(다음 프로젝트부터)"* — 9t fTyping 은 생성(`<commit>`) 때 «프로모션» 그룹 아래 놓였다가 사용자가 «25 fSnippetCli 아래» 로 다시 옮겼다
* 구현 명세:
    - `pm-new` 절차(`.claude/skills/pm/SKILL.md` · `.agents`·`plugins/fpm-core` 사본)에 «트리 위치» 단계 추가: 위임 문구·청사진의 «트리 위치»(`{노드} 아래`)를 읽어 그 자리에 노드 1줄을 넣는다. 지정이 없으면 기반 prj 유무를 묻거나 `goal_parent` 그룹 아래
    - `{{goal_parent}}` 정의를 «목적 축 그룹 노드명(트리 위치와 별개)» 로 정정 — 스키마 정본 prj6 `_doc_arch/project-identity-scheme.md` `goal_parent` 절
    - `_doc_arch/projects-map-design.md` 에 단일 배치 원칙 1절(9t 선례)
    - 검증: 다음 `pm-new` 1건에서 생성 직후 `/projects-map` 의 노드 위치가 위임 문구의 트리 위치와 같다 — 사후 이동 0회

## Issue625: 번들 동기가 원본 배치에 의존하는 테스트를 fpm-core 번들로 반출한다 — 번들에서 FileNotFound·FAIL ✅
* 목적: `scripts/fpm-bundle-sync.sh` 가 반출하는 테스트는 번들 배치에서 그대로 통과해야 한다 — 원본 상대경로에 기대는 테스트는 반출하지 않거나 번들 경로로 해석되게 한다
* depends: prj3#Issue1047
* 구현 명세:
    - 동기 스크립트의 반출 목록(매니페스트)에서 원본 배치 의존 테스트를 판정하는 기준을 한 곳에 둔다 — 제외하거나 번들 경로 해석을 넣는다
    - 검증: 번들 배치에서 (a)·(b) 를 실행해 FileNotFound·FAIL 0, `fpm-bundle-sync.sh --check` 표류 0

## Issue624: hub `/mq` 부제 «할 일 / 예약 / 대기» 분리 — prj3#Issue1046 표시 계약 동기 ✅
* 목적: `/mq` 부제가 `미종결 N · 종결(최근) M` 한 숫자라 기한 전 예약 리마인더까지 «쌓인 일» 로 보인다(2026-10-09 실측 13건 중 지금 할 일 1건). prj3#Issue1046 이 넛지·MCP list 를 할 일/예약/대기로 나눴으니 화면도 같은 규칙을 따른다
* depends: prj3#Issue1046
* 구현 명세:
    - `services/hub/server.py` `_mq_collect` — 항목별 `_class`·집계 `action_count`·`reserved_count`·`wait_count` · 부제 `할 일 A · 예약 R · 대기 W · 종결(최근) M`
    - 검증: `services/hub/test_mq_*` 계열에 분류 회귀 1개(due·기한 지난 pending·기한 전 pending·watching·waiting 픽스처)

## Issue623: hub 카드 미완료 배지를 프로젝트 이슈맵(`Issue_map.htm`) 기준으로 — 서버 자체 `Issue.md` 판정이 `🏁 완료-해결순` 을 몰라 fSnippet 이 0건인데 20 (해결: 2026-10-09, commit: <commit>, <commit>) ✅
* 목적: 카드 배지 숫자가 이슈맵이 보여 주는 미완료 수와 같게 한다 — 완료 판정은 이슈맵 생성기 한 곳(`build_issue_map.py`)만 한다
* depends: prj3#Issue1039
* 구현 명세:
    - [server.py](plugins/fpm-core/services/hub/server.py) 배지 값 = 맵 파일의 기본 변형 집계(`data-variant="base"` 의 `이슈 N건 · 완료 M건`, 구버전 맵은 첫 집계 문구) → 미완료 = N − M. 맵이 없으면 `null`(배지 `–`), 맵이 `Issue.md` 보다 오래되면 배지 흐림 + 툴팁
    - 서버의 `Issue.md` 직접 순회(`_count_open_issues`)와 완료·제외 섹션 미러를 제거
    - 검증(TDD red 먼저): 생성기로 만든 fixture 맵(완료 섹션명 `🏁 완료-해결순`)에서 배지 0 · 미완료 2건 맵에서 2 · 맵 부재 `None` · 구버전 맵 폴백
    - 번들 동기(<commit>): `build_issue_map.py`·`SKILL.md` ← prj3 <commit>(잔여 0건도 맵 유지), 테스트 3번 `--all` 우회 제거, `.fpm-integrity.json` 재생성. `commands/fpm-issue-map.md` 에 «0건이면 안 만든다» 서술 없어 정정 불필요
    - TDD(종결): 해당 항목 · local — `test_issue_badge_map_issue623.py` 9 passed (3번 `--all` 제거 후 green)

## Issue621: fbot-map 명부 표 — 짧은 열이 글자 단위로 쪼개진다(`le/a/d`·`p/rj`) · 긴 호칭·현재 작업이 폭을 독차지 ✅
* 목적: `/fbot-map?tab=roster` 명부 표에서 role·상태·career·prj·소속·지시자 열이 한두 글자씩 줄바꿈되어 읽을 수 없는 것을 없앤다
* 구현 명세:
    - [server.py](plugins/fpm-core/services/hub/server.py) 명부 행: 짧은 열(role·상태·career·prj·소속·지시자)에 `fm-nw`(`white-space:nowrap`) · 호칭·현재 작업은 `fm-clip`(최대 폭 + 3줄 말줄임) 이고 전문은 `title` 툴팁으로 보존
    - 검증(TDD red 먼저): 긴 호칭 fixture 1건 → 명부 HTML 의 짧은 열 셀에 `fm-nw` · 호칭 셀에 `fm-clip` + `title` 전문 · 기존 fbot-map 테스트 회귀 green

## Issue620: fbot-map 보드 ⛔ `blocked(unconfirmed)` 배분에 사유 표기 — «선행대기» 오표기 제거 ✅
* 목적: prj3#Issue968 로 sweep 이 판정 불가 배분을 `blocked(unconfirmed)` 로 올리며 `payload.unconfirmed.reason` 에 사유(«증거 세션 없음 — 배분 뒤 몸체 미기동»·«완료 섹션이나 완료 표기 누락 — Issue944»)를 적는데, 보드는 사유를 버리고 모든 blocked 를 «⏸ 선행대기» 로 그린다 — 매니저가 무엇을 확정해야 하는지 화면에서 안 보인다
* 구현 명세:
    - [server.py](plugins/fpm-core/services/hub/server.py) `_fbot_dispatch_edges` 에 `blocked_by`·`block_reason` 싣기 · 사유 문구 단일 지점 `_fbot_block_note(e)` → 보드 엣지(`note`)·jobs·흐름 그래프 툴팁(`full`)이 같은 함수를 읽음
    - 미룬 일 분류(`_fbot_board_work`): blocked(unconfirmed) 는 why `unconfirmed`(⛔ 완료 미확인), 그 외 blocked 는 종전 `gate`
    - 화면: 작업 행 툴팁·배분 상세(jobBox)에 «사유» 행
    - 검증(TDD red 먼저): fixture 원장에 unconfirmed 배분 1건 → 엣지 note·why·그래프 full 에 사유 문구 · 다른 blocked 는 종전 표기 유지 · 기존 fbot 테스트 회귀 green

## Issue619: linked worktree 커밋 시 pre-commit 무결성 게이트 거짓 양성 «removed 204» — 훅 env `GIT_DIR` 이 매니페스트 생성기의 추적 목록을 비운다 ✅
* 목적: `git worktree add` 작업트리에서 번들 파일을 커밋할 때 `[integrity]` 가 정상 번들을 불일치로 거부해 `SKIP_INTEGRITY=1` 우회가 상례가 되는 것을 없앤다 — 상시 우회는 진짜 변조를 묻는다
* 구현 명세:
    - 스크립트 내부 git 호출 env 판정 단일 지점(`_git_env`) — 위치 결정 변수(`GIT_DIR`·`GIT_WORK_TREE`·`GIT_COMMON_DIR`·`GIT_PREFIX`)는 제거해 `-C` 경로로 재발견하게 하고, `GIT_INDEX_FILE` 은 **절대경로로 고정해 유지**(커밋 중인 인덱스 = 추적 판정 근거, 임시 인덱스 커밋 `issue-tx commit` 도 동일)
    - 검증(TDD red 먼저): 임시 repo + linked worktree + 훅과 같은 env(`GIT_DIR` 주입)에서 `--check` OK · 메인 작업트리·env 없음 회귀 OK

## Issue622: 핀봇 조직도 «🚀 스폰 대기» 잔존 — 잠금 해제 기록 없는 배분(`dispatch --spawn`)이 몸체 왕복 뒤에도 10분간 출근 대기 ✅
* 목적: Issue618 뒤에도 «스폰 대기 1건 · 미종결 원장 1건» 이 남았다(사용자 지시 2026-10-09). 팀장(lead-common)이 44초 만에 출근·보고·퇴근했는데 배너는 «스폰 대기» 였다

## Issue618: 핀봇 조직도 «🚀 스폰 대기» 오표시 — 몸체가 이미 떴다 퇴근한 배분을 출근 대기로 판정 ✅
* 목적: `/fbot-map` 배너가 «스폰 대기 1건 — 나래 → pm 팀장핀봇 … 출근 대기 413초» 로 떴으나 팀장은 이미 3회 출근해 완료 보고(`defer --status done`)까지 하고 퇴근한 상태였다 — 진행 중 안내로 오독돼 종결 대기(원장 미종결)가 가려진다

## Issue616: (!) hub 회고 — 각 페이지 점검 → 이슈화 → «나만 쓰는» UI 를 처음 보는 사람도 쓰게 개선 → ego-browser 최종 검증 ✅
* 목적: hub(`http://127.0.0.1:9876`) 화면이 «아직 나만 쓸 수 있는 수준» — 만든 사람의 맥락(내부 약어·이슈 번호·핀봇 고유어·숨은 클릭 동작)을 알아야 쓸 수 있다. prj8 공개 미러로 나가는 제품 표면이므로 처음 보는 사용자가 안내 없이 쓸 수 있어야 한다 (사용자 지시 2026-10-09, 나래 접수)
* 구현 명세:
    * 서버 `plugins/fpm-core/services/hub/server.py`(+ 정적 자원) — 화면 변경은 페이지별 테스트(`services/hub/test_*.py`) red→green 먼저(tdd-playlist-rules)
    * prj3 동반 수정이 생기면 2원 구조(번들 sync) 확인 — 커밋은 각 repo 에서
    * 출고(버전·태그·push·deploy)는 이 이슈 범위 밖 — H 결정(Issue973 계열)
    * 검증: 회고 보고서 + 전·후 캡처 + 테스트 green + 서브 이슈 전부 ✅
    * 마무리(나래 지시 2026-10-09, fbotreq-<commit>): `/hub restart` → `after/` 재캡처로 전·후 비교 + Issue617 재현 문서의 이미지 표시 확인 → 616 종결

## Issue616_1: [H] 사람용이 아닌 JSON 엔드포인트(`/boards`·`/projects-list`·`/job-catalog`)·`/md-doc`·`/htm-doc` 오류가 주소창 진입 시 raw JSON — 안내 페이지 + `/boards` 토큰 노출 면 점검 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: 페이지별 테스트 red 먼저 — Accept 헤더별 응답, `/boards` 응답에 token 부재(소비처가 있으면 인증 경로로만) (red→green)

## Issue616_2: [H] `/hub` 첫 화면 — 페이지 목적 1줄·통계줄 설명(영어 혼용 i18n)·탭 제목 고정 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: `test_i18n_parity.py` 확장 · title 고정 테스트 (red→green)

## Issue616_3: [H] 375px 가로 넘침 — `/mq` scrollWidth 1233·`/hub` 524 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: 375px 에서 `scrollWidth<=clientWidth` 를 ego-browser 재캡처로 확인 + CSS 회귀 테스트 (red→green)

## Issue616_4: [M] 공통 헤더·내비 통일 — `/mq`·`/sched-log`·`/md-doc` 에 hub 복귀·페이지 간 이동 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: 각 페이지 HTML 에 공통 내비 존재 테스트 (red→green)

## Issue616_5: [M] `/fbot-map` 고유어 용어 도움말·페이지 길이·카드 `summary` 소비 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: `test_fbot_map_*` 확장 (red→green)

## Issue616_6: [M] 개인 경로·메모 노출 — `/Users/user` 절대경로(mq 헤더·sched-log·issue-map 36곳)·`/projects-map` 개인 메모 박스 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: 경로 축약 단위 테스트 (red→green)

## Issue616_7: [M] `/mq` 목록 가독성 — 출처 표기·이중 ID·긴 본문 접기·버튼 라벨 툴팁·`/sched-log` 구분선 설명 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: `test_mq_*` 확장 (red→green)

## Issue616_8: [M] `/hub` 활동피드 노이즈 — «세션 종료 (other)» 반복 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: 피드 정렬·묶기 테스트 (red→green)

## Issue616_9: [M] 초기 로드 무게·설정 모달 재검증 — `/hub` 228KB·`/boards` 712KB, 첫 시도 탭 무응답 재현 여부, ⚙️ 설정 모달 미관측 ✅
* 목적: hub 회고(`_doc_work/report/2026.10.09_hub-retro_report.md`) 문제 표 — 처음 보는 사람이 안내 없이 쓰게 한다
* 구현 명세: 서버 `plugins/fpm-core/services/hub/server.py` · 검증: ego-browser 재측정 기록 (red→green)

## Issue617: hub `/htm-doc` 렌더에서 `_doc_work` 밖 상대 이미지가 `/htm-res` jail 403 — 기존 `abs=` 해법이 이 경로에 안 닿는 원인 제거 ✅
* 목적: `_doc_work/report/*.html` 이 참조하는 `tdd/*/evidence/*.png` 같은 `_doc_work` 밖 이미지가 403. 사용자 말 «기존에 해결한 부분 — 이전 이슈를 확인해서 해결하라» (prj7 결속 세션 <commit> 경유 인박스 `fbotreq-<commit>-<commit>` ②, 나래 접수 2026-10-09)
* 구현 명세:
    * red 먼저 — 재현 fixture(`_doc_work` 밖 상대 이미지를 참조하는 html)로 403 을 고정하는 `services/hub/test_*` 추가 → 수정 → green
    * $HOME jail·dotfile 게이트(Issue393(비공개))는 유지 — 보안 회귀 테스트 함께
    * 검증: 테스트 green + ego-browser 로 재현 문서 이미지 표시 확인

## Issue615: 핀봇 조직도 그래프 가독성 — 좌→우 흐름·노드는 제목만·활성 팀장 칩 ✅
* 목적: `/fbot-map?tab=map` 그래프가 상→하로 흐르고 노드에 상세(세션·상태·긴 작업문)가 실려 글자가 뭉개진다. 칩도 `전체`·`나래` 뿐이라 프로젝트별로 볼 수 없다 (사용자 지적 2026-10-08, 스크린샷)
* 구현 명세:
    * `services/hub/server.py` `_fbot_org_data` — `root_filter` 가 팀장(role=lead·prj 소속·비퇴역)이면 하위 트리 필터, `leads` 목록 반환. 루트도 팀장도 아니면 종전대로 `unknown_root`
    * `_fbot_graph_elements` — `label` 말줄임 + `title` 전문 분리, `sub` 는 패널 전용
    * Cytoscape — `breadthfirst` 대신 자체 LR tidy-tree(preset 좌표, CDN 추가 없음)
    * 검증: `services/hub/test_fbot_map_lr_issue615.py` red→green + 기존 `test_fbot_map_issue402.py` 회귀 + 실서버 화면 확인

## Issue614: 신규 맥 앱 스캐폴드(`/fpm-pm-new` mac 타입)가 `data/exec.yml` 을 초기 생성 — 실행 머신 선언 기본값 (해결: 2026-10-08, commit: <commit>) ✅
* 목적: 신규 mac 프로젝트가 만들어질 때 빌드·실행 머신 선언 `data/exec.yml` 이 함께 생겨, 프롬프트(*"host 에서 진행해줘"*) 없이 저장소 선언으로 host 가 정해지게 한다
* depends: prj5#Issue119
* 구현 명세:
    - 템플릿 `data/template/exec.yml` 신설(또는 `fpm-scaffold-fill.py` 의 mac 분기 생성) — 값: `prj: {번호}` · `status: draft` · `host: host`(사용자 확정 2026.10.08 — 적용 9개 전부 host) · `sync` 는 판정 불가 시 `null` · `build`/`run`/`test` 는 비움(fail-loud) · `release` 비움
    - mac 타입에서만 생성(general·web 미생성). 이미 있으면 덮어쓰지 않음(멱등)
    - 공개 repo 로 만들어지는 경우 커밋 제외 규약(`.git/info/exclude`) 안내 — 스키마 문서 «공개 repo» 조항 준수
    - `pm` 스킬 3벌(`.claude/skills/pm`·`.agents/skills/pm`·`plugins/fpm-core/skills/fpm-pm`) «## mac» 필수 초기화에 1줄 추가 + 번들 무결성 매니페스트 재생성
    - 검증: 임시 디렉토리에 mac 타입 스캐폴드 → `data/exec.yml` 존재·키 검사 / general 타입 → 미생성 / 재실행 → 무변경 (red 먼저)
    - 완료 해시는 prj3#Issue976 에도 기록 요청(fbot-lead-claude 회신)

## Issue610: `..ask` 질문 경로 이상 동작 정상화 — VSCode 네이티브 다이얼로그 수준을 UX 기준선으로 (해결: 2026-10-07, commit: <commit>) ✅
* 목적: 사용자 보고(2026-10-05, prj6 세션 «요즘 `..ask` 가 이상하게 동작한다»)에 따라 이상 동작을 진단하고 원인을 제거한다. 목표 동작은 VSCode 네이티브 `AskUserQuestion` 다이얼로그와 같은 수준으로 잡는다 — 즉시 뜨고, 보기를 고르고, 바로 회신이 이어지는 흐름이다. Issue611(preview 2단 이식)의 선행이다
* depends: prj3#Issue975
* 구현 명세:
    - ① 재현: 이상 장면의 cwd·session_id 로 `hub_flag_file`·`hub_effective` 판정값을 실측하고, intercept 가 어느 분기로 나갔는지 확정한다
    - ② 원인 제거: 판정이 한쪽만 갱신돼 갈라진 지점이 있으면 판정 단일 지점으로 통일한다. 우회·비활성화는 1순위가 아니다
    - ③ 기준선 대조표: 네이티브 다이얼로그와 hub 폼을 축별(표시 지연·보기 선택·기타 입력·preview·회수)로 비교해 남은 격차를 결과에 적는다. preview 격차는 Issue611 로 넘긴다
    - 검증: 재현 fixture(hub on cwd)에서 intercept 가 deny + 폼 경로로 나가는지 단언 · 사용자 재현 장면이 다시 일어나지 않음
    - ⚠️ 이 hook 은 헤더 가드상 글로벌 SCAR(설계 SSOT `~/.claude/_doc_arch/hub-mode-arch.md`)이다. 수정 시 prj3 동반 여부를 먼저 판정한다

## Issue613: 출고 3대 검증 게이트 보강 — ship-verify fixture FAIL 경로·clone_version 판정·⑤P1·⑥캡처 결합 ✅
* 목적: Issue609 QA 판정 «반쪽» 의 후속이다. `fpm-ship-verify` 는 ③무결성·④`/healthz`·`/boards` 만 자동 판정하고, 명세의 «한 대라도 FAIL 이면 출고 완료로 닫지 않는다» 는 ⑤P1·⑥캡처에 대해 런북 문장에만 의존한다. 두 번째 출고(v0.9.0)부터 이 틈이 실제 게이트 누락이 된다
* depends: Issue607
* 구현 명세:
    - fixture 에 plugin 버전 불일치·integrity FAIL 케이스를 추가하고 각각 rc=1 단언 · `clone_version` ≠ 출고 버전이면 FAIL · fixture 결과를 `evidence/fixture-<ver>.log` 로 보존
    - ⑤ P1 결과(FAIL 수, jpc1 symlink 예외 제외)를 판정표 열로 받아 rc 에 반영 · ⑥ 캡처 파일 실재(`shots/hub-<host>.png`)를 판정 항목으로 넣는다(캡처 자체는 수동 허용)
    - Issue607 이 들어가면 ①② 를 그 표준 명령 호출로 단계에 결합
    - 검증: fixture 3종(구 hub `/boards` 404·plugin 불일치·integrity FAIL) 전부 rc=1 · 정상 0.8.3 증거로 rc=0

## Issue607: 출고·라인 마감이 prj1 단독 — prj3 동반(lockstep)·소비자 hub 재기동이 절차에 없다 ✅
* 목적: v0.8.4 는 prj1·prj3 가 같은 번호로 함께 가는 출고인데 `deploy`·라인 마감은 prj1 만 본다. 그래서 prj1 만 태그·release/0.8.5 로 넘어가고 prj3 는 release/0.8.4 에 남았다. 또 소비자 전파가 plugin·clone 만 갱신하고 상주 hub 는 구버전 코드로 계속 돈다
* depends: Issue601, prj3#Issue973
* 구현 명세:
    - deploy 선검사: prj3 현재 브랜치·VERSION 이 prj1 라인과 같은지 판정(다르면 중단) · 마감 단계는 prj1·prj3 동시 수행(태그·main merge·다음 라인)
    - 소비자 전파 표준 명령에 hub 재기동 포함(systemd 유닛이면 `systemctl --user restart fpm-hub`, 아니면 pid 종료 후 절대경로 기동) + healthz 확인
    - 검증: 격리 클론에서 prj3 라인 불일치 fixture → deploy 선검사 rc≠0

## Issue609: prj8 출고본을 jpc1·host·host 에 배포해 테스트하는 상설 단계 — 출고마다 3대 재설치·hub 재기동·실기동 검증·증거 ✅
* 목적: prj8(fpm 공개 미러) 출고가 «미러 push» 로 끝나고 소비자 3대(jpc1 Windows·host Linux·host macOS)의 실제 동작은 출고 이슈마다 즉석으로 점검해 왔다. 그래서 공개 0.8.3 의 무결성 FAIL 3/3·jpc1 hub «Loading…» 이 출고 뒤에야 사람 눈으로 잡혔다. **출고 1건 = 3대 배포·테스트 1회** 를 정해진 단계와 증거로 고정한다
* depends: Issue608
* 구현 명세:
    - 단계(머신별, host 에서 원격 실행): ① plugin **재설치**(같은 번호 재출고는 `plugin update` 무효) + 클론 갱신 ② 상주 hub 재기동(systemd 면 `systemctl --user restart fpm-hub`, 아니면 pid 종료 후 절대경로 기동) ③ `check.sh` 무결성 PASS ④ `/healthz`·`/boards` 200 ⑤ P1 TDD(FAIL 0, jpc1 symlink 환경 예외 명시) ⑥ hub 홈 화면 캡처(ego)
    - 증거: `_doc_work/_release/v<ver>/evidence/{state,post,shots}-<host>` · 3대 표를 출고 이슈 결과에 붙인다. 한 대라도 FAIL 이면 출고 «완료» 로 닫지 않는다
    - 첫 실행 = Issue608 의 0.8.3 재출고(S6). 두 번째 출고부터 런북 `_doc_work/plan/release-ship-3os_plan.md` S6 를 이 단계로 대체
    - 검증: 0.8.3 재출고 뒤 3대 ③④⑤ PASS 증거 · 의도적 구 hub(재기동 생략) fixture 에서 ④ 가 FAIL 로 잡히는지 1회 확인

## Issue608: 0.8.3 통일 뒤 미출고 수정분 출고 경로 결정 — 공개 0.8.3 소비자 회귀(무결성 FAIL 3/3 · jpc1 hub 멈춤) ✅
* 목적: 0.8.3 통일로 v0.8.4 가 철회되면서 Issue605·606(및 593·594·595·602) 수정이 소비자에게서 빠졌다. 공개 0.8.3 에서 무결성 FAIL 3/3 과 jpc1 hub «Loading…» 이 재현된다. 수정은 release/0.8.3 `<commit>` 에 있고 네이티브 TDD green 이므로, **번호만 정하면** 출고할 수 있다
* depends: prj3#Issue973
* 구현 명세:
    - 번호 결정 뒤 런북 `_doc_work/plan/release-ship-3os_plan.md` S0~S9 (prj1·prj3 동반) — S6 소비자는 재설치·hub 재기동
    - 검증: 3대 `check.sh` 무결성 PASS · jpc1 `/boards` 200·홈 정상(ego) · P1 FAIL 0(jpc1 symlink 환경 제외)

## Issue612: 버전 번호 변경 가드레일 — prj1·prj3·prj8 의 VERSION 변경·번호 상향 출고는 사람이 터미널에서 남긴 승인 기록이 있어야만 (해결: 2026-10-05, commit: <commit>, prj3 <commit>) ✅
* 목적: prj1·3·8 은 한 번호로 묶여 출고된다(lockstep). 세션이 «사용자 지시» 표기만으로 0.8.3 → 0.8.4 를 올리고 출고하고 0.8.5 라인까지 연 사고(prj3#Issue973)를 구조로 막는다. 다른 프로젝트의 무승인 minor 상향은 건드리지 않는다
* depends: prj3#Issue973
* 구현 명세:
    - 본체 `scripts/version-guard.sh` — `check-commit`(스테이징 VERSION·매니페스트 버전 ≠ HEAD 면 승인 필요, 우회 env 없음) · `check <V>` · `approve`(TTY·비 Claude 전용) · `list`·`revoke`. 승인 기록 `~/.local/state/fpm/version-approvals/<group>-<V>`(24시간 유효)
    - 검사 지점: ① prj1·3·8 pre-commit(설치 `scripts/install-precommit-version-guard.sh`) ② `fpm-sync.sh deploy` 가 bump(번호 변경) 전에 승인 확인 ③ 전역 PreToolUse 훅이 Claude 의 승인 저장소 쓰기·approve 실행·VERSION 가드 repo 의 `--no-verify` 차단
    - prj3 `release-line-guard.sh` 의 «다음 버전으로 올려라» 안내를 «다음 번호는 사람이 정한다» 로 교체 · deploy 완료 로그의 다음 라인 안내도 같이
    - 검증: 승인 없는 VERSION 변경 커밋·번호 상향 deploy 계산이 거부되는 red 테스트 먼저 (`scripts/test_version_guard_issue612.sh`)

## Issue603: digest 신선도 판정을 반출 기준(HEAD)으로 통일 — 타 세션의 미커밋 Issue.md 가 deploy 를 막는다 ✅
* 목적: forward 는 `git archive HEAD` 를 반출하는데 `fpm-issue-digest.sh --check` 는 **작업트리** `Issue.md` 와 비교한다. 동시 세션이 Issue.md 를 고치는 동안에는 반출물과 무관한 이유로 deploy 선검사가 반복 중단된다(Issue592 실측 — 이슈 등록 1건으로 재중단)
* 구현 명세:
    - `--check` 의 비교 대상을 `HEAD:Issue.md` ↔ `HEAD:Issue_public.md` 로(forward 경로). 재생성도 HEAD 판 Issue.md 를 원본으로 쓰는 옵션 — 미커밋 이슈 텍스트가 digest 에 섞이지 않게
    - 검증(TDD red 먼저): 임시 repo 에서 커밋된 digest 가 신선한 상태로 작업트리 Issue.md 만 수정 → `--check` rc 0 · Issue.md 커밋 후 → rc 3

## Issue605: prj20 publish 무결성 매니페스트가 sanitize 이전 바이트로 생성됨 — 마켓 설치 소비자 `check.sh` 전원 FAIL (해결: 2026-10-05, commit: <commit>) ✅
* 목적: 소비자는 prj20 마켓에서 fpm-core 를 받는데 그 안의 `.fpm-integrity.json` 이 sanitize **전** 정본 바이트로 만들어져, sanitize 가 바꾼 파일(8건)이 항상 «변조/구버전» 으로 판정된다. 진짜 변조와 구분이 안 되어 무결성 게이트가 무력화된다
* 구현 명세:
    - `do_publish`: staging sanitize **뒤** staging 트리에서 매니페스트를 재생성해 vendor 한다(정본 불변)
    - 검증(TDD red 먼저): `tdd/cases/deploy.yml` 에 publish 경로 순서 검사(sanitize < 매니페스트 재생성 < rsync vendor) — 현 코드에서 FAIL 확인 후 수정

## Issue606: hub `/boards` 가 Windows 에서 크래시 — `os.uname()` 부재로 대시보드가 `Loading…` 에서 멈춤 (해결: 2026-10-05, commit: <commit>) ✅
* 목적: Windows(Git Bash·네이티브 Python) 소비자의 hub 메인 화면이 영구 로딩 상태다. `_collect_bots()` 의 `os.uname().nodename` 이 Windows Python 에 없어 `/boards` 요청마다 AttributeError → 연결 끊김
* 구현 명세:
    - `platform.node()`(또는 `socket.gethostname()`)로 교체 — 번들 내 `os.uname()` 호출은 이 1곳
    - 검증(TDD red 먼저): `os.uname` 을 제거한 상태에서 `_collect_bots()` 호출 단위 테스트 → 수정 전 AttributeError, 수정 후 `bots_scope` 문자열 · `sh/check.sh` 크로스플랫폼 항목(15)에 `os.uname(` 정적 검출 추가

## Issue601: 릴리스 라인 마감을 출고 절차에 배선 — deploy 가 소스 태그·GitHub Release·다음 라인까지 (해결: 2026-10-05, commit: <commit>) ✅
* 목적: v0.8.3 출고 뒤 `release/0.8.3` 이 닫히지 않아 539커밋이 출고된 이름 아래 쌓이고, 출고 절차가 `deploy minor` 로 0.9.0 을 계산한 사고를 절차 수준에서 재발 방지한다
* depends: prj3#Issue967
* 구현 명세:
    - `fpm-sync.sh deploy` 마감 단계: 미러 태그에 더해 **소스(prj1) 태그** `v$NEW` · `--push` 시 **GitHub Release** `gh release create v$NEW -R Finfra/fpm --verify-tag` · 완료 로그에 «다음 라인 `release/<다음>` 을 prj1·prj3 에 열 것» 안내
    - [fpm-gitflow.md](_doc_arch/fpm-gitflow.md) R1 정리 — 규칙은 `release/{X.Y}` ↔ `{X.Y}.0` 인데 실태는 `release/0.8.0`·`0.8.1`·`0.8.3`·`0.8.4`(X.Y.Z). 한쪽으로 확정(가드는 둘 다 수용)
    - «출고» 절의 `next-version minor`·`deploy minor` 고정 해소 — VERSION 이 이미 라인 버전이면 `deploy <VERSION>`(명시), 라인 전환만 minor
    - Issue592 검증 기준 «미러·marketplace 버전 0.8.3 일치» → v0.8.4 로 정정(0.8.3 은 09-01 출고분)
    - 검증: 격리 클론에서 deploy dry 경로 — 소스 태그 생성·Release 명령 조립·`deploy patch` 가 VERSION==라인 버전일 때 경고/거부

## Issue602: hub-internal 모드에서 aoa-mq(/mq)가 내부 탭이 아니라 OS 새 탭으로 열림 (해결: 2026.10.05, commit: <commit>) ✅
* 목적: `render_tab_mode: hub-internal` 이면 hub 가 여는 화면은 /hub-shell 내부 탭에 실려야 하는데, 📮 Aoa-mq 만 OS 새 탭으로 빠져 단일 표면 계약이 깨진다
* 구현 명세:
    - `#btn-mq` 에 `data-title` + `onclick="return fpmOpenInShell(event,this)"` (비임베드 /hub 는 종전 새 탭 유지)
    - /mq 페이지에 임베드 판정 헬퍼 1개 — 임베드면 부모 셸로 `fpm-open-tab` postMessage, 아니면 새 탭. `window.open(_blank)` 지점과 same-origin `a[target=_blank]` 클릭을 이 헬퍼로 모은다(외부 URI·vscode:// 제외)
    - 검증: 회귀 테스트(red→green) — HUB_HTML 의 `#btn-mq` 라우팅 · /mq 페이지에 `_blank` 직접 호출 잔존 0 · 헬퍼가 `fpm-open-tab` 을 보낸다

## Issue600: aoa-mq·aoa-memory `tools/list` 에 `resultType` 누락 — Claude Code(2026-07-28)가 «tools fetch failed» 로 도구를 안 올려 전 세션에서 MCP 도구 부재 (해결: 2026.10.05, commit: <commit>) ✅
* 목적: 두 서버의 모든 결과 응답을 2026-07-28 계약대로 맞춰 세션이 aoa-mq·aoa-memory 도구를 다시 받게 한다
* 구현 명세:
    - `resultType` 부여를 결과 응답 한 곳(ex) `reply` 의 result 경로)으로 모아 `tools/list`·`initialize` 외 모든 result 에 적용 — 메서드별 복제 금지(판정 단일 지점) · 2026-07-28 스펙에서 필수인 메서드 목록을 스펙으로 확인
    - 검증(TDD red 먼저): [mcp/tests](mcp/tests) 에 «협상 버전 2026-07-28 이면 모든 result 에 `resultType`» 단언 → red → green · 실측: 대화형 세션 `/mcp` 에서 두 서버 ✔ 도구 수 표시
    - prj3 사본 동기: aoa-mq 설정이 `~/.claude/mcp/aoa-mq/server.py` 를 가리키므로 prj1 → prj3 동기까지 해야 해소(prj3 커밋은 보고)

## Issue598: prj8 v0.9.0 R1 재실패(2회차) 원인 제거 — 번들 표류 경합·release-run-remote 하네스 차이 (해결: 2026-10-05, commit: <commit>) ✅
* 목적: Issue597 로 닫은 R1 fail 2건이 후보 `<commit>` 에서 그대로 재발했다. 재동기·«일과성 추정»으로 닫지 말고 원인을 실측으로 확정해 제거한다
* depends: Issue597
* 구현 명세:
    - ① 판정 단일화: 번들 동기를 R1 진입 직전 단계로 고정하거나 출고 후보 시점 스냅샷으로 고정한다 — «prj3 라이브가 앞서면 R1 이 깨지는» 경합 자체를 없앤다. 선택 근거를 `_doc_arch/` 해당 출고 문서에 남긴다
    - ② R1 하네스 실행과 직접 실행의 차이(cwd·env·worktree·원격 상태)를 실측으로 확정 → 원인 제거. 진단 경로·오진(Issue597)을 `_doc_work/debug_TECH.md` 에 기록
    - 검증: R1 하네스와 같은 조건(격리 worktree)에서 `deploy-chain-integrity`·`release-run-remote` 개별 PASS + 재생목록 1행 dev-playlist-green PASS
    - 완료 시 수리 커밋·후보 커밋 hash 를 fbot-lead-fpm 에 회신 → R1 재실행부터 재배분
    - 결과: 격리 worktree(R1 하네스)에서 deploy 16/16·`test_run_remote.sh` 33/33·핀 테스트 5/5 PASS(반복 시 `--check` 10회 중 1회 표류 2건 일과성 관측 — 재현 못 함, 핀 기준 판정으로 갱신된 뒤 9/9 clean). 후속: 재출고 커밋에 `release-gates.yml` 포함
    - 진행: ② 원인 확정 = R1 하네스가 주입한 `FPM_RELEASE_CANDIDATE` 를 테스트가 상속(fixture 에 없는 SHA → rc 2, 20건) · 수리 = 테스트 env 격리. ① 수리 = 번들 동기 핀(`data/releases/bundle-live-ref`)·R1 핀 기준 판정 (`_doc_arch/fpm-release-gate.md` «번들 동기 핀»). 오진 경로 `_doc_work/debug_TECH.md` 2026-10-05

## Issue597: prj8 v0.9.0 출고 R1 fail 2건 수리 — deploy-chain-integrity·release-run-remote ✅
* 목적: prj8 미러 출고(H:배포 승인 mq `<commit>-224248-001`)가 prj1 R1 게이트(dev-playlist-green)에서 차단됐다. 두 테스트를 원인 수리로 개별 green 으로 만든다
* 구현 명세:
    - 각 fail 의 원인을 환경 vs 코드로 실측 확정 → 원인 수리 (환경 원인이면 근거와 함께 `_doc_work/debug_TECH.md` 기록)
    - 검증: `bash tdd/run-tdd.sh --only deploy` 와 `bash scripts/test_run_remote.sh` 가 개별 전부 PASS
    - 완료 시 커밋 해시를 fbot-lead-fpm 에 회신 → fpm 팀장이 재출고(R1→main merge→deploy minor→back-merge) 재배분

## Issue595: /mq «집은 주체» 클릭 → VSCode 빈 세션 — headless(`sdk-*`) 세션을 «재개 가능»으로 판정 (해결: 2026-10-04, commit: <commit>) ✅
* 목적: VSCode 가 열 수 없는 headless 세션을 hub 가 열기 가능으로 판정해 빈 새 세션을 띄우는 것을 끝낸다 — 판정 단일 지점(`_session_open_mode`)을 확장의 실제 계약에 맞춘다
* 구현 명세:
    - `_session_open_mode(sid)`: 레지스트리 밖이면 트랜스크립트 첫 200줄의 `entrypoint`(및 `sessionKind`)를 읽어(`_transcript_cwd` 와 같은 캐시 방식) `sdk-cli|sdk-ts|sdk-py`·`daemon*` 이면 열기 불가. 레지스트리 안이라도 caps.entrypoint 가 `sdk-*` 이고 editor 표지가 없으면 같다(Zed 는 기존 분기 유지)
    - `_mq_claimed_session`: 열기 가능 여부와 열기 대체 URL(`/s/{cwd_h}/{sid}?token=…` — 기존 종료 세션 폴백 뷰)을 함께 싣는다. 대상 cwd 가 미등록이면 URL 없음 → 종전 sid 복사
    - `/mq` JS `whoHtml`·`openClaimed`: 열기 불가 세션은 ⏻ 대신 «📜 기록» 표시·툴팁 «headless 세션 — VSCode 에서 열 수 없음, 대화 기록 보기», 클릭은 새 탭으로 트랜스크립트 뷰. `/open-session` 도 열기 불가 sid 는 딥링크를 쏘지 않는다(서버 방어)
    - 검증: TDD red 먼저 — `sdk-cli` 트랜스크립트 fixture 로 `_session_open_mode` 가 `(vscode, False)` · interactive(`claude-vscode`·`cli`) fixture 는 `True` 유지 · `/mq` 수집 결과에 대체 URL · 회귀 `test_mq_progress_issue506.py`·Issue526·542 테스트 · 실측: 같은 항목 클릭 시 트랜스크립트 뷰가 열리고 VSCode 빈 탭이 생기지 않음
    - 종결 시 `_doc_work/debug_TECH.md` 에 기록(원인이 외부 도구 계약 — 기록 트리거 ③)

## Issue593: (!) /mq 잡 탭 «최신 결과 문서» 링크 — 잡 선언 `result:` → 최신 산출물 문서로 (해결: 2026-10-04, commit: <commit>, <commit>, <commit>, <commit>, prj3 <commit>) ✅
* 목적: /mq 잡 탭에서 잡이 마지막으로 만든 결과 문서를 한 번에 연다. 지금은 실행 로그(Issue581)까지만 이어지고 산출물은 찾아 들어가야 한다
* depends: prj3#Issue893
* 구현 명세:
    - ① 판정 먼저: 결과 문서가 hub 허용 트리 밖이면 `/md-doc` 가 403 이다. register-doc 경유로 열지, 허용 규칙을 넓힐지 정하고 근거를 이 블록에 남긴다(허용 범위를 넓히는 쪽이면 공개 노출 경계 점검 포함)
        - ✅ 판정(2026-10-03, 설계핀봇): **둘 다 아님 → 잡 라벨 키 전용 라우트 `GET /sched-result?job=<잡>`** — `/sched-log`(Issue580) 선례 복제. 클라이언트는 라벨만, 경로는 서버가 prj3#Issue893 잡 조회의 «최신 일치 파일» 에서 꺼낸다. 허용 단위 = 경로 패턴이 아니라 «선언된 잡 1건의 최신 1파일». 정본: [hub_htm.md](_doc_arch/hub_htm.md) "GET /sched-result?job=<잡> (Issue593)"
        - register-doc 기각: registry 가 곧 hub 카드 목록이라 결과가 카드로 쏟아지고, mtime 기준 prune(7일)이 오래된 최신 결과를 깎아 다시 403(거짓 링크), 재등록은 사용자가 지운 카드를 부활시키며 hub-internal 모드면 등록마다 탭 push
        - 경로 규칙 확장 기각: `_htm_doc_autoregister` 는 경로 접미사만 봐서 홈 아래 모든 repo 의 그 폴더(일일 브리핑 등)가 열린다. 결과 위치는 잡마다 달라 폴더 규칙으로 못 덮는다
        - 노출 경계 점검: 네트워크 반경 불변(`_ip_allowed`+`_host_allowed` 2단 게이트 뒤, 공개 포트 없음) · 데이터 반경 = `result:` 선언 잡의 최신 1파일 · 서버 재검증 `$HOME` 하위·실존·`path_is_sensitive()` 아님·`.md` · registry 무기록
        - prj3 소유 2건: 조회 결과 필드명 ✅ 확정(prj3#Issue893 `<commit>` — `status --json` jobs[] 의 `result`·`result_latest`{path,mtime}|null) · 잡 선언 문서 «`result:` 선언 = tailnet 기기 열람 동의» 문구 → prj3#Issue894 등록(`<commit>`, ② 구현의 선행 아님)
    - ② ✅ 구현(2026-10-03): `server.py` `_handle_sched_result`(`/sched-result`)·`resultLink()`(잡 탭 최근 칸 아래) · 테스트 `test_sched_result_issue593.py` 14/14·`test_mq_sched_result_link_issue593.js` 7/7 · 회귀 580 41/41·JS 10/10. ✅ 운영 hub 교체(2026-10-04 launchd 재기동) 후 실데이터 확인 — 아래 결과 참조
    - ② 잡 탭 각 행에 «📄 최신 결과» 링크(파일명·상대 시각) → `/sched-result?job=<잡>`. `result` 없음 → 링크 없음 · 일치 0건 → «결과 없음» 회색 표시 · `.htm/.html` 결과는 1차 범위 밖(파일명만 회색)
    - 검증: hub 테스트 red→green(있음·없음·0건·재검증 403·잡 없음 404 경로) + 재생목록 행 추가 · 운영 hub 교체 후 실데이터 잡 1건에서 링크가 문서를 연다

## Issue591: fpm-core 번들 누적 드리프트 25건 동기 — deploy 재생목록 `bundle-in-sync` fail 해소 (해결: 2026-10-03, commit: <commit>, <commit>) ✅
* 목적: 0.8.3 출고(Issue592)의 재검증 관문인 재생목록 #5 `deploy-chain-integrity` 가 `bundle-in-sync` 1건으로 fail 한다. 라이브(prj3) ↔ `plugins/fpm-core/` 번들을 다시 맞춰 17/17 PASS 로 되돌린다
* 구현 명세:
    - `bash scripts/fpm-bundle-sync.sh` (catalog 제외 전량) → `catalog.yml` 은 `git -C ~/.claude show HEAD:data/fbot/icons/catalog.yml` 로 번들에 기록 → 무결성 매니페스트 재생성
    - 검증: `bash tdd/run-tdd.sh --only deploy` 17/17 PASS. 단 catalog 는 라이브 미커밋분 때문에 `--check` 가 계속 DRIFT 로 볼 수 있다 — 그러면 원인과 해소 조건(prj3 커밋 후 재동기)을 결과에 적는다

## Issue590: hub Project List — Domain 열 축약·설명 잘림 해소·컬럼 정렬(정렬 상태 영속) (해결: 2026-10-02, commit: <commit>) ✅
* 목적: Project List 모달에서 설명 열이 오른쪽으로 잘리고 `Map` 열이 화면 밖으로 밀린다. Domain 열을 `g`·`w` 폭으로 줄이고 표를 모달 폭에 맞춰 설명이 보이게 하며, 헤더 클릭 정렬을 더한다
* 구현 명세:
    - Domain 헤더를 `D`(title=Domain)로 축약, 열 폭 최소화·가운데 정렬
    - 표 폭 고정(`table-layout: fixed` + 열별 폭) · 경로 `code` 는 `overflow-wrap:anywhere` · 설명 열은 남는 폭 전부 · 모달 폭 확대
    - 정렬: 번호·프로젝트명·Domain·경로·설명·hub·Map 헤더 클릭 → 오름/내림 토글, 화살표 표시. 번호는 `9a` 같은 접미 id 를 자연 정렬. 상태는 `localStorage` `plSort` 에 `{key,dir}` 저장, 재오픈·새로고침 뒤 복원
    - 검증: `test_pl_sort_issue590.js` — 서버 HTML 에서 정렬 함수를 떼어 node vm 으로 실행(자연 정렬·역순·영속 키). 브라우저 실측 1회

## Issue588: prj6 개명(___architect → ___oracle) 후속 — 옛 경로 참조 갱신 팬아웃 + 생성물 재렌더 ✅
* 목적: prj6 폴더가 `~/_git/___oracle` 로 바뀌었다(prj6#Issue21, `<commit>`). 옛 경로를 가리키는 참조를 갱신하고 호환 symlink 를 걷을 수 있게 한다
* 구현 명세:
    - prj1 자기 몫: `data/template/CLAUDE.md:7`·`.claude/skills/pm/SKILL.md:141`·`plugins/fpm-core/skills/fpm-pm/SKILL.md`(+ fpm 미러 동기)·`data/claude_forNewServer/CLAUDE.md` 의 옛 경로 → `___oracle`. `Projects_map.md:206` click href 는 재렌더로. `~/.claude/.hub-projects-cache` 는 `hub-scope.sh` 재생성 확인
    - 팬아웃(승인 후): 각 repo CLAUDE.md/AGENTS.md 의 `# 스키마 정본` 1줄 + license 링크 — 대상 목록은 prj6 세션 도구 출력 `~/.claude/projects/-Users-user--git----architect/<commit>-1a01-4df1-9568-<commit>/tool-results/bysvvvud0.txt`(repo 별 건수). 과거 기록(Issue_OLD·report·z_done·htm)은 소급 치환하지 않는다
    - 검증: `rg --hidden --no-ignore -l "___architect" ~/_git ~/_doc -g '!**/htm/**' -g '!*.jsonl' -g '!**/_doc_work/report/**' -g '!**/z_done/**' -g '!**/*_OLD.md'` 가 prj6 자기 기록(구 이름 명시) 외 0건 → symlink 제거
    - 승인 범위(총괄 C 결정 `fbotev-<commit>-<commit>`, 원 요청 `fbotreq-<commit>-<commit>` 사용자 지시): ① 타 repo 팬아웃 기계 치환·repo 별 커밋 **승인** ③ 호환 symlink 제거 **승인** — 위 검증 0건 + `old-path-gone` 통과 뒤에만 ② fpm 미러(prj8) 동기는 **보류** — mq `[H:공개]` `<commit>-194056-001` 결정 전 손대지 않는다
    - prj1 잔여(같은 배분에 묶음): `Projects_map.htm` 재렌더 · `~/.claude/.hub-projects-cache` 가 `hub-scope.sh` 로 `___oracle` 재생성되는지 확인. prj1 자기 몫은 `<commit>` 로 완료
    - **진행 결과 (2026-10-02, fbot-developer-issue588)**: ① 팬아웃 완료 — 타 repo 24곳 커밋(`<commit>` ___cg · `<commit>` _doc · `<commit>` claudeCloudSession · `<commit>` ___common · `<commit>` finfraHome · `<commit>`·`<commit>`·`<commit>` m2slide · `<commit>` videoStudio · `<commit>` fBoard · `<commit>` fSnippet · `<commit>` fSnippet/_public · `<commit>` fWarrange · `<commit>` fWarrange/_public · `<commit>` fGoogleSheet · `<commit>` fQRGen · `<commit>` social · `<commit>` dockers · `<commit>` fBanner · `<commit>` fSnippetWinv-basic · `<commit>` f-claude-plugins · `<commit>` fCapture · `<commit>` Karabiner/n2sh). 타 세션 미커밋분은 HEAD blob 치환 → 인덱스 직접 갱신으로 비혼입. 실측이 «35곳» 을 넘어 약 60 파일이었고 `~/_git` 밖 n2sh 1곳 추가 발견(tdd `old-path-gone` 이 검출)
    - ③ 완료 — `~/_git/___architect` symlink 제거, `tdd/run.sh old-path-gone` PASS. `Projects_map.htm`·`.hub-projects-cache` 는 이미 `___oracle`(재생성 불필요 확인)
    - 치환 제외(의도): prj6 자기 기록 · 이력 서술(`___pm`·social Issue.md) · 생성물(`evolved_obs_*`·m2slide `Issue_map.htm`) · 테스트 fixture(`___cg/tdd`·`test_mq_doc_issue565.py`) · fpm 미러(prj8) 전체
    - **② fpm 미러(prj8) 동기 (2026-10-02 19:5x, 사용자 세션 직접 승인 «편집+repo별 커밋»)**: fpm 6파일(`CLAUDE.md`·`sh/fpm-identity-collect`·`.claude/skills/pm/SKILL.md`·`services/hub/server.py`·`plugins/fpm-core/{services/hub/server.py,skills/fpm-pm/SKILL.md}`) 치환 + `.fpm-integrity.json` 재생성(선행 drift `commands/fpm-hub.md` 1건 흡수) → `<commit>` **로컬 커밋만, push 없음** — 공개(push·deploy)는 mq `<commit>-194056-001` 사용자 결정으로 남긴다
    - 2차 보강(같은 세션): 테스트 fixture 도 치환 — `___cg/tdd/test_doc_arch.py`(`<commit>`, 19 tests OK)·`test_mq_doc_issue565.py`(56 passed) · `architect-identity` → `oracle-identity` 문서명 참조(hub `server.py`·`fpm-identity-collect`) · fBoard `tdd/playlist.md`(`<commit>`)·social `visual-scar-inventory.md`(`<commit>`) · hub 로컬 데이터 `data/hub/*.json` 101건(gitignored, 백업 후 치환) · prj1 2차 `<commit>`
    - 커밋 안 한 편집(디스크만): fSnippet `_doc_arch/fsnippet-identity.md`(타 세션 미커밋 변경과 혼재 — 그 세션이 커밋) · 미추적 4파일(m2slide `license-attribution.md`·`m2slide-identity.md` · videoStudio `CLAUDE.md` · social `AGENTS.md`)
    - 최종 검증: 생성물(graphify-out·Issue_map.htm)·이력(Issue*.md·evolved_obs)·prj6 자기 기록 제외 **0건** · symlink 부재 확인 · `Projects_map.htm` 재렌더 0건

## Issue589: prj6#Issue21 착수 조건 7 잔여 — 수집기 미지 필드 pass-through(`--json`) + `Identity.md` `now` 열 + `tdd` 열 갱신 (해결: 2026-10-02, commit: <commit>) ✅
* 목적: prj6 가 L1 선택 필드 `handles:`·`now:` 를 더했다(Q4 담당 판정·Q5 현황 맵). 수집기가 그 값을 버리지 않고 색인·맵 자동부에 싣게 한다
* depends: prj6#Issue21
* 구현 명세:
    - `REQUIRED` 불변. 미지 필드 pass-through — 최소 `handles`·`now` 원문 한 줄
    - `--json`: 파일을 쓰지 않고 stdout 에 `{"<prj id>": {필드: 값}}` JSON 1개 · `Identity.md` 표에 `now` 열(값 없으면 빈 칸, 경고 문자열 아님) · 블록 리스트는 `--check` 에 «블록 리스트 무시» 1줄
    - 알 수 없는 플래그는 **파일을 쓰기 전에** 거부(rc 2) — 위 부작용의 재발 방지. prj1 `tdd/playlist.md` 에 재현 목표 1행
    - 검증: `bash ~/_git/___oracle/tdd/run.sh collect-passthrough collect-now-column` 전부 PASS (prj6 인수 시나리오 4·5행)
    - TDD(종결): 해당 항목 · local(host) — red 10건 FAIL → green (`python3 tdd/cases/test_identity_collect.py` PASS · prj6 `run.sh collect-passthrough collect-now-column` PASS 2/2) · playlist 69행 신설
    - 구현: `sh/fpm-identity-collect` — `PASSTHROUGH`(handles·now) · `--json` · `now` 열 · 미지 플래그 rc 2(쓰기 전) · `--check` 블록 리스트 무시 1줄 · 헤더 `정체성 (identity)`(prj6 테스트 계약). `Projects.md` 6행 tdd ➖→🆕 (gitignore 파일이라 로컬 반영만)

## Issue585: 테스트 샌드박스가 운영 aoa 폴더에 그림자 policy 를 다시 만든다 — 임시 HOME + 상속 `AOA_MEMORY_DIR` 로 Issue576 가드 통과 (해결: 2026-09-29, commit: <commit>) ✅
* 목적: Issue576 이 막은 그림자 사본이 같은 날 22:41 에 **다른 경로로** 되살아나 prj3 정본 policy 를 다시 가린다 — 가드가 «정본 유무» 를 `$HOME` 기준으로만 보고, 테스트는 `HOME` 만 바꾸고 `AOA_MEMORY_DIR` 는 운영값을 상속한다
* 구현 명세:
    - ① 테스트 격리: install·bootstrap 을 부르는 테스트 전부 `AOA_MEMORY_DIR`(·`AOA_MQ_DIR`)를 임시 경로로 명시하거나 `env -i` — `grep -ln "install.sh\|fbot-bootstrap" scripts/test_*.sh` 전수
    - ② bootstrap 방어(판정 단일 지점): `AOA_DIR` 이 `$HOME` 밖인데 `$HOME` 에 prj3 정본이 없으면 «HOME 과 데이터 루트가 다른 머신 문맥» 으로 보고 policy 를 쓰지 않거나 fail-loud — 소비자 기본 경로(`$HOME/.claude/data/aoa`)는 종전 생성 유지
    - TDD red 먼저: `scripts/test_bootstrap_policy_shadow_issue576.sh` 에 «임시 HOME + HOME 밖 AOA_MEMORY_DIR → 사본 없음» 케이스 추가 → 현행에서 red 확인 → 수정 → green · 재생목록 58 행 목표 갱신
    - 검증: prj1 `tdd/run.sh` 전체 실행 전후 운영 `~/_git/___common/data/aoa/policy.yml` 부재 유지(실행 전 사본이 없을 때)

## Issue587: prj3#Issue757 종결분 번들 동기 — 관리직 몸체 추가 배선·환기 대상·매뉴얼 개정 12종·관찰 봇 표지 (해결: 2026-09-29, commit: <commit>) ✅
* 목적: prj3#Issue757 마무리(2026-09-29) 변경을 fpm-core 번들에 싣는다 — Issue757 구현 명세의 «prj1 번들 md5» 검증
* 구현 명세:
    - `bash scripts/fpm-bundle-sync.sh` → `--check` 표류 0 · prj1 재생목록(번들 동기 행) green · 라이브↔번들 md5 대조
    - 선행 확인: prj3 쪽 해당 파일에 미커밋 편집이 없는지(`git -C ~/.claude status --porcelain -- <경로>`) — 있으면 그 커밋 뒤 동기

## Issue584: tagcheck 맹점 3종 — prj3#Issue793 의 prj1 `scripts/precommit-tagcheck.py` 짝 (해결: 2026-09-29, commit: <commit>) ✅
* 목적: prj3 `sh/precommit-tagcheck.py` 와 2원 구조인 prj1 짝을 같은 판정(«staged Issue.md 에서 그 번호의 블록이 바뀌었는가»)으로 맞춘다
* depends: prj3#Issue793
* 구현 명세:
    - prj3#Issue793 의 판정 함수와 동일 규칙으로 개정 — TDD red 먼저(맹점 ⓐⓑⓒ 재현)
    - 검증: prj1 tagcheck 테스트 green · prj3#Issue793 결과에 prj1 해시 병기
    - TDD(종결): 해당 항목 · local — prj3 `sh/test-precommit-tagcheck.py` 를 [test_tagcheck_block_touched_issue584.py](scripts/test_tagcheck_block_touched_issue584.py) 로 이식(케이스 동일, issue-tx 는 prj3 공유본) → red 7(ⓐ·ⓑ·net-zero·ⓒ 선언 단일·복수·인과 인용·issue-tx e2e) → green 17/17 · 회귀 Issue566 7/7 · 재생목록 [tdd/playlist.md](tdd/playlist.md) 67행 `tagcheck-block-touched` 러너 pass

## Issue583: projects-map 박스별 분리 렌더 — Main Map 순서대로 서브맵을 따로 그려 쌓는다 ✅
* 목적: 사용자 지시 *"프로모션을 가장 위에, 다음이 App 개발, 그 아래 강의_과목"*(2026-09-28). 한 장 flowchart 에서는 **박스 세로 순서를 지정할 수 없다** — dagre 가 교차 최소화로 정하고, 데이터 편집마다 다시 섞인다. 사용자 선택: **박스별 분리 렌더**(ELK 대안은 아래)
* 구현 명세:
    - **박스 순서** = Main Map `Goal` 자식 중 참조(`"맵"`)의 순서 → 참조되지 않은 서브맵은 파일 순서로 뒤에(현재 Infra 하나 — `@6` 경유로 이어짐)
    - **머리 다이어그램**: Main Map(Goal·`@6` 판정 주체)은 작은 도식 1장으로 맨 위에. 박스 간 간선(Goal 부채꼴)은 순서 자체가 대신한다
    - **박스마다 mermaid 1장**(`flowchart LR` + 현행 init 간격). 제목 = 서브맵 이름. 다른 박스에도 나오는 노드(현재 `42 m2slide`: 프로모션 정의 + 강의_과목 뿌리)는 두 박스 모두에 그린다 — 세션 배지·hover 는 `flowchart-P{id}-` 를 `querySelectorAll` 로 찾으므로 두 곳 모두 붙는지 확인
    - 박스를 넘는 트리 간선은 현재 없다(`6 → 5` 는 Infra 박스 안, `58 ↔ 58a` 는 제거됨). 생기면 그 자리에 «→ {맵} {노드}» 표식
    - 보존: 숨김(Issue574)·미할당 목록·note 박스·텍스트 트리·Issue573 id 해시·데드 루프·목적 충돌 검사
    - red 먼저: 순서가 다른 서브맵 3개 + Main Map 참조 순서를 가진 임시 소스로 **출력 HTML 의 박스 등장 순서 = 참조 순서** 단언
    - 검증: hub `/projects-map` 에서 위→아래 `Main Map 머리 · 프로모션 · fApp · 강의_과목 · 컨설팅 · Infra`, 박스별 축소 없음(폭 ≤ 컨테이너)

## Issue545: 핀봇 ↔ 이슈맵·nPTiR 연동 + 지시 흐름 시각화 (prj1 화면 구현) (해결: 2026-09-28, commit: <commit>) ✅
* 목적: 누가 누구에게 무엇을 시키고 있는지 root 기준으로 보이지 않는다(사용자 지적 4·5). 설계 SSOT 는 prj3
* depends: prj3#Issue739, prj3#Issue740
* 구현 명세:
    - prj3#Issue739(구 Issue725 M1 — 원장 공백 제거·`parent_dispatch_id`) 완료 전 착수 금지 — 원장이 비면 화면도 빈다
    - 검증: 실배분 2단 이상 체인 1건 실측 렌더

## Issue581: /sched-log 회차 절단·잡 산출물 링크 — Issue580 C·D 후속 (해결: 2026-09-28, commit: <commit> — D 는 이슈후보로 분리) ✅
* 목적: Issue580 은 누적 로그 끝부분 + «회차 구분 불가» 로 동작한다. 과거 회차를 누르면 이후 회차 출력이 보인다 — 회차 단위로 잘라야 「최근 실행」 행 링크가 그 회차 결과가 된다
* depends: prj3#Issue780
* 구현 명세:
    - prj3 이슈 등록(경계 표식 형식 합의) → prj1 절단 + 테스트(경계 있음/없음 혼재 로그 · 회전 경계 · 거짓 절단 금지)

## Issue579: fbot 신규 훅 2종 번들 편입·플러그인 배선 — SendMessage 위임 자동 기록·포그라운드 Agent 봇 매핑 (prj3#Issue739) (해결: 2026-09-28, commit: <commit>) ✅
* 목적: prj3#Issue739 M1-3 이 훅 2종을 신설했다(prj3 <commit>). prj3 `settings.json` 에는 배선됐으나 번들(`plugins/fpm-core/hooks/`)·플러그인 `hooks.json` 에는 없다 — 플러그인 설치 머신에서 SendMessage 로 넘긴 지시가 원장에 안 남고, 포그라운드 Agent 봇의 송신자가 미상이 된다(prj3#Issue559 가 훅 7종에서 겪은 같은 결손)
* depends: prj3#Issue739
* 구현 명세:
    - `fpm-bundle-sync.sh` 신규 편입(수동) → 번들 복사 · 매니페스트 `FPM_MANIFEST_EXTRA`
    - 플러그인 `hooks.json` 배선 4건(PreToolUse Agent·SubagentStart·SubagentStop·PostToolUse SendMessage) — 예산: 플러그인 쪽 SubagentStart 이벤트 신설
    - 검증: prj3 `hooks/test-fbot-agent-map.py`·`test-fbot-sendmessage-record.py` 를 번들 경로로도 실행 · 설치 머신에서 SendMessage 지시 1건 → 원장 `source=sendmessage` 1건

## Issue580: /mq 스케줄·잡 탭에 실행 결과 링크 — 「최근 실행」 행 → 그 회차 로그, 잡 → 마지막 실행 결과 (해결: 2026-09-28, commit: <commit>) ✅
* 목적: 사용자 요청(2026-09-28, prj5 세션 — «"최근 실행"에서 결과 확인하는 링크 추가 · 잡에서도 마지막 실행 결과 링크»). 지금 `/mq?tab=schedule` 「최근 실행」 표와 스케줄·잡 행의 「최근」 칸은 ledger 의 시각·rc·소요만 보여 준다. **무엇이 나왔는지**는 `~/.claude/data/schedule/log/<잡>.out·.err` 를 터미널로 열어야 안다
* 구현 명세:
    - A (prj1 단독) 잡 로그 뷰 라우트 `/sched-log?job=<잡>[&run=<pid>]` — 잡 이름은 `_SCHED_NAME_RE` 로 검증하고, 파일 경로는 `schedule.sh status --json` 의 잡 `log` 필드(없으면 `data/schedule/log`)에서 **서버가 조립**한다(사용자 경로 입력 없음). `.out`·`.err` 를 `_send_md_html` 셸로 보이고, 잡음 줄은 접는다(숨기지 않는다)
    - B 링크 배치 — 「최근 실행」 각 행 · 스케줄 행 「최근」 · 잡 탭 「최근」(= 마지막 실행 결과)의 rc pill 옆에 📄 → `/sched-log`
    - C 회차 단위 절단은 **prj3 보강이 선행**한다 — `schedule-run.sh` 가 실행 전후 `.out`·`.err` 에 경계 줄(`── <ts> <event> <job> pid=<pid> ──` / `── rc=<rc> <dur>s ──`)을 남기거나, ledger detail 에 `off=<out>,<err>` 를 싣는다. prj1 은 `run=<pid>` 로 그 구간만 자른다. prj3 보강 전에는 A·B 가 **누적 로그 끝부분 + «회차 구분 불가» 안내**로 동작한다(거짓 절단 금지). prj3 이슈는 C 착수 시 등록
    - D (선택) 잡 산출물 링크 — 잡 선언에 `result:`(파일 glob, ex) `~/_git/___common/mq-asset/강모/*.md`)를 두면 잡 탭에 «최신 결과 문서» 링크. 403 을 피할 방법(register-doc 경유·허용 규칙)은 착수 시 판정
    - 검증: hub 테스트 — `/sched-log` 잡 이름 검증(`../`·대문자 거부)·없는 잡 404·잡음 접힘 · 세 칸의 링크 렌더(js, 기존 `test_mq_job_*` 형식)
    - 요청 출처: prj5 세션(Issue106 주간 수집 운영 중) — 등록 대행

## Issue577: projects-map 배치 압축 — Main Map 을 박스에서 빼고 간격을 줄여 축소 없이 읽히게 (해결: 2026-09-28, commit: <commit>) ✅
* 목적: 사용자 지적 *"좀 잘 보이게 배치, 공간 낭비 없게"*(2026-09-28). 원본이 화면보다 훨씬 커서 폭 맞춤으로 **축소**되고, 그만큼 글자가 작아진다. prj6 가 `Projects.md` 만으로 할 수 있는 부분은 적용했고, 남은 개선은 생성기 코드 몫이다
* 구현 명세:
    - `render_mermaid()`: Main Map 노드는 `subgraph` 없이 정의(맵 경계 표시가 필요하면 Goal 노드 스타일로 대신) · 머리에 flowchart init 지시문
    - 기존 규약 보존: 노드 id `P{id}`(세션 배지·hover JS) 불변, 숨김(Issue574)·미할당 목록 불변
    - 검증: 현행 `Projects.md` 로 viewBox 폭 ≤ 1675(축소 없음) · 노드 점유율 v2 대비 상승 · hub 캡처

## Issue578: hub /mq 스케줄 탭 발화 누락 표시 — 가동 중 누락(⚠)·꺼짐 누락 배지 + 최근 기대·발화 요약 (prj3#Issue775 후속) (해결: 2026-09-28, commit: <commit>) ✅
* 목적: prj3#Issue775(<commit>)가 `schedule.sh status --json` 에 발화 누락 판정(`events[].missed`·최상위 `missed`)을 더했다. 스케줄 탭은 «다음 실행» 만 보여 줘, 예정 시각에 **안 돈 것**이 화면에 드러나지 않는다(2026-09-28 prj3 세션 통지 — 이슈후보에서 승격)
* 구현 명세:
    - 스케줄 행 «상태» 칸 + 이벤트 상세표에 누락 배지: `up` 이 있으면 ⚠ 빨강 «누락 N», `off` 만 있으면 회색 «꺼짐 누락 N» · title 에 슬롯 시각·원인 목록
    - 부제에 «최근 {hours}h 기대 {expected} · 발화 {fired}» + 누락이 있으면 «⚠ 누락 N(가동중 a · 꺼짐 b)»
    - TDD(red 먼저): 서빙 스크립트 `renderSchedule()` 을 node 로 실행해 배지·요약 렌더 단언

## Issue574: projects-map 숨김 표기 — 일부러 안 그리는 프로젝트가 «미할당(목적 없음)» 상자에 섞인다 (해결: 2026-09-28, commit: <commit>) ✅
* 목적: 사용자가 맵을 **프로젝트 단위로 간추리려고** 표시하지 않을 프로젝트 11건을 지정했다. 트리에서 빼면 그래프에서는 사라지지만, 완전성 보장이 이들을 `미할당 11건` 상자로 되살려 *"아직 어느 목적에도 붙지 않은 프로젝트 — 목적 미할당 신호"* 라고 표시한다. **숨김**과 **목적 없음**이 한 자리에 섞여 미할당 신호가 오염되고, 숨긴 것도 계속 보인다
* 구현 명세:
    - 표기 후보: `# Project Map` 안 `### 숨김` 절(렌더 제외 맵) 또는 노드 접두 표기. 숨김 목록은 완전성 계산에 넣어 `미할당` 에 뜨지 않게 하고, 필요하면 다이어그램 아래 별도 «숨김 N건» 접힘 목록으로 둔다
    - 숨김 표기 문법은 [projects-map-design.md](_doc_arch/projects-map-design.md) «표기 규칙» 에 추가 · `.claude`·`.agents` 사본 둘 다
    - red 먼저: 숨김 절에 적은 id 가 `미할당` 목록에 **없음**을 단언하는 테스트 → 현행 실패 확인 후 구현
    - 이관: 위 11건을 숨김 절로 옮겨 `미할당 0건` 이 되는지 확인

## Issue573: projects-map 한글 맵 이름 subgraph id 충돌 — 글자 수가 같은 서브맵이 한 박스로 합쳐진다 (해결: 2026-09-28, commit: <commit>) ✅
* 목적: `Projects.md` 서브맵 `### 생애 판정` 을 추가하자 `### 강의_과목` 과 **한 박스로 합쳐져** 렌더된다. 두 맵 이름이 모두 5글자라 subgraph id 가 같아지기 때문이다. 앞으로 한글 맵이 늘수록 같은 길이끼리 계속 충돌한다
* 구현 명세:
    - 방향: 치환이 일어난 키에만 원문의 짧은 해시를 접미한다(ex: `SG_____` + `_{sha1[:6]}`). ASCII 키(`P9a`·`SGfApp`·`SGInfra`)는 그대로 두어 JS 규약을 건드리지 않는다
    - `.claude`·`.agents` 사본 둘 다(playlist #26 과 같은 이중 사본)
    - red 먼저: 같은 길이 한글 맵 2개를 가진 임시 소스로 subgraph id 가 서로 다름을 단언 → 현행 실패 확인 후 수정. `tdd/playlist.md` 에 재현 목표 1행
    - 검증: 현행 `Projects.md` 재생성 시 subgraph 8개 · hub `/projects-map` 에서 `생애 판정`·`강의_과목` 이 별개 박스

## Issue576: fbot-bootstrap 이 prj3 정본이 있는 머신에 그림자 policy 사본을 만든다 — 로더 1순위라 정본을 가린다 (해결: 2026-09-28, commit: <commit>) ✅
* 목적: prj3#Issue755 관측·prj3#Issue757 스위치 켜기 중 확정. 2026-09-27 18:41 `sh/fbot-bootstrap.sh` 가 운영 aoa 폴더(`AOA_MEMORY_DIR`=`~/_git/___common/data/aoa`)에 템플릿으로 `policy.yml` 을 만들었다. fbot 로더는 «aoa 폴더 → prj3 정본 → policy_org» 순이라 이 사본이 prj3 정본(`~/.claude/data/aoa/policy.yml`, Issue626 이관)을 가린다 — prj3 정책 개정(`fbot_dispatch_repeat_hourly_limit` 등)이 운영에 안 닿고, 새 스위치(`fbot_manager_multibody`)도 켜지지 않는다
* depends: prj3#Issue757
* 구현 명세:
    - `sh/fbot-bootstrap.sh` 3단계 앞: 정본 판정(`$HOME/.claude/data/aoa/policy.yml` 존재 · aoa 폴더 실경로 ≠ 정본 폴더 실경로) → 건너뜀 + 사본 경고
    - 검증: `scripts/test_bootstrap_policy_shadow_issue576.sh`(red 먼저) · 기존 `test_decision_policy_seed_issue566.sh` 불변

## Issue575: hub 핀봇 카드·타임라인에 관리직 몸체 표시 — 한 관리직의 여러 몸체를 구분 (prj3#Issue757 T15 ⑦) (해결: 2026-09-28, commit: <commit>) ✅
* 목적: prj3#Issue757 T15 — 관리직(총괄·팀장)은 지휘 흐름마다 몸체가 하나씩 뜬다(몸체 원장 `fbot_body`). 봇 행은 몸체들의 사영이라 카드의 «세션» 칸은 최근 몸체 하나만 보여 준다 — 몇 개의 몸체가 어떤 흐름을 쥐고 있는지 화면에서 보이지 않는다. 사용자 승인(2026-09-28)
* depends: prj3#Issue757
* 구현 명세:
    - IO: `_fbot_board_data` 가 살아 있는 몸체(open · lease 유효)를 읽어 `_fbot_board_payload(bodies=)` 로 넘긴다
    - payload: `bots[bid].bodies = [{session, flow, state, started_at}]`(최근 순) · 이벤트·job payload 에 `by_session`·`by_flow` 통과
    - 카드: 몸체 2개 이상이면 «몸체 N» 줄에 흐름·상태 · 관리직 타임라인 항목에 몸체 표지(세션 앞 8자)
    - 검증: `test_fbot_bodies_issue575.py`(red 먼저) · hub `test_*.py` 전건 · 매니페스트

## Issue568: /mq 「🔨 작업 중 · 🙋 내 차례 · ⏳ 대기」 구분 표시 + [진행] 클릭 즉시 대상 prj 기동 (prj3#Issue770 추적) (해결: 2026-09-28, commit: <commit>, <commit>) ✅
* 목적: 사용자 지적(2026-09-28) — `/mq-doc?id=<commit>-113830-001`(기다려야 함)과 `<commit>-120452-001`(진행 중이어야 함)이 화면에서 똑같이 `in_progress` 주황 배지라 구분되지 않고, [진행] 을 눌러도 대상 prj 에서 아무것도 시작되지 않는다. 상태 어휘·승인 판정·대상 prj·기동 helper 는 큐 정본인 prj3#Issue770 몫이고, 여기는 prj1 이 소유한 화면과 [진행] 배선이다
* depends: prj3#Issue770
* 구현 명세:
    - **배지 3색**: 🔨 작업 중(주황 — 현행 + 경과) · 🙋 내 차례(빨강, `needs_human` 존재 시, 목록 **최상단 고정**, 체크리스트 펼침) · ⏳ 대기(회색, `wait_for` + `recheck_ts` 표시, 경과 배지 없음). `/mq-doc` «정보» 표에도 같은 표기와 `대기 조건`·`재확인`·`승인`·`대상 prj` 행 추가(`_mq_item_md` `:3222`)
    - **버튼**: ⏳ 항목 [▶ 재개] · 🔨 항목 [⏸ 대기로](사유·재확인일 입력) · 🙋 체크리스트 항목별 [승인]. 모두 prj3 helper 경유(큐 파일 직접 쓰기 금지)
    - **[진행] 즉시 기동**: start 처리 직후 hub 가 prj3 `aoa-mq-progress.sh launch <id>` 호출 → 결과(기동 cwd·세션 id·거부 사유)를 행에 즉시 표시. 대상 cwd 에 살아 있는 세션이 있으면 기동 대신 그 세션으로 전달하고 `/open-session` 링크를 세운다(`_mq_claimed_session` `:2934` 재사용)
    - 회귀 테스트(red 먼저): `test_mq_render_issue521.js` 계열로 3배지·버튼 조건, `test_mq_doc_issue565.py` 에 정보 행 추가 케이스, [진행]→launch 호출 목(mock) 테스트
    - 실례 2건으로 수용 확인: 113830 → ⏳(재확인 09-29 09:00) · 120452 → [진행] 시 prj16 cwd 에서 기동, 세션 몫 수행 후 🙋 (스크린샷 선정·Connect 제출·privacy 게시)

## Issue543: 출고 TDD 강화 — 격리 worktree R1·G4→R2·네이티브 머신·출고 후 검증 (해결: 2026-09-28, commit: <commit>, <commit>, <commit>, <commit>, <commit> — 잔여 M4·M5 prj8#Issue2 이관) ✅
* 목적: G3 기록 12/12 `dirty: yes` 로 지금 deploy 하면 G4 가 항상 막힌다. prj8 배포·push 절차와 mac(다른 머신)·linux·win 설치 검증이 출고 전 TDD 로 고정돼 있지 않다(사용자 지적 2·3, prj3#Issue715 정합)
* depends: prj3#Issue726
* 구현 명세:
    - M0 격리 worktree 실행기(기록은 본 작업트리로) → M1 드라이버 `tdd/run-release.sh`·md 증거 → M2 R2 배선 → M3 원격 러너(laptop·gpu-server) → M4 win11 → M5 P1~P3
    - 검증: 각 마일스톤 red 재현 후 green (task 파일 완료 조건)

## Issue556: fpm-core Apache-2.0 번들 전파(prj8·prj20) + prj20 README 예외 줄 교체 — Issue550 후속 (해결: 2026-09-28, commit: <commit>, <commit> — 잔여 prj8#Issue1·prj20#Issue13 이관) ✅
* 목적: Issue550 이 원천 `plugins/fpm-core/.claude-plugin/plugin.json` 을 Apache-2.0 으로 고쳤지만 미러 2곳은 아직 PolyForm NC 다. 전파는 원천에서만 한다(미러 직접 수정 금지 — Issue550 상세). forward 는 `release/*` 에서 G2 dry-run 이라 이 세션에서 반출할 수 없었다
* depends: Issue550
* 구현 명세:
    - 트리거: fpm 다음 출고(main 병합 + forward/deploy)
    - 검증: prj8·prj20 사본의 `plugin.json` `license` = `Apache-2.0` · `gen-integrity-manifest.sh --check --bundle <미러>/plugins/fpm-core` OK · prj20 README 예외 줄 교체

## Issue572: 핀봇 비실행 원칙 prj1 측 — fbot 데이터 번들 동기(조직 선언 스윕·신설 매뉴얼 seed) + hub 카드 요청 버튼 관리직 한정 (prj3#Issue757 추적) (해결: 2026-09-28, commit: <commit>, <commit>)
* 목적: prj3#Issue757(총괄·팀장은 일을 직접 하지 않는다 — 사람 지시는 총괄·팀장만 받는다) 의 prj1 측. 사용자 승인(2026-09-28 «승인함 진행. 단, prj1의 세션 검토»)
* depends: prj3#Issue757
* 구현 명세:
    - `scripts/fpm-bundle-sync.sh` — 번들에 이미 있는 `data/fbot/org/_hq.yml`·`org/_template/*`·`manuals/ref/*` 이름 일치 스윕 추가. ⚠️ 번들의 사용자 prj 인스턴스(`org/<N>.yml`, prj3#Issue559 편입)는 대상 아님(범위 밖 — 공개 경계 판단은 별건)
    - 신설 매뉴얼 9종 + `ref/` 2종 수동 seed(«신규 편입은 수동» 원칙) → 이후 스윕이 따라간다 · 무결성 매니페스트에 신규 파일 명시(`FPM_MANIFEST_EXTRA`)
    - hub: «요청 보내기» 조건 `mgr` → 총괄·팀장(`nonexec`) · «재기동 요청(wake)» 총괄·팀장 카드만 · 워커 카드엔 «팀장에게 요청» 안내
    - TDD(red 먼저): `scripts/test_bundle_sync_fbot_data_issue572.sh`(스윕 대상·인스턴스 무접촉·--check 고지) · hub 카드 버튼 조건 테스트 · `tdd/playlist.md` 행

## Issue561: 핀봇 질문 상향 중계 prj1 측 — 번들 동기 + hub 카드 «❓ 질문 대기» 답변 UI (prj3#Issue749 추적) (해결: 2026-09-28, commit: <commit>, <commit>, <commit>, <commit>, <commit>) ✅
* 목적: 사용자 요청(2026-09-28 `/dev`) — 나래가 팀장에게 일을 시키고 팀원이 AskUserQuestion 상황을 만나면 질문이 **사람에게 의뢰를 받은 세션**으로 올라가 거기서 사람에게 물을 수 있어야 한다. 핵심(포착·라우팅·배분 `blocked(question)`·재개)은 fbot 훅 SSOT 인 prj3 몫이라 prj3#Issue749 로 등록했다(사용자 결정 2026-09-28 «prj3 이슈 + prj1 추적»). 여기는 prj1 이 소유한 두 가지 — 번들 사본과 hub 답변 창구
* depends: prj3#Issue749
* 구현 명세:
    - 번들 동기: `scripts/fpm-bundle-sync.sh` → `--check` 표류 0 · md5 일치 확인 후 `Chore(bundle): prj3#Issue749 …` 커밋
    - hub 카드: 배분이 `blocked` + `payload.blocked_by=question` 인 워커 카드에 «❓ 질문 대기» 칩 · 수신 매니저 카드 인박스 목록에서 `kind=question` 항목은 질문·선택지를 렌더하고 선택지 버튼 + 자유 입력 «답하기» 제공
    - `POST /fbot-inbox-reply` — `fbot-inbox.py reply <qid> --status done --body <답> --by hub:<사람>` 얇은 래퍼(판정·재개는 prj3 `reply` 가 한다 — 서버에 복제 금지). `_handle_fbot_inbox_send()` 와 같은 경로 해석·503 폴백
    - TDD(red 먼저): `services/hub/test_fbot_question_issue561.js`(또는 py) — 칩 렌더·선택지 버튼·reply POST 인자 · `test_fbot_inbox_badge.py` 회귀 유지 · `tdd/playlist.md` 행 추가

## Issue566: fpm-bundle-sync 가 data/decision-authority.yml 을 동반하지 않음 — 번들 동기 후 플러그인 사용자의 [컨펌] 전건 거부 (해결: 2026-09-28, commit: <commit>) ✅
* 목적: prj3#Issue756 이 mq 등록 helper(`aoa-mq-enqueue.sh`)에 `[컨펌] [H:<분류>]` 게이트를 넣었고, 게이트는 정책 파일 `~/.claude/data/decision-authority.yml` 을 읽는다(부재 시 fail-loud). `scripts/fpm-bundle-sync.sh` 는 manuals·icons 만 동기해(`:219-220`) helper 만 번들에 실리면 플러그인 사용자 머신에서 모든 `[컨펌]` 이 exit 1 로 거부된다
* 구현 명세:
    - `fpm-bundle-sync.sh` 동기 목록에 `data/decision-authority.yml` 추가 → `--check` 로 표류 0 확인 · 다음 출고(Issue556) 전 동기
    - 원안 정정(2026-09-28 착수 실측): **번들에 싣는 것만으로는 소비자에게 닿지 않는다.** helper 는 번들이 아니라 repo `mcp/aoa-mq/` 로 배송되고, 번들 훅·helper 모두 `$HOME/.claude/data/…` 를 읽는다. 소비자 머신에서 그 자리를 채우는 주체는 `sh/fbot-bootstrap.sh`(install.sh 가 호출) 하나뿐이다 → 원본은 repo 템플릿으로, 배치는 bootstrap 이
    - `scripts/fpm-bundle-sync.sh`: `sync_file data/template/decision-authority.yml ← ~/.claude/data/decision-authority.yml` (aoa-policy.default.yml 과 같은 템플릿 자리, Issue449) — helper(mcp/aoa-mq)와 같은 커밋으로 나가야 한다는 주석
    - `sh/fbot-bootstrap.sh` 4단계: `${AOA_DECISION_POLICY:-~/.claude/data/decision-authority.yml}`(helper 와 같은 해석) 부재 시에만 템플릿 복사 · 존재하면 불변(키 병합 안 함 — H 분류 목록은 운영자의 방침이라 템플릿 값을 덧붙이면 방침을 몰래 넓힌다) · 템플릿 부재는 fail-loud exit 1
    - 동기: `--only data/template/decision-authority.yml` + `--only mcp/aoa-mq`(prj3#Issue756 산출 3건 — 게이트 helper·server.py·게이트 테스트)를 이 커밋에 함께 싣는다
    - 배포 케이스 `decision-policy-template-tracked`(tdd/cases/deploy.yml) — 저작 머신은 prj3 추적 파일이 늘 있어 존재 검사로는 통과하므로 **git 추적**을 본다 · 재생목록 #51 `decision-policy-shipped` · #5 케이스 17건
    - TDD: red — `scripts/test_decision_policy_seed_issue566.sh` 7 실패(템플릿 미동기·--check 무고지·bootstrap 미seed·배송 helper 게이트 없음) → green — 10/10 · 회귀 `test_bundle_sync_no_clobber.sh` 10/10 · `mcp/aoa-mq/test-aoa-mq-confirm-gate.sh` 18/0 · 배포 케이스 red(UNTRACKED) → 커밋 후 재실행
    - 커밋 중 발견·수정: tagcheck 훅이 동기 사본 `mcp/aoa-mq/test-aoa-mq-confirm-gate.sh:37` 의 prj3 번호로 커밋 거부 — 제외가 번들(`plugins/`, Issue364)에만 걸리고 같은 동기 스크립트의 두 번째 목적지 `mcp/<유닛>/` 에는 없었다(판정 한쪽만 갱신). `scripts/precommit-tagcheck.py` 가 `fpm-bundle-sync.sh` 의 `sync_mcp_unit` 선언에서 제외 접두를 파생(목록 복제 없음 · `mcp/server.py` 는 계속 검사). TDD: red — `scripts/test_tagcheck_sync_dest_issue566.py` 3 실패 → green 7/7
    - TDD(종결): 전체 · local — red 7 → green 10/10 · tagcheck red 3 → green 7/7 · 재생목록 전 행(HEAD `<commit>`) pass 48·fail 1·skip 5 — fail #25 는 이 이슈와 무관(Issue561 번들 동기 회귀, `<commit>` 복구 후 7/7) · 배포 케이스 17/17

## Issue571: 핀봇 조직도 보드 요약 배지 — 상태·열린 배분·교착·자리 배지도 클릭하면 목록 ✅
* 목적: 사용자 요청(2026-09-28 `/dev`, 스크린샷) — 보드 탭 요약 바에서 인박스·미종결은 누르면 내용이 나오는데(prj1#Issue557) «작업중·수신대기·완료대기·출근중·퇴근·열린 배분»(+교착·자리·공석·스폰 대기)은 `<span>` 이라 숫자만 보이고 무엇이 그 수인지 확인할 길이 없다
* 구현 명세:
    - 패널 일반화: `state.chip`(열린 배지 키 1개) + 공용 패널 1개. 인박스도 이 경로로 합류(같은 배지 재클릭 = 접기, 다른 배지 = 전환)
    - 순수 함수 `chipRows(data, key)` — 상태 키(`working`…`checkout`)는 그 상태 봇, `open_dispatch` 는 열린 배분, `deadlocks` 는 ⛔ hard(명부에 없음 고아 + 순환), `spawning` 은 스폰 대기, `seats` 는 공석 자리. **행 수 = 배지 수**(summary 와 같은 기준)
    - 항목 클릭: 봇 → 자리 선택 + 조직도 포커스(인박스 행과 같은 착지) · 배분 → `selJob` · 공석 → 그 자리 선택
    - TDD(red 먼저): `services/hub/test_fbot_chip_panel_issue571.py` — 서빙 JS 의 `chipRows` 를 node 로 실행해 키별 행 수 = summary 수 · 배지가 전부 `data-go` 버튼 · `test_fbot_inbox_badge.py` 회귀 유지

## Issue569: hub mermaid 가 라벨 속 `x@` 하나로 통째로 오류 박스가 된다 — 부동 CDN 태그 + 무방비 렌더 ✅
* 목적: fWarrange 라이브 뷰(`/s/…/live`) 문서의 flowchart 가 «Syntax error» 폭탄으로 대체됐다(사용자 신고). 라벨 `C[%@ ↔ %lld 불일치]` 한 줄이 원인이다. 같은 계열(라벨 문자 하나로 다이어그램 전체 소실)이 prj3#Issue183·prj3#Issue733 에 이어 세 번째이고, 둘 다 작성 룰 보강으로만 막았다
* 구현 명세:
    - `md_shell.py` 에 공용 `MERMAID_JS`(한 벌) — `quoteLabels`(flowchart/graph 의 따옴표 없는 노드·edge 라벨을 `"…"` 로) · `plan`(파싱 OK → 그대로 / 실패 → 따옴표 보정 후 재파싱 OK → 보정본 / 여전히 실패 → 원문 코드블록 + 오류 한 줄) · `run`(직렬화)
    - 유효한 다이어그램은 **건드리지 않는다** — 보정은 파싱이 실패했을 때만, 보정본이 파싱될 때만 채택
    - `CDN_MERMAID` 를 정확 버전(현 서빙본 11.17.2)으로 고정 — 오늘 동작 변화 0, 이후 문법 변경은 의식적 bump 로만
    - `server.py` `MERMAID_RUNTIME` 은 `md_shell.CDN_MERMAID`·`MERMAID_JS` 로 조립 — 사본 제거
    - 검증: `test_mermaid_heal_issue569.js`(보정·판정 단위 + 두 런타임 단일 출처) red→green · 실 CDN 브라우저에서 보정본 렌더 · 신고 라이브 뷰 재확인

## Issue570: 핀봇 조직도 「승인 필요 액션」에서 컨펌할 수 없음 — 에스컬 판정 통일 + 사람 결정 대기 인라인 처리
* 목적: `/fbot-map` 봇 상세의 「승인 필요 액션 (mq [컨펌] · 사람 ACK 후 집행)」 칸을 사람이 **결정 대기 목록**으로 읽는데 누를 것이 없다(상비봇은 안내 1줄뿐). 옆의 빨간 「에스컬 8」 은 전부 이미 수락된 요청이라 거짓 경보다. 사람은 무엇을 어디서 답해야 하는지 모른 채 봇이 멈춘 것으로 본다(사용자 지적 2026-09-28 — *"이거 어떻게 컨펌하나? … 계속 멈춰있게 됨"*)
* 구현 명세:
    - ① 에스컬 = `escalated_at ∧ result IS NULL` 로 통일: 봇별 `escalated` 집계 SQL · 요청 job `problem` · `work.deferred(unaccepted)` 가 같은 기준을 쓴다
    - ② 봇 상세에 「사람 결정 대기」 칸 신설 — mq 미종결 중 `[컨펌]` ∧ `source` 가 그 봇인 항목을 싣고, 행마다 **승인·거절 버튼**(기존 `/mq-ack` 계약 그대로, 새 종결 경로 없음)과 문서 링크(`/mq-doc`). 없으면 *"이 봇이 기다리는 사람 결정 없음"* 을 명시
    - ③ 기존 칸은 「관리 요청 올리기 (→ mq [컨펌])」 로 이름을 바꿔 결정 대기 목록으로 오독되지 않게 한다
    - ④ 열린 요청은 원장 로드의 7일·400건 상한과 무관하게 따로 싣는다(`_fbot_extra_jobs`). 실측 — 이벤트가 7일 1,780건이라 400건이 3.5시간치(09:41 이후)로 줄어 나래의 열린 요청 18건이 「받은 일 0」 으로 사라졌다. 기다리는 일이 안 보이면 멈춘 이유도 안 보인다
    - 검증: 순수 함수 단위 테스트(에스컬 판정·결정 대기 매칭·상한 밖 열린 요청) red → green, 실서버 `/fbot-map.json` 에서 나래 `escalated` 0 확인
    - 범위 밖(prj3 이관): 매니저가 수락하면서 *"사용자 확인 후 착수"* 로 미룬 요청이 `[컨펌]` 으로 올라가지 않아 조용히 멈추는 규약 결손 → prj3#Issue773 (`fbotreq-<commit>-<commit>`) — hub 가 산문을 해석해 잡을 일이 아니다

## Issue565: /mq 큐 탭 — 📋 mq ID 메뉴(스케줄·잡과 같은 꼴) + 내용 클릭 → 문서 뷰(md-doc 셸) + 처리 버튼 이모지 ✅
* 목적: 큐 탭에는 mq 번호를 복사할 길이 없다(스케줄·잡 탭은 📋 메뉴가 있다 — Issue540·558). 또 내용 열은 `esc()` 로 개행까지 뭉개 한 덩어리 산문으로 보인다 — `1) … 2) …` 번호 목록·`①②③` 하위 항목이 있는 결정 묶음은 특히 읽기 어렵다(사용자 요청, 스크린샷 `<commit>-102923-001`)
* 구현 명세:
    - 서버: `GET /mq-doc?id=<id>` — id 형식 검증(경로 탈출 차단) → `queue/`·`queue_done/` 의 `<id>.json` 직접 조회(종결 40건 한도 밖도 열림) → `_mq_item_md()` 가 md 조립 → `_send_md_html()`
    - `_mq_item_md()`: 첫 줄 = 제목(` — ` 앞, 선두 `[태그]` 는 칩) · 메타 표(ID·상태·마감·등록·출처·질의) · 본문 줄 `N)` → 번호 목록, `①…` → 하위 불릿, 번호 없는 긴 산문은 문장 단위 불릿 · 진행 3종(집은 주체·진행·결과) 절 · `prjN#IssueM` → `/issue` 링크, 본문 속 mq id → `/mq-doc` 링크
    - 화면: 내용 본문 클릭(텍스트 선택 중·링크·버튼 클릭 제외) → 새 탭 `/mq-doc` · 📋 메뉴 = mq ID 복사 · 내용 복사 · 문서로 보기 · 문서 링크 복사
    - TDD(red 먼저): `test_mq_doc_issue565.py`(md 조립·id 검증·조회) + `test_mq_id_menu_issue565.js`(행 📋·본문 링크·메뉴 항목) · 재생목록 행 추가

## Issue567: install.sh 완료 안내 heredoc 의 백틱이 명령으로 실행된다 — `python3 server.py` 가 호출 위치에서 돈다 ✅
* 목적: Issue543 M3 네이티브 실측(host·host 둘 다)의 샌드박스 로그에 `python3: can't open file '…/src/server.py'` 가 찍혔다. `sh/install.sh` «5. 안내» 가 `cat <<EOF`(따옴표 없는 heredoc — `$REPO_DIR` 전개용)인데 본문에 `` `python3 server.py` `` 를 백틱으로 적어, 설치할 때마다 **호출한 셸의 cwd 에서 그 명령을 실행**한다. 안내 문구에서는 그 부분이 빠진다
* 구현 명세:
    - 백틱 이스케이프(`\``) — heredoc 은 `$REPO_DIR` 전개가 필요해 따옴표 heredoc 으로 바꿀 수 없다
    - TDD(red 먼저): `scripts/test_install_heredoc_backtick.sh` — ① `server.py` 스텁(표식 파일 생성)이 있는 cwd 에서 샌드박스 install → 스텁 미실행 ② 안내 출력에 `` `python3 server.py` `` 문자 그대로 ③ 정적 검사: `sh/*.sh` 의 따옴표 없는 heredoc 본문에 비이스케이프 백틱 0 · 재생목록 행 추가

## Issue564: claude CLI 판정이 7곳으로 갈림 — 공식 설치 경로 `~/.local/bin` 을 케이스·install·uninstall·check 가 못 찾는다 ✅
* 목적: Issue543 M3 원격 러너의 첫 네이티브 실측(host, 2026-09-28)에서 `claude-cli-available` 이 FAIL(`MISSING`) — host 에는 `~/.local/bin/claude`(공식 네이티브 설치 경로)가 **있다**. SSH 비대화 PATH 에 없을 뿐이다. 같은 결함을 `sh/update.sh` 는 prj3#Issue467(2026-08-30)에서 관례 경로 4개 탐색으로 고쳤는데, **나머지 판정 지점은 한쪽만 갱신된 채 갈라져** 있다
* 구현 명세:
    - 해석 단일 지점 `sh/fpm-claude-bin.sh` — `fpm_resolve_claude`(`sh/fbot-python.sh` 와 같은 꼴). 후보: PATH → `~/.local/bin` → `~/.claude/local` → `/opt/homebrew/bin` → `/usr/local/bin` → `/usr/bin` → nvm 최신. 채택 = 실행 가능. PATH 밖에서 찾으면 그 디렉토리를 PATH 앞에 붙여 기존 `claude …` 호출을 그대로 살린다(호출부 무변경). CLI 모드 `bash sh/fpm-claude-bin.sh` = 경로 출력(대화 셸 PATH 를 건드리지 않아야 하는 fpm_function.sh 용)
    - 7곳 전부 이 해석기로 교체 · 케이스도 같은 해석기를 부른다(케이스와 실행체의 판정이 다시 갈리지 않게)
    - TDD(red 먼저): `scripts/test_claude_bin_resolve.sh` — 해석기 후보·우선순위·실행 불가 제외·전멸 rc 1 + **claude 가 PATH 밖(`$HOME/.local/bin`)에만 있는 샌드박스에서 install.sh 가 SCAR 를 건너뛰지 않는다** · 재생목록 행 추가
    - 검증: host 원격 러너 재실측에서 `claude-cli-available` ✅

## Issue562: /mq alert 버튼 단일화 — 통지(done_unacked)는 «확인» 하나로, 후속 없음으로 종결 (prj3#Issue750 후속) ✅
* 목적: 사용자 지적(2026-09-27, `/mq` 스크린샷) — *«어짜피 확인 아님 버림인데, 둘 차이도 미묘함»*. 통지 항목에 [확인]·[버림] 두 버튼이 있으나 사람이 읽고 닫는 동작은 하나다. 실측으로는 차이가 **있다** — 그런데 그 차이가 사용자 의도와 반대 방향이다
* depends: prj3#Issue750
* 구현 명세:
    - `notice` 분기 버튼을 [확인] 하나로. 종결 action 은 «후속 없음» 으로 기록되게 한다 — 택1: ① 버튼이 `dismiss` 를 호출(라벨만 확인) ② prj3 정책 `handoff_no_followup_actions` 에 `acked_done` 추가(prj3 이슈 필요 — 정책 SSOT 가 prj3). ② 가 의미상 정확하나 repo 가 갈린다 — 착수 시 결정
    - 후속이 필요한 통지는 [확인] 대신 [진행]·[mq-handoff] 경로가 이미 있다 — 이 경로는 건드리지 않는다
    - 검증: `/mq` 통지 행 버튼 1개 · 누른 뒤 handoff 가 `z_consumed/` 로 이관(승격 대상 아님) · 기존 `[컨펌]`·예약 행 버튼 불변

## Issue560: hub 핀봇 현황 배치 — 큰 조직만 세로로 길고 옆 열이 비는 문제 ✅
* 목적: 사용자 요청(2026-09-28, `/hub` 스크린샷) — 조직 그룹(Issue547) 하나가 `.grid` **한 칸**이라, 활성 10 인 `claude 팀장핀봇` 그룹은 카드 10장이 한 열로 내려가고 활성 1 인 나래·pm 그룹 열은 카드 1장 아래가 통째로 빈다. 카드 수와 무관하게 그룹 폭이 같은 것이 원인
* 구현 명세:
    - 그룹 폭 = 활성 카드 수(열 수로 클램프) — `span min(k, C)`. 그룹 안 카드는 같은 열 폭의 내부 grid 로 가로 배치 → 활성 10 그룹은 3열×4행, 나래·pm 은 한 줄에 나란히
    - `#bots-grid` 는 `auto-fill` + `grid-auto-flow: row dense` — 빈 칸을 작은 그룹이 메우고, 그룹 1개일 때 카드가 전폭으로 늘어나지 않는다(카드 폭 일관)
    - 열 수 C 는 렌더 직후·ResizeObserver 로 계산(`gridTemplateColumns` 트랙 수). 접힌 섹션(`none`)은 건너뛴다
    - TDD: `test_bot_layout_issue560.py` red 먼저(원문 JS 추출·node 실행) · Issue402·546·547 회귀 유지 · `tdd/playlist.md` 행 추가

## Issue558: /mq 잡 탭 📋 잡 ID 팝업 — 스케줄 탭(Issue540)과 같은 꼴 + 부가 기능 ✅
* 목적: 사용자 요청(2026-09-27·28, `/mq?tab=schedule` 팝업 스크린샷) — 스케줄 탭 행에는 📋 팝업(스케줄 ID 복사·실행 명령 복사·지금 실행·설명·잡 열기)이 있는데 잡 탭에는 잡 ID 를 복사할 길이 없다. 잡 이름은 CLI `schedule.sh dispatch --job <이름>`·큐 `job:` 필드가 그대로 쓰는 식별자다
* 구현 명세:
    - 잡 행 액션 열 맨 앞에 `📋`(`.sid-copy` · `data-kind="job"`) — `.agrid` 6버튼(Issue554)은 그대로
    - `jobMenuOpen()` — 같은 `#sch-menu` 재사용. 머리 = 잡 이름 · «📋 잡 ID 복사» · «⌨️ 실행 명령 복사»(`bash ~/.claude/hooks/schedule.sh dispatch --job <이름>`) · «▶ 지금 실행»(confirm) · «✎ 설명 추가/수정»(시스템 잡 disabled) · «🗓 스케줄 보기 (N)»(스케줄 탭 «🧩 잡 열기» 의 짝)
    - 메뉴 위치 계산은 `schMenuPlace()` 로 뽑아 두 메뉴가 공유 · hover-intent 위임은 `idMenuOpen()` 한 곳에서 `data-kind` 로 가른다
    - TDD: `test_mq_job_id_issue558.js` red 먼저 · Issue554 판정 «시스템 잡 액션 없음» → «📋 만» 계약 갱신 · Issue549·555·521 회귀 유지 · `tdd/playlist.md` 행 추가

## Issue544: dashboard(board) 자동 검증 3층 — L1 단위·L2 headless 시나리오·L3 실 worker ✅
* 목적: board 시나리오 s1~s9 는 수동 확인 기록뿐이고 TDD 재생목록에 board 항목 0건이다(사용자 지적 1)
* depends: prj3#Issue727
* 구현 명세:
    - M0 기존 3종 등재 → M1 L1 신규 3종(prj3) → M2 격리 하네스·`tdd/cases/board.yml` → M3 실 worker E2E(`tdd/release.md` 7행)
    - 검증: 운영 tmux·hub(9876) 무접촉 음성 검증 포함

## Issue557: 핀봇 보드 «미종결·인박스» 배지를 목록으로 잇는다 — 누르면 미종결 배너로 이동·매니저별 인박스 요청 펼침 ✅
* 목적: 보드 요약 바의 «미종결 N · 인박스 N» 배지가 숫자만 보이고 눌러도 아무 데도 안 간다(사용자 질의 2026-09-27 «사용자가 어떻게 확인하나»). 미종결은 상단 노란 배너에 목록이 있으나 배지와 연결이 없고, 인박스는 누구 앞인지조차 안 보여 매니저를 하나씩 눌러 봐야 한다 — 인박스 전체 목록 자체가 없다
* 구현 명세:
    - 서버: `_fbot_board_data` 가 인박스 수와 **같은 쿼리**로 행을 모아 `_fbot_board_payload(inbox_items=)` 에 넘기고, payload `inbox` 배열(id·owner·owner_title·from·body·ts·escalated)로 싣는다 — 수(`summary.inbox_open`)와 목록이 같은 기준
    - 화면: 미종결 배지 클릭 → 상단 미종결 배너로 스크롤·강조. 인박스 배지 클릭 → 요약 바 아래 패널 토글, 매니저별로 묶어 경과·보낸 이·요지 표시, 행 클릭 → 그 매니저 선택
    - TDD: `services/hub/test_fbot_inbox_badge.py` red → green
    - TDD: red — 12 FAIL(payload inbox 키·배지 data-go·패널 부재) → 실측 후 2단언 추가 red 2 → green 14 passed · 기존 hub 테스트 4종 135·274·16·6 passed
    - 실측(ego-browser): `scrollIntoView({behavior:"smooth"})` 는 2초 뒤에도 0px — 즉시 스크롤로 교체. 요약 바가 SSE·폴링마다 5초 1회 교체돼 클릭 순간 요소가 바뀜 — 직전 문자열과 같으면 건너뜀(6초 0회). 원장 무변경 클라이언트 주입으로 목록 렌더·행 클릭(`sel=hq/hq-chief-1&job=…`) 확인

## Issue550: `Projects.md` license 열 신설 + prj8 fpm PolyForm NC → Apache-2.0 (prj6#Issue17 집행) ✅
* 목적: prj6 정본(license-profiles.md)의 집행 두 건 — 레지스트리 열은 prj1 소유(조항 1)이고, fpm 은 Issue.md 없는 공개 미러라 이슈를 여기 둔다
* 구현 명세:
    - 검증: `Projects.md` 소비처 파서 정상 · fpm 파일 5종 존재 · README 절 링크
    - 금지: `git push`(두 repo 모두 사용자가 push) · 기존 태그 변경
    - `Issue.md` 는 `sh/issue-tx.py stage --issues <N>` / `check` 경유 · 커밋 2건(prj1 hash · prj8 hash 둘 다 기록) 후 ✅ 이동

## Issue555: /mq 잡 탭 — 스텝을 2열로 독립(잡 | 스텝 | 최근 · 걸린 곳 | 액션) ✅
* 목적: 사용자 지적(2026-09-27, Issue554 반영 직후) — *"스텝은 두번째 컬럼으로 독립, 첫번째 컬럼에 내용이 너무 많음"*. Issue554 로 설명·상태 표시를 옮겼어도 1열에 이름 줄·스텝 칩·메타 줄이 남아 있다
* depends: Issue554
* 구현 명세:
    - `<td class="jsteps"><div class="jsteps-in">칩 · 메타</div></td>` — `.jsteps-in{width:max-content;max-width:22rem}` (칩은 기존 `.stp` 15rem 상한 유지)
    - thead `잡 | 스텝 | 최근 · 걸린 곳 | (액션)`
    - TDD: `test_mq_job_steps_col_issue555.js` red 먼저 — thead·셀 수·1열에 칩·메타 없음·2열에 칩·메타·폭 상한 규칙. Issue554 테스트는 열 번호 대신 셀 class 로 찾게 고쳐 성질(설명 이름 줄·걸린 곳 병합·상태 표시·버튼 grid)만 계속 지킨다. `tdd/playlist.md` 행 추가(`mq-job-steps-column`)
    - 검증: ego-browser 실화면 열 폭·가로 넘침

## Issue554: /mq 잡 탭 레이아웃 — 1열 정보 분산(설명 제목 옆 · 걸린 곳→최근 병합 · 상태 표시 이동 · 액션 2행) ✅
* 목적: 사용자 지적(2026-09-27, `/mq?tab=job` 주석 스크린샷) — 잡 행의 1열(잡 · 스텝)에 이름·설명·멈춤 표시·스텝·메타가 몰려 세로로 길고, 오른쪽 액션 6버튼이 한 줄로 가로 폭을 차지한다. 정보를 옆 열로 나누고 액션을 2행으로 접어 폭을 확보한다
* 구현 명세:
    - 열 구성 `잡 · 스텝 | 최근 · 걸린 곳 | (액션)` — 3열. 1열 = 이름 줄(이름 + 설명 + ✎) · 스텝 칩 · 메타
    - 2열 = `<div>최근</div><div class="jref">상태 표시 + 🗓 N · ⏰ N</div>`
    - 3열 = `.agrid`(`display:inline-grid; grid-template-columns:repeat(3,auto)`) 안에 6버튼 — 열 정렬된 2행
    - TDD: `test_mq_job_layout_issue554.js` red 먼저 — 서버가 내려준 스크립트를 vm 에서 실행해 thead·셀 수·이름 줄·상태/걸린 곳 순서·버튼 순서·grid 3열 규칙 판정. Issue549·521 회귀 유지. `tdd/playlist.md` 행 추가(`mq-job-layout-spread`)
    - 검증: ego-browser 캡처로 실화면 확인

## Issue553: hub 자리 해소 경로 connection 1개 관통 — prj3#Issue732 짝 (완료: 2026-09-27)
* 목적: prj3#Issue732 가 `fbot-org.py` 판정 함수에 `con=None` 관통 규약과 git 활동 캐시를 넣었다. hub 쪽 `_fbot_org_seats_compute`·`_org_all_scopes`·`_org_formed_cached` 가 connection 하나를 열어 넘겨야 요청당 sqlite 177회가 1회가 된다. Issue551 의 스냅샷 캐시는 «요청 비용을 끊는» 층이고, 이것은 «콜드 계산 자체를 싸게 하는» 층이다
* depends: prj3#Issue732

## Issue552: hub 홈 핀봇 명부가 해고·휴직자를 조직 구성원으로 센다 — 조직도와 재직 판정이 갈림 ✅
* 목적: 사용자 지시(2026-09-27) *"하나 제거. prj60"* — prj60 팀장 중복의 한쪽 `fbot-lead-issue4` 는 원장에서 **이미 해고(career·employment = terminated)** 인데 홈 명부(`_fbot_roster`)는 원장 전원을 실어 prj60 그룹 구성원·머리 후보로 계속 셌다. 조직도는 `_fbot_filter_career`(Issue451)로 휴직·해고를 빼므로 **같은 사실을 두 화면이 다르게 말한다**
* 구현 명세:
    - ⓐ `_fbot_retired(career)` 신설 = `career in ("leave", "terminated")`. `_fbot_filter_career` 가 이를 사용
    - ⓑ `_collect_bots`: 퇴역 행은 `bots_roster`·`bots_total` 에서 제외(활성 카드는 원래 상태 축으로 이미 빠짐)
    - TDD: `test_fbot_bots.py` 에 red 먼저 — 해고·휴직 봇이 roster 에 없고 total 에서 빠지며, 그룹 머리 후보도 아니다

## Issue547: hub 홈 핀봇 카드의 그룹 축을 루트 봇 → prj 조직으로 (조직도 org 탭과 축 일치) ✅
* 목적: 홈 카드는 Issue402 이후 루트 봇(부모 사슬 끝) 기준 그룹인데 원장의 `parent_bot_id` 는 55/60 이 `fbot-lead`(본사 팀장 자리)다 — 배분 체인 기록용 부모이지 조직 단위가 아니다. 결과 *"팀장핀봇 활성 1/56"* 한 그룹에 팀장 41·워커 15 가 전부 들어가 "어느 prj 가 무슨 일을 하나" 가 안 보인다 (Issue546 진단 문서 원인 B)
* depends: Issue546
* 구현 명세:
    - ⓐ 그룹 키 = `prj`(None 이면 본사 그룹 1개). 그룹 헤더 = 그 prj 의 팀장(`pm_bot` 판정과 같은 규칙 — role lead + prj) 호칭, 없으면 `prj{N}`
    - ⓑ 그룹 정렬은 `_org_scope_key`(hub 활성 세션과 같은 `_pid_sort_key`) 재사용
    - ⓒ *"활성 0 조직은 그리지 않는다"*(Issue611) 는 prj 단위로 그대로 적용
    - ⓓ 회귀: `test_fbot_bots.py`·`test_fbot_map_issue402.py` 의 root 기반 검사 재작성

## Issue551: 핀봇 조직도·보드 무한 로딩 — 요청마다 sqlite 177회·git 22회를 도는 자리 해소가 I/O 정체에 100배 증폭 → 스냅샷 캐시(single-flight·SWR) + 보드 JS 타임아웃 (완료: 2026-09-27)
* 목적: 2026-09-27 20:42 `/fbot-map#sel=7/ops-lead-1` 이 로딩에서 멈춤(사용자 신고). 실측 `/fbot-map`·`/fbot-map.json` 30~80초(완주 79.7초), 같은 순간 `/boards` 0.05초. 서버가 멈춘 게 아니라 조직 판정 경로가 I/O 정체에 비례해 느려졌고, 보드 JS `fetch` 에 타임아웃이 없어 스피너가 무한처럼 보였다. 진단 전문: `_doc_work/debug_TECH.md` 2026-09-27 항목
* 구현 명세:
    - `_fbot_org_seats(prj)` 를 **스냅샷 캐시** 로: 키 `prj`, TTL 60s + 조직 yml mtime 서명. **single-flight**(동시 요청은 한 계산을 공유) + **stale-while-revalidate**(만료 항목은 즉시 반환하고 배경 스레드가 갱신). 계산 본체는 `_fbot_org_seats_compute` 로 분리
    - `fbot-org.py` 는 mtime 이 바뀔 때만 `exec_module`(`_org_mod`). `_org_formed_invalidate`(해산 버튼) 가 스냅샷도 함께 비움. 기동 시 배경 예열 1회
    - 보드 JS `load()`: `AbortController` 20s → «서버 응답 지연» 표시 + 10s 후 재시도 (증상 가시화)
    - 검증: `test_fbot_org_cache_issue551.py` — 동시 6요청 계산 1회 · TTL 내 캐시 · 만료 시 즉시 반환+배경 갱신 · 해산 무효화 · 모듈 mtime 재로드 · JS 타임아웃 존재. hub 재기동 후 부하 재현(find×6+dd) 아래 `/fbot-map.json` 웜 <1s 확인

## Issue549: /mq 잡 탭 — 설명 인라인 추가·수정(✎ 설명) 스케줄 탭과 동일 UX ✅
* 목적: 사용자 요청(2026-09-27) — `/mq?tab=schedule` 행에는 ✎ 설명 버튼이 있어 프롬프트 한 번으로 스케줄 설명을 붙이는데, `/mq?tab=job` 은 잡 폼(✎ 수정)을 열어야만 설명을 고칠 수 있다. 잡 설명(«무엇을»)도 같은 한 번 클릭으로 붙인다
* 구현 명세:
    - ⓐ `renderJobs()` 잡 행의 설명 줄(`.jdesc`)에 사용자 잡 한정 `✎ 설명`(추가)·`✎`(수정) 버튼(`.mini.bnote` — hover 노출 CSS 공유) → `jobNote(name)`
    - ⓑ `jobNote(name)`: `prompt`(현재 desc 프리필) → 취소면 no-op · 200자 초과면 거부 · 그 외 `sPost({action:"job-edit", name, desc: trim})` → `sReload()` (잡·스케줄 탭 둘 다 desc 갱신)
    - TDD: [`test_mq_job_note_issue549.js`](plugins/fpm-core/services/hub/test_mq_job_note_issue549.js) red 먼저 — 렌더(사용자 잡 desc 유·무·시스템 잡)와 전송 payload(trim·취소·빈 값=삭제·200자 초과 거부). `tdd/playlist.md` 행 추가(`mq-job-note-inline`)

## Issue546: hub 홈 핀봇 카드 — 퇴근 칩 기본 접힘 + 개수 상한 (웨이브 날엔 Issue450 의 24h 창이 무력) ✅
* 목적: 사용자 지적(2026-09-27) — 홈 핀봇 섹션의 팀장핀봇 그룹 아래 퇴근 칩 30여 개가 나열돼 *"너무 복잡"*. Issue450 은 24h 이내 퇴근만 칩으로 남겼는데, 하루 26 prj 웨이브로 24h 안에 31 봇이 퇴근하면 전부 선다 — **시간 창만 있고 개수 상한이 없다**
* 구현 명세:
    - ⓐ 그룹당 퇴근 칩을 **한 줄 토글**(`bot-rest-toggle`: `최근 퇴근 {r} · 퇴근 전체 {n} ▸`)로 접는다. 기본 접힘, 클릭으로 펼침. 펼침 상태는 `openBotRest` Set 으로 5초 재렌더에도 유지(Issue104 `expandedCards` 와 같은 패턴)
    - ⓑ 펼쳐도 **개수 상한** `BOT_CHIP_MAX = 6` — 최근 퇴근 중 최신순 6개까지 칩, 나머지는 기존 `bots.restMore`(조직도 `?all=1`) 링크로. 24h 창(`BOT_RECENT_SEC`)·`bot-chip-recent` 강조는 유지
    - ⓒ i18n `bots.restToggle` ko·en(parity) · CSS `.bot-rest-toggle` + `.bot-group-rest[hidden]`(flex 가 hidden 을 이기지 않게)
    - ⓓ 토글 클릭은 Issue401 아코디언(`.bot-card[data-bot]`)·Issue505 이름 링크(`a`)와 충돌하지 않게 `bindBotToggle` 에서 먼저 가로챈다
    - TDD: [`test_fbot_bots.py`](plugins/fpm-core/services/hub/test_fbot_bots.py) 에 red 먼저 — 상한 상수·토글 클래스·기본 hidden·i18n 키. `tdd/playlist.md` 행 추가(`hub-bot-rest-collapsed`)

## Issue542: hub 문서 헤더 세션 버튼 — 에디터 능력별 표시·동작 분기 ✅
* 목적: 세션 딥링크가 없는 에디터(Zed 등)는 아이콘만, VSCode 처럼 세션을 열 수 있으면 아이콘+"열기" 표시. "열기"가 없으면 클릭 시 앱 포커스만 이동
* 구현 명세:
    - `server.py`: `_EDITOR_SESSION_DEEPLINK` 능력표 + `_session_open_mode()` · `/open-session` 에서 불가 에디터는 앱 포커스만(`_focus_editor_app`)
    - `md_shell.py`: 헤더 버튼을 `data-sid/cwd` + 에디터 아이콘(`/editor-icon/<ed>.png`, emoji 폴백) + 조건부 "열기" 로 렌더, nonce 스크립트로 클릭 바인딩(배지 포함)
    - `SID_COPY_SHIM`: `data-sid` 우선 읽기(onclick 정규식은 htm 문서 호환 폴백)
    - 검증: 단위 테스트(렌더 분기·판정·CSP 인라인 핸들러 부재) + 라이브 셸 실측

## Issue541: prj1 TDD 재생목록 전 목표 green — prj5#Issue100 배분분 ✅
* 목적: 나래(prj5#Issue100) 배분 — `tdd/playlist.md` 16목표 전부 실제 실행해 green, red 는 원인 수정
* 구현 명세:
    - 완료 판정: 러너 전체 + `--only release` + hub `test_*.py` 전건 + 신규 4테스트 PASS (실행 머신 host — 셸·파이썬 경량 격리 테스트만, 빌드성 없음)

## Issue537: (!) TDD 미실행 프로젝트 10개 첫 TDD 실행 배분 ✅
* 목적: TDD 재생목록은 있으나 한 번도 TDD 프로세스를 타지 않은 프로젝트에 첫 red→green 을 돌린다 (사용자 지시 — 나래)
* 구현 명세:
    - 완료 판정: `fbot-lead.py sweep` 수령 + 나머지 8개 재생목록 ✅ 1개 이상

## Issue540: /mq 스케줄 탭 — 스케줄 ID hover 메뉴(복사 + 부가 기능) ✅
* 목적: 스케줄(바인딩) ID 를 복사할 방법이 없다. hub 활성세션의 📋 세션 ID 메뉴(Issue383·384)처럼 hover 로 여는 메뉴에서 ID 복사와 부가 기능을 제공한다
* 구현 명세:
    - [server.py](plugins/fpm-core/services/hub/server.py) /mq 페이지 JS·CSS — hub `#sid-menu` 패턴(Issue384 hover 브리지)을 /mq 에 이식
    - 검증: ego-browser 로 hover → 메뉴 표시 · ID 복사 결과 확인

## Issue538: 핀봇 보드 — 팀장핀봇(자리) 클릭 시 조직도에 무관한 타 프로젝트 레인까지 전부 표시 (완료: 2026-09-27)
* 목적: 자리·봇을 고르면 그 팀 레인만 보여야 한다. 타 prj 레인은 **협업(배분 왕래)이 있을 때만** 함께 선다
* 구현 명세:
    - 선택 prj 판정 단일 지점 `laneKeyOf()` — scope/dept/자리 주소/봇 focus(임시 워커면 소속 레인) 모두 같은 키로 수렴. 본사(hq)는 한정 없음(현행)
    - 협업 판정 `lanePick()` — 기간 안 dispatch 의 양 끝(owner·dst)이 선택 레인과 타 레인에 걸치면 그 타 레인을 협업으로 포함
    - 검증: 순수 함수 node 실행 테스트(`test_fbot_map_issue402.py`)

## Issue536: 핀봇 조직도 그래프 탭 — 「전체 보기」 스크립트 오류·「기록 보기」 무반응·root 오지정 링크 (완료: 2026-09-26)
* 목적: 사용자 요청으로 나래(prj3 총괄핀봇)가 ego-browser 로 검토한 결과, 그래프 탭(`/fbot-map?tab=map`)의 토글 두 개가 제 역할을 못 한다(2026-09-26 실측). 사용자 지시 «진행»(나래 경유)
* 구현 명세:
    - ① 오류 원인 줄 특정(CDN 스크립트라 `Script error.` — `crossorigin` 속성 또는 로컬 재현으로 메시지 확보) → 퇴근 봇·채용 엣지가 섞인 데이터에서 레이아웃이 깨지는 조건 수정(부모 자기참조·존재하지 않는 노드 참조·compound 순환 등 점검). 한 그래프의 실패가 다른 그래프 초기화를 막지 않게 격리
    - ② `hist=1` 이 그래프 데이터에 완료·취소 배분을 실제로 포함하는지 서버측 필터 확인 → 포함되게 수정(숨김 계수와 일치)
    - ③ `root=fbot-lead` 를 만드는 링크 교정(루트 판정과 같은 규칙 사용)
    - 검증: ego-browser 로 `tab=map` · `all=1` · `hist=1` · `all=1&hist=1` 4개 URL 에서 오류 0, org boundingBox 가 노드 수에 맞게 퍼짐, flow cy 생성, `hist=1` 에서 배분 엣지 증가 · `test_fbot_map_issue402.py` 회귀
    - 외부핀봇 활용: 변경분은 codex-diff-reviewer 2차 의견 1회

## Issue535: 조직도 그래프 봇 상세 패널 링크가 개체 봇 id 를 `?root=` 에 실어 "루트 핀봇이 아닙니다" 경고 ✅
* 목적: 그래프 노드 클릭 → 옆 패널 "보드에서 이 봇 보기 →" 가 `/fbot-map?tab=board&root=<개체 bot_id>` 를 만든다. `root_filter` 는 루트 봇과만 대조되므로 `unknown_root` 경고가 뜨고, 탭·토글 링크(`_href`)가 root 를 보존해 org 탭까지 경고가 따라간다(실측 `root=fbot-contractor-issue415` — 부모 `fbot-lead`)
* 구현 명세:
    - 패널 링크를 `/fbot-map?tab=board#bot=<id>` 로 통일 (botNameLink 와 같은 계약)
    - 검증: 회귀 테스트 — 그래프 JS 에 `tab=board&root='+encodeURIComponent(d.bot)` 부재 · `#bot=` 존재

## Issue532: hub 가 라이브 뷰 탭과 md 문서 탭을 따로 띄워 브라우저 탭이 두 배로 쌓임 (완료: 2026-09-26)
* 목적: 세션당 브라우저 창 하나 — 라이브 뷰가 유일한 창이 되고 md 문서는 그 안에 인라인으로 나타난다. 자동 모드에서 문서 없는 턴은 탭 0개
* 구현 명세:
    - mailbox 가 hub 문서 Write 를 `doc` 블록(경로만)으로 적재 → 라이브 셸이 `/md-doc?raw=1` 로 인라인 렌더
    - `GET /live-route` 로 세션 라이브 창 생존 판정 → `fpm-browser-open.sh` 가 md-doc URL 을 열기 전에 조회(skip / 라이브 URL / 원래 URL, fail-open)
    - prj3 훅 선오픈은 `..show` 턴 한정
    - 검증: 단위 테스트 + hub 재시작 후 실측 탭 수

## Issue533: VSCode 에서 채팅 이름을 바꿔도 hub 세션 카드 제목이 안 바뀜 (완료: 2026-09-26)
* 목적: VSCode 탭 rename 이 hub 활성 세션 카드에 반영되지 않는다. refresh 해도 자동 제목(ai-title)이 그대로 남는다
* 구현 명세:
    - `custom-title` 을 `ai-title` 보다 우선. 역방향 스캔 중 `custom-title` 을 먼저 만나면 즉시 채택, `ai-title` 만 만나면 후보로 두고 같은 window 끝까지 `custom-title` 을 계속 찾는다
    - 검증: `test_session_title_issue533.py` — rename 후 ai-title 재append 배치에서 customTitle 반환, rename 없으면 aiTitle, 재rename 시 최신 customTitle

## Issue531: hub 핀봇 카드가 수신대기 봇을 "lease 만료·크래시 의심"으로 오표시 (완료: 2026-09-26)
* 목적: 사용자 입력을 기다리는 살아 있는 세션(나래 <commit>, PID 생존)이 hub 에서 크래시 의심으로 뜬다. reap(`fbot-state.py cmd_reap`)은 prj3#Issue554 로 waiting_input 에 `idle_ttl_secs` 유예를 두는데 hub `_collect_bots` 의 `lease_stale` 은 `now > lease` 만 봐서 판정이 갈렸다
* 구현 명세:
    - `lease_stale` 에 reap 과 같은 유예 규칙 적용(waiting_input 이고 `lease + idle_ttl_secs` 이전이면 stale 아님). `idle_ttl_secs` 는 fbot-state.py `_policy_path` 와 같은 순서로 policy.yml 을 읽고 부재 시 7200
    - 유예 구간 봇은 `lease_idle` 로 구분해 중립 문구("유휴 N분")로 표시
    - 검증: `test_fbot_bots.py` 회귀 케이스(red 먼저) + ego-browser 로 실 hub 카드 확인

## Issue530: hub 카드 헤더 배경이 진한 색으로 바뀌어 프로젝트명이 안 보임 ✅
* 목적: hub 활성 세션 카드 헤더가 파스텔 peacock 색 대신 진한 `hsl(…,60%,45%)` 로 칠해져 어두운 글자(#1a1a1a)의 프로젝트명이 묻힘. 이모지 자리엔 🆕/✅/➖ 가 뜸
* 구현 명세:
    - server.py 에 헤더 기반 단일 파서 `_projects_table_rows()` 신설, 두 로더가 이를 공유. 헤더 미인식 시 구 위치(emoji=6·color=7) fallback
    - `fpm-hub-trigger.sh`(cells[6], `..hub list` 이모지)는 정본이 글로벌 `~/.claude/hooks/` 라 번들만 고치면 역표류 → prj3 이슈로 이관(본 이슈 범위 밖)
    - 검증: `test_projects_columns_issue530.py` (tdd 컬럼 포함 표 → color·emoji 정확) + 기존 test_session_dup_issue282 회귀

## Issue529: 핀봇 조직도 — 접힘 상태를 새로고침 후에도 유지 ✅
* 목적: 다른 hub 페이지(Issue160 섹션 접기)는 접힘 상태가 localStorage 로 영속되는데 /fbot-map 만 메모리 state 라 새로고침·재진입 시 초기화된다(알림 스트림은 항상 open 으로 다시 그려짐)
* 구현 명세:
    - server.py fbot-map 스크립트에 localStorage 키 `fb-fold-state` 하나로 {open, drawer, stream, dormant} 저장·복원 (실패 시 기본값)
    - 작업 모드 prj details 도 state.open 을 따르도록 수정(하드코딩 open 제거)
    - 검증: node 로 스크립트 구문 검사 + 기존 test_fbot_map_issue402.py 통과

## Issue527: 핀봇 보드 — 조직도 블록 접기 + 프로젝트 전환 시 높이 자동 맞춤 ✅
* 목적: 프로젝트를 바꿀 때마다 조직도·작업 상세 경계를 손으로 다시 끌어야 한다(사용자: "prj 바꿀 때마다 조정하는 것은 불편함"). 조직도의 블록은 접을 수 있게 하고, 프로젝트를 바꾸면 **접힘과 높이가 자동으로** 맞춰지게 한다
* depends: Issue524, Issue525
* 구현 명세:
    - `plugins/fpm-core/services/hub/server.py` 보드 JS/CSS:
        - **블록 접기**: 위 블록마다 제목 줄에 ▾/▸ 토글. 접으면 제목 한 줄 + 요약(인원·`⏳/⏸/✗` 합계)만 남긴다. 본사 블록은 Issue525 한 줄 바를 이 공통 접기로 흡수(방식 하나로 통일)
        - **자동 규칙(선택이 바뀔 때마다 적용)**: 프로젝트 선택 → 본사 접힘 · 그 프로젝트 레인과 부서 펼침 / 본사·미선택 → 본사 펼침 · 레인은 현행. 사용자가 수동으로 접고 편 상태는 **그 선택이 유지되는 동안만** 유효하고, 선택이 바뀌면 자동 규칙으로 돌아간다
        - **높이 자동 맞춤**: 선택이 바뀌면 `#fb-org-pane` 높이를 **내용 높이에 맞춤**(하한 8rem, 상한 = 뷰포트에서 작업 상세 최소 10rem 확보). 경계 드래그(Issue524)로 정한 높이는 **현재 선택 동안만** 유지하고, 선택이 바뀌면 다시 자동 맞춤. 경계 더블클릭 = 자동 맞춤으로 즉시 복귀. localStorage `fb-orgh` 고정 복원은 제거(선택마다 자동이 기준)
        - 낮은 뷰포트에서 아래로 끌면 오히려 줄어드는 역방향 스냅(Issue524 관찰)도 이 상한 계산 통일로 함께 해소
    - 검증: `test_fbot_map_issue402.py` 통과(기존 `botNameLink` 1건 무관 실패 제외). **가동 hub 재기동 후** ego-browser 로 `host.local:9876/fbot-map?tab=board` 에서 ① 미선택 ② prj1 선택(본사 접힘·높이 자동) ③ prj42 선택(자리 많은 레인 — 높이 자동 확대) ④ 레인 부서 수동 접기 ⑤ 다시 prj1 선택(자동 복귀) 5장 캡처, 각 단계 `#fb-org-pane` 높이 수치 기록 → `_doc_work/report/issue527/`. 뷰포트 900px 에서 아래 드래그 시 줄어들지 않음 확인

## Issue526: mq 표 — 「집은 주체」 세션을 클릭해 그 세션 탭으로 바로 이동 ✅
* 목적: `/mq` 표의 `집은 주체 <commit>` 는 글자뿐이라, 어느 세션이 집었는지 보고도 그 세션을 손으로 찾아가 모니터링해야 한다. hub 세션 카드에는 이미 `/open-session`(VSCode 세션 탭 포커스)이 있으니 같은 경로로 연결한다
* 구현 명세:
    - `plugins/fpm-core/services/hub/server.py` `_mq_collect()`: `claimed_by` 가 `session:<sid>` 이면 hub `sessions` 레지스트리에서 sid → cwd 를 찾아 `_claimed_session = {sid, cwd}` 로 **덧붙인다**(원 필드 불변 · `_wip_age_sec` 와 같은 서버 부가 필드 규약). 레지스트리에 없으면 `{sid, cwd: null}`
    - `/mq` JS `msgCell()`: 세션 꼴이면 값을 버튼으로 — cwd 있으면 `POST /open-session {cwd,sid}` (원격 응답 `uri`·`folder_uri` 처리 동일), cwd 없거나 실패하면 sid 를 클립보드에 복사하고 사유 toast(Issue486 폴백 규약). 봇 꼴은 현행 글자
    - 검증: `test_mq_progress_issue506.py` 통과 + 가동 hub 재기동 후 `/mq-data` 에 `_claimed_session.cwd` 실림 확인

## Issue525: 핀봇 보드 — 본사 영역은 본사 선택 때만 펼치고, 프로젝트 선택 시 한 줄로 접기 ✅
* 목적: 1열에서 프로젝트를 고르면 조직도 위쪽의 **본사 영역**(나래·인사·팀장·발굴·HQ 임시 워커 카드 블록)이 그대로 남아 프로젝트 조직도를 아래로 밀어낸다. 프로젝트를 볼 때 본사 조직도는 매번 볼 필요가 없다
* depends: Issue523
* 구현 명세:
    - `plugins/fpm-core/services/hub/server.py` 보드 JS 조직도 렌더:
        - 펼침 조건: 선택 없음 · `scope:hq` · `dept:hq/…` · HQ 자리(`hq/…`) 선택 · HQ 봇 focus → **본사 블록 펼침**(현행)
        - 접힘 조건: `scope:N`(프로젝트) · `dept:N/…` · 프로젝트 자리/봇 선택 → 본사 블록을 **한 줄 요약 바**로 접는다: `★ 본사 ▸ · 나래 <상태점> · 총괄발 열린 배분 N · ⏳/⏸/✗ 합계` (카드 그리드 미렌더)
        - 한 줄 바 클릭 → 그 자리에서 펼침(선택은 유지, 수동 펼침은 다음 선택 변경 때 다시 자동 규칙으로 복귀). 펼친 상태에서 제목 클릭 → 접기
        - 선택이 프로젝트로 바뀌는 순간 조직도 스크롤을 맨 위로 — 접힌 결과 프로젝트 레인이 바로 보이게
    - 기존 해시·기간 토글·focus 동작 불변
    - 검증: `test_fbot_map_issue402.py` 통과(기존 `botNameLink` 1건 무관 실패 제외). **가동 hub 재기동 후** ego-browser 로 `host.local:9876/fbot-map?tab=board` 에서 ① 미선택(본사 펼침) ② 1열 prj1 클릭(본사 한 줄) ③ 한 줄 바 클릭(펼침) ④ 1열 본사 클릭(펼침) 4장 캡처 → `_doc_work/report/issue525/`. ⚠️ 격리 서버가 아니라 **가동 hub 에서** 실측(Issue524 교훈)

## Issue524: 핀봇 보드 — 조직도·작업 상세 경계를 끌어서 높이 조절 ✅
* 목적: Issue523 보드에서 위(업무 배당 조직도)와 아래(작업 상세) 경계를 **경계선 자체를 끌어** 조절하게 한다. 1열 ↔ 오른쪽 폭은 이미 끌어서 조절된다 — 같은 조작감으로 맞춘다
* depends: Issue523
* 구현 명세:
    - `plugins/fpm-core/services/hub/server.py`: `#fb-org-pane` 과 `#fb-work` 사이에 가로 분할 바(`.fb-hsplit`, `cursor:row-resize`, `touch-action:none`, hover 시 accent 선) 추가 — 기존 `.fb-split` 과 같은 pointer capture 패턴. 끌면 `#fb-org-pane` 높이 변경(하한 8rem, 상한 = 뷰포트에서 작업 상세 최소 10rem 확보), 놓을 때 localStorage `fb-orgh` 저장, **더블클릭 = 기본 높이 복귀**
    - 기존 `resize:vertical`·ResizeObserver 저장·pane 더블클릭 복귀는 제거(판정 한 방식으로 통일). 700px 이하 1열 적층에서는 분할 바 숨김
    - 검증: 셸 테스트에 `.fb-hsplit` 존재·`resize:vertical` 부재 확인 추가, `test_fbot_map_issue402.py` 통과(기존 `botNameLink` 1건 무관 실패 제외). ego-browser 로 경계 드래그 전후 캡처 + 새로고침 후 높이 유지 실측 → `_doc_work/report/issue524/`

## Issue522: hub 부팅 경쟁으로 Tailscale bind 유실 — 재시도 self-heal + 로그 정직화 ✅
* 목적: 부팅 시 hub 가 Tailscale 주소(<tailnet-ip>)에 bind 하지 못한 채 기동을 마쳐, tailnet URL(<tailnet-host>:9876)이 재부팅마다 불통이 된다. 매번 수동 restart 로 때우는 구조를 없앤다.
* 구현 명세:
    - **① bind 재시도 self-heal**: 실패한 주소를 데몬 스레드가 주기(예: 10초 간격 · 상한 30회) 재시도해 성공하면 소켓을 추가하고 serve 스레드를 띄운다. 기동 순서 의존을 없애 Tailscale 재연결·IP 변동에도 복구된다. 전부 실패 시 기존 `sys.exit(2)` 경로는 유지.
    - **② 개방 모드 배너 정직화**: `bind={BIND_HOSTS}` → 실제 성공 목록 `_bound` 로 교체. 실패분이 있으면 같은 줄에 `failed=[...]` 를 병기한다.
    - **③ `/healthz` 확장**: `bound_hosts`(실제 LISTEN 목록)·`bind_failed`(미성공 목록) 필드 추가. 외부 감시가 부분 실패를 잡을 수 있게 한다.
    - **검증**: 재부팅 후 수동 개입 없이 `lsof -nP -iTCP:9876 -sTCP:LISTEN` 가 3개를 보이고, tailnet URL 이 200 을 반환할 것.

## Issue523: (!) 핀봇 조직도 보드 탭 재설계 — 2·3열 병합(프로젝트별 업무배당 조직도 + 개체 작업 상세) ✅
* 목적: 보드 탭(`/fbot-map?tab=board`) 3열 중 2열(개체 상세)·3열(작업 체인)을 하나로 합쳐, 위에는 **프로젝트별 업무 배당 조직도**(핵심), 아래에는 선택 개체의 **받은 일·하는 일·미룬 일**을 보여준다. 1열(나래 + 프로젝트 트리)은 유지
* 구현 명세:
    - 대상: `plugins/fpm-core/services/hub/server.py` — `_FBOT_BOARD_CSS`·`_FBOT_BOARD_JS`·`_fbot_board_html`·`_fbot_board_payload`. 설계 문서 `_doc_arch/hub_internal_tabs.md` 동반 갱신
    - 레이아웃: `.fb` 를 2열(1열 트리 유지 | 오른쪽 통합)로. 오른쪽 = 위 `#fb-org`(업무 배당 조직도, 세로 크기 조절) + 아래 `#fb-work`(작업 상세). 1열 폭 splitter 는 유지(3열용 `--fb-w3` 제거). 기존 테스트가 보는 id(`fb-tree`·`fb-detail`·`fb-chain`)는 새 구조에서 의미를 옮겨 유지하거나 테스트를 함께 갱신
    - **서버 판정 단일 지점**: `_fbot_board_payload` 가 봇마다 `work={received,doing,deferred:[{id,why}],directed}` 를 싣는다. received = 나에게 온 배분(open·blocked·logged·deferred 또는 recent) + 인박스 요청 open / doing = 받은 open 중 정체 아님 / deferred why = `gate`(blocked)·`stale`(deadlocks.stale 판정)·`deferred`(명시 상태)·`unaccepted`(요청 에스컬) / directed = 내가 src 인 배분(live 또는 recent). `_FBOT_FLOW_SIGN` 에 `deferred:"⏸"` 추가(문제 아님). 화면은 이 id 만 쓴다 — 카드·상세가 다른 판정을 쓰지 않는다
    - 조직도(위): 상단 총괄 바(나래 카드 + 나래발 배분 수) → 아래 **프로젝트 레인**(scope 별 열, flex 가로 스크롤). 레인 = 루트 자리(보고선이 레인 밖인 자리, 보통 팀장) 카드 → 부서 그룹별 자리 카드(보고선 트리) → **임시 워커**(자리 없이 이 레인 봇에게 배분받은 봇). 기본은 활성/배분 있는 레인만, 「전체」 토글이면 전 레인. 1열 `scope:N` 선택 = 그 레인만 넓게(부서를 가로 열로), `dept:` 선택 = 그 부서 강조
    - 노드 카드: 상태 점 · 아이콘 · 이름·role · `LIVE` 펄스(working) · current_task 1줄(없으면 last_task 흐리게) · **가지 합계 칩** `open·⏸·✓·✗`(자기+하위 받은 배분, 기간 토글 반영) · 공석은 점선 빈 카드. 카드 왼쪽 연결선 색 = 그 카드로 온 최신 배분 status(open 실선·blocked 주황·done 회색·reaped/cancelled 빨강 점선·외부컨설턴트 점선). 카드 클릭 = 그 봇 포커스 + 나머지 흐림(가지 강조)
    - 기간 토글: `열린만 | 최근 3일(기본) | 전체` — 칩·임시 워커·지시한 일 목록에 공통 적용
    - 작업 상세(아래): 기본 포커스 = 나래, `scope:N` 선택 시 그 레인 팀장, 카드 클릭 시 그 봇. 헤더 1줄(아이콘·이름·role·상태·자리·등급·마지막 활동·인박스/에스컬 배지) + `[상세 ▾]` 서랍(기존 seatCardInner — 요청 보내기·승인 액션·타임라인 **기능 보존**) + 3칸 **받은 일 / 하는 일 / 미룬 일**(미룬 일은 why 아이콘: ⏸ 선행대기 · ⌛ 정체 · 📥 미수락 · ⏸ 보류) + 매니저거나 directed 가 있으면 **지시한 일** 목록(기존 작업 체인 행 형식 `sign 배분자→대상 · 요지 · 경과`, 부모-자식 들여쓰기, problem 먼저). 배분 행 클릭 = 배분 상세 박스(기존 selJob 화면 + 배분 닫기) 
    - 해시 상태: 기존 `sel/mem/job/mode/all/problem/bot` 유지 + `focus=<bot_id>`·`period=`. `#bot=` 딥링크는 focus 로도 해석
    - 모바일(≤700px): 1열 → 조직도 → 상세 세로 적층
    - 검증: `test_fbot_map_issue402.py` 에 work 분류 단위 테스트(gate·stale·unaccepted·directed·recent 밖 제외) 추가, 전체 통과(기존 실패 1건 `botNameLink` 홈 렌더는 무관 — 그대로면 명시). ego-browser 로 `/fbot-map?tab=board` 전체·`#sel=scope:3`·카드 클릭 3장 캡처해 `_doc_work/report/` 에 첨부
    - 후속(별도): prj3 `fbot-lead.py defer --reason` 로 `deferred` 상태 신설 — `~/.claude/Issue.md` 등록 (나래 담당)

## Issue512: 공개 미러(prj8)가 «origin 이 없다» 고 선언한 `doc-base.yml` 을 들고 있다 — 선언이 forward 로 흘러간 사본이다 ✅
* 목적: [`sh/doc-base-check.sh --all`](sh/doc-base-check.sh) 가 **🚨 불일치 1건**을 낸다 — `7 ~/_git/__all/fpm  allow 인데 추적 0 (files 1) — 백업 없음`. 겉보기에는 prj8 의 `.gitignore` 문제지만, 원인은 **`_doc_base/` 추적 선언이 repo 마다 달라야 하는데 prj1 것이 미러로 복제되고 있다**는 구조다
* depends: Issue497
* 구현 명세:
    - ① **원인 제거(prj1 몫)**: [`data/publishable-policy.yml`](data/publishable-policy.yml) `exclude[]` 에 `.claude/doc-base.yml` 추가 — 미러가 자기 선언을 소유하게 한다. 주석에 «repo 고유 판단이라 동기 대상이 아님» 을 남길 것
    - ② **증상 제거(prj8 몫 · 승인 필요)**: prj8 `.claude/doc-base.yml` 을 `tracking: deny` + 근거 «공개 origin 을 가진 미러 — 유출 경로가 실재한다» 로 교정. 그러면 `.gitignore:10` 과 선언이 일치해 🚨 가 해소된다
    - ③ ①만으로는 🚨 가 안 꺼진다 — ② 까지 가야 끝난다. ① 을 먼저 넣지 않으면 ② 가 다음 forward 에 되돌아간다. **순서는 ① → ②** 다
    - ④ 판정 SSOT [`_doc_arch/gitignore-policy.md`](_doc_arch/gitignore-policy.md) 에 «미러 repo 의 기본값은 deny» 를 1줄 명문화할지 함께 결정
    - ⑤ 검증: `bash sh/doc-base-check.sh --all` 이 `🚨 불일치 0 건` 을 낼 것
    - ⚠️ 본 이슈는 **prj1 세션이 착수하지 않았다** — ② 가 타 repo 파일 수정이라 승인 대상이고([input-interpretation-rules](.claude/rules/input-interpretation-rules.md)), ① 만 넣으면 ③ 때문에 미완으로 남는다

## Issue520: `fpm-projects-sync` 가 JSONC 를 못 읽어 prj0 색 동기화가 조용히 끊겨 있다 ✅
* 목적: VSCode `settings.json` 은 **주석을 공식 허용**하는 JSONC 다. 그런데 `[2/4]` 단계가 표준 `json` 파서를 써서 주석이 있으면 파싱에 실패하고 그 프로젝트를 **skip 한다**. 경고 1줄만 흘러가므로 색이 안 맞는다는 사실이 드러나지 않는다. 실제로 prj0(홈)은 `peacock.color` 가 `#dddddd` 로 남아 SSOT(`Projects.md`) 와 **오래 어긋나 있었고**, [Issue510](Issue.md) 전수 재배정에서도 혼자 빠졌다
* depends: Issue510
* 구현 명세:
    - ① `sh/fpm-projects-sync` 의 `settings.json` 로더를 JSONC 대응으로 바꾼다. 의존성을 늘리지 않으려면 `//`·`/* */` 를 문자열 리터럴 밖에서만 제거하는 전처리를 쓴다 — **문자열 안의 `//`(ex: URL `http://…`)를 지우면 안 된다**
    - ② 쓰기 경로도 함께 본다: 주석을 보존하며 키만 갈아끼울지, 주석이 사라짐을 고지하고 재작성할지 결정한다. 보존이 어려우면 **파싱 실패 skip 대신 명시적 경고 + 사유**를 남기는 것이 최소선이다
    - ③ 파싱 실패를 `[2/4]` 요약의 `(파싱skip N)` 으로만 세지 말고, **어느 프로젝트가 왜 skip 됐는지 끝에 다시 모아 출력**한다. 지금은 중간 로그라 뒤 단계 출력에 묻힌다
    - ④ 검증: prj0 에 주석을 남긴 채 sync → `~/.vscode/settings.json` 의 `peacock.color` 가 `#e8ccc4` 가 되는지 확인한다

## Issue519: `fpm-bundle-sync.sh` 가 타 세션의 미커밋 작업을 되돌릴 수 없게 덮는다 ✅
* 목적: 무결성 hook 이 실행을 지시하는 스크립트인데, 그 실행이 라이브(prj3)를 원본으로 복사하면서 목적지의 **in-flight 작업을 rsync 로 덮었다**. 커밋 전이라 git 에도 없어 복구 경로가 0 이었다

## Issue518: hub 격리 하네스(`FPM_TMP_ROOT`)가 구동 중인 운영 hub 의 상태 파일을 끌어간다 ✅
* 목적: `_migrate_legacy_state()`([Issue446](Issue.md))의 판정이 «`STATE_DIR` 이 구 경로와 다른가» 뿐이라, 테스트·격리용 `FPM_TMP_ROOT` 를 쓰면 그 조건이 곧바로 성립해 **운영 hub 의 `pid`·`tokens.json`·`server.log` 를 샌드박스로 move** 했다

## Issue521: /mq — 결과가 이미 있는 항목에 [진행] 버튼이 뜬다 ✅
* 목적: 사용자 발의 — *"결과가 나온 것은 완료만 누르면 되는 것 같은데, 진행이 활성화 될 필요가 있나?"* 끝난 일에 [진행] 을 누르면 항목이 다시 `in_progress` 로 서고 **세션 넛지에 없는 일이 올라간다**. 지시가 실제로 나가므로 표시 문제가 아니라 동작 결함이다
* depends: Issue513
* 구현 명세:
    - ① [server.py](plugins/fpm-core/services/hub/server.py) `render()` 에 `hasResult` 판정을 세우고 `${wip?'':…}` 를 `${(wip||hasResult)?'':…}` 로 바꾼다. 남는 버튼은 `완료`·`연기`·`취소`
    - ② 빈 값 판정은 `progLine` 과 **같은 식**(`null` 또는 공백만 = 없음)이다 — 화면에 「결과」 줄이 뜨는 것과 [진행] 이 사라지는 것이 같은 조건이어야 사용자가 둘을 연결해 읽는다
    - ③ 숨김을 택하고 «비활성 + 툴팁» 은 쓰지 않는다 — 누를 수 없는 버튼을 남기면 어차피 같은 질문을 다시 낳는다
    - ④ `done_unacked` 는 이미 별도 분기(`확인`·`버림`)라 영향 없다

## Issue513: /mq 접속 간헐 정지 — hub listen backlog 가 기본 5였다 ✅
* 목적: 사용자 보고 *"`http://<tailnet-host>:9876/mq` 브라우저 죽는 문제 있음"* 의 실체는 **렌더러 크래시가 아니라 TCP 접속 실패**다. hub 서버가 `listen(5)` 로 떠 있어 정상 사용에서 backlog 가 포화하고, 브라우저는 SYN 재전송 간격(1.06s·3.00s)만큼 멈춘 듯 보인다. 접속 자체를 되살리는 것이 목적이다
* 구현 명세:
    - ① [server.py](plugins/fpm-core/services/hub/server.py) 에 `HubHTTPServer(ThreadingHTTPServer)` 서브클래스를 신설하고 `request_queue_size = 128` · `daemon_threads = True` 를 **클래스 속성**으로 둔다
    - ② ⚠️ **인스턴스 생성 후 대입은 늦다** — `server_activate()` 가 생성자 안에서 이미 `listen()` 을 끝낸다. 생성 전에 결정되는 클래스 속성이어야 한다
    - ③ 값은 **128** — macOS `kern.ipc.somaxconn` 이 128 이라 더 올려도 커널이 깎는다(실측 `sysctl kern.ipc.somaxconn: 128`)
    - ④ bind 지점(`for _h in BIND_HOSTS`)의 `ThreadingHTTPServer(...)` 호출을 `HubHTTPServer(...)` 로 바꾸고, 중복이 된 `_s.daemon_threads = True` 줄은 제거한다
    - ⑤ 검증: 재기동 후 `SYN_RCVD` 가 5에 고정되지 않을 것 · `curl -m 3` 10회 전건 200 · `time_connect` < 10ms · 병렬 12 요청 전건 성공
    - ⑥ `services/hub` 는 `plugins/fpm-core/services/hub` 로의 **심볼릭 링크**라 사본이 2벌이 아니다(md5 일치 확인). 공개 미러(prj8 fpm) 전파는 [fpm-sync](.claude/skills/fpm-sync/SKILL.md) 의 별도 결정

## Issue510: peacock 팔레트 전수 재배정 — 52색을 거리 50 공간으로 다시 깐다 ✅
* 목적: [Issue494](Issue.md) 가 색 공간 설계를 확정했다(채도 축 · 명도 가드 유지 · 거리 40 규칙). 남은 것은 **기존 52색을 그 공간으로 옮기는 실행**이다. 현재 최근접 거리 중앙값 25.6 · 최소 11.3 이고, 빈 팔레트로 다시 깔면 **거리 50 이상 76색**이 가능하므로 목표(중앙값 40·최소 30)를 크게 넘는다
* depends: Issue494
* 구현 명세:
    - ① 후보 팔레트 산출: `sh/fpm-peacock-audit.py --headroom 50 --fresh` 로 거리 50 이상 76색을 얻고, 도메인 톤(맥=난색·웹=청록·일반=중성)으로 배분한다. **톤은 색상 힌트일 뿐 저채도를 뜻하지 않는다**(Issue494)
    - ② 이동 최소화: 기존 색과 가까운 후보를 우선 배정해 «색이 확 바뀌는» 프로젝트 수를 줄인다. 특히 일상 작업 프로젝트(prj1·2·3·5·6·9~16)는 가능한 유지
    - ③ 적용 순서: `Projects.md` color 열 갱신 → `python3 sh/fpm-projects-sync` (`[2/4]` 가 `.vscode`·`.zed` 재생성) → `[3/4]` iterm-bg alias 재생성. [/peacock-sync](.claude/commands/peacock-sync.md) 는 `peacock.color` 키만 바꾸므로 단독으로는 부족하다
    - ④ ⚠️ **역방향 reconcile 주의**: `[0/4]` 는 `settings.json` mtime > `Projects.md` mtime 이면 에디터 색을 SSOT 로 되받는다. `Projects.md` 를 **마지막에 쓴 직후** 실행하거나 `--no-reverse` 를 붙인다. 이 때문에 «Projects.md 만 먼저 고쳐 두는» 부분 적용은 금지다 — 조용히 되돌아간다
    - ⑤ 커밋 경계: prj1 은 `Projects.md`(미추적)·도구만 커밋하고, 각 repo 의 `.vscode`·`.zed` 커밋은 **그 repo 담당**에게 넘긴다
    - ⑥ 검증: `sh/fpm-peacock-audit.py` 로 중앙값 40 이상·최소 30 이상·거리 30 미만 0쌍을 확인한다

## Issue494: peacock 팔레트 색 공간 확장 — 명도·채도 축 확대 ✅
* 목적: 등록 51색이 **밝은 파스텔 한 대역에 몰려 포화**했다. prj6 전수 실측에서 최근접 거리 중앙값이 18.0 에 불과했고, 최소 4.0(prj10 ↔ prj16)은 16진수 한 자리 차이로 사실상 같은 색이다. 신규 배정 로직을 아무리 고쳐도 고를 색이 남아 있지 않으므로, 팔레트가 쓰는 **색 공간 자체를 명도·채도 축으로 넓힌다**
* 구현 명세:
    - **① 명도 축을 내리려면 전경색을 함께 바꿔야 한다** — peacock 과 [fpm-projects-sync](sh/fpm-projects-sync) 는 `activityBar.foreground`·`statusBar.foreground`·`titleBar.activeForeground` 를 배경과 **함께** 생성한다. 어두운 배경에는 밝은 전경이 필요하다. `readable_fg()` 가 이미 `lum > 0.5 → #15202b / 그 외 #e8e8e8` 분기를 갖고 있으므로 배선은 있으나, **임계 0.5 부근(중간 명도)에서 대비가 무너지는 구간**을 실측해 임계를 재보정할 것. 가드(`L>=80`·`lum>=78`)도 이 전제 위에서 완화 폭을 정한다
    - **② 채도 축** — 가드는 이미 채도를 기준으로 삼지 않는다(`#fee4e9` L 94.5% · S 92.9% 선례). 명도만 유지한 채 채도를 넓히는 것만으로도 색상환 전역을 쓸 수 있으므로, 명도 완화보다 **부작용이 작은 쪽을 먼저** 검증할 것
    - **③ 목표치**: 최근접 거리 **중앙값 40 이상** · **최소 거리 30 이상** · 신규 배정 여유분 20색 이상. Issue494_1 조치 후 현재 중앙값은 24.3 이므로 목표까지 약 1.6배가 남았다
    - **④ 파생 액센트 키 재생성 범위** — `activityBar.activeBackground`·`statusBarItem.hoverBackground`·`statusBar.debuggingBackground` 는 peacock 이 **구색에서 파생**해 만든 값이고 `fpm-projects-sync` 의 merge 집합 밖이라, 색을 바꿔도 구색 파생값이 남는다(ex: prj101 라임 배경에 `statusBarItem.hoverBackground: #bfbfce` 청회색). 전수 재배정 전에 이 키들을 도구가 소유할지 결정할 것
    - **⑤ 51개 일괄 적용 절차**: `Projects.md` color 열 갱신 → `python3 sh/fpm-projects-sync` (`[2/4]` 가 `.vscode/settings.json` + `.zed/settings.json` 을 `data/editor.yml` 의 `color_sync` 에 따라 재생성) → `[3/4]` iterm-bg alias 재생성. [/peacock-sync](.claude/commands/peacock-sync.md) `pm` 은 `peacock.color` 키만 바꾸므로 **단독으로는 부족**하다
    - ⚠️ **역방향 reconcile 주의** — `fpm-projects-sync` 의 `[0/4]` 는 `settings.json` mtime > `Projects.md` mtime 이면 에디터 색을 SSOT 로 되받는다. 전수 재배정은 `Projects.md` 를 **마지막에 쓴 직후** 실행하거나 `--no-reverse` 를 붙일 것
    - **⑥ 타 repo 커밋 경계**: `.vscode`·`.zed` 산출물은 각 프로젝트 repo 소유다. prj1 세션은 **편집까지만** 하고 커밋은 각 repo 담당에게 넘긴다([input-interpretation-rules.md](.claude/rules/input-interpretation-rules.md))
    - 검증 스크립트(재사용): `Projects.md` 표를 파싱해 전체 쌍 거리를 정렬 출력. 원본은 위임 지시서에 있었고 본 이슈 조치에서 그대로 사용해 prj6 수치를 재현했다

## Issue499: `pm-new` 스캐폴드가 양식만 놓고 내용을 안 채운다 — 템플릿 오염 12개 프로젝트 ✅
* 목적: [data/template/Issue.md](data/template/Issue.md) 가 **prj1 자신의 frontmatter**(오타 `Mananger` 포함)와 미치환 플레이스홀더를 담고 있어, `pm-new` 로 태어나는 모든 프로젝트가 그대로 물려받는다. [Harness.md](data/template/Harness.md) 는 *"동일 타입의 기존 프로젝트에서 자동 수집하여 초기 채움"* 이라 적혀 있으나 **그 수집을 하는 코드가 없다** — 집행자가 기억해서 손으로 해야 한다
* 구현 명세:
    - ① 템플릿 frontmatter 를 **플레이스홀더로** 바꿀 것 — `title: {프로젝트명} Issue`. 지금은 prj1 것이 박혀 있어 **치환 대상인지조차 보이지 않는다**. 오타 `Mananger` → `Manager` 는 prj1 자신의 `Issue.md` 도 함께 고친다
    - ② **가짜 완료 이슈를 제거**하거나 `<!-- 예시 -->` 주석 블록으로 감쌀 것. 예시를 남기려면 `✅` 를 떼고 `🌱 이슈후보` 로 옮긴다
    - ③ `pm-new` 가 **치환을 실제로 수행**하게 할 것. 현재 `CLAUDE.md`·`PROMPTS.md`·`vscode.json`·`zed.json` 만 치환하고 `Issue.md`·`Harness.md`·`noteForHuman.md` 는 `cp` 다. 치환 대상 목록을 스킬에 명시한다
    - ④ `Harness.md` global layer **자동 채움을 구현하거나 문구를 «수동» 으로 고칠 것.** 문서가 자동이라고 말하는데 구현이 없어 집행자마다 결과가 다르다 — **Issue496 과 같은 형태**(문서가 약속한 것을 코드가 안 한다)다

## Issue497: 로컬전용 docs 표준 블록이 origin 없는 프로젝트를 "버전이력·백업 0" 으로 만든다 ✅
* 목적: [gitignore-policy.md](_doc_arch/gitignore-policy.md) 의 6항목 표준 블록은 **신규·미추적 프로젝트에 자동 적용**된다. origin 이 없는 프로젝트에 적용되면 `Issue.md`·`CLAUDE.md`·`_doc_arch/` 가 **버전 이력도 원격 백업도 없는** 상태가 된다. 같은 문서가 `_doc_base/` 에 대해 **이미 이 실패를 기록**하고 있으면서(Issue477) docs 블록에는 그 교훈이 적용돼 있지 않다
* 구현 명세:
    - ① **판정축을 다시 origin 으로 돌리지 말 것** — 정책의 "왜 origin 기반을 폐기했나" 절이 30개 전수 실측으로 그 불변식이 이미 깨져 있었음을 보였다. 같은 실패를 docs 블록에서 반복하면 안 된다
    - ② 유력안은 **`_doc_base/` 와 같은 명시 선언**이다. `pm-new` 가 `.claude/doc-base.yml` 을 만들듯 docs 추적 여부도 선언 파일로 받는다
    - ③ **안전측이 어느 쪽인지 먼저 정할 것.** `_doc_base` 는 *유출 방지*가 안전측이라 미선언을 `deny` 로 뒀다. docs 는 유출 위험이 낮고 **유실 위험이 높아** 안전측이 반대일 수 있다 — 이 판정이 ②의 기본값을 정한다
    - ④ ~~전수 조사할 것~~ → **완료(아래 절).** 결과가 ③의 답을 사실상 정해 준다
    - ⑤ 결론이 나면 prj7 의 현재 상태(`<commit>`)를 표준으로 승격할지 되돌릴지 확정한다. 그때까지 prj7 은 **의도된 예외**로 둔다

## Issue508: graphify brief 리포트가 3개월 낡아 「최우선 진입점」이 옛 요약을 가리킨다 ✅
* 목적: [graphify-rules](.claude/rules/graphify-rules.md) 는 `GRAPH_REPORT.brief.md` 를 *"존재 시 최우선"* 진입점으로 규정하고 매 턴 hook 이 그 파일을 가리킨다. 그런데 prj1 의 brief 는 **2026-06-12 · 2,948 노드**이고 실제 `graph.json` 은 **2026-09-01 · 9,155 노드**다. **3.1배 차이로 3개월 낡은 요약이 최우선으로 읽힌다** — 조회가 틀리는 것이 아니라 *조용히 옛날 사실을 답한다*
* depends: Issue495
* 구현 명세:
    - ① brief 갱신을 **빌드에 종속**시킬 것 — 빌드·`graphify update` 성공 시 prune 을 자동 호출하거나, 최소한 brief 가 `graph.json` 보다 오래되면 hook 이 경고한다. 어느 쪽이든 수동 기억에 의존하는 구조를 없앤다
    - ② **신선도 판정 기준을 수치로 명문화**할 것 — `graph.json` mtime 대비 brief mtime 이 N일 이상 뒤지면 stale. 임계 N 은 실측으로 정한다(mtime 뿐 아니라 노드 수 배율도 후보다 — 3.1배·6.4배는 날짜보다 먼저 눈에 띈다)
    - ③ stale 일 때의 **동작**을 정할 것: 경고만 띄우고 그대로 쓸지, brief 를 건너뛰고 `GRAPH_REPORT.md` 로 폴백할지. **낡은 요약을 최우선으로 읽는 것이 무경고보다 위험**하므로 폴백 쪽이 기본값 후보다
    - ④ **조치 위치는 prj3 일 가능성이 높다** — `graphify-rules` 와 매 턴 hook 은 글로벌 SCAR 다. prj1 에서 기준을 확정한 뒤 [글로벌 SCAR 변경 절차](.claude/rules/global-scar-change-rules.md) 로 prj3 에 이슈를 등록한다. **prj1 세션이 직접 고치지 않는다**

## Issue509: `/mq` 액션 후 화면이 「처리 중…」에서 멈춘다 — 낙관적 상태가 영구히 남는다 ✅
* 목적: `/mq` 에서 버튼을 누르면 결과가 화면에 반영되지 않고 「처리 중…」 칩만 남는다. 수동 새로고침해야 보인다. 데이터는 이미 바뀌어 있으므로 **그리는 쪽의 결함**이다. 위임 요청서: `~/.claude/_doc_work/report/mq-autorefresh-gap_delegation.md` (fbot-chief-narae)
* 구현 명세:
    - ① `ACKED` 를 `{action, at, status, due_ts}` 레코드로 바꾼다 — 언제 눌렀고 누를 때 상태가 무엇이었는지 기억해야 「반영됐는가」를 판정할 수 있다
    - ② `load()` 끝에 조정 단계를 둔다: 목록에서 사라졌거나 `status`·`due_ts` 가 눌렀을 때와 달라졌으면 반영된 것 → `ACKED` 에서 제거. 판정을 **한 지점**에 두어 호출 경로마다 갈라지지 않게 한다
    - ③ TTL(25초) 만료 시에도 제거하고 버튼을 되살린다 — 반영이 늦어도 화면이 영구히 잠기지 않아야 한다. 만료는 토스트로 알린다
    - ④ `consumed:false` 분기에서도 즉시 `load()` 하고 후속 재조회를 2·5·10·20초에 예약한다. tick 이 소비하는 즉시 화면이 따라간다
    - ⑤ 검증: `python3 -m py_compile` · hub 재시작 후 `/mq` 에서 실제 클릭 → 버튼 복구·목록 갱신 육안 확인

## Issue506: `/mq` 표에 진행 3종 표시 — prj3#Issue643 의 화면 절반 ✅
* 목적: prj3#Issue643 이 큐 스키마에 `claimed_by`·`progress`·`result` 를 세우면, **그것을 사람이 보는 자리**가 이쪽이다. 지금 `/mq` 표는 `in_progress` 와 경과 배지까지만 보여줘서 *"누가 집었나·뭘 하나·결과가 뭔가"* 에 답하지 못한다(2026-09-19 사용자 지적)
* depends: prj3#Issue643
* 구현 명세:
    - `_mq_collect()` 가 `claimed_by`·`progress`·`result` 를 그대로 실어 보낸다(서버가 해석하지 않는다 — 정본은 prj3 큐 파일)
    - 표 **내용 열**에 진행 정보를 덧붙인다. 열을 새로 늘리지 않는다 — Issue501 에서 내용 열에 폭을 몰아준 결정이 유효하고, 열이 늘면 모바일에서 다시 갈린다
    - `claimed_by` 는 짧게(세션 8자 또는 봇 title), `progress` 는 1줄, `result` 는 경로면 링크로 세운다
    - 필드가 없는 기존 항목은 **아무것도 렌더하지 않는다**(빈 칸·`-` 표시 금지 — 없는 것과 비어 있는 것은 다르다)
    - 검증: 3종이 채워진 항목과 비어 있는 항목을 나란히 두고 `/mq` 를 열어 전자만 표시되는지 확인

## Issue495: graphify 그래프 갱신이 shrink 가드에 막혀 있다 — Issue465 hub 이동 잔재 797 노드가 원인 ✅
* 목적: `graphify-out/` 자동 갱신이 shrink 가드에 거부되어 **그래프가 갱신 정지 상태**였다. graphify-first 규칙상 코드·구조 질문은 이 그래프를 1차 조회하는데, 갱신이 멈춘 채로는 최근 변경이 조회 결과에 반영되지 않는다. 가드는 fail-closed 라 기존 데이터는 안전했으나, 사유를 모른 채 `--force` 하면 진짜 chunk 유실을 덮어쓰므로 **사유 규명이 선행 조건**이었다

## Issue496: `fpm-do` 가 신원 미상(unknown) pane 에 주입하고 조용히 무동작한다 ✅
* 목적: `pane_verdict` 가 `unknown` 인 창에 interactive 경로로 프롬프트를 send-keys 하는데, 그 창이 실제로는 **맨 쉘**이면 프롬프트가 zsh 로 쏟아진다. 그런데 `fpm-do` 는 `위임 완료(interactive)` 를 출력하고 **rc=0** 으로 끝나므로, 호출자는 위임이 성사된 줄 알고 결과를 기다린다. 실행된 것은 아무것도 없다
* 구현 명세:
    - ① **`unknown` 을 interactive 분기에서 뺄 것** — 조건을 `!= "dead"` 가 아니라 `= "alive"` 로 좁힌다. `unknown` 은 "claude 확인됨"이 아니다
    - ② `unknown` 일 때의 행동을 정할 것 — **fail-loud(rc=1)** 를 기본으로 하고, 무인 위임이면 803~805 행 주석이 이미 권하는 대로 `-p` 경로로 보낸다
    - ③ **출력과 실제 성사를 분리**할 것. `위임 완료(interactive)` 는 send-keys 가 성공했다는 뜻일 뿐이다. 주입 후 pane 을 재확인해 프롬프트가 소비됐는지 보고 rc 를 정한다
    - ④ Issue492 선례를 그대로 쓸 것 — 봇 스폰 경로는 이미 `verdict != dead` 를 **rc=1 거부**로 바꿨다(786~791 행). 같은 처방을 일반 위임에 넓히는 것이 본 이슈다
    - ⑤ **판정 수단을 `capture-pane` 으로 두지 말 것** — `claude -p` 는 최종 출력 전까지 화면을 그리지 않아 **살아 있는 `-p` 세션과 맨 쉘이 화면상 같다**. 이번 오판의 1차 지점이다. pane 자식 프로세스로 본다: `tmux list-panes -t <target> -F '#{pane_pid}' | xargs -I{} pgrep -P {} -fl`. `pgrep -f` 단독은 Issue439 의 명령줄 오탐이 남고 *"이 pane 의 것인가"* 도 답하지 못한다
    - ⑥ 곁가지: 완료된 `-p` 위임이 **커밋 없이 스테이징만 남기고** 끝나면 다음 세션이 "넘겨받은 몫"인지 "미완"인지 구분할 수 없다. 위임 프롬프트에 커밋까지를 계약으로 박을지 별도 판단

## Issue505: hub 봇 카드에서 조직도(`/fbot-map`)로 넘어갈 길이 없다 — 클릭이 아코디언에 점유됨 ✅
* 목적: hub 「🤖 핀봇 현황」의 **봇 카드에서 그 봇의 조직도로 갈 수 없다.** 카드 본체 클릭은 Issue401 펼침 상세(아코디언)가 점유해 사용자 눈에는 *"내용만 조금 확대"* 로만 보이고, 조직도 링크는 그룹 헤더 우측 끝의 작은 👥 뿐이라 **개체 단위 진입점이 0개**다. 사용자 지시(2026-09-19): *"각 핀봇에서 해당 페이지로 넘어가야 함 — 아이콘을 만들 것이 아님"*
* 구현 명세:
    - `botCard()` 의 봇 **제목 자체**를 앵커로 만든다 — `/fbot-map?tab=board#bot=<bot_id>`, `target=_blank`. 아이콘 부착이 아니라 이름이 진입점이다(사용자 지시)
    - board `readHash()` 에 `bot` 키를 추가하고, 데이터 도착 후 `bot_id` 로 `seat.addr` 을 찾아 `state.sel` 로 승격한 뒤 `writeHash()` 로 `sel=` 로 정규화한다. 자리 없는 봇(미배치)은 승격 실패해도 보드가 그대로 뜬다(fail-soft)
    - `bindBotToggle()` 의 click·keydown 에 `e.target.closest('a')` 가드 — 링크 클릭이 아코디언을 **동시에** 토글하지 않게. Issue401 25항(카드 클릭=펼침)은 그대로 보존한다
    - CSS `.bot-name-link`(색 상속·hover 밑줄) + i18n `bots.openBoardTitle` ko/en
    - 검증: 브라우저로 hub 를 열어 카드 제목 클릭 → 새 탭 board 에서 **그 봇의 자리가 선택된 상태**로 열리는지 실측

## Issue504: `/mq` 표에 in_progress 경과 배지 — prj3#Issue638_1 의 화면 절반 ✅
* 목적: prj3#Issue638_1 이 tick 쪽 감시(경과 집계 + Discord 백오프 통지)를 세웠으나, **화면 배지는 표 렌더를 소유한 이쪽 몫으로 남았다.** `/mq` 목록은 `in_progress` 를 재발견할 **유일한 경로**다 — 재질의 대상에서 빠져 있고 stale 자동 정리 대상도 아니라, 화면에서 눈에 띄지 않으면 사람이 알 방법이 없다
* depends: prj3#Issue638_1
* 구현 명세:
    - `_mq_collect()` 가 항목에 경과(`started_at` 없으면 큐 파일 mtime 기준)를 실어 내보내고, `/mq` 표의 상태 열 `in_progress` 배지 옆에 **경과 시간**을 표시한다
    - 임계 초과분은 시각적으로 구분한다(색·아이콘). 임계값은 prj3 policy `wip_stale_hours` 를 **읽어서** 쓴다 — 숫자를 이쪽에 복제하면 두 곳이 갈라진다
    - 기준 시각이 없는 항목도 감시 면제를 만들지 않는다(mtime 폴백 — 선행 구현과 같은 규칙)
    - 검증: in_progress 항목을 임계 미만·초과 2건 만들고 `/mq` 를 열어 배지·강조가 갈리는지 확인

## Issue503: 이슈맵 페이지에서 바로 재생성 — 🔄 업데이트 버튼 ✅
* 목적: `/issue-map` 으로 연 관계도가 낡았을 때(`Issue.md` 가 더 최신) 화면은 "흐림 표식" 으로 고지만 하고, 재생성은 **터미널로 가서 `/fpm-issue-map` 을 치는 것** 뿐이었다. 폰·원격 브라우저에서는 그 경로가 아예 없다. 보고 있는 그 자리에서 갱신할 수 있어야 한다
* 구현 명세:
    - **버튼은 serve 시점 주입**(`COPY_LINK_SHIM` 동형). 생성기가 버튼을 심으면 ① 이미 만들어진 맵에는 버튼이 없어 *재생성해야 재생성 버튼이 생기는* 닭-달걀이 되고 ② `file://` 로 연 맵에 눌러도 안 되는 거짓 버튼이 남는다
    - 엔드포인트 `POST /issue-map/rebuild {cwd}` — 게이트는 GET `/issue-map` 과 **같은 함수**를 공유(등록 프로젝트 at-or-under 화이트리스트). 경로는 서버가 재계산하므로 traversal 입력면 없음
    - 생성기 경로 해석은 [fpm-issue-map.md](plugins/fpm-core/commands/fpm-issue-map.md) 의 2단계 resolver(플러그인 번들 → 글로벌 SCAR) 미러. 하드코딩 금지
    - 재생성 후 `_issue_map_cache` 무효화 — 안 하면 TTL 동안 stale 표식이 그대로 남는다

## Issue502: hub 가 tick 을 SIGKILL 해 고아 락을 남긴다 — /mq 클릭이 30분간 무효 ✅
* 목적: `/mq` 에서 **진행을 눌러도 아무 일도 일어나지 않고 버튼이 계속 살아 있는** 현상의 원인. UI 버그가 아니라 **큐 전체가 멈춰 있었다**
* 구현 명세:
    - **B (본 이슈)**: `run()` 을 `Popen` + `communicate(timeout)` 로 바꿔 **SIGTERM 을 먼저** 준다. 그래도 안 죽으면 SIGKILL. kill 이 끝나면 `_mq_reap_orphan_lock()` 으로 **자기가 죽인 tick 의 잔여 락만** 걷는다 — 살아 있는 tick 이 하나라도 있으면 손대지 않고, `rm -rf` 가 아니라 `os.rmdir`(빈 디렉토리 전용)로 지운다
    - **C (본 이슈)**: `consumed:false` 일 때 응답에 락 상태(`held`·`age_sec`·`alive`)를 실어 UI 가 **사실대로** 안내한다. 종전 문구 *"다음 tick(≤5분)이 반영"* 은 락이 고아면 30분간 거짓말이었다
    - **A (prj3 소관 · 별도 등록)**: 락에 PID 를 기록하고 보유 프로세스 liveness 로 stale 을 즉시 판정. 30분 대기 자체를 없앤다. `~/.claude/mcp/aoa-mq/aoa-mq-tick.sh` — 글로벌 SCAR 라 `~/.claude/Issue.md` 에 등록
    - 대상: `plugins/fpm-core/services/hub/server.py`

## Issue501: /mq 내용 열 확장 — 출처를 `@`·` (` 에서 접어 잉여 폭을 본문에 넘긴다 ✅
* 목적: 열을 6개까지 줄였는데도 **내용 열이 화면의 3분의 1 남짓**이다. 출처 `claude@sreMsa (fbot-lead-sremsa)` 가 `nowrap` 단일 줄이라 열 하나가 30자 폭을 점유하고, `td.msg` 에 걸린 `max-width` 가 남는 폭을 본문이 받지 못하게 막는다
* depends: Issue500
* 구현 명세:
    - 출처: `srcCell()` 로 `@` 뒤·` (` 앞에 `<br>` 삽입. 열 폭이 최장 조각 하나로 수렴한다. `nowrap` 은 유지 — 조각 **안쪽**이 임의로 깨지면 오히려 읽기 어렵다
    - 내용: `max-width` 제거 후 `width:100%` — auto table layout 에서 잉여 폭이 본문 열로 몰린다
    - 필터·검색은 원본 `x.source` 를 그대로 쓰므로 영향 없음(`<br>` 은 표시 계층에만 들어간다)
    - 대상: `plugins/fpm-core/services/hub/server.py` `_MQ_PAGE_HTML`

## Issue500: /mq 큐 표 2차 접기 — 출처·질의 통합 · 마감 2줄 · ID 강조 반전 ✅
* 목적: [Issue498](Issue.md) 로 열 8 → 7 까지 줄였으나 **질의 열이 전 항목 `0` 인 채 폭을 통째로 먹고**, 마감은 `2026-09-19 09:00:00` 한 줄이라 여전히 가로를 밀어낸다
* depends: Issue498
* 구현 명세:
    - 출처·질의: 열 1개로 병합, **출처 위 · 질의 아래**(`질의 N` 라벨 동반 — 헤더가 스크롤 밖으로 나가도 숫자의 뜻이 남는다). 헤더 `출처 / 질의`, 두 키 모두 정렬 가능
    - 마감: `2026-09-19`(진함·위) / `09:00:00`(흐림·아래). 값이 없으면 `–` 한 줄
    - ID: 강조 반전 — `114718-001`(흐림·위) / `<commit>`(진함·아래)
    - `colspan="7"` → `6` 동반 수정
    - 대상: `plugins/fpm-core/services/hub/server.py` `_MQ_PAGE_HTML`

## Issue498: /mq 큐 표 가독성 — ID 2줄 분할 + 상태·유형 열 통합 ✅
* 목적: `/mq` 큐 표가 가로로 퍼져 **내용 열이 sticky 처리 열에 밀려 잘린다**. 정작 읽어야 할 것은 내용인데 고정폭 메타(ID·상태·유형)가 가로를 먹는다
* 구현 명세:
    - ID: `YYYYMMDD` / `HHMMSS-SEQ` 2줄. 날짜는 식별 보조라 흐리게, 시각-순번을 본문 톤으로
    - 상태·유형: 열 1개로 병합, 상태 배지 위 · 유형 아래 2줄. 헤더는 `상태 / 유형` 이고 **두 키 모두 정렬 가능**해야 한다(`/ 유형` 을 별도 `data-k` 로 두고 버블링 차단)
    - `colspan="8"` → `7` 동반 수정 (빈 목록 행)
    - 대상: `plugins/fpm-core/services/hub/server.py` `_MQ_PAGE_HTML`

## Issue492: fpm-do 창 이름이 prj 단위라 한 prj 에 봇 2기를 못 띄운다 — 작업이 남의 세션에 섞인다 ✅
* 목적: 시나리오 검증(복합 프로젝트·발굴 핀봇) 중 **실발생**. 발굴핀봇 스폰이 prj3 팀장핀봇 세션에 그대로 밀려 들어가 **작업이 엉뚱한 봇에 귀속**됐다. 조직 규모가 커질수록 반드시 재발한다
* 구현 명세:
    - 창 이름에 **봇 식별자를 넣는다** — `FBOT_ID` 가 있으면 `pmdo<prj>-<bot-slug>`. 없으면 현행 `pmdo<prj>` 유지(일반 위임 동작 불변)
    - `FBOT_ID` 스폰인데 대상 창이 **claude 로 점유 중**이면 send-keys 하지 않는다 — 새 창을 만들거나 **fail-loud 로 거부**(rc≠0). 조용한 오염보다 실패가 낫다
    - 기존 `dispatch-claim`(prj3#Issue555) 은 *같은 배분*의 중복 스폰만 막는다 — **다른 배분이 같은 창을 만나는 경우**는 못 잡는다. 축이 다르므로 별도 가드가 필요하다
    - 검증: ⓐ 같은 prj 에 lead·scout 동시 스폰 → 창 2개·결속 2건 ⓑ 점유 창에 강제 스폰 시 rc≠0 ⓒ 일반 위임(FBOT_ID 없음) 동작 불변

## Issue491: 상비 핀봇에 「해고 검토 요청」 버튼이 뜬다 — 조직 골격은 해고 대상이 아니다 ✅
* 목적: 사용자 지시(2026-09-10) — *"필수 핀봇은 「해고 검토 요청」 버튼 있으면 아니됨."* 상비봇은 **조직 골격**이라 해고하면 그 자리의 기능이 통째로 사라진다. 눌릴 수 있는 자리에 둔 것 자체가 결함이다
* 구현 명세:
    - `_fbot_board_payload`(또는 bots 조립부)에서 각 봇에 **`core: true|false`** 를 싣는다. 판정은 prj3 `is_core_bot` 과 **동일 규칙**으로 — 규칙을 새로 쓰지 말고 옮긴다(단일 지점 유지)
    - 카드 렌더에서 `core` 면 「해고 검토 요청」을 **만들지 않는다**. 숨김(CSS)이 아니라 미생성 — DOM 에 있으면 개발자도구로 눌린다
    - 대신 **왜 없는지 1줄**을 남긴다(ex: *"상비 — 조직 골격이라 해고 대상이 아니다"*). 버튼만 사라지면 사용자는 렌더 실패로 읽는다
    - 「재기동 요청(wake)」은 **그대로 둔다** — 상비봇도 깨울 수는 있어야 한다
    - 서버측 `/fbot-mq-confirm` 에도 **같은 판정으로 방어**한다. 버튼을 지우는 것은 UI 이고, 엔드포인트는 직접 호출될 수 있다 — `action=terminate` + 상비면 거부
    - 검증: ego-browser 로 상비 4종 카드에 버튼 부재·비상비 카드에 버튼 존재 · `curl -X POST /fbot-mq-confirm` 로 상비 terminate 가 거부되는지

## Issue489: hub 테스트가 2세대에서 사라진 mermaid API 를 계속 부른다 ✅
* 목적: 보드 2세대(Cytoscape) 전환 때 서버가 mermaid 문자열을 만들지 않게 되었는데 `test_fbot_map_issue402.py` 가 그 함수를 계속 호출해 **회귀가 통째로 죽어 있었다**. 이름 개편(prj3#Issue610) 회귀를 돌리다 드러났다
* 구현 명세:
    - 검증 대상을 **렌더 문자열에서 데이터 층으로** 내렸다 — 표기 요구(prj·아이콘·개체색·고아 구분·세션 배지)는 그대로 유효하고 이제 노드 필드가 그 계약을 진다
    - 흐름 그래프는 `_fbot_deadlocks` 판정 + `dispatch[].sign`·`recent` 로, 페이지는 `id="fb-cy-org"`·`var DATA={org:` 로 확인
    - 결과 **216 케이스 전건 통과** · hub 25파일 전건 통과

## Issue488: fpm-do — Issue485 완료-판정 가드가 죽어 있었다 (`completed_block` 은 디렉토리를 받는데 `…/Issue.md` 를 넘김) ✅
* 목적: prj3#Issue591 안정성 S1 실측 — 완료 이슈(prj2 Issue1) 감시가 켜진 채 `completed · 0s` 반환. 추적 결과 Issue485 가 넣은 두 가드(변환 ③·감시 끔) 모두 `completed_block "$prj_path/Issue.md"` 로 호출 → 함수가 `/Issue.md` 를 다시 붙여 `Issue.md/Issue.md` → 항상 빈 값 → 가드 미발동. 실전에선 검토 어휘 규칙(②)이 대신 막아 드러나지 않았다
* depends: Issue485, Issue487

## Issue487: fpm-do — bare 숫자 fallback 이 영숫자 토큰 속 숫자(`S1`·`v2`·날짜)를 이슈 번호로 오인 ✅
* 목적: prj3#Issue591 안정성 S1 실측 — 위임 프롬프트 *"안정성 검토 S1 — …"* 에서 `extract_issnum` ③ fallback 이 `S1` 의 1 을 뽑아 `prj2#Issue1`(2026-06 완료)을 감시, 첫 폴링에 `completed · 0s` 로 반환. 작업은 정상 완료됐으나 감시가 엉뚱한 곳을 봤다(Issue417 의 `p2`·`prj16` 오인과 같은 계열 — 그때는 prj 접두만 걷어냈다)
* depends: Issue485

## Issue486: hub 중요 칩 — 응답 대기 알림에서 대상 세션으로 못 가고, 실패해도 세션 ID 조차 못 얻음 ✅
* 목적: 헤더 중요 칩 `fWarrangeCli — 응답 27분 대기, 요청 필요` 를 눌러도 그 세션에 도달할 수 없다. 칩이 가진 정보가 활동 피드 항목 id 뿐이라 **피드로 스크롤**만 하고(피드가 접혀 있으면 아무 일도 안 일어난다), 세션 이동 경로가 아예 없다. 사용자 지시 — 이동이 불가하면 **세션 ID 라도 클립보드에 복사**할 것
* 구현 명세:
    - 서버 `_compute_important_events` R2: 같은 cwd 의 live 세션 후보 중 **피드 항목 ts 와 갱신 시각이 가장 가까운** 세션을 골라 `sid`/`cwd`/`session_url`/`origin` 을 이벤트에 부착
    - 클라 `renderImportant`: `sid` 보유 칩은 `impGotoSession(this)` 로 배선(데이터는 `data-*` 로 전달)
    - `impGotoSession`: origin=vscode/zed → `openSessionRaw` 로 탭 포커스, 실패 시 sid 복사 / origin=terminal → 즉시 sid 복사 + 사유 토스트 / sid 없음 → 기존 피드 포커스 폴백
    - 복사는 insecure context(host.local) 대비 `execCommand` → `prompt` 3단 폴백 (Issue276 과 동일 규약)
    - i18n `msg.sidCopied*` ko/en 동시 추가 (test_i18n_parity 통과)

## Issue485: fpm-do — 완료된 이슈의 검토·조사 위임이 `/issue-fix` 로 둔갑하고 감시가 즉시 `completed` 로 오판 ✅
* 목적: prj3#Issue573 실측(2026-09-07 21:05, 세션 `<commit>`) — 중역핀봇이 *"Issue86 은 이미 완료다. 해결 결과를 검토하라"* 를 prj5 PM 에 위임하자 ① `resolve_cmd` 가 `Issue86`+`해결` 어휘로 `/issue-fix-g 86` 을 만들어 **검토가 재수정 지시로 바뀌었고** ② 감시 번호 86 이 이미 ✅ 라 첫 폴링에서 `completed · noHash · 0s` 로 반환해 **완료 통지가 영영 오지 않았다**(prj3 memory 의 "prj 번호 위임 감시 오탐" 재발)

## Issue476: `pm-new` 등록 게이트에 저작자 판정이 없다 — 남의 repo 가 명부에 든다 ✅
* 목적: 등록 시 *"이게 내 프로젝트인가"* 를 묻는 자리가 없어 **외부 저작 클론이 명부에 섞였다**. 실발생 1건(prj17)이 212일 무커밋 🔴 로 잡혀 일몰 심사 후보까지 올라갔는데, 실제로는 방치가 아니라 **남의 repo** 였다
* 구현 명세:
    - **판정 한 줄**: *"내 커밋이 0건이고 origin 이 upstream 이면 등록하지 않는다."* 둘 다여야 한다 — fork 후 내가 커밋했으면 정당한 내 프로젝트다
    - ⚠️ **경로 기준(`_open/` 하위 제외)으로 잡지 말 것** — 그것은 관례일 뿐이라 보관소 밖에 둔 남의 repo 를 못 잡는다. prj6 초안이 경로 기준이었고, 저작자 기준이 실측 가능하고 경로에 의존하지 않는다는 이유로 바꿨다
    - `pm` 스킬 등록 절차에 확인 단계 추가 — `git log --author` 0건 + `git remote get-url origin` 이 upstream 이면 **경고 후 사용자 확인**. 차단이 아니라 확인이다(의도적 등록도 있을 수 있다)
    - 기존 명부 전수 점검은 **하지 않는다** — prj6#Issue7 이 미할당 25건을 이미 훑었고 나온 것은 prj17 하나다. 나머지는 손댈 때 걸린다
    - 연관: Issue472_7(`pm-new` 가 L1 을 얹는다)과 같은 등록 게이트를 건드리므로 함께 손보는 것이 자연스럽다

## Issue471: `fpm-simple-browser` 허용목록이 조항1 을 거부한다 — grep 사각지대 ✅
* 목적: [fpm-identity.md](_doc_arch/fpm-identity.md) 조항 1(외부 링크 = hub URL)을 **지킬수록 깨지는** 지점. hub 가 조항대로 `advertise_url`(MagicDNS 이름) 링크를 만들면 vscode 확장이 그 URL 을 **거부**한다
* depends: Issue469
* 구현 명세:
    - 허용목록을 `advertise_host` 기반으로 — 하드코딩 대신 hub `/healthz` 값 또는 설정에서 유도. **보안 허용목록 완화를 겸하므로 범위를 좁게** 잡을 것(임의 외부 URL 이 열리면 안 된다)
    - `vscode-ext/fpm-simple-browser/README.md:21` 동반 갱신
    - 🔑 재발 방지: **준수 실측을 grep 으로 갈음하지 말 것** — 출구(외부 발신·URL 생성·허용목록) 목록을 전수 대조하는 것이 시작점이다

## Issue475: `fpm-do` 가 자유 명령 위임에서 조용히 죽는다 — `set -e` + AND-list ✅
* 목적: `/issue-fix-*` 형태로 **변환되지 않는 모든 위임**이 무출력·rc=0 으로 종료된다. 실패했는데 성공처럼 보이므로 호출자는 위임이 걸린 줄 안다
* 구현 명세:
    - `[ -n "$n" ] && { ...; }` → `if [ -n "$n" ]; then ...; fi` (AND-list 를 없앤다) 또는 각 분기 뒤 `|| true`
    - 회귀 확인: ① `/issue-fix-g 3` ② `"Issue472 …"` ③ `"5 …"` ④ 숫자 0개 자유 명령 — **네 형태 모두** 위임이 걸리는가
    - ⚠️ **소유 경계 확인 필요** — 설계 SSOT 는 prj3 [`_doc_arch/fpm-do.md`](~/.claude/_doc_arch/fpm-do.md), 실행체는 `~/.bin/fpm-do`(prj5 가 `~/.bin` 배포 관리). 글로벌 SCAR 변경 가드 대상이므로 **prj3 `Issue.md` 등록 후 별도 세션**에서 수정한다. 본 이슈는 prj1 측 발견 기록이다
    - 무출력 자체도 결함이다 — `set -e` 로 죽더라도 trap 으로 사유 1줄은 남겨야 한다

## Issue474: tagcheck 가 서브이슈 번호를 구조적으로 거부한다 — `HEADING_RE` 가 `##` 만 본다 ✅
* 목적: 코드 주석에 **서브이슈 번호를 달 수 없다.** [precommit-tagcheck.py:29](scripts/precommit-tagcheck.py#L29) 의 `HEADING_RE` 가 `^## Issue` 만 매치하는데 서브이슈 헤딩은 `### Issue472_2:` 이므로, 정상 등록된 서브이슈도 *"오타·미등록 번호"* 로 판정되어 커밋이 거부된다
* 구현 명세:
    - `HEADING_RE` 를 `^#{2,3} Issue(...)` 로 확장. `issue-g.md` 규칙6·7 이 서브이슈를 부모 하위에 두도록 규정하므로 `###` 는 정상 형태다
    - L109 의 `HEADING_RE.match` 도 같은 패턴을 쓰므로 자동 해소된다
    - 회귀 확인: `### Issue{N}_{M}:` 등록분을 코드에 태그한 커밋이 통과하는가 · 미등록 `IssueN_M` 은 여전히 거부되는가
    - ⚠️ **부모 번호 태그를 금지하지는 않는다** — 코드가 부모 이슈 전체의 산출물인 경우가 정상이다. 서브이슈 번호를 **쓸 수 있게** 하는 것이 목적이지 강제가 아니다

## Issue472: 프로젝트 아이덴티티·목표 3층 체계 — CLAUDE.md frontmatter 소유 + Identity.md 집계 ✅
* 목적: 프로젝트가 **무엇이고 어디로 가는가**가 4곳에 흩어져 대부분 비어 있다. [fpm-identity.md](_doc_arch/fpm-identity.md) 가 생긴 이유(*"규약을 아는 곳은 있었으나 규약이 적힌 곳이 없었다"*)가 프로젝트 단위로 그대로 반복되는 중
* depends: Issue469, prj6#Issue2
* 구현 명세:
    - **3층 + 소유 주체** — L1 한 줄 정체성·수명은 각 프로젝트 `CLAUDE.md` frontmatter · L2 불변 조항 문서는 각 프로젝트 `_doc_arch/{name}-identity.md`(영속형+외부노출) · L3 **방법론·템플릿**은 prj6 `___architect`(조항 4) · **집계 생성물·수집기는 prj1**
    - **L1 필드 9종** (선택 2) — `prj`·`identity`(현재 무엇인가)·`identity_origin`(최초 목적, **갈렸을 때만**)·`not`(무엇이 아닌가)·`goal_parent`(목적 트리 부모)·`lifetime`(`finite`/`perpetual`)·`outcome`(기대 성과)·`deadline`(시한, 영속형 생략 가능)·`status`
    - **CLAUDE.md 에 두는 근거**: 매 세션 자동 로드되는 유일한 파일 → 정체성이 문서가 아니라 **작업 중 판정 기준**으로 작동한다. 별도 파일은 안 읽혀서 썩는다
    - 집계 `Identity.md` 는 **생성물**(직접 편집 금지). 미기재는 `⚠️ 미기재` 로 출력
    - ⚠️ **알림·스케줄·훅을 만들지 않는다** (prj6 조항 6) — 비어 있음·시한 경과는 **볼 때 보이는 표면**에만 노출한다. 목적 트리 `미할당` 과 같은 철학
    - 50개 일괄 금지 — 활성분부터. 나머지는 미기재로 남겨 노출만 한다

## Issue473: 조직도 노드가 아이콘 갤러리가 된다 — mermaid 주입 인라인 style 이 `width=16` 을 덮어씀 ✅
* 목적: 사용자 지적 — 조직도 아이콘이 너무 커서 한 화면에 조직이 안 담긴다. 노드가 아이콘 갤러리가 되고 정작 **관계**가 안 보인다
* 구현 명세:
    - [server.py](plugins/fpm-core/services/hub/server.py) `_render_fbot_map` CSS 에 `pre.mermaid img{display:inline-block !important;width:2.4em !important;height:2.4em !important;vertical-align:middle;margin-right:.25em}` 1규칙 추가. 인라인 style 을 이기는 수단은 `!important` 뿐
    - 아이콘 SVG 전환은 **불필요** — `data/fbot/icons/*.svg` 로 이미 전부 SVG 다(신규 생성분도 `fbot-icon` 스킬이 SVG 로 만든다). 구조 변경 0

## Issue469: 조항1(외부 링크=hub URL) 코드 정합 — aoa-mq 폴백 통일 + 발신 가드 ✅
* 목적: [fpm-identity.md](_doc_arch/fpm-identity.md) 조항 1 을 신설하며 실측했더니, 같은 규약이 코드 **3곳에서 각자 발명**되어 있었고 성숙도가 갈렸다. 조항을 문서로 박제했으니 구현을 그 문서에 맞춘다. 규약이 적힌 곳이 없어 새 출구마다 재발명되던 것이 근본 원인이다.
* 구현 명세:
    - `aoa-mq-tick.sh`: `ADVERTISE_HOST` 를 `/healthz` 의 `advertise_url` 조회로 교체. 값 부재 시 **Discord 발송에서 링크 줄을 빼고**, 그 사실을 본문에 1줄 명시(죽은 링크 금지 — 받는 쪽이 "링크 없음"과 "hub 꺼짐"을 구분할 수 있어야 함)
    - 잔존 0건 검증: `grep -rn "host\.local" mcp/ plugins/ sh/ scripts/` → 0
    - 조항 집행 가드(선택, 별도 판단): 외부 발신 직전 페이로드에서 로컬 절대경로·`file://`·`127.0.0.1`·`*.local` 을 검출하는 hook. 현재 조항 1 은 집행 수단이 없는 **passive** 상태이며, 가드를 넣어야 advisory 이상으로 올라간다
    - 종결 시 [fpm-identity.md](_doc_arch/fpm-identity.md) "현행 준수 실측" 표와 "미해결 항목" 을 같은 커밋으로 갱신

## Issue258: hub 내부 탭 alt+w 닫기 시 Chrome 크래시 — **macOS 접근성(AX) abort** ✅
* 목적: Issue223(디바운스)·237(playwright headless)·250(iframe fallback) 이후에도 Chrome 이 죽는 케이스 잔존. 사용자 확정 repro: **"hub 탭 여러 개 떠있을 때 + 내부 탭 alt+w 로 닫을 때"**. "완전 해결"(탭 수 무관) 요구.
* depends: Issue223, Issue237, Issue250

## Issue461: 공개 마켓 repo 는 sanitize 미적용 — 미러와 위생 정책 비대칭 + 유물 태그 ✅
* 목적: 미러(prj8)는 sanitize 를 거치는데 마켓 repo(prj20)로 가는 `do_publish` 는 **정본을 무치환 rsync** 한다. 공개 repo 에 내부 호스트명이 그대로 게시되는 상태
* 구현 명세:
    - 위생 정책을 어느 쪽으로 통일할지 **먼저 결정** — ⓐ 마켓도 sanitize 적용 vs ⓑ 내부 호스트명을 공개 허용으로 명문화
    - 유물 태그 삭제는 **사용자 승인 필수**(원격 ref 파괴 — `input-interpretation-rules` 예외 아님)

## Issue465: hub `server.py` 이중화 — 실행본과 배포 정본이 따로 있다 ✅
* 목적: `services/hub/`(실행)와 `plugins/fpm-core/services/hub/`(배포 정본)가 따로 존재해 bundle-sync 로만 일치가 유지된다. 한쪽만 고치면 조용히 갈라지는 구조 — 2원 자산의 전형
* 구현 명세: ⓐ 단일화(심볼릭 링크·단일 소스) vs ⓑ 현행 유지 + 자동 검증 강화 판정 → 택일 후 적용. 배포 경로에 영향이 크므로 배포 사이클 밖에서 착수

## Issue466: 에디터 지정이 macOS 전용 — `open -a` 잔존 (Issue432 잔여) ✅
* 목적: `_open_cmd()` 로 열기 자체는 3축 분기됐으나 **에디터 지정 경로**는 `open -a` 를 그대로 쓴다. Linux(host)·Windows(jpc1)에서 에디터 지정이 동작하지 않음
* 구현 명세: `open -a` 사용처 전수 → 플랫폼 분기(macOS `open -a` · Linux `xdg-open`/직접 실행 · Windows `start`) → 3축 스모크

## Issue459: 미러 무결성 매니페스트가 sanitize **이전** 기준으로 생성됨 — 소비자 `check.sh` 가 항상 FAIL ✅
* 목적: `.fpm-integrity.json` 은 정본 `$SRC/plugins/fpm-core` 바이트로 생성되는데 forward 는 미러에 **sanitize 변환본**을 쓴다. 매니페스트가 미러 바이트를 검증할 수 없어 **설치한 소비자가 check.sh 를 돌리면 무조건 무결성 FAIL** — 진짜 변조와 구분이 안 되므로 게이트가 무력화됨
* 구현 명세:
    - `gen-integrity-manifest.sh` 호출 시점을 forward(sanitize) **이후 미러에서** 재생성·커밋하도록 배포 순서 교정
    - 교정 후 미러에서 `check.sh --quiet` 무결성 FAIL 0 을 종결 조건으로 확인

## Issue467: `_doc_work/board/**/README.md` 추적 정책 (Issue430 곁가지) ✅
* 목적: gitignore 앵커를 고친 뒤 그동안 누락돼 있던 board README 들이 추적 대상으로 드러났다. 추적할지 계속 제외할지 정책 미정
* 구현 명세: board 산출물의 수명(이슈 단위 휘발 vs 영속) 판정 → gitignore 확정 → 이미 추적 중인 것 정리

## Issue463: `z_htm` 읽기 경로 제거 — 유지 근거의 전제 2개가 모두 소멸 ✅
* 목적: `_doc_arch/htm-lifecycle-design.md` 가 읽기 경로를 유지한 유일한 근거는 "제거하면 prj2 의 htm 77건이 즉시 403" 이었는데, 2026-09-01 재대조에서 그 피해 대상이 실측 0건으로 확인됨. 문서가 스스로 적어 둔 재검토 조건이 충족된 상태
* 구현 명세: `services/hub/server.py:144` `HTM_DIRS` 1줄 제거 + 주석·docstring 6건 정리 → `htm-lifecycle-design.md` FIXME 종결. 제거 후 hub 문서 링크 스모크 1회

## Issue457: deploy 에 정본↔미러 문서 diff 검출 가드 — INSTALL drift 재발 방지 ✅
* 목적: 코드·브랜치 가드(F5 계열)는 문서 역류를 못 잡는다 — INSTALL.md drift(Issue441) 실측의 재발 방지. `fpm-gitflow.md` "문서 파일도 C1~C3 대상" [TODO] 의 집행체 (후보 승격)
* 구현 명세: deploy 전 단계에서 정본↔미러 md 대조(tdd `mirror-doc-no-orphan-edit` 의 배포 게이트 편입 검토)

## Issue456: `check.sh` editor.yml 파싱이 로케일에 좌우된다 — LC_ALL=ko 에서 주석 미제거 WARN 13건 ✅
* 목적: [`sh/check.sh`](sh/check.sh) 409행 `sed -E` 가 host(`LC_ALL=ko_KR.UTF-8`)에서 주석을 못 걷어 한글 낱말을 에디터 이름으로 오인, WARN 13건 잡음. 실해는 없으나 같은 파싱이 다른 값에 번지면 오판이 된다 (후보 승격 — host 실측 2026-08-31)
* 구현 명세: 해당 sed 호출에 `LC_ALL=C` 접두(또는 파싱을 python 으로) + host 재실측으로 WARN 0 확인

## Issue441: `INSTALL.md` 가 prj1 ↔ 미러로 갈라졌다 — 미러 쪽이 더 최신이다 ✅
* 목적: host 설치 테스트 중 `INSTALL.md` 의 요구사항 절을 보강하려다 발견했다. **미러(prj8)에는 있고 prj1 에는 없는 내용**이 있다 — SSOT 가 하위 사본보다 낡았다
* 구현 명세:
    - ⓐ 두 판본을 **대조**해 미러에만 있는 개선을 prj1 으로 역류시킨다 (i18n 짝 `INSTALL_ko.md` 동반)
    - ⓑ 역류 후 sync 로 재배포해 **양쪽이 같은 내용**임을 확인한다
    - ⓒ 재발 방지 — 미러 직접 커밋이 문서에까지 일어났다는 것은 C1 규약이 문서에는 덜 지켜진다는 뜻이다. `deploy.yml` 에 **prj1↔미러 문서 drift 케이스**를 둘지 검토한다
    - ⓓ 검증: `diff` 로 두 판본의 요구사항 절이 일치

## Issue455: `..ask` 모달에서 답한 질문이 계속 펼쳐져 있어 다음 질문이 화면 밖으로 밀린다 — 질문 접기 ✅
* 목적: 사용자 지적(스크린샷 실측) — 질문 2건에 각 옵션 4개·설명문이면 모달 한 화면에 **한 질문도 다 안 들어간다**. 이미 답한 질문이 같은 높이를 계속 차지해, 다음 질문을 보려면 매번 스크롤해야 하고 지금 무엇에 답하는 중인지도 흐려진다
* depends: Issue452
* 구현 명세:
    - ⓐ `legend` 를 토글로 — 클릭하면 그 카드 본문만 접힌다. caret 로 상태 표시
    - ⓑ **답하면 자동으로 접는다** — radio 선택 시 그 카드를 접고 legend 에 **선택한 라벨을 요약**으로 남긴다(무엇을 골랐는지 접힌 채로 보여야 한다). 접은 뒤 다음 미답 카드로 스크롤
    - ⓒ 자동 접기를 **하면 안 되는 경우**를 지킨다: ① checkbox(multiSelect — 여러 개 고르는 중) ② '기타 (직접 입력)' 선택(입력이 남았다) ③ 카드가 1개뿐(접을 이유가 없다)
    - ⓓ CSP — shim JS 는 nonce 를 타므로 인라인 핸들러 금지, `addEventListener` 만 (Issue452 와 동일 제약)
    - ⓔ 폼 구조에 과하게 기대지 않는다 — 폼 HTML 은 Claude 생성이라 class 가 어긋날 수 있다. `legend` 가 있는 `fieldset` 이면 붙인다

## Issue449: aoa 정책 템플릿이 정본·미러 두 벌로 갈라진다 — 동기 수단도 검사도 없다 ✅
* 목적: Issue447 처리 중 실측으로 드러났다. `data/aoa/policy.default.yml` 이 **정본(prj1)과 미러(prj8) 양쪽에 각각 존재**하는데, `publishable-policy.yml` 의 `exclude[]` 에 `data/aoa/` 가 있어 forward 가 이 파일을 전송하지 않는다. 즉 **한쪽을 고쳐도 다른 쪽은 영원히 모른다**
* depends: Issue447
* 구현 명세:
    - ⓐ 세 안 중 택일 — ① 템플릿을 `data/aoa/` **밖**으로 옮긴다(`data/template/` 등. 런타임 디렉토리와 배포 자산을 분리 — 뿌리 제거) ② `exclude[]` 를 `data/aoa/` → 런타임 산출물 개별 항목으로 좁힌다(신규 산출물 자동 노출 갭 발생) ③ 정책 스키마에 `!` 재포함을 도입해 rsync `--include` 로 변환(엔진 변경 — `_commit_is_exclude_only` 등 다른 소비처 영향 검토 필요)
    - ⓑ **미러 결손 4키를 먼저 해소**한다 — ⓐ 결정 전이라도 소비자 실해가 진행 중이다. 미러 직접 수정은 타 repo 이므로 승인 대상
    - ⓒ 이행 후 검증 — 정본과 미러의 템플릿이 **내용 동일**한지 tdd·`check.sh` 중 한 곳에서 본다. 지금은 갈라져도 아무도 모른다
    - ⓓ 같은 형태의 자산이 더 있는지 전수 — "미러 단독 자산 8종"(Issue411 검증 목록)이 각각 왜 단독인지, 갈라짐 검사가 있는지

## Issue452: hub `..ask` 가 맥락 문서를 55vh iframe 에 가둔다 — 주종을 뒤집어 a 문서 위 모달로 ✅
* 목적: `..ask` 는 b(폼)를 주 페이지로 열고 짝 a(`..show` 렌더)를 `<details>`+`iframe height:55vh` 로 종속 임베드했다(prj3#Issue143). 정작 읽어야 할 본문이 반쪽 창에 갇혀 이중 스크롤이 되고, iframe src 가 `/md-doc` 셸이라 hub 헤더가 두 번 렌더되며, 탭·URL 이 2개로 갈렸다. **맥락이 주(主), 질문이 종(從)** 이 되도록 뒤집는다. 본 이슈 범위는 **hub 서버**뿐 — 생성 지점(hook `show-pair` 스니펫)은 짝 이슈 prj3#Issue492

## Issue454: 조직도에 완료·취소 배분과 원장 고아가 상시 그려진다 — 기록을 옵션 버튼으로 ✅
* 목적: 사용자 지적 — 원장에만 남은 고아(fbot-research-issue4363, done)가 점선으로 **영원히** 남는다. 조직도의 목적은 "지금 어떤 핀봇이 어떤 핀봇에게 일을 시키는가" 이지 done·cancelled 잔재 열람이 아니다. 옵션 버튼 요구

## Issue446: hub 의 `/tmp` 상태 경로가 셸과 python 에서 **다른 폴더**다 — Windows 에서 상태 파일이 갈라진다 ✅
* 목적: Issue437 검증 중 발견. hub 가 죽어 pid 파일을 지우려 했는데 **셸에서 지운 파일과 python 이 보는 파일이 서로 달랐다.** 지웠는데도 같은 오류가 반복돼 원인을 한 번 헛짚었다 — 사람을 오진으로 끌고 가는 종류다
* depends: Issue437
* 구현 명세:
    - ⓐ 상태 루트를 **1지점**에서 결정한다. python 은 `/tmp` 하드코딩 대신 `tempfile.gettempdir()`(Windows = `%TEMP%`)를 쓰고, 셸은 **그 값을 물어보는** 형태로 맞춘다 — 양쪽이 각자 계산하면 다시 갈라진다
    - ⓑ `/tmp/___pm/…` 하드코딩을 전수 제거(셸·python 양쪽). 남은 1건이 곧 갈라짐이다
    - ⓒ 이행 — 기존 경로에 파일이 있으면 새 경로로 이관하거나 self-heal 한다. 그냥 옮기면 구동 중인 hub 가 자기 pid 파일을 잃는다
    - ⓓ 검증: jpc1 에서 ① 셸과 python 이 **같은 파일**을 가리키는지 ② `/hub stop` 이 실제 그 파일을 지우는지 ③ macOS 회귀 없음(`/tmp` 그대로)

## Issue451: 조직도 all=1 에 퇴역(휴직·해고)까지 같은 비중으로 그려진다 — 그래프 제외·명부 전수 보존 ✅
* 목적: 사용자 지적 — `?all=1` 전체 뷰에 퇴근이 너무 많다. 실측: taskmgr 그룹 11봇 중 **5봇이 휴직(leave)** 인데 전부 그려짐. `all` 은 하루 축(출근/퇴근) 복원이지 경력 축 퇴역까지 그리라는 뜻이 아니다

## Issue450: 홈 핀봇 카드 퇴근 워커 무한 성장 — 최근 24h 칩만 남기고 "외 N개" 접기 ✅
* 목적: 사용자 지적 — 작업핀봇 그룹에 퇴근 워커 칩 11개가 나열되고 이슈마다 늘어난다. 조직도(?root=fbot-taskmgr, Issue488 활성 기본)와도 정합하지 않는다. 활성 세션의 "외 N개" 관례로 접는다

## Issue447: `policy.default.yml` 이 gitignore 에 걸려 배포되지 않는다 — 소비자의 aoa 부트스트랩이 통째로 막힌다 ✅
* 목적: [`sh/fbot-bootstrap.sh`](sh/fbot-bootstrap.sh) 가 정책 템플릿 정본으로 읽는 `data/aoa/policy.default.yml` 이 **git 이력에 한 번도 올라간 적이 없다.** 소비자는 clone 직후 `🚨 정책 템플릿 부재 (저장소 손상?)` 를 받는다 — 저장소는 멀쩡한데 손상됐다고 보고하는, 사람을 오진으로 끌고 가는 종류다
* 구현 명세:
    - ⓐ [`.gitignore`](.gitignore) 에 `!data/aoa/policy.default.yml` 예외를 둔다 — 런타임 산출물(`registry.db`·`learn.db`·`policy.yml`)은 계속 무시하고 **템플릿만** 추적. 미러 반출 대상인지도 함께 확인한다(`publishable-policy.yml` 이 이미 이 파일을 "미러 단독 자산" 으로 열거하고 있다 — 정본이 없는데 검증 목록에는 있다)
    - ⓑ 템플릿을 **실제로 작성**해 커밋한다. 현재 파일 자체가 없으므로 [`mcp/aoa-memory/policy.py`](mcp/aoa-memory/policy.py) `DEFAULTS` 18키를 근거로 만들되, `consolidation_budget_monthly_tokens: 0`(미지정 시 fail-loud) 같은 항목은 **주석으로 의미를 남긴다**
    - ⓒ tdd 케이스 — 템플릿이 **git 에 추적되는지**(`git ls-files`)를 본다. 파일 존재만 검사하면 저작 머신에서 통과하고 소비자에서 깨진다(Issue435 계열의 함정 그대로다)
    - ⓓ 가드 순서 재검토 — 정책 템플릿 부재가 스토어 생성까지 막을 이유가 있는지. 없다면 policy 단계 직전으로 내린다
    - ⓔ 검증: 깨끗한 clone 에서 `bash sh/fbot-bootstrap.sh` 가 rc=0 이고 `registry.db`·`policy.yml` 이 모두 생기는지

## Issue448: (!) hub 헤더에 핀봇 조직도 버튼 신설 + fbot-map 이모지를 👥 로 분리 ✅
* 목적: 사용자 지적 2건 — ① `/fbot-map` 진입이 핀봇 섹션 안 작은 링크뿐이라 헤더 버튼이 필요 ② 그 링크가 프로젝트 Map 버튼과 같은 🗺 이모지를 써서 **두 지도가 구분되지 않는다**. 조직도는 👥(구성원 은유)로 분리한다(사용자 선택)

## Issue436: `python3` 가 MS Store 스텁인데 설치기가 그것을 실물로 잡아 MCP 커맨드에 박는다 ✅
* 목적: jpc1 에서 MCP 서버 2종(`aoa-mq`·`aoa-memory`)이 **연결 실패**(`CONNECTION_CLOSED`)한다. 원인은 등록된 커맨드가 `…/WindowsApps/python3` — 실행하면 rc=49 로 죽는 **Microsoft Store 리디렉터 스텁**이다. Windows 는 `python3` 라는 이름이 *"있지만 실행되지 않는"* 상태가 기본값이라, `command -v` 만으로는 판정이 안 된다
* 구현 명세:
    - ⓐ 인터프리터 판정을 **존재 → 실행**으로 바꾼다: `"$c" -c 'import sys' >/dev/null 2>&1` 이 통과한 후보만 채택. 후보 순서는 `$FBOT_PYTHON` → `python3` → `python` → `py -3`
    - ⓑ 채택 근거를 **1줄 로그**로 남긴다(어느 후보가 왜 탈락했는지). 지금은 스텁을 잡은 사실이 출력에 안 보인다
    - ⓒ MCP 재등록에 **경로 검증 후 갱신** 경로를 둔다 — 등록된 커맨드의 인터프리터가 실행 불가면 "보존" 이 아니라 교체한다. 사용자 커스터마이즈 보존 원칙과 충돌하므로, 교체는 **실행 실패가 확인된 경우로 한정**한다
    - ⓓ `fbot-bootstrap.sh` 의 실패 메시지에서 FTS5 단정을 걷어낸다 — FTS5 여부를 **실제로 검사한 뒤에만** 그 원인을 말한다
    - ⓔ 검증: jpc1 에서 `claude mcp list` 가 2종 모두 ✔ Connected 인지 확인

## Issue437: Git Bash 에 `pkill`·`pgrep`·`setsid` 가 없다 — hub 재기동이 Windows 에서 성립하지 않는다 ✅
* 목적: 설계문서 W6 축의 실측 결과. tdd `process-mgmt` 가 **FAIL** 이다. Git Bash(MSYS2)는 procps 를 동봉하지 않아 세 명령이 **모두 부재**한다 — "동작 차이" 가 아니라 "없음" 이다
* 구현 명세:
    - ⓐ 프로세스 조회·종료를 **헬퍼 1지점**으로 모은다(`_fpm_pgrep`·`_fpm_pkill`). OS 로 분기하지 말고 **도구 가용성으로 분기**한다 — 원칙 3-1
    - ⓑ Windows 폴백: `tasklist`/`taskkill` 또는 MSYS `ps` 파싱. 어느 쪽이 PID 정합을 유지하는지 jpc1 에서 먼저 측정한다
    - ⓒ 폴백조차 없으면 **조용히 넘어가지 말고** 경고를 낸다 — "재기동했다" 는 거짓 보고가 지금의 실패 양상이다
    - ⓓ 검증: jpc1 에서 `process-mgmt` 케이스 PASS + hub stop/start 실제 확인

## Issue445: 핀봇 조직도·홈에서 "누가 누구에게 일을 시켰는지" 와 "봇↔세션 연결" 이 안 보인다 ✅
* 목적: prj3 세션 위임. 조직 관측의 목적이 *"묻지 않아도 안다"* 인데, 정작 **지시 관계**와 **봇↔Claude 세션 연결**이 화면 어디에도 없어 사용자가 세션 UUID 를 들고 와 "이게 중역핀봇이냐" 고 되물어야 했다(2026-08-31 실발생 — `<commit>-…` 는 `fbot-igmaker-issue335` 였고 나래는 별도 세션 `<commit>-…`).
* 구현 명세:
    - A. 표시 — `_collect_bots()` 에 `parent_title`·`session_id`·`tmux_target` 편입, `botCard()` 표면에 지시자 이름 + 세션 단축칩, `botDetail()` parent 를 **이름(ID)** 로 resolve, `/fbot-map` 명부 표에 **지시자·세션·pane** 3열 추가
    - B. 기록 — `fbot-state.py` 에 `dispatch-record` 서브커맨드 신설(배분 원장 `kind='fbot_dispatch'` 1행 기록, **상한 미차감·미검증** — 이미 일어난 사건의 기록이지 신규 배분 승인이 아니다), `~/.bin/fpm-do` 가 봇 스폰 위임(`FBOT_ID` 있음)에서 호출
    - 판정 단일 지점 유지 — 부모-자식은 `_fbot_root_map()` 재사용, 배분자 해소는 레지스트리 `parent_bot_id`/`whois` 재사용. 재귀·역조회 로직 재작성 금지
    - **중간 사영 파일 금지** — `registry.db` 직독 유지(`server.py` 2913-2914 anti-pattern)
    - payload 비대화 주의 — 신규 필드는 **활성 봇 카드(`bots`)에만**. `bots_roster`(전원)에는 싣지 않는다(아이콘을 루트 봇에만 싣는 기존 판정 승계)
    - 구 스키마 호환 — `session_id`·`tmux_target` 은 prj3#Issue448 ALTER 로 들어온 컬럼이다. `PRAGMA table_info` 로 실재를 확인하고 SELECT 를 구성한다. 없는 DB 에서 `no such column` 으로 핀봇 섹션이 통째로 죽으면 안 된다
    - 2원 배포 동시 수정 — `services/hub/server.py` ↔ `plugins/fpm-core/services/hub/server.py`
    - ⚠️ **repo 경계**: `~/.claude/hooks/fbot-state.py`(prj3 라이브 SSOT)·`~/.bin/fpm-do` 는 **다른 repo** 다. 본 세션은 위임 안전 지시에 따라 **편집만 하고 커밋하지 않는다** — 해당 커밋은 각 repo 소유 세션 몫

## Issue444: hub htm 문서가 목록에서 빠지면 `/hub-rescan` 이 되살리지 못한다 — 활성 세션 프로젝트만 스캔한다 ✅
* 목적: 6일 전 만든 hub 문서를 다시 열자 403 `not a registered htm doc`. **파일은 멀쩡히 있고 tombstone 도 아닌데**, 설계가 약속한 복구 경로(`/hub-rescan`)가 그 파일을 되살리지 못했다. 게다가 이 증상은 *"Tailscale 로만 안 보인다"* 로 오인되기 쉽다 — 원격에서 열려다 실패하지만 실제로는 `127.0.0.1` 도 똑같이 403 이다(실측)
* 구현 명세:
    - [`services/hub/server.py`](services/hub/server.py)(+번들 사본 `plugins/fpm-core/services/hub/server.py`)에 `_registered_project_dirs()` 신설 — `REPO_ROOT/projects/{번호}` 전수를 읽어 존재하는 디렉토리 경로 목록을 반환
    - `_handle_hub_rescan()` 의 스캔 대상을 `for h, p in snap`(런타임 `projects` 만) 에서 **활성 세션 cwd ∪ `_registered_project_dirs()`** 집합으로 확장 — 세션 유무와 무관하게 등록 프로젝트 전체가 스캔 대상이 되어 `_prune_htm_registry` 와 대칭이 맞음
    - 판정 보류: "링크 수명을 registry 수명과 분리해 경로 화이트리스트로 열지" 여부는 별도 설계 결정 사항으로 남긴다 — 이번 수정은 rescan 이 등록 프로젝트를 빠짐없이 스캔하는 것만으로 재현 증상을 해소함

## Issue435: `run-tdd.sh` 가 케이스 0건을 돌고 "전부 통과" 를 낸다 — 검증 체계 자신이 실패를 삼킨다 ✅
* 목적: jpc1 실측에서 `bash tdd/run-tdd.sh` 가 **PASS 0 / FAIL 0 / exit 0 / "✅ 이 머신에서 전부 통과"** 를 출력했다. 한 건도 돌지 않았는데 통과로 보고한 것이다. tdd 는 "조용한 실패" 를 잡으려고 만든 폴더인데 **러너 자신이 그 패턴의 사례**가 됐다
* depends: Issue436
* 구현 명세:
    - ⓐ 케이스 수 파싱을 **fail-loud** 로: 파서가 실패하면 `0` 이 아니라 **즉시 비정상 종료**(rc≠0)한다. "돌 게 없다" 와 "돌 수 없다" 를 구분한다
    - ⓑ **실행 0건이면 통과가 아니다** — `PASS+FAIL == 0` 이면 성공 문구를 내지 말고 rc=1 로 끝낸다. 파싱을 고쳐도 이 가드는 남긴다(다른 이유로 0건이 되는 경우가 또 생긴다)
    - ⓒ 인터프리터 해석을 `python3 → python → py -3` 순 폴백으로. `core.yml:python3-available` 이 이미 쓰는 계약과 일치시킨다
    - ⓓ 검증: 인터프리터를 일부러 못 찾게 한 상태에서 러너를 돌려 **rc≠0** 인지 확인한다

## Issue443: 죽은 `/sync-ma` 자산 폐기 — 호스트 `ma` 부재 (prj5#Issue80 요청) ✅
* 목적: `/sync-ma` 는 **영구 실패 상태**로 방치돼 있었다. 대상 호스트 `ma` 는 2026-04-02 `host` 로 개명됐고 지금 `~/.ssh/config` 에도 DNS 에도 **없다** — 호출하면 `Could not resolve hostname ma` 로 반드시 실패한다. 죽은 커맨드가 목록에 남아 있으면 다음 세션이 그것을 유효한 선택지로 읽는다. 요청 출처는 **prj5(`___common`) Issue80**(2026-08-31 사용자 승인 "전체 진행"), 위임 요청서는 prj5 `_doc_work/plan/sync-ma-retire_task.md`
* depends: prj5#Issue79 (완료 — `/sync-host` 진입점 PATH shim, prj5 `<commit>`·`<commit>`)
* 구현 명세:
    - **삭제 2건**: [`.claude/commands/sync-ma.md`](.claude/commands/sync-ma.md)(wrapper 커맨드) · `.claude/skills/sync-ma/`(폴더째, 내부 `index.md`)
    - **갱신 5건**: [`Harness.md`](Harness.md) "동기화 (sync)" 절 · [`_doc_arch/Harness/Harness.md`](_doc_arch/Harness/Harness.md) sync 도메인 블록·실행 환경 분류 표·글로벌 의존성 표 · [`_doc_arch/prj1-prj5-scope-split.md`](_doc_arch/prj1-prj5-scope-split.md) 43행(🚧 해소) · [`.claude-plugin/README.md`](.claude-plugin/README.md) 공개/비공개 자산 표 · ⚠️ **요청서에 없던 2건 추가** — [`_doc_arch/prj1-prj5-scope-split.md`](_doc_arch/prj1-prj5-scope-split.md) **31행**(A 표 "잔류 확정" 항목이 `sync-ma` 를 열거하고 있어 43행 각주와 어긋남) · — [`data/publishable-policy.yml`](data/publishable-policy.yml) `exclude[]` 의 `sync-ma` 2행. 파일이 사라지면 죽은 참조가 되므로 `rename-reference-rules`("사후 0건") 취지에 따라 함께 제거
    - **보존** — 당시에 사실이었던 기록은 손대지 않는다: `_doc_work/Issue_OLD.md` · `_doc_work/z_done/` · `_doc_work/report/_dailyBriefing/` · [`_doc_arch/publishable-policy.md`](_doc_arch/publishable-policy.md)(redaction 예시) · [`_doc_arch/issue-private-mode.md`](_doc_arch/issue-private-mode.md)(이력 재작성 당시 커밋 사실) · [`_doc_arch/fpm-competitive-benchmark.md`](_doc_arch/fpm-competitive-benchmark.md)(chezmoi 비교 문맥)
    - 절차: `rename-reference-rules` 준수 — 사전 grep → 제거 → 참조 갱신 → 사후 확인 → **단일 커밋**

## Issue440: `tdd/results/` 가 소비자 repo 에서 추적 후보로 뜬다 — 미러 `.gitignore` 는 sync 대상이 아니다 ✅
* 목적: [`tdd/README.md`](tdd/README.md) 는 *"결과는 `tdd/results/` 에 남고 **gitignore** 다 — 개인 경로·호스트명이 섞이므로 공유하지 않는다"* 고 규정한다. 그러나 소비자 머신에서 `git status` 는 `?? tdd/results/` 를 낸다 — 규약과 실제가 어긋나 **개인 정보가 커밋될 수 있는 상태**다
* 구현 명세:
    - ⓐ 미러 `.gitignore` 를 고치는 길은 C1 규약상 **단명 브랜치 왕복**이 필요하다 → 채택하지 않는다
    - ⓑ 대신 **결과 폴더가 스스로를 무시**하게 한다 — 러너가 `results/` 를 만들 때 그 안에 `.gitignore`(`*`) 를 함께 둔다. 미러를 건드리지 않고 어느 설치본에서든 성립한다

## Issue439: rc 블록이 있으면 **경로가 달라도 갱신하지 않는다** — repo 이전·재설치에서 낡은 경로가 고착된다 ✅
* 목적: host 클린 설치 실측에서 드러났다. `~/_git/fpm` 을 지웠는데 `.zshrc:242`·`.bashrc:137` 의 fpm 블록은 남아, 셸을 열 때마다 `no such file or directory: …/sh/fpm.sh` 가 났다. 그 상태로 재설치했더니 [`sh/install.sh`](sh/install.sh) 는 **"이미 fpm 블록 존재 — skip"** 을 냈다
* 구현 명세:
    - ⓐ 블록 안의 `FPM_BASE` 를 읽어 **현재 repo 와 비교**한다. 같으면 skip, 다르면 갱신
    - ⓑ 갱신은 **백업 후 블록 범위 안에서만** 치환한다 — rc 의 다른 라인은 건드리지 않는다
    - ⓒ 검증: 낡은 경로 블록 + 블록 밖 동명 변수(decoy)를 둔 rc 로 설치해 **블록만 갱신**되는지 확인

## Issue438: `source` 의 rc 로 판정해 cdf 로드를 오탐한다 — 부트스트랩의 rc 가 우연에 좌우된다 ✅
* 목적: host `check.sh` 가 `cdf 함수 로드 실패` WARN 을 냈다. 그러나 실제 셸에서 `cdf` 는 **정상 동작한다**. 검증기가 멀쩡한 설치를 실패로 보고한 것이다
* 구현 명세:
    - ⓐ `check.sh` 의 판정을 **결과 기준**으로 — source 의 rc 를 보지 않고 `cdf` 가 정의됐는지만 본다
    - ⓑ `fpm.sh` 의 **source rc 를 계약으로 고정** — 말미에 명시적 성공을 둔다. 부트스트랩의 rc 가 "마지막 선택 파일의 존재 여부" 에 좌우되면 안 된다. ⓐ 만으로는 `source fpm.sh && …` 를 쓰는 다른 소비자가 같은 함정에 빠진다

## Issue421: 미러에 릴리스 브랜치를 두면 F5-0 가드와 충돌한다 ✅
* 목적: prj8 미러를 `release/0.8.0` 으로 체크아웃한 상태에서 `forward` 를 돌리면 **F5-0 가드가 차단**한다(*"미러 상주 브랜치는 main 하나다"*). 릴리스 라인을 6곳에 맞추라는 운영 요구와, 미러를 단일 브랜치로 묶는 가드가 **서로를 배제**한다. 이번(Issue420)에는 두 브랜치가 같은 커밋이라 `main` 전환 → forward → `release/*` 를 main 으로 이동해 넘겼지만, **수동 3단계를 매번 반복**해야 하고 잊으면 미러 브랜치가 갈라진다
* 구현 명세:
    - ① **판정 먼저** — ⓐ 미러는 `main` 만 두고 릴리스 라인은 **정본·prj3 에만** 두는가, ⓑ 미러도 `release/*` 를 갖되 F5-0 이 `main` + `release/*` 를 함께 허용하는가
    - ② ⓐ 채택 시 — [`fpm-gitflow.md`](_doc_arch/fpm-gitflow.md) R1~R4 에 *"미러는 릴리스 라인을 갖지 않는다"* 를 명문화하고, 미러의 `release/*` 를 정리
    - ③ ⓑ 채택 시 — `guard_dst_branch()` 의 허용 목록에 `release/*` 추가. ⚠️ 그러면 **어느 브랜치로 sync 됐는지**가 갈릴 수 있어 `mirror_scan()` 의 미흡수 판정 기준을 함께 손봐야 한다
    - 검증: 판정된 쪽으로 `forward` 를 1회 태워 **수동 브랜치 전환 없이** 통과할 것

## Issue433: jpc1 적용 전 점검 3종 — 설계·전제조건·Windows 시뮬레이션 ✅
* 목적: 사용자 지시 — *"이제 jpc1 에 적용할 것인데 그 전에 ① 설계 문서 검토 ② 설치 문서에서 pre-requisite 검토(claude code 설치 여부, 노드 최소 버전 등) ③ 윈도우 버전에 대한 tdd 시뮬레이션"*
* depends: Issue432

## Issue432: OS별 설치 문서 + Windows 판정을 Git Bash 로 전환 ✅
* 목적: 사용자 질문 — *"설치 문서 따로 있나? README.md 에 있는 것이 다인가? 맥·리눅스·윈도우 버전별 설치 문서가 필요해졌는데, 윈도우는 gitbash 방식이 더 유리하지 않은지 검토도 같이 해달라"*
* depends: Issue431

## Issue431: `mcp/` 제거 판정 + tdd 확충 + Windows 이식 설계 ✅
* 목적: 사용자 지시 — *"mcp 폴더는 이제 제거되어야 하지 않을까? prj20 에서 진행하잖아. tdd 작업 진행(host·host)하고, 이번 tdd 성공하면 windows 버전 테스트 진행 예정이니 설계문서와 tdd 항목과 windows 구현을 위한 설계를 진행해달라"*
* depends: Issue430
* 구현 명세:
    - ① tdd core 케이스 **+3** — `mcp-server-present`(위 사실을 **케이스로 붙잡아 둔다** — 이행 전까지 누가 지우면 즉시 FAIL) · `hub-tick-resolvable` · `aoa-mq-due-transition`(파싱만이 아니라 **전이까지** 확인)
    - ② [`windows-port.md`](windows-port.md) 신설 — **실패 축 W1~W8**(줄바꿈·심볼릭링크·경로형식·python 이름·date·프로세스관리·파일권한·대소문자) · 셸 후보 4종 비교 · 이행 순서
    - ③ windows 케이스 **8종** 완비 — 설계 문서의 W# 와 케이스 id 를 상호 연결
    - ④ `_doc_arch/README.md` 색인 등재

## Issue430: Windows 11 대비 3축 설계 + 머신별 기능 테스트 `tdd/` 신설 ✅
* 목적: 사용자 지시 — *"최종적으로 windows11 에서도 동작해야 한다. 이런 문제를 해결하기 위한 설계 업데이트가 필요하고, 동작하는 각 머신에서 기능 테스트를 위한 목록 파일도 같이 동기화되어야 한다. github 에 공유되어야 하니 `_doc_*` 폴더가 아닌 `tdd` 폴더를 따로 만들어 관리하면 좋겠다"*
* depends: Issue429
* 구현 명세:
    - ① `_fpm_platform()` 신설 — `macos|linux|wsl|windows|unknown` 정규화 1단어. **wsl 을 linux 와 나눈다**(파일시스템·시계·GUI·`wslpath` 가 달라 "리눅스인데 리눅스가 아닌" 실패가 난다)
    - ② **`tdd/` 신설** — `machines.yml`(명부) · `cases/{core,macos,linux,windows}.yml` · `run-tdd.sh`(러너). 케이스마다 `why:` 에 **실패 이력(이슈 번호)** 을 남긴다 — 왜 있는지 모르면 다음 사람이 지운다
    - ③ `publishable-policy.yml` — `mirror_dir_allow` 에 `tdd` 등재(**소비자가 받아야 한다**), `exclude` 에 `tdd/results/`(개인 경로·호스트명 섞임)
    - ④ [`fpm-sync-deploy.md`](fpm-sync-deploy.md) — 3축 표 · Windows 실패 축 5종 · `tdd/` 절 (489 → 616줄)

## Issue429: 크로스플랫폼 함정을 검사로 잡는다 + 배포 경로 교통정리 ✅
* 목적: 사용자 지적 — *"배포 절차가 복잡하고 역방향과 정방향도 있고 복잡하다. 정방향 쪽도 Linux 와 mac 의 차이라 OS 따라 다르게 진행되는 스크립트가 필요하니 교통정리가 필요하다. 배포설계문서 보강하고 함정 해결해달라"*
* depends: Issue428, prj3#Issue475, prj3#Issue476
* 구현 명세:
    - ① [`check.sh`](../sh/check.sh) **항목 15 신설** — 15-1 BSD date 에 GNU fallback(**FAIL**) · 15-2 홈 절대경로 실행체 탐색(WARN) · 15-3 **이 OS 에서 date 파싱 실측**(FAIL)
    - ② 15-3 이 핵심 — 코드를 읽어 `date -j` 가 Linux 에서 안 되는 것은 알아도 **그 실패가 `0` 으로 둔갑해 무증상이 된다**는 것은 정적 검사로 안 보인다. **실행해 본다**
    - ③ [`fpm-sync-deploy.md`](fpm-sync-deploy.md) 에 *"크로스플랫폼 — 배포되는 코드는 남의 OS 에서 돈다"* 절 신설 — 함정 3종 표 · *"왜 조용히 실패하는가"* · **3원칙** · 집행 표 · **배포 경로 3종 표** · 버전 같으면 갱신 안 되는 문제(Issue422 부작용)

## Issue428: hub 가 tick 스크립트를 홈 절대경로로만 찾는다 — 소비자 머신에서 타이머 미기동 ✅
* 목적: 0.8.1 발행 검증 중 발견. [`server.py`](services/hub/server.py) 가 `AOA_MQ_TICK` 을 **`~/.claude/mcp/aoa-mq/aoa-mq-tick.sh` 하나로 하드코딩**한다. host 는 `~/.claude` 가 곧 prj3 repo 라 파일이 있지만, **소비자 머신의 `~/.claude` 는 플러그인 설치본**이라 그 경로가 없다 → host 에서 hub 의 **tick 타이머가 통째로 미기동**했다
* depends: Issue425
* 구현 명세:
    - `_resolve_aoa_mq_tick()` 신설 — env(`AOA_MQ_TICK`) → **repo 동거본**(`REPO_ROOT/mcp/aoa-mq/`) → 홈(`~/.claude/mcp/`) → 폴백. `REPO_ROOT` 는 942행에 이미 `__file__` 기준으로 정의돼 있다
    - 우선순위가 **repo 동거본 먼저**인 이유 — hub 를 띄운 그 repo 의 tick 과 짝이 맞아야 버전 불일치가 없다

## Issue427: Discord 알림에서 hub 로 넘어갈 링크가 없다 — 체인이 네 군데 끊겨 있었다 ✅
* 목적: 사용자 지적 — *"tailscale 을 쓰는 이유가 openclaw 에서 링크해서 넘어가기 위함(외부망일 때)인데, openclaw 설정부터 해서 discord 로 전송되게 해야 한다"*. 목적을 듣고 보니 **체인 전체가 끊겨 있었다** — Issue425 가 고친 것은 그중 한 조각일 뿐이었다
* depends: Issue425, Issue426
* 구현 명세:
    - ① `hub_links()` 신설 — `/healthz` 의 `advertise_url` 을 조회해 `{base}/mq`·`{base}/hub` 2줄. **값이 없으면 링크를 만들지 않는다**(Issue425 원칙 그대로)
    - ② **링크는 sanitize 뒤에 붙인다** (사용자 판정: 링크만 예외). 본문의 다른 개인 경로·계정·사설 프로젝트명은 그대로 마스킹된다 — 예외는 링크 줄에 한정. 경계 assert(`assert_clean`)는 절대경로·토큰·이메일만 보므로 정상 통과
    - ③④ 사용자 입력 대기 — 채널 id·설치

## Issue426: 설정창에서 tailscale 설정을 찾을 수 없다 ✅
* 목적: 사용자 지적 — *"tailscale 설정 어디 있는지 나는 못 찾겠음"*. 실제로 **설정창 어디에도 "tailscale" 이라는 단어가 없었다**. 항목은 `advertise_host`(한글 라벨 **"어드버타이즈 호스트"**)이고 설명은 *"Claude Code 가 채팅에 표시하는 hub|both URL 의 host"* 뿐이라, **"tailscale" 로도 "advertise" 로도 검색되지 않았다**
* depends: Issue425
* 구현 명세:
    - ① `bind_host` — 값별 의미(루프백/LAN/전체)와 *"다른 기기에서 접속이 안 되면 대개 여기가 127.0.0.1 이다 — 열어도 안 되면 짝인 advertise_host 확인"*
    - ② `advertise_host` — *"외부 기기에서 이 hub 를 열 주소. 비워 두면 링크를 만들지 않는다(= 외부 공유 안 함)"* + **【Tailscale 을 쓴다면】** MagicDNS 권장·공식 문서 링크·macOS resolver 주의 + **【Tailscale 설치】** macOS·Linux 설치 명령(사용자 요청: *"설정창의 ? 버튼에 설치 방법 표시"*)
    - ③ ko·en 양쪽 갱신 (parity 테스트 통과 필수)

## Issue425: hub 링크의 호스트가 문서에 하드코딩돼 있다 — host 에서 host 주소를 보낸다 ✅
* 목적: 사용자 지적 — *"설정파일에서 읽는 것 맞나? host 에서도 잘 작동하나?"*. **둘 다 아니었다.** social `daily-digest.md` 가 `<tailnet-host>:9876` 을 **문서에 박아** 두고 있어, host 에서 digest 를 돌리면 **host 큐를 안내해야 할 자리에 host 주소를 보낸다**. Issue420 에서 링크만 `/mq` 로 바꾸고 이 하드코딩은 그대로 답습했다
* depends: Issue420
* 구현 명세:
    - ① `/healthz` 에 **`advertise_host`·`advertise_url`** 추가 — hub 가 자기 공개 주소를 아는 **유일한 주체**다
    - ② 미설정이면 **`null`** 이다 — 빈 문자열이나 `localhost` 로 때우지 않는다. 그럴듯한 값을 지어내면 **열리지 않는 링크를 폰으로 보낸다**
    - ③ social `daily-digest.md` — 하드코딩 제거, `curl /healthz | jq -r '.advertise_url'` 조회로 교체. 비었으면 링크 없이 `/mq-list --all` 폴백

## Issue424: /mq 액션 체계를 "진행 → 완료" 로 — 할 일과 끝난 일에 같은 버튼을 달지 않는다 ✅
* 목적: 사용자 지적 — *"scheduled 인 큐(미완료)는 완료보다 **진행** 버튼이 맞고, 이미 완료된 작업은 완료 대신 **확인**이 맞다. 진행을 누르면 작업을 진행하고, 완료를 누르면 완료 상태로 이동하면 되잖아"*. Issue423 이 상태별로 버튼을 갈랐지만 **착수라는 단계 자체가 없었다**
* depends: Issue423, prj3#Issue473
* 구현 명세:
    - ① `/mq-ack` 허용 action 에 `start` 추가 (prj3#Issue473 이 tick 쪽 소비를 담당)
    - ② 버튼 — 미종결: **[진행][완료][연기][취소]** · `in_progress`: [완료][연기][취소](진행 숨김) · `done_unacked`: **[확인][버림]**
    - ③ 라벨 정정 — `done_unacked` 의 "읽음 확인" → **"확인"**, 미종결의 "완료" 는 종결 의미 유지
    - ④ `in_progress` 배지 스타일 · [진행] 버튼 강조(accent)
    - ⑤ 안내문에 **"진행은 종결이 아니다"** 를 첫 줄에 명시

## Issue423: /mq 의 액션이 "눌러도 아무 일이 없다" — 이름·의미·반영 셋이 어긋났다 ✅
* 목적: Issue420 이 만든 처리 액션을 사용자가 실제로 써 보니 **셋 다 어긋나 있었다**. ⓐ 안내문이 *"처리 버튼"* 이라 쓰는데 그런 버튼이 없다(`처리` 는 컬럼 헤더다) ⓑ `완료` 와 `확인` 이 **비슷한 의미로 둘** 있다 ⓒ **눌러도 목록에서 사라지지 않는다**
* depends: Issue420
* 구현 명세:
    - ① **`aoa-mq-tick.sh --consume-only`** 신설(prj3) — `consume_inbox()` 까지만 태우고 종료. 상태 전이 로직을 **복제하지 않으므로 소유는 여전히 tick 하나**다. 세션 활성 판정(pgrep·tmux)도 건너뛴다 — 통지를 안 하므로 불필요
    - ② `/mq-ack` 가 접수 직후 ①을 **동기 실행**. 실패해도 접수는 끝났으므로 200 을 유지하고 `consumed:false` 로만 알린다
    - ③ **상태별 액션** — `done_unacked` → [읽음 확인][버림] · 그 외 → [완료][연기][취소]. 각 버튼에 결과 상태를 `title` 로 명시
    - ④ 접수 후 `consumed` 면 **`load()` 재조회** — 종결 항목이 목록에서 실제로 빠진다
    - ⑤ 안내문을 액션별 의미 설명으로 교체

## Issue422: R3 가 코드로 집행되지 않는다 — forward 의 AUTOBUMP 기본값이 1 ✅
* 목적: Issue417 이 R3(*"값을 올리는 것은 `deploy` 하나뿐"*)를 [`fpm-gitflow.md`](_doc_arch/fpm-gitflow.md) 에 못 박았으나, [`fpm-sync.sh`](scripts/fpm-sync.sh) 의 `AUTOBUMP` **기본값은 `1` 그대로**였다. **규칙은 문서에만 있고 코드가 반대로 동작**한 것이다
* depends: Issue417
* 구현 명세:
    - ① `"${AUTOBUMP:-1}"` → **`"${AUTOBUMP:-0}"`** — Issue417 ⓐ(배포 단위) 채택이다. R3 를 코드가 집행한다
    - ② `deploy` 는 영향 없음 — 자체 `write_version_files` 로 bump 하고 forward 에는 이미 `AUTOBUMP=0` 을 export 한다(`do_deploy` 449행). 즉 **올리는 경로는 deploy 하나로 좁혀진다**
    - ③ 문서 동반(hook-rules 규칙2) — R4 아래에 *"R3 는 코드로 집행된다"* 를 명시. R4 의 `AUTOBUMP=0` 은 이제 기본 동작이라 따로 걸 필요가 없다
    - ④ VERSION 6곳을 `0.8.0` 으로 재고정(R1·R2)

## Issue420: aoa-mq 전용 관리 페이지 — 목록만 있고 검색·정렬·처리를 할 수 없다 ✅
* 목적: 현재 mq 를 다루는 수단이 셋인데 **어느 것도 "쌓인 것을 훑어보고 처리하는" 용도가 못 된다.** ⓐ 세션 넛지 배너는 건수만 알리고 클릭할 것이 없다 ⓑ tick 이 만드는 `hub_htm_*_b_aoa-mq-ask.htm` 폼은 **그 회차 due 항목만** 담고 세션이 활성이면 아예 안 뜬다 ⓒ `mq_list_*.htm` 은 **리스트 뿐**이라 검색·정렬·처리가 없다. 그 결과 미종결이 8건까지 쌓이고 `ask_count` 가 47회에 이른 항목이 생겼다
* 구현 명세:
    - ① **hub 헤더에 `📮 Aoa-mq` 버튼** — [`services/hub/server.py`](services/hub/server.py) 의 `📋 Projects`([L11358](services/hub/server.py#L11358)) **왼쪽**에 배치
    - ② **`GET /mq`** — 전용 페이지. 서버 내장 template(hub 와 같은 방식)
    - ③ **`GET /mq-data`** — 큐 JSON. `queue/`(미종결) + `queue_done/`(종결, 최근 N)를 함께 반환해 "처리한 것"도 볼 수 있게 한다
    - ④ **필터** — 속성별(status·type·source·bot) + **유저 키워드**(message 전문 검색). 복수 조건 AND
    - ⑤ **정렬** — due·created·ask_count·status 오름/내림
    - ⑥ **처리 액션** — 완료(`confirm`)·연기(`snooze:<days>`)·취소(`dismiss`)·확인(`ack`)·닫기(`defer`)
    - 🔑 **ack 는 기존 `/answer` 를 재사용한다** — `POST /answer?cwd=<큐 소유 cwd>&sid=aoa-mq` · body `[{question:"aoa-mq-ack:<id>:<action>[:<arg>]", answers:[action]}]`. tick 의 `consume_inbox()` 가 그 시그니처를 소비하므로 **새 종결 API 를 만들면 배관이 둘로 갈라진다**
    - ⚠️ 큐 경로는 tick 과 **같은 knob** 을 쓴다 — `AOA_MQ_DIR`(기본 `~/.claude/data/aoa/mq`). 하드코딩하면 prj5 레거시 큐를 보게 될 수 있다
    - ⚠️ 처리 결과는 **즉시 반영되지 않는다**(다음 tick 이 소비) — UI 가 "접수됨"과 "종결됨"을 구분해 표시해야 사용자가 눌렀는데 안 변한다고 오해하지 않는다
    - 검증: 버튼이 `Projects` 왼쪽에 렌더 · `/mq` 가 미종결 8건 표시 · 키워드로 좁혀질 것 · 정렬 동작 · 액션 1건 실행 후 inbox 에 파일 생성 → 다음 tick 에서 종결 확인

## Issue419: fApp 6종 + cliApp 페어 버전 전면 정합 — App Store 등록 사전 검토 ✅
* 목적: 내일(2026-08-31) App Store 등록 작업을 앞두고 fApp 6종(prj11~16)과 cliApp 페어(prj25·26)의 버전이 서로 어긋난 지점을 전부 찾아 맞추고, 각 앱이 제출 가능한 상태인지 실측으로 확인한다
* 구현 명세:
    - 정책 확정: paidApp ↔ cliApp 은 **patch 급까지 강제 동일**. prj15·prj16 양쪽 `_doc_arch/version_manage_with_cliApp.md` §3 동시 개정 (종전 "정렬 권장·patch 제외" 폐기)
    - prj15 bump 시 MARKETING_VERSION 은 **4곳 전부**(App+Tests) — prj16 의 2곳 규칙을 베끼지 않음(각 pbxproj 구조가 다름, prj15 문서 §2 명시)
    - `CURRENT_PROJECT_VERSION` 은 별개 축이라 미변경 (App Store 업로드 시에만 +1)
    - prj13 아이콘은 1024 원본에서 `sips` 리사이즈로 10규격 생성 + Contents.json 재작성
    - 검증: 6종 Release 빌드 전수 통과(error 0) + 번들 `Info.plist` 실측(CFBundleShortVersionString·CFBundleVersion·LSApplicationCategoryType·CFBundleIconName)
    - 마스터 정본 [`_doc_arch/fapp-version.md`](_doc_arch/fapp-version.md) 에 2026-08-30 섹션 추가 + **cliApp 열 신설**(2026-07-17 항의 🚧 TODO 해소)

## Issue417: 버전이 커밋마다 소비된다 — 릴리스 단위를 표현하지 못한다 ✅
* 목적: 2일간 버전이 **15회** 변경됐다(`v0.6.0` → `0.7.4`, auto-bump 9 + deploy 6). 그중 실제 배포는 6회다. 버전 번호가 *"무엇이 릴리스됐는가"* 를 더 이상 말하지 못하고 **커밋 카운터**에 가까워졌다
* 구현 명세:
    - ① **판정 먼저** — 버전이 표현해야 하는 것이 ⓐ 배포 단위인가 ⓑ 정본 스냅샷인가. ⓐ면 auto-bump 를 걷어내고 `deploy` 만 올린다. ⓑ면 현행이 맞고 대신 **배포 일련번호를 따로** 둔다
    - ② ⓐ 채택 시 — `forward` 의 `AUTOBUMP` 기본값을 0 으로 뒤집는다. ⚠️ 그러면 미러가 정본보다 뒤처진 버전을 달게 되므로, **미러 VERSION 의 의미**(정본 스냅샷 vs 배포본)를 함께 정해야 한다
    - ③ 어느 쪽이든 [`fpm-gitflow.md`](_doc_arch/fpm-gitflow.md) "VERSION 충돌 차단 규칙" 에 **버전이 언제 오르는가**를 명문화 — 지금은 *누가* 올리는지만 있고 *언제* 가 없다
    - ⚠️ 태그(`v*`)와의 관계도 정리 — 현재 tag 는 `deploy` 만 만든다. bump 15회 중 6회만 태그가 있어 **버전과 태그가 1:1이 아니다**
    - 검증: 정책 확정 후 배포 1회를 태워 버전 증가 횟수가 **의도와 일치**할 것 · 6곳(정본·미러·마켓·소비자 2·prj3/5) 버전이 배포 직후 **동시에** 같아질 것

## Issue416: `hub_htm.md` 의 FIXME 가 낡았다 — 이미 고쳐진 결함을 "코드 수정 필요" 로 안내한다 ✅
* 목적: 설계 문서가 **없는 결함을 있다고 말한다.** 읽는 사람이 고칠 필요 없는 코드를 고치러 가거나, 반대로 *"어차피 문서 FIXME 는 낡았겠지"* 라며 진짜 FIXME 를 흘려보내게 된다. 문서의 신뢰는 한 건이 깨지면 전체가 깎인다
* 구현 명세:
    - ① FIXME 표기 제거하고 **해소 사실과 근거**(`_htm_output_stem` 단일 게이트 · Issue311/353_1)로 대체. 단순 삭제는 하지 않는다 — 왜 한때 결함이었는지가 사라지면 같은 오해가 재발한다
    - ② 같은 문단의 *"코드 수정 필요, 이슈후보 등록"* 문구도 함께 정리 — 그 이슈후보는 본 이슈로 승격됐다
    - ⚠️ **코드는 건드리지 않는다.** 이번 건은 문서만 낡은 것이고, 멀쩡한 코드를 "정합" 명목으로 손대면 회귀만 만든다
    - 검증: `hub_htm.md` 에 `FIXME` **0건** · `_htm_output_stem` 3분기 유지 · `/boards` `htm_docs` 에 `hub_htm_*` 가 계속 잡힐 것

## Issue415: 공개 digest 에 `\1` 리터럴이 새겨진다 — awk 는 replacement 백레퍼런스를 지원하지 않는다 ✅
* 목적: 공개 미러로 나가는 [`Issue_public.md`](Issue_public.md) 에 `Issue{385}(비공개)\1가드로 검사하지만` 같은 **깨진 문자열**이 (여기 `{}` 는 digest 자기치환을 피하려는 표기) 실린다. 공개 산출물이라 그대로 배포되고, 읽는 사람에게는 오타로 보인다
* 구현 명세:
    - ① 캡처가 필요 없는 방식으로 — `index()`+`substr()` 로 토큰을 직접 스캔해 치환하는 awk 함수. 뒤 문자가 `[0-9_]` 면 다른 번호의 일부이므로 건너뛰고, 그 외(문자열 끝 포함)면 `(비공개)` 를 붙인다
    - ② 기존 두 `gsub`(중간·문자열 끝)을 **함수 하나로 통합** — 끝 케이스는 "뒤 문자가 빈 문자열" 로 자연히 처리된다. 두 벌로 두면 한쪽만 고쳐지는 사고가 난다
    - ③ 이미 오염된 `Issue_public.md` 는 digest **재생성**으로 교정(수기 편집 금지 — 생성물이다)
    - 검증: 재생성 후 `Issue_public.md` 에 `\1` **0건** · `Issue{N}(비공개)` 뒤 원문 한 글자가 **보존**될 것 · `Issue{385}` 와 `Issue{3850}` 이 구분될 것(접두 오치환 없음)

## Issue413: 마켓 발행과 forward 자동 bump 가 서로를 앞질러 무결성 검사가 상시 FAIL 이다 ✅
* 목적: 저작 머신에서 check.sh 항목 13(설치본 무결성)이 **거의 항상 FAIL** 이다. 원인은 표류가 아니라 **두 자동화의 순서**다. 상시 FAIL 은 진짜 표류를 묻는다 — 항목 13 이 존재하는 이유를 무력화한다
* 구현 명세:
    - ① 판정 — 마켓 발행을 `deploy` 안으로 넣을 것인가, 아니면 `publish-scar` 에도 `AUTOBUMP=0` 배선을 줄 것인가. **버전을 움직이는 주체를 하나로** 모으는 것이 요점이다
    - ② 저작 머신에서 항목 13 의 의미 재정의 — 저작 머신에는 **설치본이 없다**(항목 14 가 이미 "플러그인 미등록(저작 머신)" 으로 판정한다). 검사 대상이 없는 곳에서 FAIL 을 내는 것이 맞는지부터 정한다
    - ③ 발행 대기 상태(정본이 마켓보다 앞섬)는 **정상**이다 — 이것을 FAIL 이 아니라 "미발행 N건" 같은 정보로 낼 것
    - ⚠️ 버전 번호를 손으로 맞추는 것은 해법이 아니다 — 다음 커밋에서 즉시 어긋난다(실측)
    - 검증: 발행 → 임의 커밋 → check.sh 가 FAIL 을 내지 않을 것 · 진짜 내용 표류(②형)는 여전히 검출될 것

## Issue412: prj3 → prj1 번들 `hooks/` 사본이 조용히 늙는다 — 동기 수단도 검사도 없다 ✅
* 목적: Issue388 이 `flat_file` 에서 없앤 *"사본이 원본과 갈라져도 아무 신호가 없다"* 가 **`plugin.hooks` 에는 그대로 남아 있다**. 배포 체인의 **가장 상류**라, 여기서 누락되면 그 아래 순방향 전체가 낡은 것을 실어 나른다
* 구현 명세:
    - ① **판정 먼저** — `hooks/` 의 소스가 prj3 인가 prj1 인가. 매니페스트 선언(prj1)과 실운영(prj3)이 어긋난 상태이므로, 고치기 전에 어느 쪽이 정본인지 정한다. 정하지 않고 스크립트부터 만들면 반대 방향으로 굳는다
    - ② prj3 정본으로 확정 시: [`sh/scar-flatfile-sync.sh`](sh/scar-flatfile-sync.sh) 와 **같은 형태**로 `hooks/` 동기 경로 신설(단방향 prj3 → prj1 · 원본 읽기 전용 · 선언에 없는 사본은 orphan 보고). 바퀴를 다시 만들지 말고 그 스크립트의 인벤토리 방식을 따를 것
    - ③ `scar:` 인벤토리에 `hooks` 키 추가 + check.sh 가 **양방향 대조**(선언↔디스크, 사본↔원본). 항목 12 와 같은 구조
    - ④ prj1 고유 훅(`fpm-browser-open.sh` 등)은 **명시적 예외 목록**으로 — "prj3 에 없음" 이 결손인지 정상인지 사람이 매번 판단하게 두지 않는다
    - 검증: prj3 훅 1건을 고치고 동기를 **돌리지 않은** 상태에서 check.sh 가 **검출할 것** · 동기 후 PASS · 예외 목록 항목은 검출되지 않을 것

## Issue414: 회수(reverse)를 **판정 자동화**로 바꾼다 — "sync 한 것은 자동 승인, 바뀐 것만 검토" ✅
* 목적: 개발 머신이 늘어난다(host Linux · **windows 예정**). 지금의 정방향·역방향 절차는 **단계가 너무 많고 사람이 매번 판단**해야 해서, 머신 수만큼 부담이 곱해진다. 회수를 자동 판정으로 바꿔 **사람은 실제로 바뀐 것만** 보게 한다 (2026-08-29 사용자 방향)
* 구현 명세:
    - ① **reverse 판정 축을 커밋으로 전환** — 대상은 *"마지막 `Sync:` 이후 미러에서 실제로 바뀐 파일"* 뿐. 그 외는 정본에서 나간 그대로이므로 **회수 대상이 아니다**(= sync 한 것은 자동 승인). VERSION 게이트는 보조 신호로 강등
    - ② ①이 서면 **sanitize 차이는 구조적으로 후보에서 빠진다** — 되돌릴 파일 목록 자체가 "미러에서 바뀐 것" 으로 좁혀지기 때문. 별도 sanitize 비교 로직을 만들지 말 것(다대일이라 복원 불가)
    - ③ forward 게이트와 **같은 함수**를 공유 — 두 축이 갈라진 것이 교착의 원인이므로 판정 지점을 하나로 모은다
    - ④ 자동 승인 경계 — **`fpm:private` 블록·시크릿 스캔은 자동화 대상이 아니다**(P1 3번째 이유·P5). 파일 목록 판정만 자동화하고 이 둘은 게이트로 남긴다
    - ⑤ 다중 머신 대비 — 회수 출처를 `on <machine>` 으로 기록. 머신이 늘면 *"어느 머신발 변경인가"* 가 판정에 필요하다(`prjN#IssueM` 과 별개 축)
    - 검증: 미러를 건드리지 않은 상태의 reverse → **후보 0건**(현재는 20건) · 미러에서 1파일만 고친 뒤 → **그 1건만** 후보 · 그 상태에서 forward 도 같은 판정을 낼 것(교착 없음)

## Issue410: `do_forward` 에 DST(미러) 브랜치 가드가 없다 — 미러가 `main` 이 아니면 배포가 엉뚱한 사유로 중단된다 ✅
* 목적: `deploy` 는 `$SRC`(prj1) 브랜치를 Issue385(비공개) 가드로 검사하지만 **`$DST`(미러) 브랜치는 판정하지 않는다.** 비대칭이라 미러가 `develop`·`fix/*` 에 체크아웃돼 있으면 F5-1 미흡수 가드가 **엉뚱한 사유로** 발화해 배포가 중단되고, bump 는 이미 끝난 뒤라 버전 번호만 소비된다
* depends: Issue409
* 구현 명세:
    - ① [`scripts/fpm-sync.sh`](scripts/fpm-sync.sh) `do_forward` 진입부(F5-1 **앞**)에 DST 브랜치 판정 추가. `$DST` 가 `main` 이 아니면 fail-loud `exit 1` + 조치 문구를 `switch main` 으로 명시. 우회는 `FPM_ALLOW_DST_BRANCH=1`
    - ② 집행 등급 **enforce** — Issue385(비공개)(`$SRC` 가드)와 대칭. advisory 경고 금지
    - ③ `sh/check.sh` 에 소비자 브랜치 경고(advisory) 추가 — `$FPM_BASE` 가 `main` 이 아니면 경고
    - 검증: 미러를 임시 브랜치에 두고 `forward` → 새 메시지로 중단 · `main` 복귀 후 정상 통과 · `FPM_ALLOW_DST_BRANCH=1` 우회 동작

## Issue409: fpm 배포 브랜치 이원화 정리 — 미러 상주 `develop` 폐지, 배포본 직접 수정은 조건부 허용 ✅
* 목적: Issue408 은 갈라진 브랜치를 **합치는 것**으로 끝났고 구조는 그대로였다. 배포본을 직접 고치는 습관이 남으면 같은 분기가 반복된다. *"어느 브랜치가 배포 정본인가"* 와 *"배포본 직접 수정을 허용하는가"* 를 판정해 문서에 박는다
* depends: Issue408

## Issue407: 구버전 `Projects_org.md` 로 설치된 사본은 `# Project Map` 섹션을 영영 못 받는다 — 맵이 통째로 미생성 ✅
* 목적: `place_org()` 는 실파일이 있으면 무조건 보존하므로, 템플릿이 나중에 보강돼도 기존 설치본은 갱신되지 않는다. host 은 7/17 에 트리 섹션이 없던 org 를 복사했고 8/23 에 org 가 보강됐으나 반영되지 않아, `Projects_map.htm`·`.md` 가 둘 다 생성되지 않는다(빌더 rc=1 `# Project Map 섹션을 찾지 못함`).
* 구현 명세:
    - SSOT `data/scar-manifest.yml` `shell.org_files[]` 에 선택 필드 `sections` 추가(첫 항목이 삽입 정본, 나머지는 허용 별칭). `projects_map` 블록으로 빌더·산출물 경로도 SSOT 화
    - `gen-install-manifest.sh` → `FPM_ORG_SECTIONS`·`FPM_PROJECTS_MAP_{BUILDER,OUT}` 투영
    - `install.sh` 4단계: 파일 보존 원칙은 유지하되 **허용 헤딩이 하나도 없을 때만** org 에서 해당 섹션을 append(사전 백업). 이어서 산출물 부재 시 빌더 1회 실행
    - `check.sh` 5단계: 섹션 결손·산출물 부재를 경고로 검출

## Issue405: 퇴근한 핀봇의 **마지막 실행 시각**이 hub payload 에 없다 — 5분 전 퇴근과 두 달 전 퇴근이 같은 칩 ✅
* 목적: 사용자가 *"나래가 지금 도는가"* 를 hub 화면만으로 판정할 수 없다. 퇴근 봇은 `⬜ 나래(중역핀봇)` 칩 하나로만 그려지고 시각 정보는 **조직 전체 `last_ts` 1개**뿐이라 개체별 최신성이 사라진다. 방금 퇴근한 봇과 오래 전 퇴근한 봇이 화면상 구분되지 않아, prj3#Issue438 이 없애려던 "세션에 되묻는 상황" 이 그대로 재현된다
* depends: Issue404
* 구현 명세:
    - 서버 — 봇별 마지막 job 시각을 `SELECT owner, MAX(created_at) FROM job WHERE kind LIKE 'fbot_%' GROUP BY owner` 로 집계. `_fbot_session_counts` 와 **같은 커넥션·같은 fail-soft 규약**(실패는 빈 dict, 봇 카드를 깨지 않는다)
    - roster 의 **비활성(퇴근) 봇에만** `last_seen` 을 싣는다 — 활성 봇은 카드가 이미 정보를 들고 있어 소비처가 없다(아이콘을 루트에만 싣는 것과 같은 판정)
    - 클라이언트 — 마지막 실행이 **24시간 이내**면 칩에 `{t} 전 퇴근` 을 덧붙이고 강조한다. 24h 초과분은 현행 칩 유지하되 **툴팁에 절대시각**을 남겨 정보 손실을 만들지 않는다
    - ⚠️ `server.py` 는 `services/hub/`(실행 경로)·`plugins/fpm-core/services/hub/`(배포 정본) **두 벌**이다 — 양쪽 동시 수정 + 단일 커밋
    - 검증: 픽스처로 **24h 경계 양쪽**을 박제(경계 조건 회귀가 잦다) · 활성 봇에 `last_seen` 이 안 실리는지 · launchd hub 실측

## Issue404: hub 를 띄우는 launchd agent 에 `AOA_MEMORY_DIR` 이 없다 — 핀봇 섹션이 통째로 "봇 0" ✅
* 목적: 상시 hub 는 **launchd agent `kr.finfra.htm-server`** 가 띄운다. 그 plist 의 `EnvironmentVariables` 에는 `PATH` 뿐이라 `AOA_MEMORY_DIR` 이 없다. prj3#Issue450(커밋 `<commit>`)이 `FBOT_AOA_DIR` 기본값을 `~/_git/___common/data/aoa` → `~/.claude/data/aoa`(제품 중립)로 바꾸면서, **env 없이 뜬 hub 는 레지스트리 DB 를 못 찾는다.** Issue399·400·401·402 가 만든 핀봇 섹션이 전부 화면에서 사라진다
* depends: Issue402

## Issue402: 핀봇 조직도 — 루트 핀봇 단위 그룹 + 클릭 시 위임 관계 별창 시각화 ✅
* 목적: Issue401 로 카드 상세는 열렸으나 **"어느 핀봇이 어느 핀봇에게 일을 시켰는가"** 는 여전히 안 보인다. 사용자는 개체 나열이 아니라 **조직 구조**를 보고 싶어 하며, 진입 단위는 *"나와 소통하는 핀봇"*(= 부모 없는 루트 봇)이다. 이슈맵(`Issue_map.htm`)이 이슈 의존을 그리듯, 봇 위임을 그린다
* depends: Issue401, prj3#Issue456
* 구현 명세:
    - ⓐ **별창은 hub 라우트로** — `/fbot-map`(신설). `registry.db` 를 `mode=ro` 직독해 **매 요청 실시간 생성**한다. `Issue_map.htm`·`Projects_map.htm` 은 파일 산출물이지만 그 패턴을 **쓰지 않는다** — Issue438 ③ 계약 *"중간 사영 파일 금지 — 판정 단일 지점"* 과 정면 충돌하기 때문. 헤더 합성은 기존 맵 2종과 동형([`services/hub/server.py`](services/hub/server.py) `_handle_projects_map` 선례)
    - ⓑ **홈 섹션 그룹핑** — `renderBots()` 를 루트 봇 기준 그룹으로 재편. 그룹 헤더에 루트 봇 호칭·소속 수·활성 수. 퇴근 봇도 조직 구성원으로 표기하되 상태로 구분(Issue400 의 "전원 퇴근을 숨기지 않는다" 를 그룹 단위로 승계)
    - ⓒ **클릭 의미 분리 주의** — 카드 본체 클릭은 Issue401 아코디언(상세 펼침)이 **이미 점유**했다. 조직도는 **별도 어포던스**(그룹 헤더의 맵 아이콘 등)로 열고 `target="_blank"`. 카드 클릭을 빼앗으면 Issue401 회귀
    - ⓓ **엣지 렌더** — 채용은 실선, 배분은 화살표 + 이슈·`status` 라벨(cancelled 는 흐리게). `/fbot-map?root=<bot_id>` 로 해당 루트 하위 트리만 필터
    - ⓔ mermaid 생성 규약은 [`skills/mermaid-diagram`](.claude/skills/) 준수. 아이콘·개체색은 `bot.icon`·`bot.color`(prj3#Issue438 ③ 채용 시 생성분) 재사용 — 새 색 체계 금지
    - 검증: 나래 그룹에 하위 3봇이 **실제로 그려지는지**(배분 원장 0건인데도) · 고아 노드 표기 · 루트 3그룹 전건 렌더 · 카드 아코디언 무회귀(Issue401 25항) · `bots_error` 경로에서 맵도 조용히 죽지 않는지

## Issue403: dash 카드가 영구 running 으로 박제된다 — pid 검증 불가 경로에 강등이 없다 ✅
* 목적: `status: running` 인데 `pid` 가 정수가 아니고 `worker_pid` 키도 없으면 [`services/hub/server.py`](services/hub/server.py) `_effective_dash_status` 가 *"검증 불가 → running 유지"* 로 빠진다. mtime 이 며칠 정체돼도 강등이 없고, `running` 은 `_is_clearable_status` 가 False 라 **hub "정리" 버튼으로도 지워지지 않는다.** Issue58·83 이 잡으려던 좀비 카드의 **미처리 잔여 경로**
* 구현 명세:
    - ⓐ `_effective_dash_status` 에 **mtime 기반 강등** 추가 — `status == "running"` 이고 pid 검증이 불가능하면(둘 다 비정수) `mtime_ts` 정체를 본다. 임계는 `interval` 의 배수로 산출(고정 상수 금지 — 10초 보드와 5분 보드가 같은 임계를 쓰면 한쪽이 반드시 틀린다). `interval` 부재 시에만 기존 `DASH_STATUS_NONE_GRACE_SEC` 준용
    - ⓑ 강등 결과는 `stale` — `_is_clearable_status` 가 이미 `stale` 을 포함하므로 **"정리" 버튼이 자동으로 먹는다**. 별도 분기 추가 금지(Issue83 이 없앤 렌더·정리 비대칭을 되살리지 말 것)
    - ⓒ ⚠️ **정상 보드 오강등 금지** — 살아 있는 순수 모니터링 보드는 runner 가 매 주기 write 하므로 mtime 이 전진한다. 임계를 `interval` 배수로 잡는 이유가 이것. 실가동 보드 1건으로 무회귀 실측 필수
    - 검증: 정체 보드 → `stale` 강등 + 정리 버튼 동작 · 가동 보드 → `running` 유지(오강등 0) · `pid` 보유 보드 무회귀(Issue58) · 렌더·정리 판정 일치(Issue83)

## Issue401: 핀봇 카드 클릭 → 세부 펼침 (prj3#Issue444 의 prj1 접점) ✅
* 목적: hub 핀봇 카드는 title·role·prj·상태·`current_task`(2줄 clamp)만 보여준다. 레지스트리가 **이미 들고 있는** `bot_id`·`career`·`parent_bot_id`·`lease_expires` 와 잘린 작업 전문을 hub 안에서 볼 길이 없어, 결국 `/fbot <bot_id>` 로 터미널에 되돌아가야 한다 — 관측 진입점이 요약에서 끊긴다
* depends: Issue400, prj3#Issue444
* 구현 명세:
    - `.bot-card.open .bot-detail { display: block }` + 펼침 시 `.bot-task` 의 `-webkit-line-clamp` 해제 → 잘린 작업 전문 복구
    - 표시 항목: `bot_id` · `career`(수습/정식/휴직) · 부모 봇 · lease 잔여/만료 경과 · 현재 작업 전문
    - 접근성: `role="button"` + `tabindex="0"` + Enter/Space — 피드 항목과 동일 수준
    - ⚠️ **회귀 주의**: 주기 갱신이 `grid.innerHTML = …` 로 카드를 통째 재생성한다 → 열어둔 카드가 갱신마다 닫히는 결함이 나기 쉽다. 피드의 `openFeedItems` 와 동형으로 `bot_id` 기준 열림 상태를 보존한다
    - 검증: 활성 봇 2개 이상 독립 토글 · 재렌더 후 펼침 유지 · 키보드 단독 조작 · 유휴 요약 줄(Issue400)은 토글 대상 아님

## Issue400: 핀봇 섹션이 "전원 퇴근" 을 통째로 숨긴다 — 기능 사망과 봇 유휴가 화면상 구분 불가 ✅
* 목적: Issue399 가 만든 hub 홈 핀봇 섹션은 `활성 0 → 섹션 미표시` 계약이라, 13봇 전원 `checkout` 인 상태에서 **홈에 아무것도 남지 않는다**. 사용자는 기능이 죽은 건지 봇이 노는 건지 화면만 봐선 구분할 수 없어 결국 세션에 되묻게 된다 — prj3#Issue438 이 없애려던 상황 그 자체
* depends: Issue399
* 구현 명세:
    - `_collect_bots()` 에 `bots_today` 신설 — `registry.db` `job` 원장을 같은 `mode=ro` 커넥션으로 직독해 오늘(로컬 자정 이후) `배분`·`완료`·`취소` 건수 + 마지막 fbot job 시각. 중간 사영 파일 금지(Issue399 와 동일 원칙)
    - `job.store` 값이 `'fbot'`·`''` 로 갈려 있어 **`kind LIKE 'fbot_%'` 로 판정**한다(store 필터는 세션 완료 10건을 통째로 놓친다 — 실측)
    - `job` 에 완료 시각 컬럼이 없다 → 집계는 **`created_at` 기준**임을 payload·i18n 문구·툴팁에 명시. 추정치를 확정치처럼 보이게 하지 않는다
    - `renderBots` 표시 조건 교체: `total===0` 이면 미표시(fbot 미설치 graceful — 기존 계약 유지) · `total>0 && active===0` 이면 **유휴 요약 1줄** 표시 · 그 외 기존 카드 그리드
    - i18n `bots.idle`·`bots.today*` ko/en 추가. 카운트 배지는 `0/13` 로 유지해 총원이 보이게 한다
    - 검증: `test_fbot_bots.py` 에 `bots_today` 집계·store 혼재·미설치 graceful 회귀 추가 + 기존 hub 테스트 무회귀

## Issue399: hub 홈 핀봇 현황 카드 + badge `icon` 필드 ✅
* 목적: prj3#Issue438 ③ 의 prj1 접점. 핀봇 조직이 돌아도 사용자가 **세션에 물어야만** 진행 상황을 알 수 있었다. hub 홈에 활성 봇 카드를 상시 표시해 "묻지 않아도 보이게" 한다
* depends: prj3#Issue438
* 구현 명세:
    - fbot 미설치 환경 graceful — DB 부재·`bot` 테이블 부재는 "봇 0" 과 동일 취급(섹션 미표시). 경로는 `AOA_MEMORY_DIR`·`FBOT_ROOT` env 우선 + `$HOME` 상대(개인 경로 하드코딩 금지)
    - **조용한 실패 금지**: DB 손상·WAL `-shm` 생성 불가 등 진짜 오류는 `bots_error` 로 분리 노출. "봇 0" 으로 보이면 봇이 노는 것으로 오독되어 이 기능의 목적을 정면으로 배반한다
    - 검증: 회귀 `services/hub/test_fbot_bots.py` 27항(경로 탈출·스킴 가드·폴백 우선순위·오류 분리·멱등) + hub 테스트 18종 무회귀

## Issue398: projects-map 메모(note 박스) 실시간 인라인 편집 — 저장 버튼 없는 초단위 자동 동기화 ✅
* 목적: `/projects-map` 의 `_note.md` 메모 박스가 읽기 전용(클릭 시 VSCode 오픈)이라 브라우저에서 즉석 수정이 불가. 저장 버튼 없이 타이핑만으로 서버(`_note.md`)에 자동 반영되게 한다
* 구현 명세:
    - builder: `read_note` contenteditable 부여, NOTE_EDIT_SCRIPT(DOM→md 직렬화·1s throttle·`.` 즉시 flush·pagehide sendBeacon·sync-err 표시) 추가, 안내 문구 갱신
    - hub 서버: `POST /projects-map/note` 신설 — `{md}` 수신 → `_note.md` tmp+`os.replace` 원자 기록. `_rebuild_projects_map_if_stale` stale 판정에 `_note.md` mtime 포함

## Issue397: live 세션 live_pid 사망 시 gc_meta.shell_pid 승격 복구 — 오염 pid 방어 ✅
* 목적: 훅이 단명 pid 를 등록(prj3#Issue428)하면 서버가 `live_pid` 를 pop 하고 복구 경로가 없어, 살아있는 세션이 LIVE_TTL(300s) 경과 후 카드에서 사라짐(prj9a 실측 — 생존 4세션 중 2개만 표시). 훅 수정과 별개로 서버측 방어선을 추가
* depends: 없음 (prj3#Issue428 훅 수정과 상호 독립 — 양쪽 모두 단독으로 증상 완화)
* 구현 명세:
    - `_claude_proc_like(pid)` 헬퍼 신설 — `ps -o comm=,args=` 로 basename claude|claude-code 또는 args 에 claude 배포본 cli.js/native-binary 매칭
    - pop 분기 진입 시 승격 1회 시도 → 성공 시 live_pid 교체 + gc_meta 재캡처 + log, 실패 시 현행 pop 유지
    - ps 호출은 live_pid 사망 시에만 발생(희귀 경로) — 폴링 비용 순증 0
    - 검증: 단명 pid 등록 시뮬레이션으로 승격 확인 + 기존 test_session_gc.py 회귀 통과

## Issue391: check.sh 가 저작 머신(host)을 소비자로 오판해 상시 FAIL 1건 ✅
* 목적: Issue389 로 인벤토리 FAIL 3건을 없앴는데 `플러그인 미설치: fpm-core` FAIL 이 남는다. 그런데 **host 에서는 미설치가 정상**이다 — 경보 피로를 없애려다 마지막 1건이 남아 `check.sh` 는 여전히 rc=1 이다
* 구현 명세:
    - 판정: `REPO_DIR` 이 `$FPM_BASE` 이면서 `~/.claude` 에 라이브 SCAR 가 존재하면 **저작 머신**
    - 저작 머신에서는 플러그인 설치 항목을 FAIL → **skip 또는 WARN** 으로 강등 (소비자 머신 동작은 불변)
    - 검증: host 에서 `bash sh/check.sh` rc=0 · 소비자 머신(host·host)에서는 기존대로 FAIL 유지

## Issue390: 백업 선행 게이트 — 이력 시크릿 148건의 성격 판정 ✅
* 목적: [`scripts/fpm-backup-repo.sh`](scripts/fpm-backup-repo.sh) 가 Issue387(비공개) 백업을 **차단**하고 있다. 148건이 진짜 자격증명인지 식별자인지 성격이 갈리는데, 판정 없이는 회전도 강행도 못 한다. 유출은 비가역이라 추정으로 넘길 수 없다
* 구현 명세:
    - 판정 3분기: ⓐ 진짜 자격증명 → **회전 먼저**, 그 다음 백업 ⓑ 식별자·오탐 → 스캐너 allowlist 에 등재해 신호를 정상화 ⓒ repo 에 있으면 안 되는 산출물 → gitignore + 이력 제거
    - `.playwright-mcp/` 는 ⓒ 가 유력 — 다만 **이력 제거는 파괴적**(filter-repo/BFG)이므로 사용자 승인 필수
    - ⚠️ 값 출력 금지 — 유형·경로·건수만 다룬다 (opus-4-8-execution-rules §5 민감정보)
    - 게이트를 `--no-scan` 으로 우회하는 것은 **판정이 아니라 회피**다. 유형별 결론을 먼저 낸 뒤에만 허용

## Issue396: `fpm-backup-repo.sh` 의 push 가 git 문법상 성립하지 않는다 — `--all --tags` 동시 사용 불가 ✅
* 목적: prj3 배선 중 실측된 버그. [`scripts/fpm-backup-repo.sh`](scripts/fpm-backup-repo.sh) 의 `--push` 경로가 **한 번도 성공할 수 없는 명령**을 쓰고 있었다. 백업 실행체 자신이 백업을 못 하는 상태였다 (prj3 위임)
* 구현 명세:
    - push 를 2회로 분리: `push --all` → `push --tags`. 각각 독립 실패 메시지(브랜치/태그)로 어느 쪽이 죽었는지 드러낸다
    - 헤더 주석에 재발 방지 근거 3줄 기재 — "합치면 push 가 통째로 실패해 백업이 안 된다"
    - 검증: scratch repo 로 결합=fatal / 분리=성공 + 원격 refs(`heads/main`·`heads/develop`·`tags/v1`) 실측. `bash -n` 통과

## Issue388: `data/claude_forNewServer/` 공개 사본이 prj3 원본과 drift — 몇 달 전 SCAR 가 배포되고 있다 ✅
* 목적: Issue386 판정 중 실측. 공개 배포되는 글로벌 SCAR 사본이 원본과 어긋난 채 굳었다. 사본 방식은 원본이 움직이면 **조용히 늙는다** — 실패 신호가 없다
* depends: Issue386
* 구현 명세:
    - 판정 먼저: ⓐ 사본을 원본에서 **재생성**(동기 스크립트 + drift check) 하는가 ⓑ 매니페스트를 현행에 맞게 줄이는가
    - drift 검사를 [`sh/check.sh`](sh/check.sh) 에 편입해 **실패 신호를 만든다** — 사본 방식을 유지하려면 이것이 필수 조건
    - ⚠️ prj3 파일을 prj1 이 고치지 않는다(단방향 prj3 → prj1 사본)

## Issue386: prj3(~/.claude) 백업·미러 체계 판정 — 위임 회신 ✅
* 목적: prj3 가 remote 없는 로컬 단일 사본이라는 문제에 대해, prj1 의 publishable 체계를 재사용할지 **prj1 이 판정**해 회신한다 (prj3#Issue416 위임)
* 구현 명세:
    - 신설: [`scripts/fpm-backup-repo.sh`](scripts/fpm-backup-repo.sh) — repo 무관 오프사이트 백업. prj1·prj3 공용
    - 기본 **읽기 전용 점검**(gitleaks 이력 스캔 + 로컬↔원격 tip 대조), 쓰기는 `--push` 명시 시에만. 삭제 전파(`--mirror`) 금지 — 로컬 실수 삭제가 백업까지 지우면 백업이 아니라 복제다
    - **push 여부와 무관하게 항상 신선도를 대조하고 불일치를 non-zero 로 보고**한다. Issue387(비공개) 의 실패 모드("백업은 있는데 최신이 아니다")를 구조적으로 검출하기 위함
    - ⚠️ 위임 범위 준수: prj3 저장소 **무수정**(읽기 전용 실측만), 원격 push **미실행**(승인 필요 → Issue387(비공개))

## Issue384: 📋 세션 작업 메뉴를 hover 로 연다 — 툴팁이 메뉴로 오인돼 클릭 불가였던 문제 ✅
* depends: Issue383
* 목적: 사용자 보고 — *"팝업은 나오는데 마우스 가져가면 팝업이 사라져서 클릭을 할 수가 없음."* Issue383 이 없애려던 **"발견 불가능"** 병이 툴팁 문구 층에서 그대로 재발했다

## Issue383: 📋 세션 ID 복사 버튼을 2지선다로 — 복사 / 세션 내용 새 창 보기 ✅
* 목적: **VSCode·Zed 세션은 브라우저에서 대화 내용을 볼 경로가 아예 없다.** 활성 세션 행 클릭은 origin 별로 갈리는데([server.py:10530](services/hub/server.py#L10530)) `terminal` 만 `openSessionViewer()` 로 뷰어를 열고, `vscode`·`zed` 는 에디터 탭 포커스로 빠진다. 즉 에디터 세션의 내용을 hub 에서 읽으려면 방법이 없다. 📋 버튼 자리에서 **복사 / 내용 보기**를 고르게 하여 이 비대칭을 없앤다
* 구현 명세:
    - ⚠️ **UX 분기 — 착수 전 택일 필요**:
        - **(A) 클릭 시 소형 메뉴 (권장)**: 📋 클릭 → 버튼 아래 2항목 메뉴(📋 ID 복사 / 👁 내용 보기). hover 팝업보다 접근성·모바일·오작동 면에서 안전하고, 기존 `#live-tip` hover 툴팁과 **충돌하지 않는다**
        - **(B) hover 팝업 (요청 원문)**: hover 로 팝업. 단 `.copy-sid` 는 이미 hover 에 툴팁을 띄우므로 **둘이 겹친다** — 툴팁을 팝업으로 대체하거나 지연을 둬야 하고, 포인터가 팝업으로 이동하는 사이 사라지는 고전적 문제를 처리해야 한다(선례: Issue275 hover 후 ~2.5s 지연 팝업, [debug_TECH.md](_doc_work/debug_TECH.md))
    - 메뉴 항목 2종: `copySid(sid, btn)` 재사용 · `openSessionViewer(url, topic)` 재사용
    - `s.url` 이 빈 세션은 "내용 보기" 항목을 **비활성**(회색)으로 렌더 — 눌러도 아무 일 없는 항목을 살아 있는 것처럼 두지 않는다
    - 위임 핸들러가 `closest('button,a')` 로 버튼을 제외하므로([server.py:10434](services/hub/server.py#L10434)) 메뉴 클릭이 행-클릭을 발동시키지 않는지 확인
    - `live_session_copy_button` 토글(Issue277)과의 관계 정리 — false 면 메뉴 자체가 없어지므로 "내용 보기"도 함께 사라진다. 이것이 의도인지 판단(아니면 옵션 의미를 재정의)
    - locales [ko.json](data/locales/ko.json)/[en.json](data/locales/en.json) 문자열 추가, 2원 사본([services/hub/server.py](services/hub/server.py) + [plugins/fpm-core](plugins/fpm-core/services/hub/server.py)) 동시 반영
    - 검증: vscode·zed·terminal 3 origin 각각에서 메뉴 2항목 동작 · 행 클릭 회귀 없음 · 툴팁 이중 표시 없음

## Issue381: fpm 미러가 45커밋 뒤처져 host hub 는 여전히 구버전 — 고친 것이 소비자에 도달하지 않는다 ✅
* depends: Issue377, Issue378
* 목적: hub 수정이 **host 에서만 산다**. host 은 hub 서버를 `~/_git/fpm`(공개 미러 배포본)에서 돌리는데 그 미러가 45커밋 뒤처져 있어, Issue377(양방향 funnel)·Issue378(자기이동)·Issue379(Host 게이트)가 host 에는 하나도 없다. 사용자가 최초 보고한 "URL 2종 혼란"의 host 쪽 절반이 **미수정 상태로 남아 있다**. 배포 경로를 돌려 고친 것을 소비자까지 도달시킨다
* 구현 명세:
    - ① `fpm-sync forward` — ___pm → fpm 공개 반영. `data/publishable-policy.yml` 필터 경유(개인정보 가드는 결정적 sh 헬퍼가 집행)
    - ② 45커밋 누적분이므로 **반영 후 diff 리뷰 필수** — 이번 세션 3이슈 외 Issue361~374 대의 변경이 함께 나간다. 공개 반출 부적합 문자열이 섞이지 않았는지 확인
    - ③ `fpm-sync deploy` — 버전 bump + push. ⚠️ **공개 미러 push = 외부 시스템 변경 → 사용자 승인 필수**(글로벌 룰 §5)
    - ④ 소비자 전파 — 배포 후 host·host `plugin update` 까지 수행해야 실제로 반영된다(배포만 하고 멈추면 소비자는 계속 구버전)
    - ⑤ 검증: host 에서 `/hub-shell` → 302 `/hub` · `/boards` 에 `render_tab_mode` 존재 확인
    - ⚠️ 타 머신(host) 서비스 재시작을 수반한다 — systemd 관리이므로 재시작 방법을 확인하고 진행

## Issue379: hub 가 Host 헤더를 판정하지 않아 임의 도메인으로 200 응답 — DNS rebinding 표면 ✅
* 목적: hub 는 `bind_host` 3소켓(`127.0.0.1`·`<lan-ip>`·`<tailnet-ip>`)에 도달하기만 하면 **`Host` 헤더가 무엇이든 200** 을 준다. `curl -H 'Host: evil.example' http://127.0.0.1:9876/hub` → 200 실측(2026-08-15). Issue141 의 source-IP 게이트(`_ip_allowed`)는 **어디서 왔는가**만 보고 **어느 이름으로 불렸는가**를 안 보므로, 브라우저를 경유하는 DNS rebinding 은 src 가 loopback 이라 그대로 통과한다. 수신 이름을 known-host 집합으로 제한해 이 표면을 닫는다
* 구현 명세:
    - 진입점 3곳 단일 삽입 — [do_GET:3648](services/hub/server.py#L3648)·[do_POST:3830](services/hub/server.py#L3830)·[do_OPTIONS:3645](services/hub/server.py#L3645) 의 `_ip_allowed` 직후에 `_host_allowed()` 호출. 핸들러별 산재 금지(판정 단일 지점)
    - `_host_allowed(host_header)` 산출 집합: `bind_host` 전 항목 + `advertise_host` + `localhost` + `hostname -s` 결과 + `{hostname}.local` + 신규 키 `extra_hosts[]`. 정규화 = `:port` 분리 · 소문자화 · trailing dot 제거 · IPv6 `[...]` 해제
    - **IP 리터럴 Host 는 항상 통과** — 잠김 사고 방지의 핵심. rebinding 은 반드시 도메인 이름을 Host 로 보내므로 IP 리터럴 허용은 방어를 약화시키지 않고, 게이트 오설정 시 사용자는 `http://127.0.0.1:9876` 으로 항상 복구할 수 있다
    - 거부 응답 `421 Misdirected Request` + `[hostgate] DENY — host='...' KNOWN=[...]` 로깅 (`_ip_allowed` 의 `[allowlist] DENY` 로그 형식과 대칭)
    - Host 헤더 부재(HTTP/1.0) → source IP 가 loopback 일 때만 통과, 그 외 거부
    - fail-open 조건 명시: known 집합 산출 실패·공집합이면 게이트 **비활성**(종전 동작). 설정 파싱 사고가 hub 를 통째로 죽이지 않게 한다
    - 신규 yml 키 2종 — `host_gate: true`(기본 on) · `extra_hosts: []`. [data/hub_setting.yml](data/hub_setting.yml)·[hub_setting_org.yml](plugins/fpm-core/data/hub_setting_org.yml)·`SETTING_FIELDS`·locales [ko.json](plugins/fpm-core/data/locales/ko.json)/[en.json](plugins/fpm-core/data/locales/en.json) 동시 반영
    - 2원 사본 동시 반영 — [services/hub/server.py](services/hub/server.py)(SSOT) + [plugins/fpm-core/services/hub/server.py](plugins/fpm-core/services/hub/server.py)(번들 미러)
    - 문서 갱신: [hub-remote-access.md](_doc_arch/hub-remote-access.md) 에 "수신 이름 게이트" 절 추가 — 2단 게이트(source-IP)가 3단(+Host)이 됨을 SSOT 로 기록. 승격 포워딩 기각 근거도 함께 박제
    - 검증: 등록 7종 이름 전부 200 유지 · `Host: evil.example` → 421 · `Host` 부재 loopback → 200 · 폰(ts.net)·host 실기 접속 200 · `host_gate: false` 로 되돌리면 종전 동작

## Issue378: 이미 열려 있는 hub 탭이 모드 변경을 모른다 — 302 는 재진입에만 걸려 새로고침을 요구한다 ✅
* depends: Issue377
* 목적: Issue377 이 `/hub ↔ /hub-shell` funnel 을 양방향으로 만들었지만, 302 는 **새 요청**에만 작용한다. 이미 200 으로 serve 되어 떠 있는 탭은 그 뒤 `render_tab_mode` 가 바뀌어도 자기가 무효 표면이 된 걸 모르고 그대로 남는다 → 사용자가 수동으로 새로고침해야 유효 표면에 합류한다. **떠 있는 탭도 현재 모드에 맞는 URI 로 스스로 이동**하게 하여, 새로고침 요구 없이 "유효 표면 1개" 불변식이 시간에 대해서도 유지되게 한다
* 구현 명세:
    - 서버 ①: `/boards` 응답(`_handle_dashboards`)에 `render_tab_mode` 키 추가 — additive 라 기존 소비자 무영향
    - 서버 ②: `_handle_hub_events` keepalive 루프에서 모드가 `hub-internal` 이 아니게 되면 `event: mode-change` push 후 스트림 종료 → 쉘은 15초 이내 반응(서버 주도, 폴링보다 빠름)
    - 클라 ①: HUB_SHELL_HTML — SSE `mode-change` 수신 시 `location.replace("/hub")`. `pollDocs` 에도 동일 판정을 폴백으로 이중화(SSE 끊긴 구간 커버)
    - 클라 ②: HUB_HTML `reload()` — top-level 이고 모드가 `hub-internal` 이면 `location.replace("/hub-shell")`. embed(`window.top !== window.self`)면 이동 금지
    - `location.replace` 사용(`href` 아님) — 무효 표면을 히스토리에 남기지 않아야 뒤로가기로 되돌아가지 않는다
    - 2원 사본(`services/` SSOT + `plugins/fpm-core/` 번들 미러) 동시 반영
    - 검증: 서버 가동 중 yml 모드를 바꾸고 각 탭이 자동 이동하는지 실측. 이동 후 재이동(핑퐁) 0 · iframe home 탭 정상 확인

## Issue377: /hub ↔ /hub-shell funnel 이 한쪽만 있어 render_tab_mode 와 어긋난 표면이 그대로 열린다 ✅
* 목적: 같은 서버에 `/hub`(standalone)와 `/hub-shell`(내부 탭 쉘) 두 표면이 공존하는데, funnel 이 **hub-internal → /hub → /hub-shell 한 방향만** 구현돼 있다. `render_tab_mode: browser-tab` 인데 `/hub-shell` 을 열면 쓰지 않기로 한 쉘이 그대로 뜨고, hook 은 같은 모드에서 OS 새 탭도 열어 **표면 2개가 동시에 산다**. 설정이 표면을 결정한다는 계약을 양방향으로 복원해 "지금 유효한 표면 1개"만 남긴다
* 구현 명세:
    - `_handle_hub_shell` 최상단에 역방향 게이트: `render_tab_mode != "hub-internal"` → 302 `/hub`
    - 루프 불가 검증: 두 조건이 배타(`== hub-internal` vs `!= hub-internal`)라 동시 성립 없음. 설정 변경 순간의 교차도 브라우저 리다이렉트 상한이 흡수
    - 쿼리스트링은 전달하지 않는다 — `_shell=1` 이 넘어가면 `/hub` 가 embed 로 오인해 정방향 가드를 건너뛴다
    - 검증: browser-tab 에서 `curl -sI /hub-shell` → 302 Location `/hub`, `/hub` → 200 / hub-internal 로 바꾸면 정확히 반대

## Issue375: projects-map 맵 배경 전역 클릭 제거 — 🗂️ 버튼이 있는데 아무 데나 눌러도 Projects.md 가 열림 ✅
* 목적: `/projects-map` 은 헤더에 **🗂️ Projects.md 열기(VSCode)** 버튼을 이미 갖고 있는데, 맵 영역 아무 곳을 눌러도 같은 `vscode://file` 링크가 열린다. 명시 버튼과 광역 클릭이 공존해 후자가 오작동으로 읽힌다
* 구현 명세:
    - `.claude/skills/projects-map/build_projects_map.py` — CLICK_SCRIPT_TMPL 의 `#map-canvas` click 리스너 제거(사유 주석 유지). Projects.md 진입점은 헤더 `btn-projects-md` 단일화
    - 같은 파일 CSS `#map-canvas { cursor: pointer; }` 제거 — 클릭 대상이 아닌 곳에 pointer 커서는 거짓 신호
    - meta 안내 문구 `맵 빈 곳 클릭 → Projects.md` → `🗂️ 버튼 → Projects.md`
    - `📝`/note 박스 → `_note.md` 는 존치 (박스 경계가 명확하고 사용자 지적 대상 아님)
    - 재생성 후 `curl /projects-map` 로 canvas 리스너 0건 확인

## Issue374: live 세션에도 heartbeat 신선도 게이트 — 세션보다 오래 사는 호스트 프로세스가 만든 영구 좀비 카드 ✅
* 목적: `content_type="live"` 는 `_pid_alive(live_pid)` 가 **단독 권위**라, 세션이 끝나도 그 세션을 띄웠던 프로세스가 남아 있으면 카드가 영구히 활성 세션에 남는다. dashboard 는 `pid 생존 + age ≤ DASH_HEARTBEAT_STALE` 를 **함께** 요구해 같은 시나리오를 막는데, live 만 그 게이트가 없다 — 이 비대칭이 원인이다
* 구현 명세:
    - `services/hub/server.py` — 상수 `LIVE_HEARTBEAT_STALE = 172800.0`(48h) 신설. live 는 hook 발동 시에만 heartbeat 가 오르므로(장시간 유휴가 정상) `DASH_HEARTBEAT_STALE`(1800s)보다 훨씬 넓게
    - `_collect_live_sessions()` live 분기 — dismiss tombstone 검사 직후, `live_pid` 판정 **앞**에 `age > LIVE_HEARTBEAT_STALE → terminal_keys` 게이트 삽입 (pid 유무 양쪽 경로에 동일 적용)
    - prune 되어도 다음 hook 발동에 재등록되므로 손실은 유휴 구간의 카드 표시뿐 (Issue341 self-heal 과 같은 성질)
    - 번들 미러 `plugins/fpm-core/services/hub/server.py` 동기 후 hub 재기동·실측 검증

## Issue373: 활성 세션 행 제목 툴팁에서 세션 ID 제거 — sid 병기는 📋 버튼의 역할 ✅
* 목적: Issue369 가 sid 를 `data-tip-sid` 로 **행 `<li>` 에도** 붙여, 세션 제목 hover 만 해도 36자 uuid 가 따라 뜬다. 제목 hover 는 *"무슨 세션인가"*(topic)를 보는 자리이고, sid 확인은 복사 직전 📋 위에서 하면 된다 — 제목 쪽 sid 는 읽히지 않는 소음
* 구현 명세:
    - `services/hub/server.py` `rowHtml()` — `const sidAttr` 선언과 `<li>` 의 `${sidAttr}` 삽입 제거. `liveTipShow()` 의 `data-tip-sid` 처리는 손대지 않음(📋 가 계속 사용)
    - 번들 미러 `plugins/fpm-core/services/hub/server.py` 동기
    - 검증: `ast.parse` OK → hub 재시작 → `/hub` 서빙 HTML 에서 `li.live-item` 의 `data-tip-sid` 0건 · `button.copy-sid` 의 `data-tip-sid` 유지 실측

## Issue372: 이슈맵 신호를 2단 → 3단으로 — "맵은 있는데 그래프가 없다"를 노드 테두리로 ✅
* 목적: Issue371 은 `issue_map`(맵 파일 존재 **AND** 그래프 보유) 하나로만 갈라, **맵 문서는 있는데 선수 관계가 없는** 프로젝트를 "아무것도 없음"과 같이 취급했다. 그 문서에도 이슈 목록·완료 이력 등 정보가 있으므로 열 수 있어야 한다. 또 지금은 **hover 해야만** 이슈맵 유무를 알 수 있어, 맵 전체를 훑으며 "어디에 관계도가 있나"를 볼 수 없다
* 구현 명세:
    - 서버: `_projects_list_with_htm()` 에 `issue_map_file`(= `_issue_map_scan()[0]` 존재) 추가. 기존 `issue_map`(그래프 보유)은 그대로 — 판정 단일 지점 유지
    - 맵: 점선은 SVG `rect` 의 한 변만 파선 처리할 수 없으므로 노드 `<g>` 에 `<line>` 을 얹는다(세션 배지가 `<text>` 를 얹는 것과 같은 방식·같은 재적용 주기)

## Issue371: Projects_map 노드 hover 팝업 — 그 프로젝트의 이슈맵으로 가는 버튼 ✅
* 목적: `/projects-map` 은 "무엇이 무엇을 필요로 하는가"(프로젝트 축)를 보여주지만, 거기서 **그 프로젝트 안의 이슈 선수 관계**로 내려가려면 hub 로 되돌아가 카드를 찾아야 한다. 노드에 마우스를 올렸을 때 이슈맵 진입 버튼을 바로 띄워 두 축을 잇는다
* 구현 명세:
    - `.claude/skills/projects-map/build_projects_map.py` 에 팝업 CSS + 스크립트 템플릿 추가, `render_map()` 조립부에 삽입
    - 노드 → prj id 는 기존 규약(`svg g.node[id*="flowchart-P{id}-"]`) 재사용
    - 빌드 후 `Projects_map.htm` 재생성 (생성물이라 git 비추적)

## Issue370: Project List 행 hover 배경을 프로젝트 색으로 — Map 셀과 행이 따로 놀지 않게 ✅
* 목적: Issue368 로 색이 `Map` 셀 배경으로 내려가면서, 행에 마우스를 올리면 나머지 셀만 파란 hover 색(`#e8eef9`)이 되고 Map 셀만 프로젝트 색으로 남아 **한 행이 두 색으로 쪼개져 보인다**. hover 시 행 전체를 그 프로젝트 색으로 칠해 "지금 가리키는 행 = 이 프로젝트" 를 한 덩어리로 읽히게 한다

## Issue368: Project List 의 `색` 컬럼 → `Map` — 이슈맵 아이콘 3단 가시성, 색은 셀 배경 ✅
* 목적: Project List 팝업의 마지막 컬럼이 색 스와치만 보여줘 **정보량이 0에 가깝다**. 색은 이미 행마다 고유하니 셀 배경으로 충분하고, 그 자리는 hub 메인 카드처럼 **이슈맵 유무**를 알려주는 데 쓰는 편이 낫다. 프로젝트별로 "관계도를 볼 수 있는가"를 목록에서 한눈에 판정하고 바로 열 수 있게 한다
* 구현 명세:
    - 백엔드: `_projects_list_with_htm()` 행에 `issue_map`·`issue_map_stale` 주입 (`_issue_map_visible`/`_issue_map_stale` 재사용, TTL 30s 캐시 공유)
    - 프런트: `renderProjectList()` 의 `td.pl-color` → `td.pl-map`, 헤더 `{T:projectList.col.map}`. 링크는 카드와 동일하게 `fpmOpenInShell` 경유
    - 행 클릭 위임 핸들러에 `closest('a')` 가드 추가 — 아이콘 클릭이 행 선택으로 새지 않게
    - i18n: `data/locales/{ko,en}.json` 키 교체 (`col.color` 제거, `col.map` 추가)

## Issue369: 활성 세션 툴팁이 마우스 포인터에 가린다 — 행·버튼 네이티브 title 전면 → #live-tip + sid 병기 ✅
* 목적: hub 활성 세션 행의 📋 버튼이 **네이티브 `title`** 을 쓴다. 브라우저가 툴팁을 **커서 바로 아래**에 띄우므로 마우스 포인터에 가려 읽히지 않는다. 게다가 문구가 "세션 ID 복사" 뿐이라 **어느 세션의 sid 인지 복사 전에 확인할 수 없다**
* 구현 명세:
    - `services/hub/server.py` `rowHtml()` — 행 `<li>`·`.copy-sid`·`.card-close`(✕ 3종)·`.approve-btn` 의 `title=` → `data-tip=` 일괄 전환. 활성 세션 행에 네이티브 title 잔존 0
    - sid 는 `data-tip-sid` 속성으로 전달, `liveTipShow()` 가 `.tip-sid`(모노스페이스·디밍) 줄로 조립. **innerHTML 미사용** — topic 은 임의 문자열이라 DOM 조립만
    - `LIVE_TIP_SEL` 상수 신설(중복 셀렉터 2곳 통일) — 위임 대상 한 곳에서 관리
    - `#live-tip` 의 `white-space: nowrap` 폐기 → `pre-line` + `overflow-wrap: anywhere`. nowrap 은 `max-width` 를 무력화해 sid·행 설명을 실으면 화면을 넘긴다
    - 번들 미러 `plugins/fpm-core/services/hub/server.py` 동기 (i18n 키 추가 없음 — 기존 `liveSessions.copySidTitle`·`topicTitle` 재사용)

## Issue365: bare `IssueN` 이 prj 소속을 표현 못 해 digest 근거가 오귀속·이탈한다 ✅
* 목적: 공개 digest([`Issue_public.md`](Issue_public.md))는 소스 주석의 `(IssueN)` 을 스캔해 근거 이슈를 싣는다. 그런데 번들(`plugins/fpm-core`)은 prj3·prj1 양쪽에서 온 파일이 섞여 있고 주석의 번호는 **접두 없는 bare `IssueN`** 이라, 어느 프로젝트 이슈인지 표현할 수단이 없다. 그 결과 ① prj3 번호가 prj1 번호와 충돌하면 **엉뚱한 prj1 이슈가 공개**되고 ② `Issue335` 처럼 진짜 prj1 참조인데 경로로 일괄 제외하면 **근거가 미러에서 조회 불가**가 된다. 경로 단위 제외로는 못 고치는 표현력 문제다.
* depends: 없음
* 구현 명세:
    - 후보 방향 — ① 번들 주석의 prj3-origin 태그에 `prj3#` 접두를 강제(생성기·라이브가 prj3 소관이라 prj3 협조 필요) ② digest 스캐너가 파일의 origin(라이브 대응 존재 여부)을 보고 소속을 추론 ③ 번들 전용 파일만 tagcheck 대상으로 되돌림(곁가지 한정 처방)
    - ⚠️ prj3 자산을 고쳐야 하는 방향은 prj3 `Issue.md` 에 별도 등록하고 여기서는 prj1 몫만 다룬다

## Issue363: hub 🗺️ 판정↔맵 파일 stale 구조 불일치 — 아이콘은 실시간, 맵은 스냅샷 ✅
* 목적: 카드 🗺️ 아이콘 표시 여부는 `Issue.md` 를 **실시간** 파싱해 정하는데(`_issue_md_has_depends`), 클릭하면 서빙되는 `Issue_map.htm` 은 **생성 시점 스냅샷**이다. 이슈가 바뀐 뒤 맵을 재생성하기 전까지 아이콘과 내용이 어긋나, 아이콘을 믿고 눌렀는데 낡은 관계도(혹은 "생략" 안내)를 만난다. Issue361 원인 B 로 실측된 뒤 코드 버그가 아니라는 이유로 미뤄 둔 **구조적** 불일치다.
* depends: 없음
* 구현 명세:
    - 후보 방향 — ① `Issue.md` 보다 오래된 맵이면 아이콘에 stale 표식 ② `/issue-map` serve 시 mtime 비교 후 온디맨드 재생성 ③ `Issue.md` 편집 hook 으로 재생성
    - ⚠️ **방향 선택 시 제약**: ③은 hook 신설이라 이벤트 총합 예산·no-op 가드 규약([`~/.claude/rules/hook-rules.md`](~/.claude/rules/hook-rules.md))에 걸리고 배선이 prj3 소관이 된다. ①·②는 prj1 `services/hub` 안에서 닫힌다
    - 변경 범위는 **prj1 안으로 한정**한다. `~/.claude`(prj3) 수정이 필요한 방향은 별도 이슈로 분리
    - 검증: 맵보다 새로운 `Issue.md` 상태를 만든 뒤 카드 아이콘·서빙 결과가 일치함을 실측 · 기존 hub 테스트 회귀 없음

## Issue364: tagcheck 가 번들 동기 커밋을 구조적으로 차단 — 파생 경로 제외 부재 ✅
* 목적: [`scripts/precommit-tagcheck.py`](scripts/precommit-tagcheck.py) 의 `EXCLUDE_PREFIX` 에 `plugins/` 가 없다. 번들(`plugins/fpm-core`)은 라이브의 **기계적 파생물**이라 코드 주석의 Issue 태그가 prj3 번호(Issue360_4·366·370·371 등)를 그대로 들고 오는데, 검사는 prj1 `Issue.md` 기준이라 전부 "미등록 번호"로 잡힌다. 번들 동기 커밋은 **구조상 항상** 차단되고, 매번 `SKIP_TAGCHECK=1` 로 우회하면 게이트가 형해화된다.
* depends: 없음
* 구현 명세:
    - **채택: ① `EXCLUDE_PREFIX` 에 `plugins/` 추가 단독.** 근거는 "번들 태그는 공개 스위치가 아니다"가 **아니라** *"태그를 저작하는 곳이 여기가 아니라 원본이고, 원본은 이 검사를 그대로 받는다"* 이다. 번들 사본에서 차단해 봐야 고칠 곳이 여기가 아니라 조치로 이어지지 않고 동기 커밋만 막힌다
    - ⚠️ **digest 참조 코퍼스(`fpm-issue-digest.sh` pathspec)는 건드리지 않는다** — 초안은 `':(exclude)plugins/**'` 를 짝으로 넣었으나 검증에서 *"정당한 근거 손실 0"* 주장이 **거짓으로 반증**됐다(아래 결과 참조). 남는 구멍은 Issue365 로 분리
    - 검증: 번들 동기 커밋이 `SKIP_TAGCHECK` 없이 통과 · prj1 소스의 실제 오타 태그는 **여전히 차단**됨을 양성/음성 양쪽으로 실측

## Issue661: prj3#Issue1140_4 정합 — scar-layering-design 소유 축 포인터(D11)·번들 구성원 목록 단일화(D12) (등록: 2026-10-22, 출처: fbot-lead-claude 위임 fbotreq-<commit>-<commit> (사용자 승인 2026-10-22 D11·D12))
* 목적: prj3 가 세운 SCAR **소유 축**(`scar-ownership-arch.md`)을 prj1 설계에도 잇고, 번들 구성원 목록이 prj1 `data/scar-manifest.yml`(목록 정본)·prj3 `data/scar-ownership.yml`(분류 정본) 두 곳으로 갈린 상태를 장기적으로 하나로 모은다 — prj3#Issue1140_4(D11·D12) 위임, 사용자 승인 2026-10-22
* 구현 명세:
  - D11 1절 추가 → D12 방향 결정(근거·대안 비교를 `_doc_arch/` 해당 절에 기록) → prj1 측 반영(manifest·sync 스크립트·검사) → 예외 건수 전후 대조
  - 검증: `bash scripts/fpm-bundle-sync.sh --check` rc · manifest drift pre-commit 게이트 통과 · 관련 tdd(bundle-in-sync 등) green. 감축 주장은 `known.*` 건수 실측으로만
  - 번들 핀(`data/releases/bundle-live-ref`)·출고는 범위 밖(H:배포) — 손대지 않는다

## Issue659: native-windows 출고 행 실행 수단 — run-remote.sh Windows(cmd 로그인 셸·심링크 전개) 지원
* 목적: 출고 재생목록 6행 `native-windows` 가 «실행 수단 없음(—)» 이라 모든 R1 증거가 `partial` 이던 것을 해소한다 — Windows 네이티브(jpc1)에서 core·windows 케이스와 샌드박스 install·check 를 `tdd/run-remote.sh` 로 돌린다
* 구현 명세: `tdd/run-remote.sh` Windows 분기(rrun·RSHELL·RDX·심링크 전개·EXPECT_TREE) · `tdd/cases/deploy.yml` `hub-single-source` 의 원격 네이티브 skip · `tdd/release.md` 6행 실행 수단 · 검증 `bash scripts/test_run_remote.sh`(33/33) + `bash tdd/run-remote.sh --machine win-pc`

## Issue660: 버전 사고 재발 원인 — 태그 존재=출고 끝으로만 읽는 auto 가 재출고 중인 라인에서 다음 patch(0.8.4)를 계산 (R1 증거 오귀속·deploy 승인 게이트 충돌)
* 목적: 재출고(같은 번호)를 사람이 정했는데도 도구가 «다음 patch» 로 흘러 버전이 어긋나는 사고를 구조적으로 끊는다 — 사용자 지시(2026-10-22): *«0.8.3 으로 고정하고 재출시, 버전 사고 원인 파악 후 해결»*
* 구현 명세: `scripts/fpm-sync.sh` `line_reopened()` 신설 + `deploy_target_version` auto — reopen 에 VERSION 이 있으면 VERSION 그대로(next-version·R1·R2·deploy 가 같은 계산 공유). patch|minor|major 명시는 불변 · `scripts/test_deploy_line_close_issue601.sh` ⑪(reopen 선언·무관 버전·해제 4케이스, red 21/1 → green 22/0)

## Issue657: hub /mq 큐 표 — 카드형 전환·제목 분리 철회: 내용은 열로 유지, 제목은 본문과 한 흐름 (Issue656 후속) (등록: 2026-10-21, 출처: prj6 세션 사용자 지적 2026-10-21 — Issue656 결과 스크린샷(창 ≈1150px) «내용 컬럼이 하부 로우처럼 작동·제목만 다른 줄 분리 불가»)
* 목적: `/mq` 큐 표에서 **내용은 끝까지 «열»** 이다 — 창이 좁아져도 행 아래로 내려가는 카드형이 되지 않고, 제목은 본문과 **같은 흐름**(한 문단)으로 이어진다
* depends: Issue656
* 구현 명세:
  * 창 폭 1500·1220·1150·1000px 4종 캡처 — 모두 «내용 열이 행 안에서 우측 열로» 보이고, 제목과 본문이 같은 문단이며, 처리 열이 내용을 가리지 않음
  * `test_mq_table_layout_issue656.py`·`test_mq_title_issue656.js` 중 카드·제목 분리를 단언한 항목은 새 계약으로 갱신(기존 테스트를 지워 통과시키지 말고 의도 변경을 커밋 메시지에 명시)

## Issue653: 에디터 런처(v/z) 사용자 alias 충돌 시 매 쉘 시작 경고 — host 의 구 dotfile alias(v=vscode·z=zshz) 가 fpm 런처와 겹쳐 노이즈 (해결: 2026-10-21, commit: <commit>, <commit>, <commit>) ✅
* 목적: 소비자 머신(host)에서 쉘을 열 때마다 `⚠️ fpm: alias 'v'·'z' 이 이미 있어 …` 가 뜨고, clear→재설치 판정이 쉘 시작을 보지 않아 재발을 못 잡는 문제를 없앤다. 다음 host·host clear 뒤에도 새 쉘이 조용히 뜬다
* 구현 명세:
    - `sh/fpm_editors.sh` — 사용자 alias 충돌 시 조용히 양보 (`FPM_EDITORS_VERBOSE=1` 이면 경고)
    - `sh/fpm-launcher-check.sh` 신설 + `install.sh` 1b 단계 — 겹치는 alias 줄을 **알리기만** (dotfile 무수정)
    - `scripts/os-test-payload.sh` `shell_startup=ok|FAIL(zsh:N,bash:M)` · `scripts/os-test-restore-payload.sh` 새 쉘 경고를 `restore_verdict` BAD 에 포함 (함수 본문 동일 — 테스트가 일치 검증)
    - 테스트 `scripts/test_editor_launcher_conflict_issue653.sh`(18) · `scripts/test_launcher_check_issue653.sh`(15) + `tdd/playlist.md` 94행 + `_doc_arch/editor-abstraction-design.md` 갱신
    - host 즉시 조치(사용자 지시): `~/.sh_aliases` 의 `alias v=vscode` 삭제 · `~/.zshrc` fpm 블록 앞뒤로 `z` alias 보존/복원 (백업 `*.bak-2026.10.21_184943`). Zed 미설치라 z 는 점프 유지

## Issue652: OS 테스트 clear·복귀·긴급복구 절차 영속화 — scripts/os-test-{payload,restore-payload,ctl}.sh + F-4 절 (host·host·jpc1) ✅
* 목적: OS 테스트(zero-base clear)가 끝나도 서버가 테스트 상태로 남는 사고를 막는다 — 2026-10-18 host clear test 후 prj3(`~/.claude`)·prj1(`~/_git/fpm`)이 복구되지 않아 사흘 뒤 긴급 복구했다. 복구 절차는 문서·스크립트 어디에도 없었고(F-3 ④ 는 gateway 만), clear 페이로드는 휘발 폴더(`_doc_work/_release/v0.8.3/`)에 있었다
* 구현 명세:
  - `scripts/os-test-payload.sh` — 릴리스 폴더에서 승격(git mv). step 1 에 `fpm-local-<stamp>.tar.gz`(fpm 의 untracked+ignored 파일) 추가, 실패 시 `~/.claude` 를 비우지 않고 중단. 백업·`.bak` 이름은 `claude-backup-<stamp>`·`fpm.bak-<stamp>`(복구 glob 은 구 `-637-` 도 받는다)
  - `scripts/os-test-restore-payload.sh` — 대상 머신에서 도는 복귀. 인자 없음 = plan(읽기 전용, 스탬프별 missing/differs 표, rc 2) · `--stamp S` = 복원 · `--dry-run`. 정책: 설정 파일은 missing/differs 면 복원(현재본은 `~/fpm-restore-safety-<시각>/` 보관), volatile(projects·session-env·history·telemetry 등)·`.credentials.json`·`.git`(존재 시)은 missing 일 때만. fpm 은 detached 면 `main` 복귀 + 로컬 파일 복원. `.bak`·tar 는 지우지 않음. 판정 `restore_verdict=ok|FAIL`
  - `scripts/os-test-ctl.sh plan|restore|clear <host>` — 접속(ssh 별칭 → tailscale IP 폴백 → 기동 명령) + `clear` 는 payload 후 **항상** restore(`--keep` 예외). 호스트명은 파일에 쓰지 않는다(`tdd/remote.local.sh` 규약 재사용)
  - 테스트 `scripts/test_os_test_restore_issue652.sh`·`scripts/test_os_test_ctl_issue652.sh` + `tdd/playlist.md` 행 + `_doc_arch/fpm-release-test.md` F-4 절
  - 검증: 샌드박스 단위(red→green) → 읽기 전용 실서버 plan(host) → **host 실 clear→복귀 왕복 → 소비자 전파 → 출고 검증** (사용자 지시 2026-10-21 — host 왕복은 이번 범위 밖)

## Issue656: hub /mq 예약 큐 표 가독성 — 내용 열 너비 부족(우측 잘림)·줄바꿈 없음 (등록: 2026-10-21, 출처: prj6 INBOX.md L24 «보기가 어렵다» + 사용자 스크린샷 2026-10-21 (host:9876/mq)) ✅
* 목적: `/mq` 큐 탭 표에서 **내용 열이 읽히게** 한다 — 사용자 지적 ① 컬럼 너비 문제 ② 적절한 줄바꿈 필요
* 구현 명세:
  * `/mq` 를 폭 1280·1000·760 px 3종으로 캡처(ego-browser)해 내용 열이 잘리지 않고 처리 버튼과 겹치지 않음을 전후 비교
  * 긴 컨펌 본문(예 213430-001·144942-001)이 열 안에서 줄바꿈되어 전문이 읽힘

## Issue650: 소비자 전파 clone 갱신 실패 은폐 — 전파 페이로드 `git pull --ff-only` 가 zero-base(태그 detached) clone 에서 FAIL 인데 같은 버전 번호라 clone_version 만 보면 성공처럼 보인다 (해결: 2026-10-18) ✅
* 목적: 3차 재출고(Issue648) 전파에서 host·host·jpc1 전부 `FPMR clone_pull=FAIL` 이었는데 드라이버는 ✅ 를 냈다 — 소비자 clone 이 zero-base 가 받은 태그 detached 라 인자 없는 `git pull --ff-only` 가 실패하고, 같은 버전 번호(0.8.3)라 `clone_version` 도 그대로여서 **갱신 실패가 성공처럼** 보였다. clone 의 `services/hub/server.py` 를 hub 가 돌리므로 구판 hub 가 남는다
* depends: Issue648
* 구현 명세:
  - `scripts/fpm-consumer-propagate-payload.sh` ① — `pull --ff-only origin main`(detached 도 갱신) + `FPMR clone_head=<짧은 해시>` 보고
  - `scripts/fpm-consumer-propagate.sh` — ssh rc 0 이어도 FPMR 줄에 `=FAIL` 이 있으면 ❌
  - 검증: red 먼저 — `bash scripts/test_propagate_clone_pull_issue650.sh`(임시 bare origin · detached clone · 더러운 트리) FAIL → PASS · 재생목록 93

## Issue648: 다음 출고 준비 — 태그판 미반영분(Issue637 ⑤ 케이스 수정) + 번들 드리프트 5건(tdd bundle-in-sync FAIL) 해소 · 출고 버전·핀 이동은 사용자 감독 (해결: 2026-10-18) ✅
* 목적: Issue637 이 남긴 «태그판에 안 실린 것» 을 한 번의 출고로 해소한다 — 소비자가 받는 v0.8.3 은 케이스 수정 전 판이고, 번들은 prj3 가 태그 이후 진행한 만큼 표류한다
* depends: Issue637
* 구현 명세:
  - ① 출고 버전 결정(v0.8.3 재출고 vs v0.8.4) — 사용자 결정. 버전 올림·핀 이동·태그는 감독하에만(memory)
  - ② 결정 후: prj3 쪽 커밋 정리 → `scripts/fpm-bundle-sync.sh` → `bundle-in-sync` green → deploy 체인(Issue637 637_1 절차) → 3 OS 재검증(Issue644 단계 포함)
  - 검증: 전체 tdd FAIL 0 · Windows 태그판 tdd FAIL 0 · 미러·GitHub 태그·prj20 일치

## Issue649: hub /md-doc 열람 권한을 «registry 등록» 이 아니라 «등록 prj 루트의 _doc_work 하위 md» 로 판정 — 수동 등록 없이도 등록 프로젝트 산출물이 열리게 (등록: 2026-10-18, 출처: prj3 세션 사용자 지시 2026-10-18 — prj7 보고서 /md-doc 403 실측 ) (해결: 2026-10-18, commit: <commit>) ✅
* 목적: 등록 프로젝트가 만든 `_doc_work/` 산출 md 가 수동 등록 없이 `/md-doc` 으로 열리게 한다 — 지금은 `_doc_work/htm/hub_htm_*` 규약 밖이면 전부 `403 not a registered md doc` 이라, 산출물을 만들 때마다 `/register-doc` 을 손으로 쳐야 한다(재발 구조)
* 구현 명세:
  - ① `/md-doc` 판정 순서: registry 적중 → (신규) **등록 prj 루트 하위 `_doc_work/**.md`** → 기존 autoregister → 403. 신규 분기는 `/sched-result` 처럼 **registry·tombstone 무기록**(카드 목록·prune·탭 push 부작용 0)
  - ② 신규 분기 판정(서버 재검증): `realpath` 가 `_registered_project_dirs()` 의 어느 루트 하위 · 그 아래 `_doc_work/` 경로 요소 포함 · 실존 일반 파일 · 확장자 `.md` · `path_is_sensitive()` 아님 · symlink 가 루트 밖으로 새지 않음(realpath 후 재판정). 판정은 단일 함수 1곳(htm-doc 와 중복 금지)
  - ③ 제외 폴더 목록(상수 1곳): 개인 기록 `_doc_work/report/_dailyBriefing/` 등 — 목록은 구현 시 `_doc_work` 하위 실측으로 확정하고 문서에 적는다. 제외 폴더 안 파일은 종전대로 registry 등록분만
  - ④ prj0(= `~`, home)은 정확 일치만 등록으로 보는 기존 규칙(`unregistered_render` 설명) 그대로 — 홈 직하 `_doc_work/` 만, 하위 폴더 미등록 취급
  - ⑤ 네트워크 반경 불변(2단 게이트 `_ip_allowed`·`_host_allowed` 뒤) — 점검 결과를 `hub_htm.md` 에 «공개 노출 경계 점검» 형식으로 적고, 2026-10-03 판정 표의 «경로 규칙 확장» 행을 «등록 prj 한정 + registry 무기록 형태로 개정(Issue649)» 로 고친다
  - ⑥ 같은 갈림 방지: `/htm-doc` 의 `.md → /md-doc` 302 와 `/htm-res`(상대 이미지)가 신규 분기를 같은 판정 함수로 타게 한다 — 보고서 안 상대 이미지가 403 으로 깨지지 않게
  - ⑦ 테스트(red 먼저): `test_md_doc.py` 에 ⓐ등록 prj `_doc_work/report/x.md` → 200 + registry 불변 ⓑ미등록 경로(`/tmp`·타 홈 폴더) → 403 ⓒ제외 폴더 → 403 ⓓ`_doc_work` 밖 등록 prj md(`Issue.md`) → 403 ⓔsymlink 탈출 → 403 ⓕsensitive → 403 ⓖ`.htm` 은 범위 밖 → 종전 동작
  - 검증: 위 7케이스 green · 기존 `test_md_doc.py`·`test_htm_*` 회귀 0 · 실서버에서 prj7 보고서 URL 이 tailnet 호스트(`<tailnet-host>:9876`)로 200 · registry 건수 불변

## Issue638: host zero-base 구현 테스트 — macOS 노트북에서 빈 `~/.claude` 부터 v0.8.3 설치·동작 검증 (해결: 2026-10-18) ✅
* 목적: 사용자 지시(2026-10-16) — jpc1·host 검증(Issue637) 성공 후 host 는 따로 작업. 이번에는 이슈만 등록
* depends: Issue637
* 구현 명세: Issue637 의 637_2 절차를 macOS 로 · 결과 `_doc_work/_release/v0.8.3/os-test/macos/<YYYY.MM.DD_HHMM>/` · 검증: 판정 md + 결함 수정분 테스트 green

## Issue644: `~/.claude` zero-base 재구성 절차에 «`~/.claude` 를 런타임으로 쓰는 외부 서비스 정지 → 설치 → 재기동·probe» 단계 추가 (해결: 2026-10-18) ✅
* 목적: Issue637_3 이 host `~/.claude` 를 비운 동안 OpenClaw gateway 재시작이 `plugin path not found`(`~/.claude/openclaw-plugins/jev-model`)로 약 2분 실패했고, jev-model 판정기(`~/.claude/hooks/lib/selection.py`) 부재로 shadow 판정이 조용히 끊겼다(prj55 <commit> 복구). 재구성 절차가 외부 의존을 모르고 진행한 것이 원인이다
* 구현 명세:
  - zero-base 정리·설치 절차(Issue637 계열 문서·스크립트)에 단계 추가: ① 정리 전 `openclaw gateway` 등 `~/.claude` 런타임 소비 서비스 정지 ② clean clone 설치 ③ 재기동 후 probe(@claw 응답 + `~/.openclaw/logs/jev-model.jsonl` 에 `judge_missing` 이 없고 `judged` 기록 1건)
  - 검증: host 재구성 실기에서 gateway 무중단(정지 → 재기동 사이 외에는) + 위 probe 통과

## Issue646: Python 인터프리터 해석 단일 지점 통일 — prj1 fbot-python.sh ↔ prj3 py-resolve.sh 후보 순서 불일치 (등록: 2026-10-18, 출처: 이슈후보 승격 (Issue642 결과 2차)) ✅
* 목적: 같은 호스트에서 해석기가 둘로 갈린다 — prj3 `hooks/lib/py-resolve.sh`(Issue1117)는 `FBOT_PYTHON` 다음에 `~/.local/bin/python3.14` 절대경로를 두는데 prj1 `sh/fbot-python.sh` 는 PATH 후보만 봤다. PATH 앞에 3.10 `python3` 가 끼면 prj3 는 3.14 를, prj1 은 3.10(미달 경고)을 고른다
* 구현 명세:
  - `sh/fbot-python.sh` `fbot_resolve_python` 후보에 `FBOT_PYTHON` 바로 뒤 `~/.local/bin/python3.14`(pinned)·`~/.local/bin/python3`(check)를 더한다 — 실행 파일일 때만(없는 후보로 탈락 소음을 내지 않는다), HOME 에 공백이 있으면 뺀다(후보 문자열을 공백으로 편다)
  - 검증: red 먼저 — 케이스 `core:python-baseline-local-bin-abs`(PATH 에 3.10 `python3` 만, HOME 의 `.local/bin/python3.14` 가 이긴다) FAIL → PASS. 기존 `python-resolver-rejects-stub`·`python-baseline-zsh-pinned` 는 이 머신의 실물 `~/.local/bin/python3.14` 에 오염돼 FAIL 로 바뀌어 HOME 을 격리했다. 전체 `tdd/run-tdd.sh` 53 PASS / 1 FAIL(`bundle-in-sync` — 이 변경 전 HEAD 에서도 FAIL, prj3 가 번들보다 앞선 표류 5건. 번들 동기는 핀 이동을 동반해 사람 승인 대상이라 건드리지 않았다). 재생목록 90 · `_doc_arch/windows-port.md` W4 에 1문장

## Issue645: deploy --with-marketplace 가 prj20 현재 브랜치에만 push — main 반영을 확인하지 않고 «publish 완료» 보고 (등록: 2026-10-18, 출처: 이슈후보 승격 (Issue637_1 실측 2026-10-17)) ✅
* 목적: deploy `--with-marketplace` 가 prj20 의 «현재 브랜치»에만 push 하고 «publish 완료» 를 보고한다 — prj20 이 `release/*` 에 앉아 있으면 소비자 install.sh 가 받는 기본 브랜치 `main` 은 갱신되지 않은 채 남는다
* 구현 명세:
  - `scripts/fpm-sync.sh` 에 `publish_default_branch_check <repo>` 신설 — `origin/HEAD`(없으면 main) 를 fetch 해 HEAD 가 그 안에 들어 있는지 `merge-base --is-ancestor` 로 판정. rc 0 반영 · 1 미반영 · 2 확인 불가(origin 불통 — 거짓 «반영됨» 금지)
  - `do_publish` 가 push 성공 직후 호출: 미반영이면 `🚨` + 사람이 칠 명령(`git -C <prj20> push origin HEAD:<기본>`) 을 내고 «publish 완료» 앞에서 중단(exit 1). 의도한 브랜치 게시는 `FPM_MKT_BRANCH_ONLY=1`. `fpm-sync.sh` 가 `set -e` 라 rc 는 `&& rc=0 || rc=$?` 로 받는다
  - 검증: red 먼저 — `bash scripts/test_publish_default_branch_issue645.sh` 9 FAIL → 10/10 (main push·release 만 push·FF 뒤·origin/HEAD 없음·origin 불통·배선 순서·set -e 안전). 인접 `test_publish_gates`(18)·`test_deploy_line_close_issue601`(18)·`test_deploy_lockstep_issue607`(22) 무회귀. 재생목록 89

## Issue643: 📙 [tdd] `pm-group-contract` ④ 실 그룹 회귀가 원격 러너(run-remote)에서 상시 FAIL — skip 가드가 `groups.yml` 만 보고 `Projects.md`(gitignore)를 안 봄 ✅
* 목적: `tdd/run-remote.sh --machine laptop`(host)이 후보 <commit> 에서 PASS 49 / FAIL 1 — 유일한 FAIL 이 이 케이스라 «4대 tdd 통과» 판정(prj5#Issue131)을 막는다. 거짓 FAIL 이 진짜 실패를 묻는 Issue637 ④ 와 같은 패턴
* 구현 명세:
  - red: `Projects.md` 없는 트리(groups.yml 은 있음)에서 test_pm_group.py 가 FAIL 대신 `skip ④` 를 내야 한다 — `pm-group-contract-consumer` 와 같은 방식의 케이스 추가
  - 수정: ④ 가드를 «`data/groups.yml` **또는** `Projects.md` 부재 → skip» 으로 (사유 문구에 어느 파일이 없는지)
  - 검증: `bash tdd/run-remote.sh --machine laptop` FAIL 0 · host `bash tdd/run-tdd.sh` 52/0 유지

## Issue637: v0.8.3 GitHub 재출고 + jpc1(Windows)·host(Linux) 구현 테스트 — OS별 결과를 prj1 에 분리 누적 ✅
* 목적: 사용자 지시(2026-10-16 10:30, 나래 세션 <commit>) *"0.8.3 github deploy 하고, jpc·host 에서 테스트 진행 … window 와 linux 의 구현 테스트 결과는 따로 관리되고 prj1 에 쌓여야 함"* — 아직 고객이 없으므로 같은 번호 0.8.3 으로 다시 내보내고, Windows·Linux 실기에서 처음부터 설치·동작을 검증한다
* depends: Issue642, Issue639
* 구현 명세:
  - 637_1 출고: `FPM_SKIP_RELEASE_GATE=1 FPM_SKIP_REASON="아직 고객 없음 — 0.8.3 재출고(사용자 결정 2026-10-16)" bash scripts/fpm-sync.sh deploy 0.8.3 --with-marketplace` (미러 단독 커밋 `<commit>`(.gitignore — 공개 제외 대상)가 F5-1 에 걸리면 `FPM_FORCE_FORWARD=1`). 검증: 미러·GitHub 태그 v0.8.3·prj20 fpm-core 0.8.3·ahead 0
  - 637_2 jpc1(Windows 10, Git Bash): `~/.claude` 로그인 정보 외 정리 → GitHub 태그 clean clone 설치 → hub·MCP·check.sh·네이티브 TDD → 실패는 TDD red 먼저 수정
  - 637_3 host(Linux): 637_2 와 같은 절차
  - 결과 누적: OS별 분리 — 예 `_doc_work/_release/v0.8.3/os-test/{windows,linux}/<YYYY.MM.DD_HHMM>/`(증거·로그·판정 md) + 종합 리포트 `_doc_work/report/`. 회차가 쌓여도 덮어쓰지 않는다
  - 검증: 637_1 외부 상태 실측 · 637_2·637_3 각 OS 판정 md 존재·PASS/FAIL 근거 · 결함 수정분 테스트 green

## Issue642: 📙 Python 3.14 전환 — 인터프리터 해석 단일 지점·하한 검사·Windows W4 ✅
* 목적: Issue641 로 하한이 3.14 가 됐다. 문서만 바뀌고 실행 경로는 여전히 `python3` 이름에 기대므로 호스트마다 다른 minor(맥 CLT 3.9·Ubuntu 22.04 3.10·Windows 스텁)가 잡힌다 — prj3#Issue1109 의 OpenClaw 3.9.6 사고가 그 예
* depends: Issue641, prj3#Issue1109, prj3#Issue1117
* 구현 명세:
  1. tdd red 먼저 — `python3` 가 3.9 인 PATH 에서 hook 진입 시 원인 문구로 정지(침묵 TypeError 아님)
  2. 해석 함수 1곳 + 호출처 치환 · `tdd/run-tdd.sh` 에 하한 검사 케이스
  3. 3.14 로 전 파일 import 통과 확인(prj55 보고서 §4 방법)

## Issue634: hub `/md-doc` 문서 상단에 그 프로젝트의 이슈맵 패널 — 맵을 열 수 있으면 화면 위에서 바로 보이게 ✅
* 목적: 사용자 요청(2026-10-15, prj3 세션 — prj7 연계 협업 결과 hub 문서 `/md-doc?path=~/_git/___cg/_doc_work/htm/hub_htm_20261014_234855_a_collab-done.md` 를 보다가 «해당 프로젝트의 이슈 맵이 있으면 화면 위에서 보여줘야함»). 그 문서는 이슈 상태·의존·막힘을 표로 풀어 쓰는데 맵은 따로 🗺️ 탭(`/issue-map?cwd=`)을 열어야 보인다 — 문서를 읽는 자리에서 맵이 같이 보여야 표와 그래프를 대조할 수 있다
* 구현 명세:
  - A (`md_shell.py`) `render_issue_map_panel(cwd)` — `<details open class="im-panel"><summary>🗺️ {프로젝트} 이슈맵</summary><iframe src="/issue-map?cwd={urlencode}" loading="lazy"></iframe></details>`. 헤더 아래·본문(`#md-root`) 위. 높이 ~45vh(375px 폭에서는 ~35vh), 접으면 문서가 바로 올라온다. 접힘 상태 영속은 Issue632(projects-map 접기)의 방식을 따른다. 마크업을 함수로 분리 — 라이브 셸(`render_live_shell`)이 같은 패널을 재사용할 수 있게
  - B (`render_md_shell` · `server.py`) 인자 `issue_map_cwd: str = ""` 추가 — `_handle_md_doc` 이 `_issue_map_openable(proj_cwd)` 결과(프로젝트 루트)를 넘기고, 빈 값(`system/___pm-tmp`·등록 트리 밖·`Issue.md` 없음)이면 패널을 그리지 않는다. 같은 `_send_md_html` 을 쓰는 `/mq-doc`·`/sched-log`·`/sched-result` 는 기본값 빈 값 — 영향 없음
  - C (`md_shell.csp_header`) `frame-src 'self'` 추가
  - D 범위 밖(별도 판단): `/htm-doc`(`_send_htm_html`) 문서·라이브 셸에도 같은 패널 — A 의 함수 분리로 후속 이슈에서 붙인다
  - 검증(TDD red 먼저): `test_md_doc.py` 확장 — ① `_issue_map_openable` 이 루트를 내는 cwd → 셸에 `<iframe … src="/issue-map?cwd=` + 헤더 `frame-src 'self'` ② 빈 값·열 수 없는 cwd → iframe 없음 ③ cwd 의 HTML 특수문자 이스케이프 ④ `/mq-doc`·`/sched-log` 회귀 green. 라이브: hub 재기동 후 ego-browser 로 위 prj7 문서를 열어 맵이 문서 위에 보이는지·접기·375px 캡처
  - 구현 위치: prj1 단독(`plugins/fpm-core/services/hub/`). prj3 변경 없음

## Issue633: fbot-map 전체뷰 스코프 정렬 TypeError — 영숫자 prj id(9t) int/str 혼재 (해결: 2026-10-12, commit: <commit>, <commit>) ✅
* 목적: hub `/fbot-map.json` 전체뷰(보드) 스코프 정렬이 int·str prj id 혼재(prj9t `9t`)로 TypeError 를 내며 빈 payload 로 떨어져 보드 조직 트리가 비어 보이는 회귀를 고친다 (Issue628 ③ 후속)
* 구현 명세:
  - 정렬 키를 legacy `tab=org` 가 쓰던 `_org_scope_key` 로 통일(server.py:8376) — 본사(None) → 숫자 → 접미(9t → 9t1) 자연 정렬. 조직 원천 prj3 `_org_files()` 의 파일명 정렬이 아닌 hub 렌더 측 소유 정렬(기존 설계 그대로)
  - 회귀 테스트 `test_fbot_map_issue402.py` 에 scope_prj None·2·9·"9t"·"9t1" 혼재 케이스 추가
  - TDD(종결): 해당 항목 · local — red(`TypeError: '<' not supported ...` @ <commit>^) → green(326/326)

## Issue672: publishable exclude 에 fpm 전용 /WHATS_NEW.md·/WHATS_NEW_ko.md 등재 (등록: 2026-10-31, 출처: prj8 fbot-lead-fpm (fbotreq-<commit>-<commit>))
* 목적: prj8(fpm) 미러 전용 v0.8.3 What's New 문서(`WHATS_NEW.md`·`WHATS_NEW_ko.md`, 루트)가 forward `--delete` 에 지워지지 않게 한다 — README·INSTALL 과 같은 «fpm 소유 이중언어 제품 문서» 취급
* 구현 명세:
    - `data/publishable-policy.yml` `exclude[]` 의 `/README_ko.md` 아래에 `/WHATS_NEW.md`·`/WHATS_NEW_ko.md` 추가(루트 앵커 필수 — Issue430)
    - release/0.8.3 마감 뒤라면 사람 지시의 lock 예외 범위(`SKIP_RELEASE_LINE=1`, 사유 명시)로 같은 라인에 싣는다
    - 검증: forward dry-run 에서 두 파일이 delete 목록에 없음

## Issue671: tdd 러너(playlist-run.py --rows-out)가 행별 ms·rc≠0 첫 실행(red 먼저) 증적을 남기도록 확장 — prj3 격리 diff 리뷰 tests 블록 원천 (등록: 2026-10-31, 출처: prj3#Issue1191 ⓖ 분리(fbot-lead-claude, 총괄 C 결정 2026-10-31))
* 목적: prj3 격리 배분의 diff 리뷰 요약(`fbot-review/1` tests 블록)이 `red_first=observed`·`evidence[]`·행별 `ms` 를 채울 원천을 만든다 — 지금은 러너가 행 결과만 내 prj3 가 `ms:0`·`red_first:none|n_a`·`evidence:[]` 로 비워 둔다
* 구현 명세: `--rows-out` TSV 에 ms 열 추가(하위 호환 — 열 순서 고정·기존 소비자 무영향) · red 관측 기록 형식·위치 결정(ex) 행 id 별 첫 rc≠0 실행 로그) · 회귀 케이스. 끝나면 prj3#Issue1191 후속 이슈(prj3 쪽 직렬화 연결)에 형식·위치 통지

## Issue663: 구조 복구 — structure-recovery plan 실행 (P0 출혈 차단 → P1 단일 판정 → PW Windows 기능 성립 → P2 검증 → P3 경쟁 우위) (해결: 2026-10-31, commit: <commit>, <commit>, <commit>) ✅
* 목적: 구조 진단 리포트의 근본 원인 5개(R1 사본·R2 판정 분산·R3 침묵 실패·R4 범위 대비 유지 용량·R5 수작업 검증)를 원인 단위로 제거하고 Windows 포함 3 OS 에서 기능이 성립하는 상태로 만든다
* depends: prj3#Issue1193 (핀봇 경계 재설정 — plan D7. prj3 몫 Issue1187~1192 는 서브 이슈별)
* 구현 명세: 서브 이슈별. 완료 정의(D4) = 3 OS(Windows 10/11 네이티브 포함) 테스트 PASS — 사람 결정 2026-10-30(fbotreq-<commit>-<commit>, mq <commit>-150142-001)으로 «Windows 11 네이티브» 에서 개정, jpc1(Windows 10 build 19045) 실측을 D4 근거로 인정(WSL·Cygwin 등 비네이티브는 불인정). 출고(deploy)는 사람 승인 지점

## Issue667: _fpm_split_pane 이 SHELL 이 cmd.exe 등 비POSIX 셸이면 pty 창 명령이 안 돈다 — 방어 필요 (ssh 로그인 셸 실측) (등록: 2026-10-30, 출처: Issue663_9 ④ Windows 칸 실측(qa 핀봇, 2026-10-30)) ✅
* 목적: `_fpm_split_pane` 의 pty 분기가 `SHELL` 이 POSIX 셸이 아닌 환경에서도 명령을 실행하게 한다
* 구현 명세: SHELL 의 basename 이 `bash|sh|zsh|dash|ash`(`.exe` 허용) 가 아니면 `sh` 로 대체 · 회귀 `scripts/test_cdf_ptyhost_issue663.sh` 에 `SHELL=cmd.exe` 케이스(스텁 ptyhost 가 받은 인터프리터가 cmd 가 아님)

## Issue666: ptyhost posix 백엔드 — 부모가 SIGINT 를 무시 상태로 두면 pty 자식이 상속해 C-c 가 안 먹는다 (등록: 2026-10-30, 출처: Issue663_9 ③ 재생목록 백그라운드 실행 실측(hub-ptyhost·release-gate 동일 실패)) ✅
* 목적: hub 가 어떻게 기동됐든 ptyhost 창에서 C-c 가 자식에게 닿게 한다
* 구현 명세: ① 자식 구간 `execvpe` 직전 `signal.signal(SIGINT, SIG_DFL)`·`SIGQUIT`·`SIGPIPE`·`SIGHUP` 복원(`signal.pthread_sigmask` 로 차단 집합도 비움) ② 회귀 — `test_ptyhost_issue663.py` 에 «SIGINT 무시 부모에서도 C-c 가 닿는다» 케이스 추가(red 먼저: 위 재현) ③ conpty·pipe 백엔드는 해당 없음을 확인해 적는다

## Issue670: Harness.md 신규 생성 경로 제거 — pm-new 스캐폴드·scaffold-fill·템플릿 (Req5, prj3#Issue1208 후속) ✅
* 목적: 사용자 지시(2026-10-27)로 Harness.md 로컬 카탈로그를 폐기했다(prj1·prj3·prj8 제외). 이 repo 의 스캐폴드가 폐기한 파일을 신규 프로젝트마다 되살리는 경로를 끊는다. 출처 `Request.md` Req5 · prj3#Issue1208 후속 · 배분 fbotdisp-<commit>-<commit>
* 구현 명세:
    - TDD red 먼저: `tdd/cases/test_scaffold_no_harness.py`(재생목록 등재) — ① `data/template/Harness.md`·`data/harness-defaults.yml` 부재 ② scaffold-fill 이 Harness.md 를 만들지도 치환·채움하지도 않음 ③ `--check` 가 Harness.md 부재·빈 골격에 rc 0 ④ pm 스킬이 Harness.md 를 생성·채움 대상으로 안내하지 않음
    - `sh/fpm-scaffold-fill.py` — `DOC_FILES` 에서 제거 · `fill_harness`·`load_defaults`·`SECTIONS`·빈 global layer 감사 제거 · docstring 정리
    - `data/template/Harness.md`·`data/harness-defaults.yml` 삭제(신규 생성 경로 제거 — prj1 Harness.md 는 유지)
    - `.claude/skills/pm/SKILL.md` — 트리 도해·치환 대상·«타입별 기본값»·«Harness.md global layer 채움 절차»·«___pm/Harness.md 등록 절차»·보존표 행 제거. `plugins/fpm-core/skills/fpm-pm/SKILL.md` 는 `scripts/fpm-bundle-sync.sh` 로만 재동기(번들 직접 편집 금지)
    - `CLAUDE.md` scaffold-fill 설명·`Harness 구조` 문구 점검(prj1 Harness.md 는 글로벌 카탈로그 정본이라 유지)
    - 커맨드 미러 `plugins/fpm-core/commands/fpm-pm-*.md` 4종은 prj3 원본과 이미 일치(diff 0) 확인
    - 스모크: 임시 경로에서 템플릿 복사 → scaffold-fill → Harness.md 미생성. Projects.md·projects/ 등록 무접촉
    - 범위 밖: prj101·prj3 파일. `--check` 의 Issue669(prj3 Req76 대기) PLACEMENT 1건 rc 1 은 이 작업 결함과 구분해 보고

## Issue665: macOS 소비자 기본 bash 3.2 에서 board 실행 불가 — 설치 사전검사·문서에 전제 안내 없음 (등록: 2026-10-30, 출처: Issue663_9 ④ laptop 원격 tdd(scn-board-macos SKIP)) ✅
* 목적: macOS 소비자(기본 `/bin/bash` 3.2)에서 board 가 조용히 안 도는 것을 설치 시점에 알린다
* 구현 명세: ① `fpm-precheck.sh` 에 macOS 한정 «bash 4+ 없음 → board 사용 불가, `brew install bash`» ⚠️ 1줄(설치는 막지 않음) ② 문서 전제 1줄 ③ supervisor 의 bash 4+ 판정은 prj3 원본 — 사용자 메시지 개선이 필요하면 prj3 로 접수

## Issue668: sh/check.sh [15-1] 의 grep -c … || echo 0 가 0 매치에서 "0\n0" 을 만들어 산술 오류 → BSD date fallback 검사가 거짓 PASS 가 된다 (등록: 2026-10-30, 출처: Issue663_9 ④ Windows 칸 실측(qa 핀봇, 2026-10-30))
* 목적: [15-1] 검사가 «BSD date 를 쓰는데 GNU fallback 이 없는 파일» 을 잡지 못하는 경우를 없앤다
* 구현 명세: `|| echo 0` 제거 후 `${var:-0}` 로 기본값 처리(`_bsd=$(grep -cE … "$_f" 2>/dev/null); _bsd=${_bsd:-0}`) · 회귀 — BSD date 만 있는 임시 파일 fixture 에서 [15-1] 이 FAIL 하는 red 케이스(현재는 PASS 로 둔갑)

## Issue664: pm-new 흐름에 팀장 충원 연결 — G-C «PM 개체 자동 채용 금지» 문구를 불변식 에 맞춰 개정 (등록: 2026-10-27, 출처: prj3#Issue1167 ③ (사용자 확정 2026-10-25: «팀장이 없는 prj는 없어야함»)) (해결: 2026.10.29, commit: <commit>) ✅
* 목적: 새 prj 가 팀장 없이 태어나지 않게 한다 — 등록 prj 전부 팀장 보유는 불변식이다(prj3#Issue1167, `fbot-org.py check-pm --registered` 가 검사). 지금 `plugins/fpm-core/skills/fpm-pm/SKILL.md` «G-C» 절은 *"PM 개체를 자동으로 앉히지 않는다 — 일이 생길 때 인사핀봇이 앉힌다"* 라 정반대 방향이다
* 구현 명세:
    - ① `fpm-pm` SKILL «G-C» 절 개정 — `gate_org` skip(조직 기능 미도입 환경)이 아니면 pm-new 말미에 `python3 ~/.claude/hooks/fbot-org.py staff-local --prj {번호}`(dry-run 확인) → `--apply`. «PM 자동 채용 금지» 문구는 불변식 문구로 교체
    - ② 확인 단계에 `fbot-org.py check-pm --registered` 를 추가(rc 0 이어야 정상)
    - ③ hub «요청 보내기» 공석 분기(Issue658 `sendable:false` + 사유)는 제거하지 않고 **불변식 위반 표시** 문구로 바꾼다(i18n `projectList.send*`)
    - 검증: 새 prj 를 pm-new 로 등록한 직후 `fbot-org.py lead --prj {번호}` 가 `route: inbox`
    - 결과(2026.10.29): ① 원본 `.claude/skills/pm/SKILL.md` G-C 절 개정 — 불변식 문구·충원 5단계(`staff-local --prj N` dry-run → `--apply` → `resolve` → `check-pm --registered` → `lead --prj N` route inbox)·`gate_org skip` 은 그대로 건너뜀·옛 «자동 채용 금지» 문구 제거, 번들 `fpm-pm` 은 원본 복사 + 매니페스트 재생성(`scripts/fpm-bundle-sync.sh` 는 원본이 미커밋이라 dirty 로 건너뜀) ② 확인 단계 `check-pm --registered` 추가 ③ hub `/fbot-prj-lead` 응답에 `vacant`·`fix` 추가 + 화면 `projectList.sendVacant`(en·ko, 불변식 위반 표시) — 공석 분기는 제거하지 않음
    - TDD(종결): 해당 항목 · local — red(셸 `scripts/test_pm_new_lead_staffing_issue664.sh` 7 FAIL · hub `test_prj_send_issue658.py` 7 FAIL) → green 13/13 · 29/29, playlist 120 `pm-new-lead-staffing`. 검증은 실 prj 신규 등록 없이 읽기 전용 CLI(`staff-local` dry-run·`check-pm --registered` rc 0·`lead --prj 1` inbox)로 대체, 실 prj `--apply` 미실행. `tdd-registry`·`bundle-edit-guard`·`i18n parity` green. 기존 실패: `deploy-chain-integrity` 의 `bundle-in-sync` 는 미커밋 dirty 건너뜀이 원인이었고 커밋 후 해소(`--check` rc 0)

## Issue658: hub 프로젝트 행 «요청 보내기» — prj 번호에서 그 팀장 봇 인박스로 (A1, 기존 /fbot-inbox-send 확장) (등록: 2026-10-21, 출처: prj6 청사진 blueprint/2.draft/fpm-do-hub-dispatch_prj1.md (사용자 확정 2026-10-21: A1)) ✅
* 목적: hub 에서 프로젝트를 골라 명령을 보내면 **그 prj 팀장 봇 인박스**로 적재되게 한다 — 기존 봇 카드 «요청 보내기»(prj3#Issue576)를 프로젝트 단위로 확장하고, 터미널로 돌아가 `fpm-do` 를 치는 단계를 없앤다
* depends: 없음 (prj3#Issue1159 와 병행 가능 — A1 은 기존 스폰 경로 위에서 동작. 단 tmux 없는 호출자의 스폰까지 완성되는 것은 prj3#Issue1159 뒤)
* 구현 명세:
    - prj → 팀장 해소는 **기존** `fbot-org.py lead --prj <N>`(응답 `lead`·`route`)을 서버가 호출한다. 해소 로직을 새로 만들지 않는다(판정 단일 지점)
    - 전송은 기존 `POST /fbot-inbox-send` 그대로 — 새 엔드포인트·원장 쓰기 경로 없음(얇은 래퍼 유지)
    - `route` 가 `inbox` 가 아니거나 팀장이 공석이면 **비활성 + 사유 표시**까지만. 공석 채용 요청의 자동 생성은 범위 밖(사용자 미결)
    - 사람 입력은 총괄·팀장 한정이라는 기존 규칙(fbot-arch 사람 지시 창구)을 넘지 않는다
    - 문서(같은 흐름에서 갱신): [fbot-hub-ui.md](~/.claude/_doc_arch/fbot-hub-ui.md) §⑦ — 위치는 prj3 저장소이므로 prj3#Issue1159 의 문서 갱신과 충돌 없게 절만 나눈다
    - 검증: 팀장 공석·`route≠inbox` 에서 전송 비활성 · 정상 prj 에서 인박스 1건 적재 · 총괄·팀장 외 카드의 기존 «요청은 팀장에게» 안내 불변

## Issue662: R1 러너가 «hub 기동 필요» 6행을 skip 으로만 기록해 result 가 영구 partial — 러너가 hub 를 기동·대기해 실행 (해결: 2026-10-25, commit: <commit>) ✅
* 목적: R1 증거가 «hub 기동 필요» 행 때문에 구조적으로 `partial` 이 되는 것을 없앤다 — 실측: v0.8.3 4차 재출고 R1 은 fail 0 인데도 6행 skip 으로 `partial`(prj1#Issue659 리포트)
* 구현 명세:
    - R1 러너가 격리 worktree 의 후보 hub 를 임시 포트로 기동·healthz 대기 → 이 행들을 그 hub 에 대해 실행 → 종료(포트·프로세스 정리, 성공·실패 모두)
    - 기동 실패는 skip 이 아니라 fail 로 기록(조용한 건너뜀 금지) · 수동 행(`hub-ui-signoff`)은 종전대로 `--manual`
    - 테스트: 6행 pass 가 증거에 기록되고 result 가 수동 행만 남을 때 `partial` 인지 확인, hub 기동 불가 환경에서 fail 로 떨어지는지 확인

## Issue484: prj1 MCP 서버 2종이 2026-07-28 무상태 스펙 미반영 — aoa-mq 는 `initialize` 를 세션 마커로 쓰고 있어 그대로 전환하면 깨진다 ✅ 완료 (<commit>, <commit>, prj3 <commit>)
* 목적: prj20 f-claude-plugins 의 6개 MCP 서버는 무상태 스펙을 반영했으나(<commit>), prj1 이 소유한 [aoa-memory](mcp/aoa-memory/server.py)·[aoa-mq](mcp/aoa-mq/server.py) 는 미반영 상태다. 표준을 맞추되, aoa-mq 는 `initialize` 에 기능이 얹혀 있어 단순 복사가 회귀를 만든다 — 그 지점을 함께 처리한다.
* 구현 명세:
  - 로직:
    1. 두 `server.py` 의 `main()` 디스패처 맨 앞에 `server/discover` 분기 추가 — `supportedVersions: ["2026-07-28"]` · `ttlMs` · `cacheScope: "private"` · `capabilities` 반환
    2. `tools/list` 결과에 `ttlMs`·`cacheScope` 추가
    3. `tools/call` 결과에 `resultType: "complete"` 추가
    4. `initialize` 분기는 **삭제하지 않는다** — 구 클라이언트 하위호환
    5. **aoa-mq 전용**: `if method in ("initialize", "tools/call")` 를 `("server/discover", "initialize", "tools/call")` 로 확장. 이 항목이 빠지면 위 회귀가 그대로 발생한다
  - 검증:
    - 신 클라이언트 경로 — `server/discover` → `tools/list` 만으로 도구 목록 수신(`initialize` 미발생)
    - 구 클라이언트 경로 — `initialize` → `notifications/initialized` → `tools/list` 정상 동작
    - aoa-mq 마커 — `server/discover` 단독 수신 후 세션 활성 마커 파일의 mtime 이 갱신되는지 실측
    - 두 서버의 기존 도구 호출 각 1건 이상이 `resultType` 추가 후에도 정상 응답하는지 확인
  - 참조: prj20 f-claude-plugins `<commit>` (동일 변경의 선행 사례, 서버당 +19줄)

## Issue477: `_doc_base` gitignore 판정이 public/private 을 구분하지 않는다 — 백업 0 을 만든다 ✅ 완료 (<commit>, prj3 <commit>)
* 목적: 규칙의 **근거는 유출 방지**인데 **판정은 origin 유무**다. private repo 는 유출 경로가 없는데도 ignore 되어, 원천자료가 **버전이력·원격백업 둘 다 없는** 상태로 남는다. 실피해 1건 실측
* 구현 명세:
  - **판정 축을 `origin 유무` → `origin 의 공개성`으로 좁힌다**: public/미확인 → ignore(현행 유지) · **private → 추적 허용**
  - ⚠️ **반론을 함께 검토할 것 — 채택 전 결정 필요**:
    - private → public 전환 시 이력에 원천자료가 남는다. 전환은 클릭 한 번이고 **되돌려도 이미 노출된 것은 회수 불가**다. 현행 보수적 판정은 이 시나리오를 막는다
    - private 도 collaborator·조직 멤버에게는 열려 있다 — *"유출 0"* 이 아니라 *"유출면이 좁다"* 가 정확하다
    - 따라서 **자동 판정보다 프로젝트별 명시 선언**(`.claude/` 에 `doc_base_tracking: allow|deny`)이 나을 수 있다. 판정을 코드가 추측하지 않고 사람이 적는다
  - 어느 안이든 **백업 부재 자체는 별도 문제**다 — 정책을 안 고치더라도 원천자료의 백업 경로(별도 private repo·외부 백업)는 있어야 한다. aoa-mq 컨펌 항목이 그 결정을 묻고 있다
  - 전 프로젝트 영향 조사 선행: `_doc_base/` 를 실사용하면서 origin 이 private 인 repo 가 몇 개인지 — prj9a 외에도 같은 상태가 있을 수 있다

## Issue481: prj3 tagcheck 게이트가 재현되지 않는다 — 설치 스크립트 부재 ✅ 완료 (<commit>, prj3 <commit>)
* 목적: Issue478_3 이 prj3 에 이식한 `pre-commit` tagcheck 은 **그 머신에만 있다**. `.git/hooks/` 는 git 추적 밖이라, 다른 머신에서 clone 하면 게이트가 통째로 사라지고 아무 신호도 없다
* depends: Issue478_3
* 구현 명세:
  - prj3 에 `sh/install-precommit-tagcheck.sh` 신설 — prj1 원본의 마커 공존·멱등·shebang 뒤 삽입 방식을 그대로 따른다(바퀴를 다시 만들지 않는다)
  - ⚠️ **타 repo 편집·커밋이라 사용자 승인 필수**([`~/.claude/rules/input-interpretation-rules.md`](.claude/rules/input-interpretation-rules.md)). prj3 세션에서 처리하는 편이 규칙상 자연스럽다
  - 종결 조건: prj3 에서 hook 을 지운 뒤 설치 스크립트로 복원 → `python3 sh/precommit-tagcheck.py` rc=0 재현

## Issue480: sanitize 가 문서 속 마커 *예시* 를 실제 redaction 마커로 센다 — forward 통째 중단 ✅ 완료 (<commit>)
* 목적: [`fpm-sanitize.sh`](scripts/fpm-sanitize.sh) 가 `grep -cF` 로 `<!-- fpm_private -->` 개수를 세는데, **그 마커를 설명하는 문서**의 백틱 인라인 코드까지 실제 마커로 센다. 불균형 판정 → fail-loud `exit 2` → `set -euo pipefail` 인 `do_forward` 가 그 자리에서 죽는다. **지금 미러 반출이 통째로 막혀 있다**
* 구현 명세:
  - 후보 ① 마커 카운터가 백틱 인라인 코드(`` `<!-- fpm_private -->` ``)를 제외 ② sanitize 를 exclude 적용 **뒤**로 이동 ③ 문서에서 마커 예시를 백틱이 아닌 다른 표기로
  - ⚠️ ②는 P3 가드(*"exclude 밖 파일에 private 블록"*)의 의미를 바꾼다 — 그 가드는 exclude 밖을 보는 것이 목적이라 순서를 옮기면 대상이 사라진다. ①이 가장 좁은 수정으로 보이나 **보안 게이트를 느슨하게 만드는 방향**이라 실측 후 확정
  - 종결 조건: `bash scripts/test_mirror_install.sh` 11건 전건 PASS (현재 10 PASS / 1 FAIL)

## Issue482: 게이트 판정이 공허하다 — `expect: nonempty` 는 절대 실패하지 않는다 ✅ 완료 (<commit>)
* 목적: `bundle-in-sync`·`i18n-parity` 는 `echo ok || echo DRIFT` 라 **양쪽 분기 모두** 비지 않은 값을 낸다. `nonempty` 판정에서 **원리적으로 상시 PASS** 다. 상시 통과는 진짜 실패를 묻는다
* 구현 명세:
  - 지목된 2건만 `contains:ok` 로. 나머지 `nonempty` 는 **환경 사실 보고**형(플랫폼명·date 구현·case sensitivity)이라 판정이 아니라 기록이 목적 — 유지한다. `windows.yml` 주석이 이미 *"FAIL 대상이 아니라 기록 대상"* 이라 적고 있다
  - ⚠️ **선행: 러너의 skip 인식**. `contains:ok` 로 좁히면 `skip(저작 머신 전용)` 출력이 FAIL 이 된다

## Issue483: `release-check.sh` 샌드박스가 실 저장소를 오염시킨다 ✅ 완료 (<commit>)
* 목적: 스테이지3 의 `uninstall.sh` 가 `HOME=$SBX` 로 돌아도 백업은 `${FPM_BACKUP_DIR:-<repo>/_doc_work/z_done}` 기본값을 타고 **실 저장소**로 나간다. 격리 HOME 인데 산출물은 밖에 쌓인다
* 구현 명세: `sb()` 에 `FPM_BACKUP_DIR="$SBX/backup"` 을 얹는다. uninstall 호출은 전부 `sb()` 경유라 지점이 하나다

## Issue478: release 라인 검수 게이트가 없다 — 안정화 브랜치가 그대로 미러로 나간다 ✅ 완료 (<commit>, <commit>, <commit>, prj3 <commit>)
* 목적: `release/{X.Y}` 라인을 실운용(0.8.0·0.8.1·0.8.3)하면서도 **검수가 언제 도는가**가 정의되지 않았다. 그 결과 ① 안정화 중인 코드가 매 커밋 공개 미러로 반출되고 ② 만들어 둔 통합 검증 게이트는 한 번도 돌지 않는다. 게이트를 **전이(커밋·반출·병합·출고) 4지점**에 배선한다
* 구현 명세:
  - **판정 한 줄**: *"게이트는 브랜치가 아니라 전이에 붙는다."* 브랜치가 늘어도 게이트 수는 늘지 않는다
  - **신설 자산은 `tdd/cases/release.yml` 하나** — `run-tdd.sh`·`release-check.sh`·브랜치 가드 셋은 이미 있다. 나머지는 전부 배선 문제다
  - 사용자 결정(2026-09-05): ① `release` 를 **정식 브랜치로 승격** ② G3 는 **enforce + 수동 사인오프 분리**
  - 서브 이슈 4건으로 분리. **478_1 이 최우선** — 유출이 진행 중이다

## Issue479: 무결성 매니페스트가 번들 변경을 따라가지 못한다 — 저작 머신 `check.sh` 상시 FAIL ✅ 완료 (<commit>, <commit>)
* 목적: `plugins/fpm-core/.fpm-integrity.json` 재생성이 `deploy`·`forward` 경로에만 배선돼 있어, **번들만 고치고 커밋하는 경로**가 매니페스트를 stale 로 남긴다. 그 결과 `sh/check.sh` 가 상시 FAIL 이고, **상시 FAIL 은 진짜 변조를 묻는다**
* depends: Issue478_2
* 구현 명세:
  - **선행 조건**: 번들 표류 먼저 해소해야 한다 — `bash scripts/fpm-bundle-sync.sh --check` 가 현재 `plugins/fpm-core/commands/fpm-hub.md` 1건 DRIFT(prj3 Issue529 in-flight). 표류 상태에서 매니페스트를 재생성하면 **표류를 그대로 봉인**한다. 순서는 `bundle-sync → gen-integrity-manifest → 커밋` 이다
  - 근본 원인 제거: 재생성 시점을 배포 경로에만 두지 말고 **번들이 바뀌는 지점**에 붙인다. 후보 ① `fpm-bundle-sync.sh` 말미에서 재생성 ② `pre-commit` 에 매니페스트 drift 검사 추가(prj1 은 이미 scar-manifest drift hook 보유 — 같은 계열)
  - ②는 G1 게이트 강화이자 **커밋 시점 차단**이라 재발 자체를 없앤다. ①만 하면 손으로 번들을 고치는 경로가 남는다. 실측 후 선택
  - ⚠️ 이 이슈를 닫기 전에는 `bash tdd/run-tdd.sh --only release` 가 FAIL 이므로 **출고(G4)가 막힌다**. 우회는 `FPM_SKIP_RELEASE_GATE=1` 이지만 그것은 무결성 결손을 안고 나가는 것이다

