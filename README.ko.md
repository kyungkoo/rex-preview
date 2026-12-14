<p align="center">
  <img src="assets/icon.png" alt="Rex Preview" width="160" />
</p>

# Rex Preview

[English](README.md) | **한국어**

Claude Code, Codex, agy 답변에 나온 mermaid 다이어그램과 이미지 파일을 [Rex](https://www.superlogical.com/rex) 오른쪽 패널에 그림으로 보여 주는 비공식 도구입니다.

```mermaid
graph LR
  A["Claude / Codex / agy 대화 기록"] -->|1초마다 감시| M["rex-preview view"]
  M -->|macOS WebKit| P[PNG]
  P -->|kitty 그래픽| R["Rex 우측 패널"]
```

![Rex에서 실행 중인 rex-preview](assets/preview.png)

## 요구 사항

- macOS와 Rex for Mac
- `python3` (없으면 `xcode-select --install`)

브라우저나 Node는 필요 없습니다. 렌더링은 macOS에 기본으로 있는 WebKit으로 하고, mermaid.js는 설치할 때 한 번 내려받습니다.

## 설치

```sh
curl -fsSL https://raw.githubusercontent.com/kyungkoo/rex-preview/main/install.sh | sh
```

최신 GitHub Release를 SHA-256 체크섬 검증 후 설치합니다(발행된 릴리스가 아직 없으면 `main` 브랜치로 폴백). 로컬 클론에서 직접 설치할 수도 있습니다.

```sh
git clone https://github.com/kyungkoo/rex-preview.git && cd rex-preview
./install.sh
```

| 설치되는 것 | 위치 |
|---|---|
| 프로그램과 mermaid.js | `~/.local/share/rex-preview/` |
| 실행 명령 (링크) | `~/.local/bin/rex-preview` |
| `⇧⌘M` 단축키 (Rex 액션) | `~/.config/rex/rex-preview.lua` |
| 액션 불러오기 | `~/.config/rex/init.lua`에 `require("rex-preview")` 한 줄 |

여러 번 실행해도 안전하며, `rex config check`로 설정을 검증하고(실패 시 자동 롤백) 이전 버전(`mmd`, `init.lua`에 넣던 블록)으로 설치한 것은 자동으로 정리합니다.

### 업데이트 및 삭제

```sh
rex-preview update                 # 본체, rex-preview.lua, mermaid.js 모두 최신화
rex-preview update --mermaid-only  # mermaid.js만 최신화
rex-preview --version              # 설치된 버전 확인
rex-preview uninstall              # 프로그램, Rex 설정, 캐시 모두 제거
```

`rex-preview`가 `PATH`에 없거나 손상된 경우 원라이너로도 삭제할 수 있습니다.

```sh
curl -fsSL https://raw.githubusercontent.com/kyungkoo/rex-preview/main/install.sh | sh -s -- --uninstall
```

## 사용법

Claude Code, Codex, agy가 실행 중인 Rex 패널에서 `⇧⌘M`을 누르면 오른쪽에 미리보기 패널이 열리고, 다시 누르면 닫힙니다. 미리보기는 그 패널의 에이전트와 작업 폴더를 보고 대화를 고릅니다. 그림은 패널 크기에 맞춰 하나씩 가운데에 그리고, 새 답변에 그림이 나오면 그 답변의 첫 그림으로 자동 이동합니다.

| 보여 주는 것 | 조건 |
|---|---|
| mermaid 다이어그램 | 답변의 ```` ```mermaid ```` 블록 |
| 이미지 파일 (PNG, JPG, GIF, WebP, HEIC, TIFF, BMP, SVG) | 답변에 나온 경로(마크다운 링크, 백틱, 일반 경로)가 실제로 있는 파일일 때. 상대 경로는 대화의 작업 폴더 기준 |

큰 이미지는 2400px로 줄여 보여 주고, `o`를 누르면 원본 파일이 열립니다.

그림이 표시되면 패널 오른쪽 위의 `[-] 100% [+] [⛶]`를 마우스나 트랙패드로 클릭할 수 있습니다. `[-]`와 `[+]`로 배율을 조절하고, 배율 숫자를 클릭하면 패널 크기에 맞춥니다. Rex에서 `[⛶]`를 클릭하면 미리보기 패널이 최대화되고, 다시 클릭하면 원래 분할 화면으로 돌아갑니다.

| 미리보기 키 | 동작 |
|---|---|
| `←` `→` (또는 `h` `l`) | 이전·다음 그림 (답변을 넘어 이어짐) |
| `-` / `+` (또는 `=`) | 패널에 맞춘 크기를 기준으로 10%씩 축소·확대 (10~400%) |
| `0` | 패널에 맞춘 크기로 복원 |
| `o` | 지금 보는 그림을 기본 앱으로 열기 |
| `q` | 패널 닫기 |

확대한 그림이 패널보다 크면 마우스나 트랙패드로 그림을 클릭한 채 드래그해 가려진 부분을 볼 수 있습니다. 배율을 클릭하거나 `0`을 누르면 전체 그림이 다시 가운데에 표시됩니다. 그림을 넘기면 배율은 유지되고 새 그림의 중앙이 보입니다. 패널을 다시 열면 100%로 시작합니다.

| 명령 | 동작 |
|---|---|
| `rex-preview update` | 본체·`rex-preview.lua`·mermaid.js 최신화 (`--mermaid-only`, 테스트용 `--ref <ref>` 지원) |
| `rex-preview --version` | 설치된 버전 확인 |
| `rex-preview uninstall` | 프로그램, Rex 설정, 렌더링 캐시 제거 |
| `rex-preview` | 최근 답변의 다이어그램을 브라우저로 열기 |
| `rex-preview watch` | 브라우저 실시간 보기 |
| `rex-preview notes.md` | 마크다운 파일의 mermaid 렌더링 |

`view`와 `watch`는 활성 세션을 1초마다 확인하고 대화 기록에 추가된 줄만 읽습니다. 세션을 찾지 못하면 검색 간격을 최대 5초까지 늘립니다.

`view`에서는 렌더링 중에도 다른 항목으로 이동하거나 `q`로 종료할 수 있습니다. 확대와 드래그는 기존 PNG에서 표시할 영역만 바꿉니다. 배율별 이미지 사본은 만들지 않습니다. 창 크기가 바뀔 때 다시 쓸 수 있도록 최근 이미지 한 장의 전송 데이터를 최대 16MiB까지 캐시합니다. 상한을 넘는 데이터는 캐시하지 않고 원본을 3KiB씩 읽어 전송합니다. 16MiB는 전송 캐시에만 적용되는 한도입니다.

렌더링한 다이어그램(`mmd-<해시>.png`)과 변환한 이미지(`img-<해시>.png`)는 세션별 폴더 `$TMPDIR/rex-preview/<session-id>/`에 캐시되며, macOS가 오래된 임시 파일을 정리할 때 함께 지워집니다.

## 플랫폼

렌더링과 이미지 변환은 각 플랫폼에 기본으로 있는 도구를 씁니다. 지금은 macOS(WebKit, `sips`)만 지원하며, Windows와 Linux 지원은 검토 중입니다.
