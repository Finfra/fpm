---
title: What's New in fpm v0.8.5
description: User-facing summary of fpm v0.8.5 (includes v0.8.4) — Windows verified on real hardware, Orca integration, hub to-do inbox, in-page question modal, cdf groups, Python 3.14 baseline
date: 2026.12.13
---

> 🌐 **English** | [한국어](WHATS_NEW_ko.md)

# What's New in fpm v0.8.5

v0.8.4 shipped without its own notes, so this page covers **v0.8.4 and v0.8.5 together**. In short: user features were re-verified on a real Windows 10/11 machine, **Orca** can now host fpm, and the hub's **/mq inbox** and **question modal** were rebuilt around what you need to do next.

| #   | Highlight                                                              | Who it's for                |
| :-- | :--------------------------------------------------------------------- | :-------------------------- |
| 0   | [Requirement change — Python 3.14](#0-requirement-change--python-314)  | **Everyone (check before upgrading)** |
| 1   | [Windows 10/11 verified](#1-windows-1011-verified)                     | Windows users               |
| 2   | [Orca integration](#2-orca-integration)                                | People running Claude Code in Orca |
| 3   | [hub /mq — a to-do inbox](#3-hub-mq--a-to-do-inbox)                    | Anyone receiving decisions and notices |
| 4   | [hub question modal and dashboard](#4-hub-question-modal-and-dashboard) | hub dashboard users         |
| 5   | [cdf groups, help, and project tools](#5-cdf-groups-help-and-project-tools) | People juggling many projects |
| 6   | [Stronger release verification](#6-stronger-release-verification)      | Maintainers                 |

# 0. Requirement change — Python 3.14

* **The Python floor moved from 3.9 to 3.14.** 3.14 is the cross-OS baseline (Ubuntu 26.04 ships it as the OS `python3`).
    - macOS: Homebrew `python@3.14` — not `/usr/bin/python3` (Apple CLT 3.9), and not bare `brew install python` (3.15 since 2026-10)
    - Windows: python.org 3.14
* The installer resolves the interpreter as `FBOT_PYTHON` → `python3.14` → `py -3.14` → `python3` → `python` → `py -3` and **warns** when the result is older than 3.14 (`FBOT_PY_ENFORCE=1` stops instead).

# 1. Windows 10/11 verified

The v0.8.5 candidate was run again on a real Windows 10 22H2 machine (build 19045, Git Bash).

* **Core suite 78 pass · 0 fail**, every user-facing playlist row passes, and a clean install into an empty sandbox passes.
* Windows defects found along the way were fixed:
    - Carriage returns (`\r`) from Windows Python output leaking into paths and settings
    - bash lookup split across several places and sometimes picking the WSL stub — now one place
    - Path-separator differences breaking the board's repository path comparison
    - aoa-mq failing to find `jq` on Windows, and the board supervisor's queue save being refused while another process was reading it, losing state (now retried)
* The Windows install guide was rewritten for 0.8.5 — [INSTALL.md](INSTALL.md#windows-1011-git-bash), with a screenshot walkthrough in Korean at [INSTALL_win_ko.md](INSTALL_win_ko.md).
* **Scope:** the guarantee covers *using* fpm. Contributor and release tooling for *developing* fpm (bundle sync, release gates, version approval) is still macOS/Linux only.

# 2. Orca integration

When Orca hosts your Claude Code sessions, fpm adapts to it.

* **hub documents open inside Orca.** Documents produced in an Orca session open as a tab in that project's right-hand browser pane instead of an external browser.
* **Project branding is projected.** Colors, emoji and order from `Projects.md` show up in Orca's sidebar.
* **Worktree sessions are bound.** A session opened in an Orca worktree is grouped with its main project on the hub.
* **Open session.** The hub's "open session" goes to Orca for Orca chat sessions and falls back to the usual path if that fails.

# 3. hub /mq — a to-do inbox

The default `/mq` view changed from a queue listing to **to-do groups**.

* Groups: **decisions · notices · reminders · in progress · scheduled/waiting · stale · closed**. Decisions and notices open first.
* **Bulk actions** — checkboxes and select-all per group to acknowledge, postpone or cancel at once, plus a "stale" filter chip.
* **Decision buttons** — `[confirm]` items are decided with a button, and follow-up work starts only after the decision is recorded. A decision form can ask several decisions at once.

# 4. hub question modal and dashboard

* **In-page question modal.** When a session asks a question it appears as a modal over the hub dashboard, headed by the asking session's title, project and emoji, with an **open session** button.
* **📡 Subscriptions tab.** View and edit topic subscriptions on screen, with a subscription overlay on the Project Map.
* **"Send request" in Project List.** Send a request straight to a project's lead bot inbox from its row.
* **Meetings on fbot-map.** Meeting events are shown, with a meetings-only filter.
* Local links in md documents now open in that project's VS Code window (no stray new window), and mermaid charts no longer lose their colors in the light theme.

# 5. cdf groups, help, and project tools

* **Open by group name.** `cdf <group>` · `cdf @<group>` expand to the members listed in `data/groups.yml`. Every wrapper (`cdfv`, `cdfn`, `cdft`, …) accepts them too.
* **Help.** Every `cdf*` command accepts `-h`/`--help`.
* **`/issue-status`** — one table of open issues and requests across all registered projects (read-only).
* **Operational attribute ledger `Projects.csv`** — manage project kind, lifetime, remote, release and similar attributes with `sh/projects-attr` (`add`, `set`, `rm`, `mv`, `check`). On an install, `projects-attr init` builds the ledger from your own `Projects.md`.

# 6. Stronger release verification

* **Remote release gate.** `tdd/run-remote.sh --gate` sends the playlist rows touched since the last release tag to remote macOS, Linux and Windows machines.
* **Candidate bundle install mode.** Try a candidate commit on a consumer machine without publishing or pushing.
* **Run only what changed.** The playlist runner's `--changed` runs only the rows your working-tree changes touch.

# Upgrade

* **Install Python 3.14 first** ([0](#0-requirement-change--python-314)).
* Then `bash sh/update.sh` — it updates both the shell layer and the SCAR plugin. Restart Claude Code afterwards. Details: [INSTALL.md](INSTALL.md#update).

---

# Previous release — v0.8.3

## What's New in fpm v0.8.3

v0.8.3 makes fpm work **natively on Windows 10/11**, adds a **review screen for isolated dispatches**, rebuilds the **fbot-map** dashboard, and hardens the release pipeline so failures can no longer pass silently.

| #   | Highlight                                                                       | Who benefits                  |
| :-- | :------------------------------------------------------------------------------ | :---------------------------- |
| 1   | [Windows 10/11 native — no tmux needed](#1-windows-1011-native)                  | Windows users                 |
| 2   | [Diff review screen for isolated dispatches](#2-diff-review-screen-for-isolated-dispatches) | Anyone running fbot dispatches |
| 3   | [fbot-map v2 — Now · Flow · Org · Ledger](#3-fbot-map-v2)                        | Anyone watching the fbot org  |
| 4   | [Release reliability](#4-release-reliability)                                    | Maintainers and installers    |
| 5   | [Per-row TDD evidence](#5-per-row-tdd-evidence)                                  | Anyone running the TDD playlist |

## 1. Windows 10/11 native

Everything that used to depend on tmux — opening a worker window, sending keystrokes, reading the screen, closing it — now goes through one **built-in pty manager inside the hub**. The backend is chosen by what your machine has (tmux, POSIX pty, Windows ConPTY, or a non-interactive pipe), so the same commands work on macOS, Linux and Windows.

* **No tmux required on Windows.** `cdf` multi-project split, the board worker runner and fbot bodies run in ConPTY windows owned by the hub.
* **Survives hub restarts.** The pty host is a small local daemon (loopback only, token-protected), so a window opened before a hub restart is still there afterwards.
* **Installer pre-check.** `sh/fpm-precheck.sh` runs before install and stops with a one-line fix when something would break (Cygwin, CRLF line endings, no usable Python). It also warns on macOS when `bash` is older than 4 — the board needs bash 4+, so run `brew install bash`.
* **No symlink dependency, one temp-dir rule.** Consumer trees contain real files instead of symlinks, and the hub uses a single temp-directory path so Windows Python and Git Bash see the same files.

How to use it on Windows (Git Bash):

```bash
python -m pip install --user pywinpty     # ConPTY backend
export FPM_RUNNER=pty                      # prefer the built-in pty manager even if a tmux.exe is on PATH
cdf 11 12                                  # opens each project in its own pty window
```

Use the built-in viewer to look at a window: `ptyhost.sh list`, then `ptyhost.sh capture <window>`.

> Windows 10 (build 19045) was used for verification; WSL and Cygwin are not supported. See [INSTALL.md](INSTALL.md) for the full Windows setup.

## 2. Diff review screen for isolated dispatches

When an fbot dispatch runs in an **isolated git worktree**, you now review the result in one screen instead of hunting through branches:

* **Changed files and diff** side by side with the summary.
* **Test results** — pass/fail counts and per-row timing (see [5](#5-per-row-tdd-evidence)). A missing test report is shown as a gray "no result", never as a pass.
* **Approve / reject / re-dispatch** buttons. Whether approval is allowed is decided by the server, not recomputed in the page: stale or moved-HEAD results are blocked.
* **Who may approve:** work that touches `main`, `release/*`, tags, `deploy-*` paths or other human-only decisions requires a human; everything else can be approved by the team-lead bot.

Open it at `/fbot-map?ui=2&view=review&job=<id>`; without `job=` you get the list of pending reviews.

## 3. fbot-map v2

`/fbot-map?ui=2` is a rebuilt dashboard with four views and a bot drawer:

| View     | Shows                                                                       |
| :------- | :-------------------------------------------------------------------------- |
| **Now**  | What needs you first: decisions, questions, escalations, stuck work         |
| **Flow** | One dispatch's chain from origin to completion, in five phases              |
| **Org**  | Teams and the bots in them                                                  |
| **Ledger** | Searchable event history, paged by cursor                                 |

* Pick any bot to open a **drawer** with its identity, current work, reporting line, body and recent events.
* The page is roughly **10× lighter** (≤100 KB instead of a multi-megabyte ledger dump) and refreshes with ETag/304, so it stays quick on large organizations.
* If one section fails to load, the others still render and the failed one is marked **degraded** instead of blanking the page.
* The classic four-tab view is unchanged: open `/fbot-map` without `ui=2` to keep using it.

## 4. Release reliability

The 0.8.3 line removed several ways a release could look healthy while being broken:

* **Bundle drift gate.** The bundled copy of the shared tooling is checked against its source before commit and before deploy; direct edits to the bundle are blocked.
* **No more silent failures in deploy.** A failed branch or tag push now stops the deploy before anything is published and never prints "deploy complete". A failed consumer update keeps the existing install and says how to recover, rather than leaving the machine half-uninstalled. The remote log parser no longer downgrades real errors to warnings.
* **Resumable ship.** `scripts/fpm-ship.sh` runs the release as nine resumable steps; merge, release-clean, deploy and marketplace publish stay behind explicit human approval.
* **Single release-state check.** Whether a release line is open or closed is read from one place and only a human mark closes it; a tag alone does not.
* **Test registry check.** `scripts/tdd-registry-check.sh` fails when a test exists but is not in the playlist (or the reverse), and hub HTTP tests no longer default to your real hub port.
* **Green baseline: 129 passed, 0 failed, 0 skipped** across the full playlist.

## 5. Per-row TDD evidence

The playlist runner can now record, per test row:

* **Duration** in milliseconds.
* **Red-first evidence:** for a new row, whether its first run in this checkout failed (`observed`), passed straight away (`green_first`) or has no record (`none`). Nothing is ever promoted to `observed` without an actual first failing run.
* **A log path** for the row.

Opt in with `--rows-ext` (or `FPM_ROWS_EXT=1`) next to `--rows-out`. The default three-column output is unchanged, so existing consumers keep working. The diff review screen above uses this data for its test block.

## Verified on three operating systems

Full TDD playlist run remotely against the release candidate on a real machine for each OS, plus the install sandbox:

| OS                       | Pass | Fail | Skip | Install sandbox       |
| :----------------------- | ---: | ---: | ---: | :-------------------- |
| Linux test host          |   60 |    0 |    2 | 18 pass · 0 fail      |
| macOS test host          |   58 |    0 |    3 | 19 pass · 0 fail      |
| Windows 10 test host     |   64 |    0 |    5 | 20 pass · 0 fail      |

* Feature × OS matrix: **20 ✅ · 0 ❌ · 0 ◐ · 0 ❓ on each of macOS, Linux and Windows.**
* Skips are checks that do not apply to that machine, such as the author-only bundle check on consumer machines, zsh/systemd checks on Windows, and the board scenario on a macOS host without bash 4+.
* macOS iTerm2 split (`cdf` with several numbers) needs a real GUI, so it is confirmed by a manual run rather than a headless test.

## Known limits

* Board workers on Windows were verified with a synthetic worker; behavior with a live Claude Code TUI worker is not part of this verification.
* On macOS the board needs bash 4+ (`brew install bash`); the default `/bin/bash` 3.2 is not enough.
* Windows support covers Windows 10 and 11 with Git Bash and Claude Code installed natively; WSL and Cygwin are not supported.

## Upgrade

Install or update by following [INSTALL.md](INSTALL.md).
