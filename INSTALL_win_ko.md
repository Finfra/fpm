---
name: INSTALL_win_ko
description: Windows 에 fpm 설치하기 (Git Bash) — 준비물(Git·Python 3.14·jq·Claude Code) → autocrlf → clone → install.sh → cdf·check·플러그인·hub 확인
date: 2026.11.08
---

> 🌐 공통 안내·설치 후 설정: [INSTALL_ko.md](INSTALL_ko.md) · macOS: [INSTALL_mac_ko.md](INSTALL_mac_ko.md) · 단계별 스크린샷: [_doc_base/howto/fpm-install-win/README.md](_doc_base/howto/fpm-install-win/README.md)
>
> 실측: jpc1 · Windows 10 22H2 · Git 2.55 · Python 3.14.6(uv) · jq 1.8.2 · Claude Code 2.1.318 — 공개 0.8.3 설치(2026-11-08). 0.8.5 실측 요약은 [INSTALL_ko.md](INSTALL_ko.md#windows-1011-git-bash)

# 어디에 까는가 — Git Bash

**Claude Code 가 있는 쪽**에 깐다. `install.sh` 가 `claude` CLI 로 플러그인·MCP 를 배선하기 때문이다.

* Claude Code 를 Windows 에 설치했다 → 이 문서(Git Bash)
* Claude Code 를 WSL 안에 설치했다 → WSL 에서 [INSTALL_ko.md](INSTALL_ko.md) 의 Linux 절차

# 준비물

| 항목            | 확인 명령(Git Bash)    | 기준                                                                   |
| :-------------- | :--------------------- | :--------------------------------------------------------------------- |
| Git for Windows | `git --version`        | Git Bash 포함. 이후 명령은 전부 **Git Bash** 창에서 친다               |
| Python 3.14     | `python3.14 --version` | 3.14.x — `python3` 만 있으면 MS Store 스텁일 수 있다(아래 «문제 해결») |
| jq              | `jq --version`         | 1.6 이상(`jq-1.8.2` 실측)                                              |
| Claude Code     | `claude --version`     | 설치 + 로그인. 없으면 설치는 끝나도 플러그인·MCP 가 빠진다             |

```bash
git --version && python3.14 --version && jq --version && claude --version
```

네 줄 모두 버전이 나오면 준비 끝:

![Git Bash — git·python3.14·jq·claude 버전 네 줄](_doc_base/howto/fpm-install-win/out/v1_2026.11.08/02_prereq_ok-annot_v1.png)

빠진 것이 있을 때만 설치한다(PowerShell):

```powershell
winget install Git.Git jqlang.jq                       # Git Bash·jq
irm https://astral.sh/uv/install.ps1 | iex             # uv — Python 설치 도구
uv python install 3.14 --default                       # ~/.local/bin 에 python3.14·python3·python 을 만든다 (명령은 검증 필요 — jpc1 은 이 배치)
irm https://claude.ai/install.ps1 | iex                # Claude Code — 설치 뒤 claude 를 한 번 실행해 로그인
```

* jpc1 은 uv 로 깐 3.14.6 이 `~/.local/bin` 에 있고, MCP 가 그 `python3.14` 로 등록돼 연결된다. python.org 설치본(3.14)도 된다
* 설치 뒤 Git Bash 를 새로 연다 — PATH 가 새 창에서만 잡힌다

# 설치

```bash
git config --global core.autocrlf input     # ⚠️ clone 전에 — CRLF 가 섞이면 모든 .sh 가 bad interpreter 로 죽는다
git clone https://github.com/Finfra/fpm.git ~/_git/fpm
cd ~/_git/fpm && bash sh/install.sh
source ~/.bashrc
```

마지막에 `fbot 데이터 루트 준비 완료` 가 나오면 `install.sh` 가 끝난 것이다:

![install.sh 출력 — 마켓·플러그인·MCP 배선과 fbot 데이터 루트 준비](_doc_base/howto/fpm-install-win/out/v1_2026.11.08/04_installed-annot_v1.png)

* clone 은 약 6초(51.86 MiB), `install.sh` 는 약 25초 걸렸다(jpc1)
* `install.sh` 는 로그인 셸(`$SHELL`)을 보고 rc 를 고른다 — Git Bash 에서는 `~/.bashrc` 에 `# >>> fpm functions >>>` 블록이 붙고, `source ~/.bashrc` 로 지금 창에 읽어 들인다(새 Git Bash 창은 저절로 읽는다)
* 나머지(`__pmBasePath.txt`·마켓 `f-claude-plugins`·플러그인 `fpm-core`·MCP `aoa-mq`·`aoa-memory`·fbot 데이터 루트)는 macOS 와 같다 — [INSTALL_mac_ko.md «설치»](INSTALL_mac_ko.md)
* `core.autocrlf` 를 clone 뒤에 바꿨으면 이미 받은 파일은 그대로다 → 폴더를 지우고 다시 clone 한다

# 설치 확인

```bash
cdf                          # 0 → ~, 1 → ~/_git/fpm 이 보이면 동작
bash sh/check.sh             # 마지막 줄 «FAIL 0 · 핵심 설치 정상» (jpc1 PASS 30 / WARN 2)
claude plugin list           # fpm-core@f-claude-plugins · Status: ✔ enabled
claude mcp list | grep aoa   # aoa-mq·aoa-memory · ✔ Connected
```

`cdf` — 0·1 이 보인다(공개 0.8.3 의 Git Bash 는 예제 항목도 함께 찍힌다):

![cdf 첫 목록 — 0·1 과 예제 Projects.md 항목](_doc_base/howto/fpm-install-win/out/v1_2026.11.08/05_cdf_list-annot_v1.png)

`check.sh` — `PASS 30 / WARN 2 / FAIL 0`:

![check.sh 결과 — FAIL 0 · 핵심 설치 정상](_doc_base/howto/fpm-install-win/out/v1_2026.11.08/06_check_ok-annot_v1.png)

플러그인 `✔ enabled` · MCP 두 개 `✔ Connected`:

![claude plugin list·claude mcp list — fpm-core 활성, aoa-mq·aoa-memory 연결](_doc_base/howto/fpm-install-win/out/v1_2026.11.08/08_mcp_ok-annot_v1.png)

* 첫 `cdf` 는 0·1 만 낸다. 위 스크린샷은 공개 0.8.3 의 Git Bash 라 예제 `Projects.md` 의 항목(`11 ~/_git/myproj-web`·`2 ~/Documents/notes` …)이 함께 찍혀 있는데, 이후 판(Issue742)부터는 예제를 목록에 넣지 않는다. `Projects.md` 를 자기 프로젝트로 고치면 다음 `cdf` 때 반영된다
* `check.sh` 의 WARN 은 선택 기능이다(ex) VSCode·zed CLI 미발견)
* `claude mcp list` 를 그대로 치면 계정에 연결된 claude.ai 커넥터도 함께 나온다 — `grep aoa` 로 fpm 것만 본다

* 이 머신에서 기능이 실제로 도는지는 `bash tdd/run-tdd.sh` 로 본다(windows 케이스 포함). ⚠️ `PASS 0 / FAIL 0` 은 통과가 아니라 **미실행**이다 — python 을 못 찾은 것(Issue435)
* 이미 열려 있던 Claude Code 세션은 재시작해야 플러그인이 로드된다

# hub 대시보드

```bash
cd ~/_git/fpm && python3.14 services/hub/server.py
```

* 브라우저로 `http://127.0.0.1:9876/hub` 를 연다 — 서버는 이 Git Bash 창에서 돈다(끄기 `Ctrl+C`)
* 반드시 저장소 루트에서 상대경로로 띄운다 — `services/hub` 안에서 띄우면 재기동·정리가 그 인스턴스를 찾지 못한다(Issue437, Windows 에서 실제로 그렇게 떠 있었다)

![브라우저의 fpm Hub 대시보드](_doc_base/howto/fpm-install-win/out/v1_2026.11.08/10_hub_page-annot_v1.png)

# Windows 고유 제약

| 제약                   | 영향                                                                                         |
| :--------------------- | :------------------------------------------------------------------------------------------- |
| 심볼릭 링크            | 개발자 모드·관리자 권한이 없으면 `ln -s` 가 사본을 만든다 — 설치는 성공한 것처럼 보인다      |
| `cdf`·`sshf` 다중 분할 | iTerm2 전용 — Windows 는 단일 `cd`·`ssh`                                                     |
| hub «에디터로 열기»    | 브라우저·폴더 열기는 되고, 특정 에디터 지정은 기본 연결 프로그램으로 열린다                  |
| `pkill`·`pgrep` 없음   | Git Bash 에 procps 가 없다 — hub 재기동은 `powershell`·`taskkill` 폴백을 탄다(Issue437 해소) |

# 문제 해결

| 증상                                          | 원인·조치                                                                                                                                               |
| :-------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `bad interpreter: /usr/bin/env: bash^M`       | CRLF 로 받았다 → `git config --global core.autocrlf input` 뒤 다시 clone                                                                                |
| `python3` 가 아무것도 안 하거나 Store 가 열림 | `…\WindowsApps\python3.exe` 는 MS Store 스텁이다 → 3.14 를 설치하고 `python3.14` 로 부른다. 스텁을 끄려면 설정 > 앱 > 앱 실행 별칭에서 python 항목 끄기 |
| `claude mcp list` 에 aoa-mq 가 실패           | 등록된 python 경로 확인 — 스텁 경로로 등록됐으면 3.14 설치 뒤 `bash sh/install.sh` 재실행(Issue436)                                                     |
| `claude: command not found`(Git Bash)         | npm·native 설치 경로가 PATH 에 없다 → Git Bash 새 창, 그래도 없으면 `export PATH="$HOME/.local/bin:$PATH"` 를 `~/.bashrc` 에                            |

# 제거

```bash
cd ~/_git/fpm && bash sh/uninstall.sh          # rc 블록·__pmBasePath.txt·fpm-core 플러그인 (백업 후 제거)
claude mcp remove aoa-mq -s user && claude mcp remove aoa-memory -s user
claude plugin marketplace remove f-claude-plugins
```
