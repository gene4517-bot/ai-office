# gene 슬랙 AI 회의실 — Docker 실행용 (Render Docker 서비스 / 로컬 테스트 겸용)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8080

# 환경변수는 이미지에 넣지 않습니다. (SLACK_BOT_TOKEN, SLACK_APP_TOKEN, GEMINI_API_KEY 등은 실행 시 주입)
CMD ["python", "bot.py"]
