---
title: fpm — 프로젝트 매니저
description: 번호 인덱스로 프로젝트 디렉토리·서버에 빠르게 접근하고, 작업을 HTML 허브로 시각화하는 셸+Claude Code 통합 시스템
date: 2026-06-06
---

> 🌐 [English](README.md) | **한국어**

# fpm

> ### 🎯 Claude Code 를 위한 멀티프로젝트 ADE(Agentic Development Environment)
>
> 이슈 의존·위임·결정을 프로젝트 경계 너머로 잇고, 에이전트 결과는 **브라우저 한 화면**에서 리뷰한다.
>
> 어느 세션의 어떤 응답인지 추적하고, 결과를 **텍스트·HTML 중 골라** 보며, 잦은 질문은 **폼으로 모아** 처리하는 **멀티세션 관제 시스템**.

번호 인덱스로 프로젝트 디렉토리(`cdf`)와 SSH 서버(`sshf`)에 빠르게 접근하는 zsh 함수군 + 작업을 HTML 로 렌더링하는 **hub** 서버 + Claude Code SCAR(Skills/Commands/Agents/Rules) 모음.

> 💡 fPm의 핵심 아이디어는 **ACP** 입니다 — 자세한 설명: [ACP란?](https://finfra.kr/jg/2026/07/06/acp/)

> Finfra Community License 1.0 — 개인·250인 이하 조직은 상업적 사용 포함 무료, 250인 초과 조직은 허락 요청 시 무료. [LICENSE](LICENSE) · [상표 정책](TRADEMARK.md)

> 🆕 **v0.8.5** — Windows 10/11 실측 보증, Orca 연동, hub 할 일 수신함, Python 3.14 기준: [새로운 기능](WHATS_NEW_ko.md)

## 빠른 시작

클론 없이 한 줄로 설치:

```bash
curl -fsSL https://raw.githubusercontent.com/Finfra/fpm/main/sh/bootstrap.sh | sh
source ~/.zshrc
```

이후 번호로 프로젝트 점프 + 셀프 업데이트:

```bash
cdf 11        # 프로젝트 11 로 cd
cdf 11-16     # 범위 → iTerm2 분할
fpm update    # 최신 pull + SCAR 플러그인 갱신
```

> 셸만(cdf/sshf) 쓰면 zsh 외 의존성 없음. SCAR/hub/dashboard 는 추가 도구 필요 — [요구 사항](#요구-사항) 참조.
> 비공개 미러 설치 시: `gh api -H "Accept: application/vnd.github.raw" repos/Finfra/fpm/contents/sh/bootstrap.sh | sh` (`gh` CLI 인증 필요).

## 데모

[![fpm 소개 영상 — 번호 인덱스 cdf 이동 + hub HTML 대시보드](https://finfra.kr/product/fpm/intro-video-poster-kr.jpg)](https://finfra.kr/mp4/fpm-intro-kr_v1.mp4)

▶ 이미지를 누르면 **소개 영상**이 재생된다.

🎬 **프로젝트 시연 영상** — fpm의 전체 동작을 담은 개요 영상:

https://github.com/user-attachments/assets/6b9be22c-3f56-4c9c-a920-a7c8635e10cb

> 위 플레이어가 보이지 않으면 여기서 직접 재생: [00-fpm-overview.mp4](https://finfra.kr/mp4/00-fpm-overview.mp4)

📊 [소개 슬라이드](https://finfra.github.io/m2slide/fPmIntro/) · [English slides](https://finfra.github.io/m2slide/fPmIntro_en/)

## 핵심 기능

* **cdf** — 프로젝트 번호로 즉시 `cd`, 복수 지정 시 iTerm2 분할. 범위(`11-16`)·명령 전달(`--- cmd`)·heredoc 지원
* **cdfn / cdfvn** — 번호 대신 **이름 부분일치**로 이동(`cdfn snippet`). 다수 매치 시 선택창
* **sshf** — `Servers.md` 의 id/name/alias 로 SSH 접속, 복수 지정 시 분할
* **hub** — 매 작업 응답을 HTML 문서로 렌더하여 브라우저에 표시. 멀티 프로젝트 대시보드(활성 세션 보드·문서 아카이브·실시간 활동 피드)·양방향 Q&A 폼 제공 (`services/hub/`)
* **SCAR** — 프로젝트 관리용 Claude Code 커맨드/스킬/에이전트/룰 ([SCAR 개념 정의 →](https://finfra.kr/jg/2026/04/20/scar_define/))

## 요구 사항

**지원 OS: macOS·Linux·Windows 10/11(Git Bash).** macOS 가 주 타깃이며, Linux 에서는 iTerm2 분할·Finder·클립보드 기능이 단일 `cd`/`ssh` 로 축소된다. Windows 는 사용 기능을 실제 기계에서 검증했다(v0.8.5) — 기여·출고 도구는 macOS·Linux 전용이다([INSTALL_ko.md](INSTALL_ko.md#windows-1011-git-bash) 참조). Windows 지원에 기여하려는 개발자는 연락([finfra.kr/nowage](https://finfra.kr/nowage))주시면 개발을 지원해 드린다(사용 지원이 아닌 개발·기여 지원).

설정은 YAML 이 아닌 평문 텍스트(`projects/<번호>`)·마크다운(`Projects.md`/`Servers.md`) 기반이라 별도 설정 파서가 필요 없다. 다만 구동에는 아래 런타임 도구가 기능별로 필요하다.

| 도구                            | 필요도            | 용도                                                          |
| :------------------------------ | :---------------- | :------------------------------------------------------------ |
| **zsh**                         | 필수              | cdf/sshf 셸 함수군                                            |
| **macOS**                       | 권장              | iTerm2 분할·Finder·클립보드 (Linux 는 단일 `cd`/`ssh` 만)     |
| **Claude Code CLI** (`claude`)  | SCAR 사용 시 필수 | fpm-core 플러그인(Skills/Commands/Agents/Rules) 설치·실행     |
| **Node.js** (npm)               | SCAR 사용 시 필수 | Claude Code CLI 설치·일부 MCP 서버(npx) 구동 기반             |
| **Python 3.14+**                | hub·MCP 사용 시 필수 | hub 대시보드 서버(port 9876)·MCP 서버 (`services/hub/`·`mcp/`) |
| **tmux**                        | dashboard·cdft 사용 시 필수 | tmux pm 세션 관리·dashboard 에이전트 runner (Windows 는 내장 pty 관리자로 대체) |
| iTerm2                          | 선택              | cdf 다중 패널 분할                                            |
| VS Code + `code` CLI            | 선택              | cdfv / cdfvn                                                  |
| Keyboard Maestro (유료)         | 선택              | 매크로 연동                                                   |

> 셸 함수(cdf/sshf)만 쓰면 **zsh 외 의존성 없음**. SCAR·hub·dashboard 는 각각 위 도구가 있어야 동작한다. `sh/install.sh` 는 `claude` CLI 부재 시 SCAR 설치만 건너뛰고 셸 설치는 정상 완료한다.

## 설치

**권장 — 원격 원라인 설치** (`~/.fpm` 에 클론, 멱등):

```bash
curl -fsSL https://raw.githubusercontent.com/Finfra/fpm/main/sh/bootstrap.sh | sh
source ~/.zshrc
```

**수동 — 클론 먼저:**

```bash
git clone https://github.com/Finfra/fpm.git ~/_git/fpm
cd ~/_git/fpm
bash sh/install.sh
source ~/.zshrc
```

설치 후 `fpm` 커맨드로 관리: `fpm update`(브랜치 최신) · `fpm upgrade`(최신 릴리즈 태그) · `fpm version` · `fpm uninstall`. 자세한 설정은 [INSTALL_ko.md](INSTALL_ko.md) 참조.

## 사용 예

```bash
cdf            # 전체 프로젝트 목록
cdf 11         # 11번 프로젝트로 이동
cdf 11 12 13   # 다중 → iTerm2 분할
cdf 11-16      # 범위 확장(11 12 13 14 15 16) → 분할
cdf 11 data    # 11번 하위 data/ 서브폴더로 이동
cdf 11 --- ls  # 이동 후 명령 실행(구분자는 대시 3개 ---)
cdf 11 12 <<EOF   # heredoc 으로 멀티라인 명령
git status
EOF

cdfn snippet   # 이름 부분일치로 이동(번호 모름 때). 한글명·경로도 매칭
cdfn 커먼      # 한글명 매칭 — 다수 매치 시 선택창
cdfvn snippet  # 이름 부분일치 → VS Code 로 열기

cdfc 2         # 경로를 클립보드에 복사
cdfv 0 1 2     # VS Code 로 열기 (복수)

sshf           # 서버 목록
sshf 3         # id=3 서버 접속
sshf 1 2 3     # 다중 서버 → iTerm2 분할
```

## hub 대시보드

`hub` 서버(port 9876)가 모든 프로젝트의 Claude Code 작업을 단일 웹 대시보드(`http://127.0.0.1:9876/hub`)로 통합한다. 탭 전환 없이 동시 진행 세션을 한 화면에서 관제한다.

![PM Hub 대시보드 — 활성 세션 보드, hub 문서 아카이브, 실시간 활동 피드](img/hub-dashboard.png)

![프로젝트 리스트 — Projects.md 시각화, per-project hub 토글·VSCode 열기](img/hub-projects.png)

| 기능              | 설명                                                                             |
| :---------------- | :------------------------------------------------------------------------------- |
| 활성 세션 보드    | 프로젝트별 색상 카드로 동시 세션·최근 프롬프트 표시, 좀비 킬러로 죽은 세션 정리  |
| hub 문서 아카이브 | 매 응답을 HTML 로 렌더·축적, 프로젝트 필터·최신 N개만 남기기로 부피 관리         |
| 실시간 활동 피드  | 이슈 종결·세션 종료 등 이벤트를 SSE 로 즉시 push (폴링 없음)                     |
| 프로젝트 리스트   | `Projects.md`(SSOT) 시각화 — 번호·도메인·경로, per-project hub 토글, VSCode 열기 |
| 양방향 Q&A 폼     | `AskUserQuestion` 을 HTML 폼으로 제시하고 응답 자동 회수                         |

내부: Python stdlib HTTP+SSE 단일 daemon, `127.0.0.1` 바인딩, token 인증. 상세: [services/hub/README.md](services/hub/README.md)

## 아키텍처

```mermaid
flowchart TB
    User([사용자 · Claude Code])
    subgraph Shell["셸 레이어 (zsh)"]
        cdf["cdf · cdfn · cdfv"]
        sshf["sshf"]
    end
    subgraph SSOT["설정 SSOT (평문)"]
        proj["Projects.md → projects/N"]
        srv["Servers.md"]
    end
    subgraph Claude["Claude Code"]
        scar["SCAR (fpm-core 플러그인)"]
        mcp["MCP 서버"]
    end
    Hub["hub 서버 :9876<br/>HTTP + SSE (Python stdlib)"]
    Browser([브라우저 대시보드])

    User --> cdf
    User --> sshf
    User --> scar
    cdf --> proj
    sshf --> srv
    scar --> Hub
    mcp --> Hub
    Hub --> Browser
```

* **셸 레이어** — 번호/이름을 `Projects.md`/`Servers.md` SSOT 경로로 해석. daemon·파서 불필요.
* **SCAR + MCP** — Claude Code 구동, 작업 응답을 **hub** 서버로 push.
* **hub** — 매 응답을 HTML 로 렌더 + 실시간 이벤트(SSE)를 브라우저 대시보드로 스트리밍.

## 구조

| 경로                                 | 설명                                                   |
| :----------------------------------- | :----------------------------------------------------- |
| `sh/`                                | cdf·sshf 셸 함수군 + `fpm.sh` 부트스트랩 (설치 페이로드) |
| `projects/`                          | 번호→경로 매핑 (개인 — gitignore, install 이 스캐폴드) |
| `Projects_org.md` / `Servers_org.md` | 운영 필수 파일 예제 (install 이 실파일 배치)           |
| `services/hub/`                      | hub HTTP+SSE 서버 (Python stdlib)                      |
| `.claude/`                           | Claude Code SCAR                                       |
| `mcp/`                               | MCP 서버 (hub/pm 기능 노출)                            |

## Keyboard Maestro 연동 (선택)

| 매크로                                  | 설명                                                 |
| :-------------------------------------- | :--------------------------------------------------- |
| `iterm - input num for broadcast input` | iTerm2 다중 패널 동시 입력 → cdf 로 각 디렉토리 이동 |
| `ff_cdf`                                | Finder/iTerm 이동, 그 외 경로 붙여넣기               |

매크로 파일은 이 저장소에 포함되어 있지 않다 — Keyboard Maestro 에서 `cdf` 를 부르는 *Execute Shell Script* 동작으로 직접 만든다.

## 더 읽기 (finfra.kr/jg 블로그)

fpm 의 설계 개념을 다룬 글 모음.

| 주제                            | 링크                                                             |
| :------------------------------ | :--------------------------------------------------------------- |
| SCAR — 공용 정의                | <https://finfra.kr/jg/2026/04/20/scar_define/>                   |
| Claude Code Harness 아키텍처    | <https://finfra.kr/jg/2026/04/21/harness_arch/>                  |
| nPTiR — 공용 정의               | <https://finfra.kr/jg/2026/04/20/nptir_define/>                  |
| Claude Code `..htm` (HTML 출력) | <https://finfra.kr/jg/2026/05/17/claude-code-html-output-htm-2/> |

## 함께 쓰는 도구

fpm 과 같이 만들어 같이 쓰는 도구입니다.

| | 도구 | 하는 일 | 설치 |
| :-- | :--- | :--- | :--- |
| <img src="img/fcapture-icon.png" alt="fCapture" width="40"> | [fCapture](https://finfra.kr/product/fCapture/kr/index.html) | macOS 스크린 캡처 CLI — 화면·윈도우·영역을 JSON 설정이나 CLI 옵션으로 캡처하고, 같은 동작을 Claude Code 에 MCP 로 노출합니다 | `brew install finfra/tap/fcapture` |

fCapture 는 MIT 오픈소스입니다.

## 라이선스

[Finfra Community License 1.0](LICENSE) — 개인과 250인 이하 조직은 상업적 사용·사내 업무 사용을 포함해 무료. 250인 초과 조직은 finfra@gmail.com 으로 허락을 요청하면 무료로 쓸 수 있다.

| 문서 | 내용 |
| :--- | :--- |
| [LICENSE](LICENSE) · [LICENSE_ko.md](LICENSE_ko.md) | Finfra Community License 1.0 원문(구속력) · 한글 참고 번역 |
| [NOTICE](NOTICE) | 재배포 시 보존해야 하는 고지 (LICENSE 제4조 (a)) |
| [TRADEMARK.md](TRADEMARK.md) | 이름 "fpm"·아이콘·"Powered by finfra.kr" 사용 범위 — 포크는 이름을 바꿔야 함. 아이콘·로고 등 브랜드 자산은 핀프라(Finfra Co., Ltd.) 저작물로 모든 권리 유보(LICENSE §4(c)) |
| [COMMERCIAL_ko.md](COMMERCIAL_ko.md) | 무료 대상·허락 요청 방법·유료 지원·컨설팅 안내 |

> **v0.8.2 이하** 는 PolyForm Noncommercial License 1.0.0, **v0.8.3** 은 Apache License 2.0 으로 배포되었고 그 사본은 배포 당시 라이선스를 유지합니다. **v0.8.4 이상** 은 Finfra Community License 1.0 입니다.
