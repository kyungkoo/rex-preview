---
title: One-Liner Install, Update, and Uninstall Lifecycle - Plan
type: feat
date: 2026-12-10
topic: oneliner-lifecycle
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# One-Liner Install, Update, and Uninstall Lifecycle - Plan

## Goal Capsule

- **Objective:** 사용자가 저장소를 클론하거나 보관하지 않고도 `rex-preview`를 설치하고, 버전을 확인하며, 안전하게 업데이트하고, 완전히 삭제할 수 있게 한다. 동시에 기존 Rex 설정을 보호하고 향후 Linux 및 Windows 지원을 위한 크로스 플랫폼 기반을 마련한다.
- **Means:** `install.sh`를 얇은 POSIX `sh` 부트스트래퍼로 축소하고, 설치·업데이트·삭제 로직을 `rex-preview` Python CLI 내부로 통합해 GitHub Release 태그·SHA-256 검증·`main` 폴백 기반으로 운영한다 (KTD1, KTD2, KTD3).
- **Product Authority:** 아래 `## Product Contract`가 사용자 동작, 릴리스 채널 규칙, 안전장치, 범위 경계의 기준이다. 구현 세부 설계는 `## Planning Contract`와 `## Implementation Units`가 맡는다.
- **Execution Profile:** 단일 PR, macOS 기준 검증, 외부 런타임 의존성 추가 없음 (POSIX `sh`, `curl`, Python 3 표준 라이브러리).
- **Stop Conditions:** `rex config check`의 `REX_CONFIG` 환경변수 동작이나 Rex Lua 런타임의 `os.getenv` 지원 여부가 가정과 다르게 확인되면 구현을 멈추고 계획을 조정한다.
- **Open Blockers:** 없음.

---

## Product Contract

Product Contract preservation: Product Contract unchanged (사용자 요청에 따라 의미를 그대로 보존해 한국어로 정리함).

### Summary

클론에 의존하던 기존 `install.sh` 흐름을 얇은 POSIX `sh` 원라이너 부트스트래퍼와 `rex-preview` CLI 내장 생애주기 명령(`install`, `update`, `uninstall`, `--version`)으로 대체한다. 배포와 업데이트는 GitHub Release 태그와 SHA-256 체크섬 검증을 기본으로 하되 발행된 릴리스가 아직 없으면 안내와 함께 `main`으로 폴백하며, Rex 설정 변경 시 `rex config check` 검증과 실패 시 자동 롤백을 수행하고, 태그 푸시 시 릴리스 에셋과 체크섬을 자동 발행하는 워크플로우를 추가한다.

### Problem Frame

현재 `rex-preview`를 설치하려면 저장소를 직접 클론해 `./install.sh`를 실행해야 한다. `rex-preview update`는 `mermaid.js`만 갱신하므로 본체나 Lua 연동을 업데이트하려면 클론 폴더로 돌아가 `git pull && ./install.sh`를 다시 돌려야 하고, 삭제할 때도 클론 폴더가 남아 있어야 `./install.sh --uninstall`을 실행할 수 있다. 또한 `install.sh`가 bash, `/usr/bin/awk`, `grep`, 설치 시점의 `@APP@`/`@NAME@` 문자열 치환에 의존하고 있어 업데이트가 쉘 재실행에 묶여 있으며 향후 Linux·Windows 확장에 불필요한 마찰을 만든다.

### Key Decisions

- **Homebrew Tap이나 Rex 플러그인 매니저 대신 원라이너 생애주기 우선 도입** (session-settled: user-directed — chosen over Homebrew Tap / Rex plugin manager: cross-platform consistency for future Linux and Windows support). 별도 패키지 매니저 없이 OS 전반에 일관된 배포 경험을 유지한다. Governs R1, R2, R8, R9.
- **생애주기 로직은 Python CLI가 전담하고 쉘 스크립트는 얇은 POSIX 부트스트래퍼로 유지** (session-settled: user-approved — chosen over keeping lifecycle logic in shell scripts: avoids duplicating POSIX/PowerShell logic when Windows support is added). 이번 범위는 macOS 검증과 크로스 플랫폼 대비 구조까지로 두고 Windows `install.ps1`은 추후 분리한다. Governs R1, R2, R8, R11.
- **GitHub Release 태그를 기본 채널로 하되 릴리스 부재 시 `main` 폴백 허용** (session-settled: user-directed — chosen over release-only hard failure and `main`-only tracking: stable verified releases by default while keeping pre-release testing unblocked). 개발 테스트용 로컬/ref 명시 지정도 함께 제공한다. Governs R3, R4, R5, R6, R13.
- **`rex-preview update` 하나로 본체·Lua·`mermaid.js` 통합 업데이트** (session-settled: user-approved — chosen over separate `self-update` and `update` commands: one command updates everything users expect). 필요 시 `--mermaid-only`로 다이어그램 라이브러리만 갱신한다. Governs R4, R5, R6.
- **자동 릴리스, 체크섬 검증, 설정 롤백, 원라이너 삭제, `--version`을 1차 범위에 모두 포함** (session-settled: user-approved — chosen over deferring safeguards to later iterations: all five are required for a trustworthy public one-liner lifecycle). Governs R4, R7, R9, R10, R13.

### Requirements

**Bootstrap and Installation**

- R1. 공개 원라이너(`curl -fsSL <url>/install.sh | sh`)를 실행하면 로컬 Git 클론 없이 POSIX `sh`와 Python 3만으로 `rex-preview`, Rex Lua 연동, `mermaid.js`가 설치된다.
- R2. `rex-preview` CLI는 파일 배치, 실행 링크 생성, Rex 설정 등록, 구버전 정리, 초기 `mermaid.js` 준비를 담당하는 `install` 명령을 제공하며, 로컬 클론에서 `./install.sh`를 실행하면 기존처럼 로컬 체크아웃 파일로 설치된다.
- R3. 원라이너 설치와 CLI 업데이트 모두 개발 테스트를 위해 로컬 소스 경로나 특정 Git ref를 명시적으로 지정하는 오버라이드를 지원한다.

**Update and Versioning**

- R4. `rex-preview update`는 최신 GitHub Release 태그를 조회하고 SHA-256 체크섬을 검증한 뒤 설치된 `rex-preview`와 `rex-preview.lua`를 원자적으로 교체하며, 실행 중인 `_worker` 데몬을 종료하고 Rex 설정을 리로드한 뒤 `mermaid.js`를 최신화한다.
- R5. 아직 발행된 GitHub Release가 없을 때만 설치와 `rex-preview update`가 `main` 브랜치로 폴백하며, `main`에서 내려받았다는 안내를 출력하고 릴리스 체크섬 대신 기본 다운로드 유효성 검사를 수행한다.
- R6. `rex-preview update --mermaid-only`는 `rex-preview`와 `rex-preview.lua`를 건드리지 않고 `mermaid.js`만 업데이트한다.
- R7. `rex-preview --version`은 기존 `DATA_DIR/VERSION`의 `mermaid.js` 버전 정보와 충돌하지 않고 현재 설치된 `rex-preview` 버전(릴리스 태그, `main`/ref, 또는 `local`)을 출력한다.

**Uninstallation**

- R8. `rex-preview uninstall`은 원본 클론 없이도 실행 중인 `_worker` 데몬을 종료하고 `init.lua`에서 `require("rex-preview")` 및 구버전 블록을 제거하며, `rex-preview.lua` 삭제, Rex 설정 리로드, 실행 링크·데이터 폴더·임시 렌더링 캐시 삭제까지 완료한다.
- R9. `rex-preview`가 `PATH`에 없거나 손상된 경우에도 원라이너(`curl -fsSL <url>/install.sh | sh -s -- --uninstall`)와 로컬 `./install.sh --uninstall`로 삭제할 수 있다.

**Rex Configuration Safety and Compatibility**

- R10. `init.lua`를 수정한 뒤 Rex를 리로드하기 전에 `rex`가 있으면 `rex config check`로 검증하고, 검증 실패 시 이전 `init.lua`, `rex-preview.lua`, 그리고 함께 교체된 실행 파일·버전 정보를 자동 복구한다.
- R11. `rex-preview.lua`는 설치 시점의 `@APP@`/`@NAME@` 문자열 치환 없이 로컬 `rex-preview` 실행 파일을 찾으며, 기존 원격 Rex 서버(`ctx.server`) 실행 동작을 그대로 유지한다.
- R12. 구버전 정리 로직은 기존 mermaid `mmd` 스크립트와 주석 마커 블록만 제거하고 무관한 `mmd` 바이너리는 보존해 기존 `tests/test_install.sh` 보장을 유지한다.

**Release Automation**

- R13. 버전 태그를 푸시하면 GitHub Actions 워크플로우가 `rex-preview`, `rex-preview.lua`, SHA-256 `checksums.txt`를 포함한 GitHub Release를 자동으로 발행한다.

### Key Flows

- F1. 신규 원라이너 설치
  - **Trigger:** 사용자가 Python 3가 있는 macOS에서 `curl ... | sh` 원라이너를 실행한다.
  - **Steps:** `install.sh`가 Python 3와 `curl`을 확인하고 릴리스(또는 미릴리스 시 `main` 폴백)에서 `rex-preview`와 `rex-preview.lua`를 임시 폴더로 내려받아 검증한 뒤 `python3 <tmp>/rex-preview install`을 호출한다. CLI가 파일 배치, 링크 생성, `init.lua` 등록, `rex config check`, 리로드, `mermaid.js` 준비를 마치고 필요 시 `PATH` 안내를 출력한다.
  - **Covered by:** R1, R2, R5, R10, R11, R12
- F2. 통합 업데이트
  - **Trigger:** 사용자가 임의의 쉘에서 `rex-preview update`를 실행한다.
  - **Steps:** CLI가 최신 릴리스(또는 미릴리스 시 `main` 폴백, 혹은 명시적 `--ref`/`--source`)를 확인하고 아티팩트를 내려받아 검증한 뒤 `_worker`를 중단하고 파일을 원자적으로 교체한다. `rex config check` 실패 시 전체 롤백하고, 통과 시 리로드 후 `mermaid.js`를 최신화한다.
  - **Covered by:** R3, R4, R5, R6, R7, R10
- F3. 클론 없는 삭제
  - **Trigger:** 사용자가 `rex-preview uninstall`(또는 `--uninstall` 원라이너)을 실행한다.
  - **Steps:** `_worker`를 종료하고 `init.lua`에서 구버전 블록과 `require("rex-preview")`를 제거하며 `rex-preview.lua`를 삭제하고 Rex를 리로드한 뒤 실행 링크, 데이터 폴더, `$TMPDIR/rex-preview` 캐시를 모두 제거한다.
  - **Covered by:** R8, R9, R12

### Acceptance Examples

- AE1. **Covers R1, R4, R7.**
  - **Given** `rex-preview`, `rex-preview.lua`, `checksums.txt`가 포함된 GitHub Release `v0.1.0`이 발행되어 있을 때,
  - **When** 원라이너 설치 후 `rex-preview --version`을 실행하면,
  - **Then** 체크섬 검증을 통과해 설치·리로드가 완료되고 `--version`은 `v0.1.0`을 출력하며 `mermaid.js` 버전 추적(`DATA_DIR/VERSION`)은 영향받지 않는다.
- AE2. **Covers R5.**
  - **Given** 발행된 GitHub Release가 아직 하나도 없을 때,
  - **When** 원라이너 설치 또는 `rex-preview update`를 실행하면,
  - **Then** 릴리스가 없어 `main`으로 폴백한다는 안내를 출력하고 기본 다운로드 유효성 검사를 통과한 뒤 설치/업데이트를 완료한다.
- AE3. **Covers R4.**
  - **Given** 릴리스에서 내려받은 파일의 해시가 `checksums.txt`와 일치하지 않을 때,
  - **When** `rex-preview update`를 실행하면,
  - **Then** 체크섬 불일치 오류로 즉시 중단되며 기존에 설치된 `rex-preview`, `rex-preview.lua`, `init.lua`는 전혀 수정되지 않는다.
- AE4. **Covers R10.**
  - **Given** 설치 또는 업데이트 직후 `rex config check`가 실패하는 상태일 때,
  - **When** `rex-preview install` 또는 `rex-preview update`가 검증을 수행하면,
  - **Then** 이전 `init.lua`, `rex-preview.lua`, 실행 파일, 버전 정보가 모두 원복되고 명령은 0이 아닌 종료 코드와 검증 오류를 반환한다.
- AE5. **Covers R3, R6.**
  - **Given** `rex-preview`가 설치되어 있을 때,
  - **When** `rex-preview update --mermaid-only`를 실행하면 `mermaid.min.js`와 버전 파일만 갱신되고, `rex-preview update --ref main`(또는 로컬 클론의 `./install.sh`)을 실행하면 해당 명시적 소스로 업데이트된다.
- AE6. **Covers R8, R9, R12.**
  - **Given** 원라이너로 설치된 환경(로컬 클론 없음)에 무관한 `~/.local/bin/mmd`와 `$TMPDIR/rex-preview` 캐시가 함께 있을 때,
  - **When** `rex-preview uninstall`(또는 `--uninstall` 원라이너)을 실행하면,
  - **Then** `rex-preview`, `rex-preview.lua`, `require("rex-preview")`, 데이터 폴더, `$TMPDIR/rex-preview`가 모두 제거되고 무관한 `mmd` 바이너리는 그대로 남는다.

### Scope Boundaries

- **Deferred to Follow-Up Work:** Windows PowerShell 부트스트래퍼(`install.ps1`), Windows `.cmd` shim 및 경로 처리, Linux/Windows 렌더링 및 터미널 제어(`WebKit`/`sips`/`termios` 대체).
- **Deferred to Follow-Up Work:** Homebrew Tap / Formula 패키징 및 Rex 커뮤니티 플러그인 매니저(`Amber`, `lazy.rex`) 전용 지원.
- **Explicit Non-Goals:** 일반 실행 중 백그라운드 자동 업데이트 확인 또는 업데이트 알림 출력. (이유: 실행 지연과 네트워크 부수효과를 없애고 사용자가 명시적으로 `update`를 실행할 때만 변경하기 위함.)
- **Considered and Not Built:** `rex config reload` 실패 시 자동 롤백. (이유: Rex 서버가 꺼져 있는 정상 상태에서도 리로드가 실패할 수 있어 롤백하면 오프라인 설치가 불가능해짐; `rex config check`가 설정 문법 안전성을 이미 보장함.)

---

## Planning Contract

### Key Technical Decisions

- KTD1. **GitHub Releases 리다이렉트 기반 최신 태그 탐색 (`github.com/.../releases/latest`)** — 미인증 `api.github.com`의 시간당 60회 호출 제한(HTTP 403)과 POSIX `sh` JSON 파싱을 피하기 위해 `https://github.com/kyungkoo/rex-preview/releases/latest`의 리다이렉트 최종 URL(`/releases/tag/<tag>`)에서 태그를 추출한다. 리다이렉트 결과가 `/releases`이거나 HTTP 404인 경우(발행된 릴리스 없음)에만 `main`으로 폴백하며, 403/429/5xx/네트워크 오류나 릴리스에 `checksums.txt`가 누락된 경우에는 절대 `main`으로 폴백하지 않고 즉시 실패한다. Governs R4, R5.
- KTD2. **단일 롤백 트랜잭션으로 `APP/rex-preview`, `APP_VERSION`, `rex-preview.lua`, `init.lua`를 함께 복구** — `rex config check` 실패 시 설정 파일만 되돌리면 새 바이너리와 구 Lua 파일이 섞이는 split-brain 상태가 생기므로, 설치·업데이트 시작 전 네 파일의 존재 여부와 내용을 백업해 두고 `rex config check` 실패 시 모두 원복(신규 생성 파일은 삭제)한다. `BIN/rex-preview` 심볼릭 링크 생성과 레거시 `mmd` 정리는 `rex config check` 통과 이후에 수행해 실패 시 깨진 심볼릭 링크나 되돌릴 수 없는 삭제를 방지한다. 반면 `rex config check` 통과 후 `rex config reload`가 실패하는 경우(Rex 미실행 등)는 non-fatal 경고만 출력하고 롤백하지 않는다. Governs R4, R10.
- KTD3. **`rex-preview.lua`는 심볼릭 링크 `~/.local/bin/rex-preview`를 통해 로컬/원격 실행 경로를 통일** — macOS Rex GUI는 LaunchServices로 실행되어 쉘의 `XDG_DATA_HOME`이나 `PATH`가 없을 수 있다. `install`이 항상 `$HOME/.local/bin/rex-preview`를 `$APP/rex-preview`로 심볼릭 링크하므로, `rex-preview.lua`가 비어 있지 않은 `HOME` 환경변수(`env_home and env_home ~= ""`) 또는 `proc.home` 기준 `home .. "/.local/bin/rex-preview"`를 실행하면 `@APP@`/`@NAME@` 치환 없이도 커스텀 `XDG_DATA_HOME`과 원격 SSH 서버(`ctx.server`) 모두에서 일관되게 동작하며, `home`을 알 수 없을 때만 `/usr/bin/env rex-preview`로 폴백한다. Governs R11.
- KTD4. **앱 버전 메타데이터를 `DATA_DIR/APP_VERSION`으로 분리하고 실행 경로로 클론/설치본을 구분** — 기존 `DATA_DIR/VERSION`은 `mermaid_version()`이 읽고 PNG 캐시 해시에 포함되므로(`rex-preview:23,35-45,837`), 앱 버전은 별도 파일 `DATA_DIR/APP_VERSION`에 기록한다. `rex-preview --version`은 `os.path.realpath(__file__)`이 설치된 `DATA_DIR/rex-preview`와 일치할 때만 `APP_VERSION`을 읽고, 로컬 클론에서 직접 실행했을 때는 `local`을 출력해 오보고를 막는다. Governs R7.
- KTD5. **`install.sh`의 파이프 실행(`curl | sh`) vs 로컬 파일 실행을 `$0` 기반으로 엄격히 구분** — `curl ... | sh` 실행 시 `$0`이 `sh`여서 `dirname "$0"`이 `.`가 되므로, 현재 작업 디렉토리가 `rex-preview` 레포여도 로컬 설치로 오인하지 않도록 `$0`이 실제 스크립트 파일 경로일 때만 로컬 모드로 진입한다. 또한 로컬 `./install.sh --uninstall`은 `tests/test_install.sh`의 오프라인 환경(`PATH="/usr/bin:/bin"`)을 지키기 위해 네트워크 없이 로컬 `rex-preview uninstall`을 바로 호출하고, 파이프 `--uninstall`만 최신 `rex-preview`를 임시 폴더에 내려받아 손상된 로컬 설치를 정리한다. Governs R1, R2, R9, R12.
- KTD6. **`rex` 실행 파일 탐색 헬퍼 분리 (`find_rex_bin`)** — 기존 `rex_bin()`(`rex-preview:1443-1445`)은 `rex`가 없을 때 문자열 `"rex"`를 반환해 `subprocess.run`에서 `FileNotFoundError`가 난다. 생애주기 명령은 `shutil.which("rex")` 또는 `REX_BUNDLED`가 실제로 존재할 때만 경로를 반환하고 없으면 `None`을 돌려주는 헬퍼를 써서, `rex`가 없는 환경(격리 테스트 포함)에서 안전하게 체크/리로드 단계를 건너뛰고 안내 문구를 출력한다. Governs R8, R10, R12.

### High-Level Technical Design

```mermaid
flowchart TB
  subgraph Bootstrap["install.sh (POSIX sh)"]
    Detect{"$0 is local script?"}
    Detect -->|yes| LocalSrc["Use local dir (offline)"]
    Detect -->|no: piped| Fetch["Resolve releases/latest redirect -> download assets + checksums.txt (or main fallback if no release)"]
    Fetch --> VerifySh["Verify SHA-256 via python3 hashlib"]
    VerifySh --> Delegate["python3 <src>/rex-preview install|uninstall"]
    LocalSrc --> Delegate
  end

  subgraph CLI["rex-preview CLI (Python 3 stdlib)"]
    Install["install / update"] --> Backup["Snapshot init.lua, rex-preview.lua, APP/rex-preview, APP_VERSION"]
    Backup --> StopW["Stop _worker daemon"]
    StopW --> Apply["Atomic os.replace (APP, APP_VERSION, Lua) + edit init.lua"]
    Apply --> Check{"rex found? -> rex config check"}
    Check -->|fail| Rollback["Restore all 4 snapshotted targets & exit non-zero"]
    Check -->|pass or no rex| Commit["Symlink BIN/rex-preview + legacy cleanup + rex config reload (non-fatal)"]
    Commit --> Mermaid["Update mermaid.min.js (DATA_DIR/VERSION)"]
  end

  subgraph CI[".github/workflows/release.yml"]
    Tag["git push tag v*"] --> Pack["Generate checksums.txt (sha256)"]
    Pack --> Pub["Publish GitHub Release (rex-preview, rex-preview.lua, checksums.txt)"]
  end
```

### Sequencing and Delivery Shape

단일 PR로 구현한다. 구현 순서는 `U1` (`rex-preview.lua` 치환 제거) → `U2` (`rex-preview` CLI 생애주기 및 Python 단위/통합 테스트) → `U3` (`install.sh` POSIX 부트스트래퍼 전환 및 `tests/test_install.sh` 확장) → `U4` (`.github/workflows/release.yml` 릴리스 워크플로우) → `U5` (`README.md`, `README.ko.md` 문서 갱신) 순으로 진행한다.

### Risks and Assumptions

- **Rex Lua `os.getenv` 가용성:** Rex의 Lua 샌드박스가 `os.getenv`를 제한할 가능성이 있으므로, `rex-preview.lua`는 `os and os.getenv` 가드를 두고 `detect_agent`가 이미 반환하는 `proc.home`을 폴백으로 사용한다 (KTD3).
- **`rex config check`와 `REX_CONFIG` 환경변수:** `rex config --help` 문서는 `REX_CONFIG`가 설정되면 그 파일을 읽는다고 명시하고 있으나, 구현 시 `REX_CONFIG`를 지정한 격리 환경에서 `rex config check`가 해당 파일을 실제로 검증하는지 스모크 확인한다.
- **GitHub raw 캐시 지연:** `main` 폴백 경로(`raw.githubusercontent.com`)는 CDN 캐시가 최대 수 분 유지될 수 있으나, 첫 릴리스 태그 발행 이후에는 불변 릴리스 에셋 URL만 사용되므로 운영 시 영향이 없다.

---

## Implementation Units

### U1. `rex-preview.lua` 치환 제거 및 런타임 경로 해석

- **Goal:** 설치 시 `@APP@`/`@NAME@` 문자열 치환 없이 `rex-preview.lua`가 로컬 및 원격 Rex 환경 모두에서 `rex-preview` 실행 파일을 찾도록 변경한다.
- **Requirements:** R11
- **Dependencies:** 없음
- **Files:**
  - Modify: `rex-preview.lua`
- **Approach:**
  1. KTD3에 따라 `rex-preview.lua`의 로컬/원격 `argv` 구성에서 `@APP@`, `@NAME@` 플레이스홀더를 제거한다.
  2. 로컬 실행(`not ctx.server`) 시 `env_home = os and os.getenv and os.getenv("HOME")`이 비어 있지 않은 문자열(`env_home and env_home ~= ""`)이면 이를 쓰고, 아니면 `proc.home`을 사용해 `local_home .. "/.local/bin/rex-preview"`를 실행하며, 홈 경로를 얻지 못하면 `/usr/bin/env rex-preview view`로 폴백한다.
  3. 원격 서버(`ctx.server`) 분기는 기존 동작(`home .. "/.local/bin/rex-preview"` 또는 `/usr/bin/env rex-preview`)을 그대로 유지한다.
- **Patterns to follow:** `rex-preview.lua`의 기존 `detect_agent` 및 `ctx.server` 분기 구조.
- **Test scenarios:**
  - 로컬 pane(`ctx.server == nil`)에서 `os.getenv("HOME")`이 존재할 때 `argv`가 `{"/usr/bin/env", "python3", "<HOME>/.local/bin/rex-preview", "view"}`로 구성되는지 확인한다.
  - `os.getenv`가 없거나 `HOME`이 비어 있고 `proc.home`만 있을 때 `proc.home .. "/.local/bin/rex-preview"`로 폴백하는지 확인한다.
  - 원격 pane(`ctx.server ~= nil`)에서 기존처럼 `home .. "/.local/bin/rex-preview"`와 `/usr/bin/env rex-preview` 분기가 유지되는지 확인한다.
  - `rex-preview.lua` 파일 전체에 `@APP@`나 `@NAME@` 리터럴이 남아 있지 않은지 검증한다.
- **Verification:** `rex-preview.lua`가 설치 시 문자열 치환 없이 `rex config check`를 통과하고, 심볼릭 링크를 통해 커스텀 `XDG_DATA_HOME` 경로에 설치된 `rex-preview`를 실행할 수 있다.

### U2. `rex-preview` CLI 생애주기 명령(`install`, `update`, `uninstall`, `--version`) 구현

- **Goal:** 설치, 통합 업데이트, 클론 없는 삭제, 버전 조회, 체크섬 검증, `rex config check` 기반 전체 롤백 로직을 `rex-preview` Python CLI 내부에 구현한다.
- **Requirements:** R2, R3, R4, R5, R6, R7, R8, R10, R12 (F1, F2, F3, AE1, AE2, AE3, AE4, AE5, AE6)
- **Dependencies:** U1
- **Files:**
  - Modify: `rex-preview`
  - Create: `tests/test_lifecycle.py` (로컬 HTTP 서버와 가짜 `rex` 바이너리를 주입해 네트워크/체크섬/롤백/삭제 시나리오를 격리 검증하는 seam — 실제 GitHub API 네트워크 및 실제 Rex GUI 동작은 범위 밖)
- **Approach:**
  1. `main()`의 CLI 인자 파싱에 `--version`, `install`(`--source`, `--install-version`), `update`(`--mermaid-only`, `--ref`, `--source`), `uninstall`을 추가하고 상호 배타적 옵션(`--mermaid-only`와 `--ref`/`--source` 동시 지정)은 오류로 거부한다.
  2. KTD1에 따라 `github.com/kyungkoo/rex-preview/releases/latest` 리다이렉트로 최신 태그를 해석하고, 릴리스 에셋(`rex-preview`, `rex-preview.lua`, `checksums.txt`)을 내려받아 `hashlib.sha256`으로 검증한다. 릴리스가 없을 때만(리다이렉트가 `/releases`이거나 404) 안내를 출력하고 `main` raw 다운로드 + 기본 유효성 검사(비어 있지 않음, 에러 HTML 아님, `rex-preview`에 Python shebang 포함)로 폴백한다.
  3. KTD2와 KTD6에 따라 `install`과 `update`가 `APP/rex-preview`, `DATA_DIR/APP_VERSION`, `rex-preview.lua`, `init.lua`를 백업하고 `_worker`를 중단한 뒤 원자적으로 교체(`os.replace`)하며, `find_rex_bin()`으로 `rex`를 찾은 경우 `rex config check` 실패 시 네 파일을 모두 원복한다. 검증 통과 후 `BIN/rex-preview` 심볼릭 링크 생성, 레거시 `mmd` 정리, `rex config reload`(실패 시 경고만 출력)를 순서대로 실행하고, `REX_PREVIEW_SKIP_MERMAID=1`이 아니면 이어서 `mermaid.js` 업데이트를 수행한다.
  4. `update` 시 대상이 릴리스 태그이고 현재 `APP_VERSION`과 동일하며 명시적 `--ref`/`--source`가 없으면 본체/Lua 교체를 건너뛰고 `mermaid.js` 갱신만 확인한다. 또한 `update`는 실행 위치(`__file__`)와 무관하게 항상 `DATA_DIR/rex-preview`를 갱신한다.
  5. KTD4에 따라 `--version`은 설치본 실행 시 `DATA_DIR/APP_VERSION`을 출력하고 로컬 클론 실행 시 `local`을 출력하며 `DATA_DIR/VERSION`(mermaid 버전)은 건드리지 않는다.
  6. `uninstall`은 `_worker` 중단 → 구버전 `mmd` 및 주석 마커 블록 정리(무관한 `mmd` 보존) → `init.lua`에서 `require("rex-preview")` 제거(파일이 없으면 생성하지 않음) → `rex-preview.lua` 삭제 → `rex config reload`(non-fatal) → `BIN/rex-preview`(`lexists`로 깨진 심볼릭 링크 포함 삭제)·`DATA_DIR`·`OUT_DIR` 삭제 순으로 멱등하게 동작한다.
- **Execution note:** 로컬 mock HTTP 서버와 가짜 `rex` 스크립트를 활용한 격리 테스트(`tests/test_lifecycle.py`)를 함께 작성해 체크섬 불일치와 롤백 경로를 확실히 증명한다.
- **Patterns to follow:** `rex-preview`의 기존 `cmd_update()` 원자적 교체(`tmp` + `os.replace`) 및 `_stop_worker_daemon()` 호출 패턴, `tests/test_agy_db.py`의 `SourceFileLoader` 모듈 로딩 패턴.
- **Test scenarios:**
  - **Covers AE1.** 로컬 mock 서버가 릴리스 리다이렉트(`v0.1.0`)와 일치하는 `checksums.txt`를 제공할 때 `install` → `--version`이 `v0.1.0`을 출력하고 `DATA_DIR/VERSION`과 충돌하지 않는다.
  - **Covers AE2.** mock 서버가 릴리스 없음(`/releases` 리다이렉트 또는 404)을 반환할 때 `update`가 `main` 폴백 안내를 출력하고 유효한 `main` 파일로 업데이트를 완료한다.
  - **Covers AE3.** 릴리스 `checksums.txt` 해시가 불일치하거나 `checksums.txt`가 누락되거나 서버가 403/500을 반환할 때 `update`가 `main`으로 폴백하지 않고 중단하며 기존 설치 파일들을 변경하지 않는다.
  - **Covers AE4.** 가짜 `rex`가 `config check`에서 non-zero를 반환할 때 `install`과 `update` 모두 `init.lua`, `rex-preview.lua`, `APP/rex-preview`, `APP_VERSION`을 이전 상태(신규 설치였다면 미존재 상태)로 복구하고 non-zero로 종료한다.
  - 가짜 `rex`가 `config check`는 성공(0)하고 `config reload`만 실패(1)할 때 `install`/`update`가 롤백하지 않고 경고 안내 후 성공(0) 종료한다.
  - **Covers AE5.** `update --mermaid-only`가 `rex-preview`/`rex-preview.lua`를 유지한 채 `mermaid.min.js`만 갱신하고, `update --ref <branch>`와 `update --source <dir>`가 지정 소스에서 업데이트하며, `--mermaid-only`와 `--ref` 동시 지정 시 오류를 반환한다.
  - **Covers AE6.** `uninstall`이 `init.lua`의 `require("rex-preview")`와 구버전 블록, `rex-preview.lua`, `BIN/rex-preview`(깨진 심볼릭 링크 포함), `DATA_DIR`, `$TMPDIR/rex-preview`를 모두 제거하면서 무관한 `mmd`와 다른 `init.lua` 내용은 보존하며, 아무것도 설치되지 않은 상태에서도 0으로 종료한다.
  - `REX_CONFIG`와 `XDG_DATA_HOME`을 커스텀 경로로 지정했을 때 설치·업데이트·삭제가 모두 해당 경로를 따른다.
- **Verification:** `tests/test_lifecycle.py`와 기존 `tests/test_agy_db.py`가 모두 통과하고, `rex-preview`가 외부 패키지 없이 Python 3 표준 라이브러리만으로 동작한다.

### U3. `install.sh` POSIX `sh` 원라이너 부트스트래퍼 전환 및 설치 테스트 확장

- **Goal:** `install.sh`를 bash/awk/grep 의존성 없는 얇은 POSIX `sh` 부트스트래퍼로 교체해 원라이너 설치, 원라이너 삭제, 로컬 클론 설치/삭제를 모두 지원한다.
- **Requirements:** R1, R2, R3, R5, R9, R12 (F1, F3, AE2, AE6)
- **Dependencies:** U1, U2
- **Files:**
  - Modify: `install.sh`
  - Modify: `tests/test_install.sh` (POSIX `sh` 실행, 파이프 stdin 시뮬레이션, 로컬 오프라인 `--uninstall`, 레거시 `mmd` 보존/제거를 쉘 경계에서 검증하는 seam — Python 내부 세부 로직은 `tests/test_lifecycle.py`가 담당)
- **Approach:**
  1. `#!/bin/sh`와 `set -eu`로 전환하고, `install.sh`에서 `/usr/bin/awk`, `grep`, `@APP@` 치환, `init.lua` 편집 로직을 제거한다.
  2. 인자 파싱으로 `--uninstall`, `--ref <ref>`(또는 환경변수 `REX_PREVIEW_REF`)를 지원하고, KTD5에 따라 `$0`이 실제 스크립트 파일이고 옆에 `rex-preview`·`rex-preview.lua`가 있을 때만 로컬 모드로 진입한다.
  3. 로컬 모드 설치는 `python3 "$DIR/rex-preview" install --source "$DIR" --install-version local`, 로컬 모드 삭제는 네트워크 없이 `python3 "$DIR/rex-preview" uninstall`을 호출한다.
  4. 원라이너(파이프) 모드는 `curl`로 임시 디렉토리에 릴리스(또는 미릴리스 시 `main` 폴백, 혹은 `--ref`) 파일을 내려받고 `python3`로 SHA-256을 검증한 뒤 `python3 "$TMP/rex-preview" install|uninstall`을 실행하고 `trap`으로 임시 디렉토리를 정리한다.
- **Patterns to follow:** `tests/test_install.sh`의 격리된 `HOME`/`XDG_*`/`PATH="/usr/bin:/bin"` 실행 패턴.
- **Test scenarios:**
  - `sh -n install.sh` 구문 검사를 통과하고 bash 전용 문법(`pipefail`, 배열, `[[`)을 사용하지 않는다.
  - **Covers AE6.** 기존 `tests/test_install.sh`의 두 시나리오(무관한 `mmd` 보존, 레거시 mermaid `mmd` 제거)가 오프라인 `PATH="/usr/bin:/bin"` 환경에서 그대로 통과한다.
  - 로컬 클론에서 `REX_PREVIEW_SKIP_MERMAID=1 sh install.sh`로 오프라인 설치한 뒤 `rex-preview --version`이 `local`을 반환하고, `rex-preview.lua`와 `init.lua`가 정상 생성된다.
  - 레포 루트를 `cwd`로 둔 채 `REX_PREVIEW_SKIP_MERMAID=1 sh < install.sh`처럼 파이프 stdin 형태로 실행했을 때 로컬 모드로 오인하지 않고 원라이너 경로로 진입한다(로컬 베이스 URL 오버라이드로 오프라인 검증).
- **Verification:** `tests/test_install.sh`가 네트워크 없이 통과하며, POSIX `sh` 환경에서 로컬 설치·삭제와 파이프 원라이너 흐름이 모두 검증된다.

### U4. GitHub Actions 태그 기반 자동 릴리스 워크플로우 추가

- **Goal:** 버전 태그 푸시 시 `rex-preview`, `rex-preview.lua`, SHA-256 `checksums.txt`를 포함한 GitHub Release를 자동으로 생성한다.
- **Requirements:** R13 (AE1)
- **Dependencies:** U1, U2, U3
- **Files:**
  - Create: `.github/workflows/release.yml`
- **Approach:**
  1. `push.tags: ["v*"]` 트리거와 최소 권한(`contents: write`)으로 워크플로우를 구성한다.
  2. 릴리스 발행 전 테스트 스위트(`tests/test_install.sh`, `tests/test_lifecycle.py`, `tests/test_agy_db.py`)를 실행해 깨진 태그가 배포되지 않게 막는다.
  3. `sha256sum rex-preview rex-preview.lua > checksums.txt`를 생성하고 `gh release create`로 세 파일(`rex-preview`, `rex-preview.lua`, `checksums.txt`)을 첨부한 GitHub Release를 발행한다.
- **Test scenarios:**
  - `Test expectation: none -- GitHub Actions workflow YAML; validated via YAML syntax check and local test suite execution in CI.`
- **Verification:** `.github/workflows/release.yml`의 YAML 문법이 유효하고, 첨부 파일 이름(`rex-preview`, `rex-preview.lua`, `checksums.txt`)이 U2/U3의 다운로드 및 체크섬 검증 로직과 정확히 일치한다.

### U5. 사용자 문서 갱신 (`README.md`, `README.ko.md`)

- **Goal:** 원라이너 설치, 통합 업데이트(`--mermaid-only`, `--ref`), 버전 확인(`--version`), 클론 없는 삭제 및 원라이너 삭제 방법을 영문·국문 README에 반영한다.
- **Requirements:** R1, R4, R6, R7, R8, R9
- **Dependencies:** U2, U3
- **Files:**
  - Modify: `README.md`
  - Modify: `README.ko.md`
- **Approach:**
  1. Install 섹션의 기본 안내를 `curl -fsSL https://raw.githubusercontent.com/kyungkoo/rex-preview/main/install.sh | sh` 원라이너로 교체하고, 로컬 클론 설치는 개발/수동 설치 옵션으로 유지한다.
  2. Update 및 Uninstall 안내에 `rex-preview update`, `rex-preview update --mermaid-only`, `rex-preview --version`, `rex-preview uninstall`, 원라이너 삭제(`curl ... | sh -s -- --uninstall`)를 반영한다.
  3. 두 문서의 명령어와 설명이 서로 어긋나지 않게 동기화한다.
- **Test scenarios:**
  - `Test expectation: none -- documentation-only change; verified by reviewing command accuracy against U2 and U3.`
- **Verification:** `README.md`와 `README.ko.md`에 안내된 모든 원라이너 및 CLI 명령어가 구현된 인자·동작과 일치한다.

---

## Verification Contract

| 검증 항목 | 실행 명령 / 확인 방법 | 대상 단위 | 완료 기준 |
|---|---|---|---|
| POSIX 쉘 문법 검사 | `sh -n install.sh` | U3 | 종료 코드 0, 문법 오류 없음 |
| Python 구문 및 기존 테스트 | `python3 -m unittest tests/test_agy_db.py` | U2 | 전체 통과 |
| 생애주기 단위·통합 테스트 | `python3 -m unittest tests/test_lifecycle.py` | U1, U2 | 설치·릴리스/main 폴백·체크섬 실패·롤백·리로드 경고·삭제·버전 시나리오 전체 통과 |
| 설치/삭제 쉘 테스트 | `sh tests/test_install.sh` | U3 | 오프라인 레거시 `mmd` 보존/제거 및 로컬·파이프 분기 통과 |
| Lua 치환 잔재 확인 | `rex-preview.lua`에 `@APP@`, `@NAME@` 미존재 확인 및 로컬 `rex config check` | U1, U2 | 플레이스홀더 0건, `rex config check` 통과 |
| 릴리스 워크플로우 검증 | `.github/workflows/release.yml` YAML 파싱 및 에셋명 일치 확인 | U4 | `rex-preview`, `rex-preview.lua`, `checksums.txt` 일치 |

---

## Definition of Done

- `R1`부터 `R13` 및 `AE1`부터 `AE6`이 모두 구현되고 위 Verification Contract의 모든 테스트가 통과한다.
- `rex-preview`는 외부 의존성 없이 Python 3 표준 라이브러리만으로 동작하며, `install.sh`는 POSIX `sh`만으로 동작한다.
- `install.sh`와 `rex-preview`의 원라이너 설치·업데이트·삭제 흐름에서 임시 파일과 실험·실패 시도의 잔여 코드가 남지 않는다.
- `README.md`와 `README.ko.md`가 새 원라이너 설치·업데이트·삭제·버전 확인 흐름과 일치한다.
