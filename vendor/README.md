# gene 문서함 로컬 벤더 라이브러리

`docs.html`이 외부 CDN 요청 없이 오프라인에서도 동작하도록 저장소 안에 함께 두는 정적 파일입니다.

| 파일 | 라이브러리 | 버전 | 라이선스 | 출처 |
| --- | --- | --- | --- | --- |
| `vendor/xlsx.full.min.js` | SheetJS Community Edition (xlsx) | 0.18.5 | Apache-2.0 | `https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js` |
| `vendor/fflate.min.js` | fflate (ZIP 해제) | 0.8.2 | MIT | `https://cdn.jsdelivr.net/npm/fflate@0.8.2/umd/index.js` |
| `assets/vendor/pdf.min.js`, `assets/vendor/pdf.worker.min.js` | PDF.js (Mozilla) | 3.32.2 | Apache-2.0 | 기존 저장소 내장본 (tools.html과 공용) |

- 모든 파일은 브라우저 안에서만 실행되며, 열어 본 문서는 어디로도 전송되지 않습니다.
- `.hwpx`는 fflate로 ZIP을 풀고 브라우저 내장 `DOMParser`로 OWPML(`Contents/section*.xml`)을 읽습니다.
- `.hwp`(구형 5.x 바이너리)는 SheetJS에 포함된 `XLSX.CFB`(OLE/CFB 리더)와 fflate의 raw inflate로 `BodyText/Section*`을 읽습니다.
