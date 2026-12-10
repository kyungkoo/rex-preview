# mmd: Rex에서 Claude·Codex의 mermaid 다이어그램 보기

Claude Code나 Codex가 답변에 mermaid를 쓰면, Rex 오른쪽 패널에 그림으로 그려 줍니다.

```mermaid
graph LR
  A["Claude / Codex 대화 기록"] -->|1초마다 감시| M["mmd view"]
  M -->|macOS WebKit| P[PNG]
  P -->|kitty 그래픽| R["Rex 우측 패널"]
```

## 요구 사항

- macOS와 Rex for Mac
- `python3` (없으면 `xcode-select --install`)

Chrome이나 Node는 필요 없습니다. mermaid.js는 처음 실행할 때 한 번 내려받아 `~/.local/share/mmd`에 둡니다.

## 설치

```sh
git clone https://github.com/kyungkoo/rex-mermaid.git && cd rex-mermaid
./install.sh
```

`install.sh`가 하는 일은 다음과 같습니다.

1. `~/.local/bin/mmd`에 스크립트를 설치합니다.
2. `~/.config/rex/init.lua`에 `⌥⌘M` 단축키 블록을 추가합니다. 표시 주석 사이의 블록만 바꾸므로 여러 번 실행해도 됩니다.
3. mermaid.js를 내려받습니다.
4. `rex config reload`로 설정을 다시 읽습니다.

제거할 때는 `./install.sh --uninstall`을 실행합니다.

## 사용법

| 동작 | 결과 |
|---|---|
| Claude·Codex 패널에서 `⌥⌘M` | 오른쪽에 뷰어를 열거나 닫음 |
| `mmd update` | mermaid.js를 최신 버전으로 업데이트 |
| `mmd` | 최근 답변의 다이어그램을 브라우저로 열기 |
| `mmd watch` | 브라우저 실시간 뷰어 |
| `mmd notes.md` | 마크다운 파일의 mermaid 렌더링 |

뷰어는 `⌥⌘M`을 누른 패널에서 실행 중인 에이전트(Claude 또는 Codex)와 작업 폴더를 보고 대화를 고릅니다. 다이어그램은 패널 크기에 맞춰 하나씩 가운데에 그리고, 새 답변에 mermaid가 나오면 그 답변의 첫 다이어그램으로 자동 이동합니다.

| 뷰어 키 | 동작 |
|---|---|
| `←` `→` (또는 `h` `l`) | 이전·다음 다이어그램 (답변을 넘어 이어짐) |
| `o` | 지금 보는 PNG를 기본 앱으로 열기 |
| `q` | 패널 닫기 |

렌더링한 PNG는 `$TMPDIR/mmd/png/`에 내용 해시 이름으로 캐시되며, macOS가 오래된 임시 파일을 정리할 때 함께 지워집니다.

## 환경 변수

| 변수 | 설명 |
|---|---|
| `MMD_RENDERER=chrome` | WebKit 대신 headless Chrome으로 렌더링 |
| `MMD_CHROME` | Chrome 실행 파일 경로 |
