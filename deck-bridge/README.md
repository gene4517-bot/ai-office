# DeckPad Studio · PC 브릿지

노트8 공폰을 가로로 거치해 `deck-studio.html`을 PC 모니터·런처로 쓰기 위한 초경량 로컬 서버입니다.

## 구성

| 파일 | 역할 |
|---|---|
| `gene_deck_server.py` | Python 표준 라이브러리만으로 도는 HTTP 서버 (기본 포트 `8766`) |
| `deck-studio.html` | 서버가 `/` 에서 직접 서빙하는 화면 (같은 폴더 또는 `web\` 폴더) |
| `start-deck.vbs` | 콘솔 창 없이 백그라운드 실행 |
| `apps.json` | (선택) 앱 실행 경로 수동 지정 |

## 실행

```
python gene_deck_server.py
```
또는 `start-deck.vbs` 더블클릭(창 없음).

콘솔에 표시되는 **폰에서 열 주소** `http://<PC IP>:8766` 을 노트8 공폰 크롬에서 열면
별도 설정 없이 자동 연결되고 2초마다 실시간 갱신됩니다.

## API

- `GET /api/ping` → `{"ok":true,"app":"gene-deck-bridge"}`
- `GET /api/stats` → CPU/GPU/메모리/C드라이브/네트워크/전력·배터리/미디어/볼륨 JSON
- `POST /api/action` → `launch` · `open_url` · `open_path` · `media` · `volume` · `mic` · `power` · `pc_check`

## 참고

- CPU%·메모리·C드라이브·네트워크·배터리는 외부 패키지 없이 Windows API(ctypes)·WMI로 읽습니다.
- GPU 사용률: `nvidia-smi`가 있으면 우선 사용, 없으면 Windows GPU 성능 카운터(WMI)를 6초마다 읽습니다.
- 볼륨 실시간 제어는 `psutil` 없이도 동작하며, 볼륨 제어만 `pycaw`(선택)가 있으면 절대값 0~100%를 맞춥니다. 없으면 슬라이더는 화면 값만 바뀌고 다른 기능은 그대로 동작합니다.
- 마이크 음소거는 PowerShell `AudioDeviceCmdlets` 모듈이 있을 때 동작합니다.
- 방화벽 인바운드 TCP `8766` (개인/사설 네트워크) 을 허용해야 폰에서 접속됩니다.
