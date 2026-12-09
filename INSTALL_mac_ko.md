---
name: INSTALL_mac_ko
description: macOS 에 fpm 설치하기 — 준비물 확인 → 공개 저장소 clone → install.sh → cdf·check·플러그인·hub 확인 (jma 2026.11.07 실측)
date: 2026.11.07
---

> 🌐 공통 안내·설치 후 설정: [INSTALL_ko.md](INSTALL_ko.md) · Windows: [INSTALL_win_ko.md](INSTALL_win_ko.md) · 단계별 스크린샷: [_doc_base/howto/fpm-install-mac/README.md](_doc_base/howto/fpm-install-mac/README.md)

# 준비물

| 항목        | 확인 명령              | 기준                                                       |
| :---------- | :--------------------- | :--------------------------------------------------------- |
| git         | `git --version`        | 2.x — Apple Command Line Tools 판이면 된다                 |
| Python 3.14 | `python3.14 --version` | 3.14.x — `/usr/bin/python3`(CLT 3.9)는 쓰지 않는다         |
| jq          | `jq --version`         | 1.6 이상 — macOS 27 은 기본 탑재(`jq-1.7.1-apple`)         |
| Claude Code | `claude --version`     | 설치 + 로그인. 없으면 설치는 끝나도 플러그인·MCP 가 빠진다 |

Terminal 에서 한 줄로 확인한다 — 네 줄 모두 버전이 나오면 준비 끝:

```bash
git --version && python3.14 --version && jq --version && claude --version
```

![Terminal — git·python3.14·jq·claude 버전 네 줄](_doc_base/howto/fpm-install-mac/out/v1_2026.11.07/02_prereq_ok-annot_v1.png)

빠진 것이 있을 때만 설치한다:

```bash
xcode-select --install              # git 이 없을 때 (Command Line Tools)
brew install python@3.14 jq         # python3.14·jq 가 없을 때 (Homebrew)
curl -fsSL https://claude.ai/install.sh | bash   # Claude Code 가 없을 때 — 설치 뒤 claude 를 한 번 실행해 로그인
```

* `brew install python` 은 2026-10 부터 3.15 를 깐다 — 반드시 `python@3.14` 로 지정한다

# 설치

```bash
git clone https://github.com/Finfra/fpm.git ~/_git/fpm
cd ~/_git/fpm && bash sh/install.sh
exec zsh
```

마지막에 `fbot 데이터 루트 준비 완료` 가 나오면 `install.sh` 가 끝난 것이다:

![install.sh 출력 — 마켓·플러그인·MCP 배선과 fbot 데이터 루트 준비](_doc_base/howto/fpm-install-mac/out/v1_2026.11.07/04_installed-annot_v1.png)

`install.sh` 가 하는 일(jma 실측 약 20초):

1. `~/.zshrc`·`~/.bashrc` 끝에 `# >>> fpm functions >>>` 블록을 붙인다 — `FPM_BASE` 와 `sh/fpm.sh` 부트스트랩
2. `~/.info/__pmBasePath.txt` → `~/_git/fpm/projects`, `projects/0`(홈)·`projects/1`(fpm) 생성
3. Claude Code 마켓 `f-claude-plugins`(GitHub) 등록 → 플러그인 `fpm-core@f-claude-plugins` 설치(user scope)
4. MCP 서버 `aoa-mq`·`aoa-memory` 를 user scope 로 등록(`~/.local/bin/python3.14` 또는 찾은 3.14)
5. fbot 데이터 루트 `~/.claude/data/aoa` 와 `decision-authority.yml` 생성

* 플러그인·MCP 를 빼고 셸 함수만 원하면 `bash sh/install.sh --no-scar`
* `exec zsh` 는 새 설정을 읽은 셸로 바꾼다. `source ~/.zshrc` 도 되지만, 개인 설정 파일이 같은 alias 를 다시 정의하면 오류가 나므로 `exec zsh` 가 안전하다(jma 실측)

# 설치 확인

```bash
cdf                     # 0 → $HOME, 1 → ~/_git/fpm 이 보이면 동작
bash sh/check.sh        # 마지막 줄 «FAIL 0 · 핵심 설치 정상»
claude plugin list      # fpm-core@f-claude-plugins · Status: ✔ enabled
claude mcp list         # aoa-mq·aoa-memory · ✔ Connected
```

`exec zsh` 뒤 `cdf` — 0·1 두 줄이 보인다:

![cdf 첫 목록 — 0 → $HOME, 1 → ~/_git/fpm](_doc_base/howto/fpm-install-mac/out/v1_2026.11.07/05_cdf_list-annot_v1.png)

`check.sh` — `PASS 32 / WARN 1 / FAIL 0`:

![check.sh 결과 — FAIL 0 · 핵심 설치 정상](_doc_base/howto/fpm-install-mac/out/v1_2026.11.07/06_check_ok-annot_v1.png)

`claude plugin list` — `fpm-core@f-claude-plugins` · `✔ enabled`:

![claude plugin list — fpm-core 활성](_doc_base/howto/fpm-install-mac/out/v1_2026.11.07/07_plugin_ok-annot_v1.png)

* 첫 `cdf` 는 0·1 만 낸다 — 예제 `Projects.md` 의 항목(`11 ~/_git/myproj-web` 등)은 목록에 넣지 않는다. `Projects.md` 를 자기 프로젝트로 고치면 다음 `cdf` 때 반영된다(Issue740·742 에서 셸 무관하게 맞춤)
* `check.sh` 의 WARN 은 선택 기능이다(ex) zed CLI 미발견) — FAIL 0 이면 통과
* 이미 열려 있던 Claude Code 세션은 **재시작**해야 플러그인이 로드된다

# hub 대시보드

```bash
cd ~/_git/fpm && python3.14 services/hub/server.py
```

* 브라우저로 `http://127.0.0.1:9876/hub` 를 연다 — 서버는 이 Terminal 에서 돈다(창을 닫으면 멈춘다 · 끄기 `Ctrl+C`)
* 반드시 **저장소 루트에서 상대경로로** 띄운다 — `services/hub` 안에서 `python3 server.py` 로 띄우면 명령줄에 경로가 남지 않아 재기동·정리가 그 인스턴스를 찾지 못한다(Issue437). bare `python3` 는 Apple CLT 의 3.9 가 잡힐 수도 있다
* Claude Code 안에서는 `/hub start` 로 백그라운드 기동할 수 있다

![브라우저의 fpm Hub 대시보드](_doc_base/howto/fpm-install-mac/out/v1_2026.11.07/09_hub_page-annot_v1.png)

# 문제 해결

| 증상                                              | 원인·조치                                                                                      |
| :------------------------------------------------ | :--------------------------------------------------------------------------------------------- |
| `python3.14: command not found`                   | `brew install python@3.14` — Homebrew 가 PATH 에 있는지 `brew --prefix` 로 확인                |
| 설치는 끝났는데 `claude plugin list` 가 비어 있음 | 설치 때 `claude` 를 못 찾았다 → Claude Code 설치·로그인 뒤 `bash sh/install.sh` 재실행(멱등)   |
| `cdf: command not found`                          | 새 설정을 안 읽은 셸이다 → `exec zsh` 또는 Terminal 새 창                                      |
| `source ~/.zshrc` 에서 alias 오류                 | 개인 rc 의 alias 재정의 충돌 — `exec zsh` 로 대신한다                                          |
| hub 가 `Address already in use`                   | 9876 을 쓰는 프로세스 확인 `lsof -nP -iTCP:9876 -sTCP:LISTEN` — 이전 hub 면 그 창에서 `Ctrl+C` |

# 제거

```bash
cd ~/_git/fpm && bash sh/uninstall.sh          # rc 블록·__pmBasePath.txt·fpm-core 플러그인 (백업 후 제거)
claude mcp remove aoa-mq -s user && claude mcp remove aoa-memory -s user
claude plugin marketplace remove f-claude-plugins
```

* `projects/`·`Projects.md`·`Servers.md` 는 지우지 않는다 — 필요 없으면 `~/_git/fpm` 폴더를 직접 지운다
* 갱신은 `bash sh/update.sh`([INSTALL_ko.md «갱신»](INSTALL_ko.md))
