---
name: INSTALL_ko
description: fpm 설치 가이드 — cdf/sshf 셸 함수, hub 서버, 갱신 경로, 선택 구성요소(fbot/MCP), 폐쇄망 설치
date: 2026.08.26
---

> 🌐 [English](INSTALL.md) | **한국어**
>
> 🧭 OS별 단계 안내: [macOS](INSTALL_mac_ko.md) · [Windows (Git Bash)](INSTALL_win_ko.md) — 이 문서는 공통 요구 사항·설치 후 설정·갱신·제거를 다룬다

# 지원 환경

| OS | 상태 | 셸 | 비고 |
| :--- | :--- | :--- | :--- |
| **macOS** | ✅ 정본 | zsh | 전 기능. iTerm2 분할·Finder·클립보드 포함 |
| **Linux** | ✅ 검증됨 | bash·zsh | `cdf`/`sshf` 는 단일 `cd`/`ssh` 로 축소. hub·SCAR·MCP 는 동일 |
| **Windows 10/11** | ✅ 검증됨 (사용 기능) | **Git Bash** | [아래 절](#windows-1011-git-bash) 참조. v0.8.5 를 Windows 10 22H2 에서 실측 — 기여·출고 도구는 macOS/Linux 전용 |

**설치 후 확인은 OS 공통이다:**

```bash
bash tdd/run-tdd.sh      # 이 머신에서 기능이 실제로 도는지 (core + 플랫폼 + deploy)
bash sh/check.sh         # 설치 상태
```

⚠️ 두 검사는 역할이 다르다 — `check.sh` 는 *설치됐는가*, `tdd` 는 *이 OS 에서 실제로 도는가* 를 본다.
2026-08-30 에 나온 이식 함정 셋(nvm PATH·BSD `date`·홈 절대경로)은 **`check.sh` 로는 하나도 안 잡혔다**.

# 요구 사항

## 필수 — 없으면 설치가 조용히 반쪽이 된다

| 항목 | 최소 | 왜 필수인가 |
| :--- | :--- | :--- |
| **Claude Code** | 설치 + 로그인 | `install.sh` 6~7단계가 `claude plugin` / `claude mcp` 로 SCAR·MCP 를 배선함. **없으면 설치는 "성공"인데 SCAR 전체가 빠짐** |
| **bash** | 4.x+ | 모든 스크립트의 실행 셸 (Windows 는 Git Bash) |
| **git** | 2.x+ | 전달 체계 전체가 git 위에 있음 |
| **python3** | 3.14+ | hub 서버·hook·빌더. 3.14 = 3-OS 기준(Ubuntu 26.04 의 OS `python3`). macOS 는 Homebrew `python@3.14` — `/usr/bin/python3`(Apple CLT 3.9)·bare `brew install python`(2026-10 부터 3.15) 아님. Windows 는 python.org 3.14 |
| **PyYAML** | any | `bash tdd/run-tdd.sh` 가 케이스 파일을 읽는 데 필요함. 없으면 케이스를 한 건도 파싱하지 못하며, 거짓 통과 대신 `rc=2` 로 중단됨 (jma 실측 2026-08-31 — Issue435). `pip3 install pyyaml` 또는 `FBOT_PYTHON` 으로 PyYAML 있는 인터프리터 지정 |
| **jq** | 1.6+ | aoa-mq 큐 원자적 갱신 — 없으면 리마인드 갱신이 조용히 실패함 |

⚠️ **Claude Code 를 nvm 으로 설치했다면** hook·cron 안에서 `which claude` 가 실패할 수 있음
(nvm 은 셸 init 에서 PATH 를 채움). `bash tdd/run-tdd.sh` 가 `claude-cli-available` 로 검사함.

## 선택 — 해당 기능만 영향

* zsh — bash 로도 동작 (`install.sh` 가 `$SHELL` 기준으로 rc 선택)
* iTerm2 — `cdf`/`sshf` 다중 패널 분할(macOS 전용); 없으면 일반 `cd`/`ssh`
* VS Code + `code` CLI — `cdfv`
* Node.js 18+ / `npx` — `/fpm-issue-map` 다이어그램 렌더. **이 커맨드만** 영향
* mermaid-cli(`mmdc`) 전역 설치 — 있으면 우선 사용, npx 다운로드 없이 즉시·오프라인 렌더. `npm i -g @mermaid-js/mermaid-cli`
* Keyboard Maestro (유료) — 매크로 연동

# 빠른 설치

```bash
git clone https://github.com/<you>/fpm.git ~/_git/fpm
cd ~/_git/fpm
bash sh/install.sh
source ~/.zshrc
```

`sh/install.sh` 가 수행하는 일:

1. `~/.zshrc` 에 `FPM_BASE` export + `sh/fpm.sh` 부트스트랩 source 라인 추가 (마커 가드 — 멱등)
2. `~/.info/__pmBasePath.txt` 생성 → `<repo>/projects`
3. `projects/` 스캐폴드 생성 (`0`=home, `1`=repo)
4. `Servers.md`/`Projects.md` 부재 시 `*_org.md` 예제 복사
    - 실파일이 **이미 있어도** 매니페스트가 요구하는 섹션(현재 `Projects.md` 의 `# Project Map`)이 없으면 `*_org.md` 에서 그 섹션만 이식합니다(사전 백업 후 append — 파일을 통째로 덮지 않습니다). 구버전 예제로 설치된 사본이 이후 템플릿 보강을 받지 못해 프로젝트 맵이 생성되지 않던 결함 대응
    - `Projects_map.htm` 이 없으면 맵 빌더를 1회 실행합니다(동명 `.md` 동반 생성). 이미 있으면 건드리지 않습니다
5. hub 서버·KM 안내 출력
6. `fpm-core` 플러그인(SCAR — hub/dashboard 등) 을 `f-claude-plugins` 마켓 경유로 설치 (기본 ON, `--no-scar` 로 생략)

# 폐쇄망(air-gapped) 설치

인터넷이 차단된 환경에서는 `sh/install.sh` 가 기본으로 사용하는 GitHub 마켓(`f-claude-plugins`)에 접근할 수 없습니다. 이 경우 인터넷이 가능한 머신에서 마켓 저장소를 미리 받아 폐쇄망 머신으로 옮긴 뒤, `--local` 파라메터로 로컬 사본을 마켓 소스로 지정합니다.

```bash
# 1) 인터넷 가능 머신에서 마켓 저장소 clone
git clone https://github.com/finfra/f-claude-plugins ~/_git/__all/f-claude-plugins

# 2) f-claude-plugins 디렉토리를 폐쇄망 머신으로 복사 (USB·내부망 등)

# 3) 폐쇄망 머신에서 로컬 사본을 마켓 소스로 지정해 설치
bash sh/install.sh --local /path/to/f-claude-plugins
```

* 경로를 생략하면(`bash sh/install.sh --local`) 관례 위치(`~/_git/__all/f-claude-plugins`, `<repo>/../f-claude-plugins`, `./f-claude-plugins`)를 자동 탐색합니다.
* 지정 경로에 `marketplace.json`(또는 `.claude-plugin/marketplace.json`)이 없으면 설치를 중단하고 안내를 출력합니다.
* `--local` 은 환경변수 `FPM_MKT_REF` 보다 우선합니다. SCAR 가 불필요하면 `--no-scar` 로 셸 부트스트랩만 설치할 수 있습니다.

# 설치 후 설정

## 1. 프로젝트 매핑 (cdf)

`Projects.md` 의 `setting Script` 블록을 자신의 경로로 편집 후 실행하거나, `projects/<번호>` 파일에 경로를 한 줄씩 기록:

```bash
echo "~/_git/myproj-web" > ~/_git/fpm/projects/11
```

```bash
cdf            # 전체 목록
cdf 11         # projects/11 경로로 cd
cdf 11 12 13   # 첫 번째 cd, 나머지 iTerm2 분할
cdff 11        # Finder
cdfc 11        # 클립보드 복사
cdfv 11 12     # VS Code
```

## 2. 서버 매핑 (sshf)

`Servers.md` 의 표를 편집하고, `~/.ssh/config` 의 `# favorite` 섹션에 Host alias 정의:

```sshconfig
# favorite
Host sg
    HostName host3.example.com
    Port 9922
    User youruser
```

```bash
sshf           # 서버 목록
sshf 3         # id=3 서버 접속
sshf gpu1      # Name 으로 접속
sshf 1 2 3     # 다중 → iTerm2 분할
```

## 3. hub 서버 (선택)

HTML 렌더 + 멀티 프로젝트 대시보드:

```bash
cd ~/_git/fpm && python3.14 services/hub/server.py
# → http://127.0.0.1:9876/hub
```

⚠️ 반드시 **저장소 루트에서 상대경로로** 띄운다 — `services/hub` 안에서 `python3 server.py` 로 띄우면 명령줄에 경로가 남지 않아 재기동·정리가 그 인스턴스를 찾지 못한다(Issue437). Claude Code 안에서는 `/hub start` 로 백그라운드 기동한다.

`/projects-map` 상단의 메모 박스는 브라우저에서 바로 수정(온라인 편집)할 수 있고, 프로젝트 루트의 `_note.md` 에 자동 저장됩니다 (gitignore 대상 — 커밋되지 않음). 처음 설치 직후에는 파일이 없어 안내 문구만 표시되고, 첫 입력 시 생성됩니다.

# Windows 10/11 (Git Bash)

> ✅ **v0.8.5 실측 완료 (2026-12-13 · Windows 10 22H2 빌드 19045 + Git Bash).**
> 핵심 스위트 78 통과 / 0 실패, 사용자 기능 재생목록 행 전부 통과, 빈 샌드박스에 새로 설치하는
> 검사도 통과했다. 캡처가 있는 단계별 안내: [INSTALL_win_ko.md](INSTALL_win_ko.md).
>
> **Windows 에서 아직 보증하지 않는 것:** 기여·출고 도구(번들 동기·출고 게이트·버전 승인). fpm 을
> *쓰는* 데는 필요 없고 *개발하는* 데만 쓰인다 — 그 작업은 macOS·Linux 에서 한다.

## 왜 WSL2 가 아니라 Git Bash 인가

**Claude Code 가 어디에 있느냐**가 기준이다. `sh/install.sh` 는 `claude` CLI 를 호출해 플러그인과
MCP 서버를 배선하므로, fpm 은 **Claude Code 와 같은 파일시스템**에 있어야 한다.

* Claude Code 를 **Windows 네이티브**로 쓴다 → **Git Bash** (기본 권장)
* Claude Code 를 **WSL 안**에 설치했다 → WSL 에 설치하고 **Linux 절차**를 따른다

WSL 에 fpm 을 깔면서 Claude Code 는 Windows 에 두면, 설치는 "성공" 하는데 hook·MCP 가
**다른 쪽 Claude 를 못 본다** — 아무 오류 없이 그냥 연결되지 않는다.

## 1) 사전 준비

| 항목 | 확인 | 비고 |
| :--- | :--- | :--- |
| Git for Windows (Git Bash) | `git --version` | `winget install Git.Git` |
| Python 3.14 | `python3.14 --version` | python.org 3.14. 맨 `python3` 는 MS Store 스텁일 수 있다 — 설치기가 건너뛴다 |
| jq | `jq --version` | 1.6 이상 — `winget install jqlang.jq` |
| Claude Code | `claude --version` | Windows 네이티브 설치·로그인 완료 |

```bash
# Git Bash 에서 — clone 전에
git config --global core.autocrlf input    # ⚠️ 필수 — CRLF 가 섞이면 모든 .sh 가 죽는다
```

`core.autocrlf=true`(Windows 기본)면 체크아웃 시 `.sh` 가 CRLF 가 되고,
`#!/usr/bin/env bash` 가 깨져 **`bad interpreter` 로 전부 실행 불가**가 된다. clone 뒤에 설정을
바꿨다면 폴더를 지우고 다시 clone 한다.

fpm 은 더 이상 심볼릭 링크를 쓰지 않으므로 **개발자 모드는 필요 없다**.

## 2) 설치

```bash
git clone https://github.com/finfra/fpm.git ~/_git/fpm && cd ~/_git/fpm
bash sh/install.sh
```

* `install.sh` 는 로그인 셸(`$SHELL`)을 보고 rc 를 고르므로 Git Bash 에서는 `~/.bashrc` 가 잡힌다.
* 사전 검사(`sh/fpm-precheck.sh`)가 먼저 돌아 Cygwin·CRLF 체크아웃·쓸 만한 Python 없음처럼 설치를
  망가뜨릴 조건이면 해결 명령 한 줄과 함께 멈춘다.
* 인터프리터는 `FBOT_PYTHON` → `python3.14` → `py -3.14` → `python3` → `python` → `py -3` 순으로
  찾고, MCP 서버는 Store 스텁이 아닌 그 실물 경로로 등록된다.

## 3) 확인

```bash
bash sh/check.sh             # 설치가 제대로 됐는가
bash tdd/run-tdd.sh          # 이 머신에서 실제로 도는가 (windows 케이스 포함)
claude mcp list              # aoa-mq·aoa-memory 가 연결됨으로 보여야 한다
```

FAIL 이 나오면 각 항목의 `why` 에 **무엇이 왜 깨지는지**가 적혀 있다. 케이스를 한 건도 돌리지
못하면 러너는 통과로 보고하지 않는다.

## 선택 — tmux 없이 터미널 창 쓰기

`cdf 11 12` 와 board 작업 창은 hub 내장 pty 관리자(ConPTY)로 뜬다:

```bash
python -m pip install --user pywinpty     # ConPTY 백엔드
export FPM_RUNNER=pty                      # 내장 pty 관리자 우선
```

## 알려진 제약

| 제약 | 영향 |
| :--- | :--- |
| hub 의 "열기" — **에디터 지정** | 브라우저·폴더 열기는 모든 OS 에서 동작. 단 *특정 에디터로 열기* 는 macOS 만 온전하다 — 타 OS 는 기본 연결 프로그램으로 열린다 |
| iTerm2 분할 | macOS 전용 — Windows 의 `cdf` 는 pty 창(위) 또는 단일 `cd` |
| 파일 권한·대소문자 | NTFS 제약 (tdd `exec-permission`·`case-sensitivity` 가 판정) |
| WSL·Cygwin | Windows 네이티브 Claude Code 의 호스트로는 지원하지 않음 |

# 갱신

이미 설치한 뒤 최신으로 올릴 때. fpm 은 머신에 **두 계층**으로 도착하며, 한쪽만 갱신하면 반쪽 상태가 됨(`cdf` 는 최신인데 hub·hook 은 구버전, 혹은 그 반대). `sh/update.sh` 가 둘을 한 번에 처리함:

```bash
cd ~/_git/fpm
bash sh/update.sh
```

| 계층 | 위치 | 출처 | `update.sh` 가 실행하는 것 |
| :--- | :--- | :--- | :--- |
| **셸** (`cdf`·`sshf`·hub) | `~/_git/fpm` (`$FPM_BASE`) | 본 저장소 | `git pull --ff-only` |
| **SCAR** (hooks·commands·agents·skills) | Claude Code 플러그인 디렉토리 | `f-claude-plugins` 마켓 | `claude plugin marketplace update` + `claude plugin update fpm-core@f-claude-plugins` |

```bash
bash sh/update.sh --shell-only   # git pull 만
bash sh/update.sh --scar-only    # 플러그인만
```

* SCAR 갱신 후 **Claude Code 재시작** 필요 — 플러그인은 기동 시 로드됨
* `claude` CLI 가 `PATH` 에 없으면 SCAR 쪽만 경고 후 건너뜀(셸 전용 사용자는 정상). 비대화 ssh 에서는 앞에 `export PATH="$HOME/.local/bin:$PATH"` 를 붙일 것
* `git pull --ff-only` 실패 = 히스토리 분기(버전 스킴 리셋 시 발생). `Projects.md`·`Servers.md` 백업 → 재클론 → `bash sh/install.sh --clean`
* `bash sh/install.sh` 재실행도 멱등이며 플러그인을 함께 갱신하므로 갱신 경로로 쓸 수 있음. `sh/update.sh` 는 그 중 갱신만 떼어낸 빠른 쪽

# 선택 구성요소 (fbot / MCP)

저장소에는 `sh/install.sh` 가 **자동 배선하지 않는** 자산도 함께 실림. 설정 전까지는 비활성이라, 건너뛰어도 기본 설치에는 영향 없음.

| 구성요소 | 실리는 위치 | 상태 |
| :--- | :--- | :--- |
| fpm MCP 서버 | `mcp/server.py` | 수동 등록 — [mcp/README.md](mcp/README.md) 참조 |
| `aoa-mq`·`aoa-memory` MCP 서버 | `mcp/aoa-mq/`, `mcp/aoa-memory/` | 수동 등록 (`claude mcp add`) |
| fbot hook + 역할 매뉴얼 | `plugins/fpm-core/hooks/fbot-*`, `plugins/fpm-core/data/fbot/` | 플러그인과 함께 설치되나 **자립적이지 않음** — 아래 참조 |

⚠️ **fbot hook 은 아직 이식성이 없음.** 데이터 저장소와 MCP 소스를 `~/_git/___common/…` 에서 해소하는데 이 경로는 어떤 fpm 설치도 만들지 않으며, `fbot-tick.sh` 는 인터프리터를 `FBOT_PYTHON`, 없으면 `PATH` 의 `python3` 에서 가져옴(Homebrew 경로를 고정하지 않음). 설치기는 `FBOT_PYTHON` → `python3.14` → `py -3.14` → `python3` → `python` → `py -3` 순으로 해석하고, 결과가 3.14 미만이면 **경고**함(`FBOT_PY_ENFORCE=1` 이면 경고 대신 정지). 활성화하려면 `AOA_MEMORY_DIR`·`AOA_MQ_DIR`·`FBOT_PYTHON` 을 실제 위치로 지정할 것. 지정하지 않으려면 fbot 을 켜지 말 것. 알려진 제약으로 추적 중.

# 제거 / 클린 재설치

`sh/uninstall.sh` 가 설치 흔적을 백업한 뒤 제거합니다 (멱등):

```bash
bash sh/uninstall.sh
```

제거 대상:

1. `~/.zshrc` / `~/.bashrc` 의 fpm 블록 (`# >>> fpm functions >>>` ~ `# <<<`)
2. `~/.info/__pmBasePath.txt`

백업 위치: `<repo>/_doc_work/z_done/fpm-uninstall-<날짜시각>/` (환경변수 `FPM_BACKUP_DIR` 로 변경 가능). `projects/`·`Projects.md`·`Servers.md` 등 사용자 데이터는 **보존**되며, 필요 시 백업 확인 후 직접 삭제하세요.

클린 재설치(백업·제거 후 재설치) 는 한 번에:

```bash
bash sh/install.sh --clean
```
