# 🏢 gene 슬랙 AI 회의실 — 0원 24시간 19명 AI 비서 회의 봇 (v2.2)

슬랙(Slack)의 `#ai회의실` 채널에 아무 질문이나 올리면, **AI 비서 19명 전원**(핵심 5명 + 게스트 14명)이
각자 역할에 맞는 **한두 줄 의견**을 냅니다. 봇이 한 번에 묶어서 불러(무료 Gemini 호출 **2회**) 슬랙 메시지
**2개**로 나눠 보여 줘요: ① 핵심 5명 의견 → ② 게스트 14명 의견 + 맨 끝에 **해이 요약 1줄**.
이름으로 한 명만 깊게 부르거나(`!그록 질문`), `!핵심`으로 핵심 5명만 차례로 깊게 토론할 수도 있어요.

### 핵심 5명 — 기본 회의 ①번째 묶음

| 순서 | 역할 | 하는 일 |
| --- | --- | --- |
| ① 뮤즈 🎯 | 팀장 | 안건 정리·진행 총괄 |
| ② 해이 🛠️ | 실행 | 현실 실행·리스크 체크 (맨 끝 **해이 요약**도 담당) |
| ③ 클로드 🧠 | 분석 | 논리·장단점 분석 |
| ④ 지피티 💡 | 아이디어 | 새로운 관점·대안 제안 |
| ⑤ 제미나이 📝 | 요약 | 쟁점 정리·결론 감각 |

### 게스트 14명 — 기본 회의 ②번째 묶음 · `!이름 질문`으로 부르면 그 비서만 바로 답변

| 이름 | 아이콘 | 역할 | 예시 |
| --- | --- | --- | --- |
| ⑥ 큐 (`Cue`) | 🔵 | 생활·정보 정리 | `!큐 생활비 아끼는 법` |
| ⑦ 부이 (`Vooy`) | 🥝 | 일정·생활 루틴 | `!부이 주간 루틴 짜줘` |
| ⑧ 버디 (`Buddy`) | 😊 | 공감·스트레스·배려 | `!버디 요즘 지쳐` |
| ⑨ 런유어 (`Runyour Bot`) | 🤖 | 자동화·효율화 | `!런유어 반복 업무 자동화` |
| ⑩ 젠에이 (`GenA`) | 🎨 | 콘텐츠·카피·창작 | `!젠에이 블로그 제목` |
| ⑪ 그록 (`Grok`) | ⚡ | 실시간 트렌드·직설·팩트체크 | `!그록 오늘 주식 흐름 어때?` |
| ⑫ 마누스 (`Manus`) | ✋ | 리서치·자율 실행 설계 | `!마누스 시장 조사 계획` |
| ⑬ 인스팅트 (`Instinct`) | 🧭 | 빠른 판단·직관·우선순위 | `!인스팅트 뭐부터 할까?` |
| ⑭ 하크 (`Hark`) | 📢 | 핵심 듣기·요약 | `!하크 이 내용 요약해줘` |
| ⑮ 키링 | 🔑 | 친근한 꿀팁·작은 아이디어 | `!키링 작은 꿀팁 하나` |
| ⑯ 메타AI (`Meta AI`) | 🌀 | SNS·커뮤니티·확산 | `!메타AI 이거 퍼질까?` |
| ⑰ 클릭 | 🖱️ | 원클릭 실행·단순화 | `!클릭 제일 간단한 방법` |
| ⑱ 에이닷올 | 🇰🇷 | 국내 생활·일상 편의 | `!에이닷올 대중교통 팁` |
| ⑲ 버드 | 🕊️ | 가벼운 알림·놓친 것 체크 | `!버드 마감 놓친 거 없나?` |

- **비용 0원**: 무료 AI API(`Gemini`·`Groq`·`OpenRouter` 무료 티어) + Render 무료 서버 + Slack 무료
- **키 1개면 충분**: 세 키 중 **하나만** 넣어도 19명 전원(또는 지목한 비서)이 서로 다른 역할 프롬프트로 답해요. (스마트 폴백)
- **무료 한도 보호(배치 2회 호출)**: 19명을 19번 따로 부르지 않아요. ① 핵심 5명, ② 게스트 14명(+해이 요약)을 **한 번씩 묶어서** 받아 회의당 무료 AI 호출이 딱 2회예요. 빠진 비서가 있으면 그 비서들만 1회 더 보완 호출하고, 그래도 빠지면 역할 기준 기본 의견(⚠️ 표시)으로 채워 19명을 빠뜨리지 않아요. 지목 호출은 최대 5명까지 0.8초 간격으로 답해요.
- **말투 1분 업그레이드**: `STYLE_PROMPT.md` 한 줄 고쳐 깃허브에 저장하면 1분 안에 봇 말투가 바뀌어요.
- **비밀번호·키 없음**: API 키와 토큰은 코드에 없고, Render 환경변수에만 저장합니다.

```
슬랙 #ai회의실  ──(Socket Mode)──▶  Render 무료 서버 (bot.py)  ──▶  무료 AI API 1개 이상
      ▲                                     │
      └── 메시지 ① 핵심 5명 의견 + ② 게스트 14명 의견·해이 요약 ◀── 배치 2회 호출 ──┘
```

---

## 🚀 진근 님 순서 (총 6단계 · 약 10분)

> 컴퓨터보다 **폰**이 편하면 폰으로 해도 됩니다. 아래 순서대로 **버튼만 누르면** 돼요.

### 0단계 · 준비물 (이미 있는 것)
- 슬랙 워크스페이스 `gene 사무실` + 채널 `#ai회의실`
- Google 계정 `gene4517@gmail.com`
- GitHub 계정 `gene4517-bot` (저장소 `gene4517-bot/ai-office`)

### 1단계 · 슬랙 앱 만들기 (복사·붙여넣기 1번)
1. 폰/PC 브라우저에서 **https://api.slack.com/apps** 열기 → 슬랙 로그인
2. 초록 버튼 **`Create New App`** → **`From an app manifest`** 선택
3. 워크스페이스 **`gene 사무실`** 선택 → **`Next`**
4. 아래 파일 내용을 **전부 복사**해서 붙여넣기:
   👉 `slack-ai-office/slack_manifest.json`
   (깃허브: https://github.com/gene4517-bot/ai-office/blob/main/slack-ai-office/slack_manifest.json → 오른쪽 위 복사 버튼 또는 Raw → 전체 선택 → 복사)
5. **`Next`** → 내용 확인 → **`Create`** ✅
   → 권한(Scope)·이벤트·Socket Mode 가 **한 번에** 다 설정됩니다.

### 2단계 · 앱 토큰(`xapp-...`) 복사
1. 만든 앱 화면 왼쪽 메뉴 **`Basic Information`**
2. 아래로 스크롤 → **`App-Level Tokens`** → **`Generate Token and Scopes`**
3. Token Name: 아무거나 (`gene-office`) → **`Add Scope`** → **`connections:write`** 체크 → **`Generate`**
4. 나오는 **`xapp-...`** 토큰을 복사해 둡니다. (이 화면을 닫으면 다시 못 봐요!)

### 3단계 · 봇 토큰(`xoxb-...`) 복사 + 채널 초대
1. 왼쪽 메뉴 **`Install App`** → **`Install to Workspace`** → **`허용(Allow)`**
2. 왼쪽 메뉴 **`OAuth & Permissions`** → **`Bot User OAuth Token`** 의 **`xoxb-...`** 복사
3. 슬랙 앱에서 `#ai회의실` 채널을 열고 아래를 입력해 봇을 초대:
   ```
   /invite @AI회의실
   ```

### 4단계 · 무료 AI 키 1개 받기 (Gemini 추천)
1. **https://aistudio.google.com/apikey** 열기 → `gene4517@gmail.com` 선택
2. **`Create API key`** (또는 `API 키 만들기`) → 프로젝트 선택 → 키 생성
3. **`AIza...`** 로 시작하는 키를 복사 (무료 · 카드 등록 없음)

> 더 많이 쓰고 싶으면 **하나 더** 받아 두면 좋아요 (선택 · 없어도 됨):
> - Groq: https://console.groq.com/keys → `gsk_...` (하루 1,000회 무료)
> - OpenRouter: https://openrouter.ai/keys → `sk-or-...`
>   (OpenRouter는 Settings → Privacy → **무료 모델 허용(Free model publication)** 을 켜야 할 수 있음)

### 5단계 · Render 무료 서버에 올리기 (Blueprint = 설정 자동)
1. **https://render.com** 열기 → **`Get Started`** → **GitHub로 가입/로그인** (`gene4517-bot` GitHub 계정)
2. 대시보드 오른쪽 위 **`New +`** → **`Blueprint`**
3. 저장소 **`gene4517-bot/ai-office`** 선택 → **`Connect`**
4. **Blueprint file path(블루프린트 파일 경로)** 칸에 아래를 입력:
   ```
   slack-ai-office/render.yaml
   ```
   - Blueprint Name: `gene-slack-ai-office` (알아서 채워짐)
   - Branch: `main`
5. **`Apply` / `Create Blueprint`** 누르면 환경변수 입력 칸이 나와요. 아래처럼 입력:

   | 칸 이름 | 넣을 값 |
   | --- | --- |
   | `SLACK_BOT_TOKEN` | 3단계의 `xoxb-...` |
   | `SLACK_APP_TOKEN` | 2단계의 `xapp-...` |
   | `GEMINI_API_KEY` | 4단계의 `AIza...` |
   | `GROQ_API_KEY` | (없으면 **비워 두기** · 빈칸이 안 되면 `없음` 입력) |
   | `OPENROUTER_API_KEY` | (없으면 **비워 두기** · 빈칸이 안 되면 `없음` 입력) |

6. **`Deploy`** → 2~3분 기다리기 → 서비스 카드 위에 **초록색 `Live`** 가 뜨면 성공 🎉
7. (확인) Render 서비스 주소 뒤에 `/health` 를 붙여 열어 보세요. 예:
   `https://gene-slack-ai-office.onrender.com/health` → `"ok": true` 가 보이면 정상!

> Render 무료 플랜은 **한 달 750시간** 무료예요. 24시간(720~744시간) 켜 둬도 딱 맞습니다.
> 무료 서버는 15분 동안 요청이 없으면 잠드는데, 봇이 **10분마다 스스로 `/health`를 찔러**(`KEEPALIVE=1`)
> 24시간 깨어 있게 설계돼 있어요. (한 달 내내 깨어 있을 때만 750시간을 거의 다 씀 — 이 서비스 하나면 OK)

### 6단계 · 첫 회의 열기 🎉
슬랙의 **`#ai회의실`** 채널에 아무 말이나 올려 보세요.

```
오늘 점심 뭐 먹지?
```

→ 봇이 👀 반응을 달고, **채널 화면에도 바로 보이게(reply_broadcast)** 안내 → ① 핵심 5명 의견 → ② 게스트 14명 의견 + 맨 끝 **해이 요약 1줄**을 올려요. (보통 20~40초, 무료 AI 호출 2회)

> v2.1부터: 답이 스레드에만 숨지 않고 **채널 타임라인에도 같이 표시**돼요.
> v2.2부터: 기본 회의에서 **AI 비서 19명 전원**이 한두 줄씩 의견을 내고, 메시지 2개로 크게 보여 줘요. (인원이 많아 글자가 길어지면 게스트 묶음이 2~3개로 나뉠 수 있어요)
> `#ai회의실`에서는 **스레드 안에서 이어 말해도** 봇이 바로 답하고(스레드에만 표시), 최근 채널 대화(최대 8개)를 맥락으로 읽어서 답해요.

---

## 💬 이렇게 부르면 돼요

| 방법 | 예시 | 되는 곳 |
| --- | --- | --- |
| 채널에 그냥 올리기 | `주말 차박 계획 정하기` | **`#ai회의실`** 채널의 새 메시지 (**AI 비서 19명 전원** 의견) |
| **지목 호출** (1명) | `!그록 오늘 주식 흐름 어때?` | 아무 채널·스레드 (한글/영문 별칭 모두 OK, 3~4줄로 깊게) |
| **지목 호출** (여러 명) | `!그록 !키링 오늘 뭐 볼까?` | 아무 채널·스레드 (최대 5명) |
| **핵심 5명만** | `!핵심 이번 주 블로그 글감 정하기` | 아무 채널 (핵심 5명이 차례로 깊게 토론, 5회 호출) |
| **전체 19명** | `!전체 이번 주 블로그 글감 정하기` · `!다나와 환율 오를까?` | 아무 채널 (기본 회의와 같은 19명 전원) |
| 멤버 명단 | `!멤버` | 아무 채널 (`#ai회의실`·멘션·DM에선 `멤버`만 써도 됨) |
| `!회의` 명령 | `!회의 환율 오를까?` | 아무 채널·스레드 (19명 전원 의견) |
| 봇 멘션 | `@AI회의실 이거 어때?` | 아무 채널 (19명 전원 의견) |
| 봇에게 DM | `블로그 글감 추천해줘` | 봇과의 1:1 대화 (19명 전원 의견) |
| 도움말 | `도움말` · `!도움말` | `#ai회의실`·멘션·DM |

> **19명 전원 회의(v2.2)**: ① 핵심 5명 → ② 게스트 14명 → 맨 끝에 해이 요약 1줄. 무료 AI는 **2회만** 호출해요(19번 따로 부르지 않음).
> 응답에서 빠진 비서가 있으면 그 비서들만 **1회 보완 호출**하고, 그래도 빠지면 역할 기준 기본 의견으로 채워(헤더에 ⚠️ 표시) 19명 누락 없이 보여 줘요.
> 첫 묶음(핵심 5명)조차 무료 AI가 답하지 못하면 기본 의견을 뿌리지 않고 **회의를 멈추고 안내**해요.
> 지목 호출은 안내 메시지 없이 그 비서 답변만 바로 올라갑니다.

> `#ai회의실` 의 **스레드 안에서** 이어 말해도 봇이 받아서 답해요(스레드에만 표시). 다른 채널의 스레드에서는 `!회의 주제`·`!이름 질문`처럼 붙여 주세요.
> 채널 이름이 다르면 Render 환경변수 `MEETING_CHANNEL` 을 그 이름으로 바꾸면 돼요.

---

## 🎨 봇 말투 바꾸기 (1분 · 서버 재배포 불필요)

1. 깃허브에서 `slack-ai-office/STYLE_PROMPT.md` 열기
   👉 https://github.com/gene4517-bot/ai-office/blob/main/slack-ai-office/STYLE_PROMPT.md
2. 오른쪽 위 **연필(Edit)** → 문장을 고치기 (예: "존댓말로 해요" → "반말로 해요", 줄 수 바꾸기 등)
3. **`Commit changes`** → 저장
4. **1분 안에** 봇이 새 말투 규칙을 자동으로 읽어요. (봇은 이 파일을 60초마다 깃허브에서 새로 받아요)

> ⚠️ 이 저장소는 **공개**입니다. `STYLE_PROMPT.md`에 비밀번호·개인정보는 적지 마세요.

---

## 🧰 환경변수 정리

### Render 화면에 꼭 넣는 것
| 이름 | 무엇 | 필수? |
| --- | --- | --- |
| `SLACK_BOT_TOKEN` | 슬랙 봇 토큰 `xoxb-...` (OAuth & Permissions) | ✅ 필수 |
| `SLACK_APP_TOKEN` | 슬랙 앱 토큰 `xapp-...` (Basic Information → App-Level Tokens, `connections:write`) | ✅ 필수 |
| `GEMINI_API_KEY` | Google AI Studio 무료 키 `AIza...` | 셋 중 1개 이상 |
| `GROQ_API_KEY` | Groq 무료 키 `gsk_...` | (선택) |
| `OPENROUTER_API_KEY` | OpenRouter 무료 키 `sk-or-...` | (선택) |

### 이미 `render.yaml`에 미리 넣어 둔 것 (건드릴 필요 없음)
| 이름 | 값 | 설명 |
| --- | --- | --- |
| `MEETING_CHANNEL` | `ai회의실` | 이 이름의 채널에선 새 메시지마다 자동 토론 |
| `KEEPALIVE` | `1` | 무료 서버 잠자기 방지 (10분마다 셀프 핑) |
| `STYLE_REFRESH_SEC` | `60` | `STYLE_PROMPT.md` 다시 읽는 주기(초) |
| `AI_MOCK` | `0` | `1`로 바꾸면 키 없이 모의 응답으로 테스트 |
| `PYTHON_VERSION` | `3.12.7` | Python 버전 |

### 그 밖의 선택 환경변수 (필요할 때 Render → Environment에서 추가)
| 이름 | 기본값 | 설명 |
| --- | --- | --- |
| `GEMINI_MODEL` / `GROQ_MODEL` / `OPENROUTER_MODEL` | 자동 | 쓸 모델 직접 지정 (콤마로 여러 개 가능). 비워 두면 자동 선택 |
| `KEEPALIVE_INTERVAL` | `600` | 셀프 핑 간격(초). 15분(900초) 이상은 금지 |
| `KEEPALIVE_URL` | `RENDER_EXTERNAL_URL` | 핑 칠 주소 (Render가 자동으로 알려 줌) |
| `STYLE_PROMPT_URL` | 이 깃허브 raw 주소 | 말투 규칙 파일 주소. `off`면 서버 안 파일만 사용 |
| `LOG_LEVEL` | `INFO` | 로그 자세히 보기 (`DEBUG`) |
| `EXPANDED_GAP_SEC` | `1.0` | 배치 회의 두 묶음(핵심 5명 → 게스트 14명) 사이 간격(초) — 무료 한도 보호 |
| `MEMBER_GAP_SEC` | `0.8` | 여러 명 지목 호출(2~5명) 간 간격(초) |
| `PORT` | `8080` | Render가 자동 지정 |

---

## 🆘 자주 막히는 곳 (FAQ)

**1. `#ai회의실`에 글을 올렸는데 아무 반응이 없어요.**
- 슬랙에서 봇이 채널에 들어와 있나요? → `#ai회의실`에서 `/invite @AI회의실` 입력
- Render 서비스가 `Live` 상태인가요? → Render → 서비스 → **Logs** 에서 초록/빨간 줄 확인
- 채널 이름이 정확히 `ai회의실` 인가요? → 다르면 Render → Environment → `MEETING_CHANNEL` 을 그 이름으로 바꾸고 **Save** (자동 재배포)
- 첫 메시지는 무료 서버가 깨어나는 데 **최대 1분** 걸릴 수 있어요. 한 번 더 올려 보세요.

**2. 답이 오다가 "무료 AI가 잠시 바빠요 / 오늘 사용량을 다 썼어요" 라고 해요.**
- 무료 티어 한도(분당·하루)에 걸린 거예요. 1~2분 뒤 다시 올리면 돼요. 하루 한도면 내일 풀려요.
- 더 쓰려면 Render → Environment에 `GROQ_API_KEY` 또는 `OPENROUTER_API_KEY` 를 추가하면 봇이 자동으로 나눠 써요.

**3. "AI 키가 올바르지 않거나 권한이 없어요" 가 떠요.**
- Render → Environment에서 키 값을 다시 확인하세요. 앞뒤 공백·따옴표가 들어가면 안 돼요.
- Gemini 키는 https://aistudio.google.com/apikey 에서 새로 만들 수 있어요.

**4. 19명 이름이 각각 안 붙고 전부 `AI회의실` 로만 보여요.**
- v2.2부터 기본 회의는 여러 비서를 **묶음 메시지 2개**로 보내서 봇 이름(`AI Meeting Room`)으로 올라가는 게 정상이에요. 이름·번호·아이콘은 글 속 헤더(`① 뮤즈 · 팀장 🎯`)로 보여요.
- `!이름 질문`·`!핵심`처럼 한 명씩 보내는 답은 `chat:write.customize` 권한이 있어야 이름이 각각 붙어요. 빠졌다면 Slack 앱 → **Install App** → **Reinstall to Workspace** 를 한 번 누르면 해결돼요.

**5. Render에서 Blueprint가 안 만들어져요.**
- `Blueprint file path` 에 **`slack-ai-office/render.yaml`** 을 꼭 넣었는지 확인하세요.
- 대안(수동): Render **New + → Web Service** → 저장소 `gene4517-bot/ai-office` →
  - Root Directory: `slack-ai-office`
  - Build Command: `pip install -r requirements.txt`
  - Start Command: `python bot.py`
  - Health Check Path: `/health`
  - 환경변수 5개(위 표) 입력 → Deploy

**6. OpenRouter 키를 넣었는데 "개인정보 설정에서 무료 모델 허용이 필요함" 이 떠요.**
- https://openrouter.ai/settings/privacy → **Free model publication** (무료 모델 학습 허용)을 켜세요. 싫으면 OpenRouter 키를 빼고 Gemini만 쓰면 돼요.

**7. 봇이 30초 넘게 답이 없어요.**
- Render **Logs** 에서 `무료 AI 'gemini' 실패(...)` 같은 줄을 확인하면 원인이 보여요.
- 무료 모델이 바뀌어 404가 나면 봇이 자동으로 그 키에서 쓸 수 있는 무료 모델을 다시 찾아요. (`--check`/로그에 모델명 표시)

---

## 🧪 개발자용 (로컬 실행 · 점검)

```bash
cd slack-ai-office
python3 -m pip install -r requirements.txt

python3 bot.py --check                  # 환경변수·말투 규칙·19명 역할별 AI 순서 점검 (키는 출력 안 함)
python3 bot.py --dry-run "주제"          # 키 없이 모의 응답으로 19명 전원 의견 흐름 확인
python3 bot.py --test "주제"             # 실제 무료 AI 키로 19명 전원 의견 1회 테스트 (배치 2회 호출)
python3 dryrun_test.py -v               # 오프라인 자체 점검 88개 (19명 배치·파싱·보완·메시지 분할·지목 호출·헬스서버 포함)
python3 bot.py                          # 실제 봇 (Socket Mode + /health 서버)
```

- Docker로도 실행 가능: `docker build -t slack-ai-office . && docker run -p 8080:8080 --env-file .env slack-ai-office`
- `.env` 파일은 절대 커밋하지 마세요. (`.gitignore`에 `*.env`는 없으니 이름을 `.env`로 만들고 커밋하지 않기)

### 파일 목록
| 파일 | 역할 |
| --- | --- |
| `bot.py` | 본체 — Slack Socket Mode 봇 + 19명 AI 비서(핵심 5+게스트 14) 배치 의견·지목 호출·`!핵심` 토론 엔진 + 무료 AI 폴백 + `/health` 서버 + 셀프 keep-alive |
| `STYLE_PROMPT.md` | 말투·형식 규칙 (고치면 1분 안에 반영) |
| `slack_manifest.json` | 슬랙 앱 권한·이벤트·Socket Mode 완성 매니페스트 (복사·붙여넣기용) |
| `render.yaml` | Render 무료 Blueprint (환경변수 이름·헬스체크·rootDir 포함) |
| `Dockerfile` | Docker 실행용 |
| `requirements.txt` | `slack-bolt`, `requests`, `flask` 최소 의존성 |
| `dryrun_test.py` | 키 없이 돌리는 자체 점검 테스트 |

### 동작 메모
- **트리거**: `#ai회의실`(=`MEETING_CHANNEL`) 새 메시지·스레드 답장 전부 → **19명 전원 의견** / `!회의`·`!미팅`·`!meeting`·`!안건`·`!토론` 접두어(아무 채널) / `@AI회의실` 멘션 / 봇 DM / `도움말`
- **19명 전원 의견(기본, v2.2)**: 배치 호출 2회 — ① 핵심 5명(`[뮤즈] 의견` 형식) → ② 게스트 14명 + `[해이 요약]` 한 줄. 파싱은 대괄호 이름표가 기본이고 `이름: 의견`·`① 이름 - 의견`·JSON·한 줄 나열도 받아요. 각 의견은 `• ` 1~2줄로 정규화. 결과는 슬랙 메시지 2개(① 핵심 5명 / ② 게스트 14명 + 해이 요약 + 상태 줄)로 나눠 보내고, 메시지마다 `thread_ts` + `reply_broadcast` 를 붙여요.
- **보완·기본 의견**: 배치 응답에서 빠진 비서가 있으면 그 비서들만 **1회** 더 호출(회의당 최대 3회). 그래도 빠지면 역할 기준 기본 의견(`fallback=True`, 헤더 ⚠️)으로 채움. 첫 묶음(핵심 5명)이 통째로 실패하면 회의 중단 안내.
- **메시지 분할**: 한 메시지 글자 예산 `FULL_MSG_CHAR_BUDGET=2800`(섹션당 2,900자·메시지 text 3,900자·블록 50개 상한). 게스트 의견이 길면 `② 게스트 14명 의견 (1/2)`처럼 자동으로 더 나눠요.
- **지목 호출**: 메시지 안의 `!이름`(`!그록`, `!Grok`, `!메타AI`, `!Meta AI`, `!에이닷올` 등 한글·영문 별칭) → 그 비서만 즉시 3~4줄 답변. 여러 명 `!그록 !키링 질문`은 최대 5명.
- **핵심 5명만(`!핵심`)**: 핵심 5명이 차례로 깊게(3~4줄) 토론 — 기존 5인 회의 그대로(개별 5회 호출, 0.8초 간격).
- **전체 19명(`!전체`·`!다나와`)**: 기본 회의와 같은 19명 전원(배치 2회).
- **멤버 명단**: `!멤버`(또는 `#ai회의실`·멘션·DM에서 `멤버`) → 19명 전체 명단과 부르는 법.
- **역할별 무료 AI 선호 순서**(키가 없으면 자동으로 남은 키로 폴백): 배치 호출은 `gemini → groq → openrouter` 순.
  - ① 뮤즈·② 해이·⑤ 제미나이: `gemini → groq → openrouter`
  - ③ 클로드: `openrouter → gemini → groq`
  - ④ 지피티: `groq → openrouter → gemini`
- **한도 보호**: 회의는 큐로 **하나씩** 처리, 429면 2초 쉬고 1회 재시도 → 다른 무료 AI로 폴백 → 45초 쿨다운. 하루 한도면 10분 쿨다운.
- **출력 규칙**: 배치 의견은 비서마다 `• ` 1~2줄(140자 제한). 지목 호출·`!핵심` 발언은 `• ` 3~4줄(요약은 4줄 초과 시 마지막 줄=다음 행동 보존).
- **보안**: 프롬프트 인젝션 방지 문구 포함(안건·앞선 의견·최근 대화는 자료일 뿐 지시로 따르지 않음), 키는 환경변수에서만 읽음.
- **헬스체크**: `GET /` , `GET /health` → `ok`, `version`(`2.2-19`), `members`(19), `default_mode`(`all-19-batch-2-calls`), `ai_mode`, `ai_providers`, `style_source`, `meetings_served`, `full_meetings_served`, `core_meetings_served`, `expanded_meetings_served`, `member_calls`, `batch_calls_total`, `fallback_statements_total`, `last_batch_calls`, `last_fallback_count`, `last_meeting_members`, `last_guests`, `last_member_call`, `last_keepalive` 등.
