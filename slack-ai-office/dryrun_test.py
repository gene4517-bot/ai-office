#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gene 슬랙 AI 회의실 — 키 없이 돌려보는 자체 점검 (오프라인 드라이런)

실행:
  python3 dryrun_test.py -v

확인하는 것:
  1. slack_manifest.json 형식·권한·이벤트
  2. STYLE_PROMPT.md 로딩
  3. 무료 AI 키 1개만 있을 때도 5역할 모두 그 키로 폴백되는지
  4. Gemini / Groq / OpenRouter 응답 파싱·모델 폴백·한도 오류 처리 (가짜 세션)
  5. 5인 토론 흐름 + 개조식 3~4줄 정규화 + 실패 시 중단 처리
  6. 슬랙 트리거 문구 처리
  7. 헬스 서버(/health) 응답
  8. CLI(--check / --dry-run) 동작
  9. 코드에 진짜 키·토큰이 하드코딩되어 있지 않은지
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["STYLE_PROMPT_URL"] = "off"  # 테스트 중에는 네트워크를 타지 않는다
os.environ.setdefault("LOG_LEVEL", "WARNING")
sys.path.insert(0, str(HERE))

import bot  # noqa: E402


class FakeResponse:
    def __init__(self, status_code: int = 200, json_data: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.text = text or json.dumps(self._json, ensure_ascii=False)

    def json(self):
        return self._json


class FakeSession:
    def __init__(self, post_handler=None, get_handler=None):
        self.posts: list[tuple[str, dict]] = []
        self.gets: list[tuple[str, dict]] = []
        self.post_handler = post_handler
        self.get_handler = get_handler

    def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        return self.post_handler(url, kwargs)

    def get(self, url, **kwargs):
        self.gets.append((url, kwargs))
        return self.get_handler(url, kwargs)


def gemini_ok(text: str) -> FakeResponse:
    return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


def groq_ok(text: str) -> FakeResponse:
    return FakeResponse(200, {"choices": [{"message": {"role": "assistant", "content": text}}]})


class ManifestTests(unittest.TestCase):
    def test_manifest_is_valid_and_complete(self):
        manifest = json.loads((HERE / "slack_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["_metadata"]["major_version"], 1)
        self.assertTrue(manifest["settings"]["socket_mode_enabled"])
        self.assertNotIn("request_url", manifest["settings"]["event_subscriptions"])

        events = manifest["settings"]["event_subscriptions"]["bot_events"]
        for ev in ("app_mention", "message.channels", "message.groups", "message.im"):
            self.assertIn(ev, events)

        scopes = manifest["oauth_config"]["scopes"]["bot"]
        for sc in (
            "app_mentions:read", "chat:write", "chat:write.customize",
            "channels:history", "channels:read", "groups:history", "groups:read",
            "im:history", "im:read", "im:write", "reactions:write",
        ):
            self.assertIn(sc, scopes)
        self.assertEqual(len(scopes), len(set(scopes)), "권한 중복 없음")
        self.assertTrue(manifest["features"]["bot_user"]["always_online"])


class StyleTests(unittest.TestCase):
    def test_local_style_prompt_loaded(self):
        text, source = bot.load_style_prompt(force=True, use_remote=False)
        self.assertEqual(source, "local")
        self.assertIn("개조식", text)
        self.assertIn("사적", text)
        self.assertIn("3~4줄", text)
        self.assertGreater(len(text), 80)

    def test_builtin_fallback(self):
        old = bot.STYLE_FILE
        try:
            bot.STYLE_FILE = HERE / "없는파일.md"
            text, source = bot.load_style_prompt(force=True, use_remote=False)
            self.assertEqual(source, "builtin")
            self.assertIn("•", text)
        finally:
            bot.STYLE_FILE = old


class ProviderOrderTests(unittest.TestCase):
    def test_single_key_covers_all_five_roles(self):
        for key in ("gemini", "groq", "openrouter"):
            for role in bot.ROLES:
                self.assertEqual(bot.provider_order(role, [key]), [key], f"{role.name} / {key}")

    def test_three_keys_prefer_mapped_provider(self):
        avail = ["gemini", "groq", "openrouter"]
        self.assertEqual(bot.provider_order(bot.ROLE_BY_KEY["muse"], avail)[0], "gemini")
        self.assertEqual(bot.provider_order(bot.ROLE_BY_KEY["claude"], avail)[0], "openrouter")
        self.assertEqual(bot.provider_order(bot.ROLE_BY_KEY["gpt"], avail)[0], "groq")
        self.assertEqual(bot.provider_order(bot.ROLE_BY_KEY["gemini"], avail)[0], "gemini")
        # 선호 키가 없으면 남은 키로 폴백
        self.assertEqual(bot.provider_order(bot.ROLE_BY_KEY["gpt"], ["gemini"]), ["gemini"])
        self.assertEqual(bot.provider_order(bot.ROLE_BY_KEY["claude"], ["groq", "gemini"]), ["gemini", "groq"])

    def test_build_pool_ignores_blank_and_placeholder(self):
        env = {
            "GEMINI_API_KEY": "   ",
            "GROQ_API_KEY": "없음",
            "OPENROUTER_API_KEY": "sk-or-v1-abcdefghijklmnop",
        }
        pool = bot.build_pool(env)
        self.assertEqual(pool.available(), ["openrouter"])

    def test_pool_order_for_with_only_gemini(self):
        pool = bot.ProviderPool({"gemini": bot.GeminiProvider("AIzaTESTKEY123456")})
        for role in bot.ROLES:
            self.assertEqual(pool.order_for(role), ["gemini"])


class ProviderParsingTests(unittest.TestCase):
    def test_gemini_model_fallback_and_thought_filter(self):
        def handler(url, kw):
            if "gemini-3.5-flash-lite" in url:
                return FakeResponse(404, {"error": {"code": 404, "message": "models/gemini-3.5-flash-lite is not found"}})
            if "gemini-3.1-flash-lite" in url:
                return FakeResponse(200, {"candidates": [{"content": {"parts": [
                    {"text": "생각 중...", "thought": True},
                    {"text": "• 결론: A안이 좋아요\n• 이유: 0원이라 부담이 없어요"},
                ]}}]})
            return FakeResponse(500, {"error": "unexpected"})

        session = FakeSession(post_handler=handler)
        p = bot.GeminiProvider("AIzaTESTKEY123456", session=session)
        text, model = p.generate("system", "user")
        self.assertEqual(model, "gemini-3.1-flash-lite")
        self.assertEqual(text, "• 결론: A안이 좋아요\n• 이유: 0원이라 부담이 없어요")
        self.assertNotIn("생각 중", text)
        # 성공한 모델을 기억해 다음 호출은 바로 그 모델로 간다
        p.generate("system", "user")
        self.assertIn("gemini-3.1-flash-lite", session.posts[-1][0])
        # 요청 본문에 시스템 프롬프트와 사용자 프롬프트가 들어갔다
        body = session.posts[-1][1]["json"]
        self.assertIn("system_instruction", body)
        self.assertEqual(body["contents"][0]["parts"][0]["text"], "user")

    def test_gemini_discovery_when_all_default_models_404(self):
        def handler(url, kw):
            if url.endswith("/models"):
                return FakeResponse(200, {"models": [
                    {"name": "models/gemini-3.1-pro-preview", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
                    {"name": "models/gemini-4.2-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-4.0-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-2.0-flash-image", "supportedGenerationMethods": ["generateContent"]},
                ]})
            if "gemini-4.0-flash-lite" in url:
                return gemini_ok("• 좋아요")
            return FakeResponse(404, {"error": {"message": "not found"}})

        session = FakeSession(post_handler=handler, get_handler=handler)
        p = bot.GeminiProvider("AIzaTESTKEY123456", session=session)
        text, model = p.generate("s", "u")
        self.assertEqual(text, "• 좋아요")
        self.assertEqual(model, "gemini-4.0-flash-lite")  # lite + 최신 버전 우선
        self.assertEqual(len(session.gets), 1)

    def test_gemini_rate_limit_and_quota_and_auth(self):
        cases = [
            (FakeResponse(429, {"error": {"status": "RESOURCE_EXHAUSTED", "message": "Rate limit per minute"}}), "rate_limit"),
            (FakeResponse(429, {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota exceeded for per day"}}), "quota"),
            (FakeResponse(400, {"error": {"message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}), "auth"),
        ]
        for resp, kind in cases:
            p = bot.GeminiProvider("AIzaTESTKEY123456", session=FakeSession(post_handler=lambda u, k, r=resp: r))
            with self.assertRaises(bot.ProviderError) as ctx:
                p.generate("s", "u")
            self.assertEqual(ctx.exception.kind, kind)

    def test_groq_parse_and_defaults(self):
        seen = {}

        def handler(url, kw):
            seen["url"] = url
            seen["body"] = kw["json"]
            return groq_ok("• 실행: 오늘 바로 가능해요\n• 리스크: 무료 한도")

        p = bot.GroqProvider("gsk_TESTKEY1234567890", session=FakeSession(post_handler=handler))
        text, model = p.generate("sys", "usr", 0.5, 900)
        self.assertEqual(model, "openai/gpt-oss-120b")
        self.assertIn("• 실행", text)
        self.assertEqual(seen["url"], "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(seen["body"]["messages"][0]["role"], "system")
        self.assertEqual(seen["body"]["max_tokens"], 900)
        self.assertTrue(seen["body"]["model"].startswith("openai/gpt-oss"))

    def test_groq_discovery_skips_non_chat_models(self):
        def handler(url, kw):
            if url.endswith("/models"):
                return FakeResponse(200, {"data": [
                    {"id": "whisper-large-v3"},
                    {"id": "meta-llama/llama-prompt-guard-2-22m"},
                    {"id": "openai/gpt-oss-safeguard-20b"},
                    {"id": "llama-3.4-70b"},
                ]})
            if "llama-3.4-70b" in kw["json"]["model"]:
                return groq_ok("• 대안이에요")
            return FakeResponse(404, {"error": {"message": "model not found"}})

        p = bot.GroqProvider("gsk_TESTKEY1234567890", session=FakeSession(post_handler=handler, get_handler=handler))
        text, model = p.generate("s", "u")
        self.assertEqual(model, "llama-3.4-70b")
        self.assertEqual(text, "• 대안이에요")
        self.assertEqual(len(p.session.gets), 1)

    def test_openrouter_parse_and_temperature_retry(self):
        calls = {"n": 0}

        def handler(url, kw):
            calls["n"] += 1
            if calls["n"] == 1:
                return FakeResponse(400, {"error": {"message": "temperature is not supported for this model"}})
            return FakeResponse(200, {"choices": [{"message": {"content": "• 분석: 장점이 커요"}}]})

        p = bot.OpenRouterProvider("sk-or-v1-abcdefghijklmnop", session=FakeSession(post_handler=handler))
        text, model = p.generate("s", "u", 0.4, 700)
        self.assertEqual(model, "openrouter/free")
        self.assertEqual(text, "• 분석: 장점이 커요")
        self.assertEqual(calls["n"], 2)

    def test_openrouter_privacy_error_is_auth(self):
        resp = FakeResponse(404, {"error": {"message": "No endpoints found matching your data policy (Free model publication)"}})
        p = bot.OpenRouterProvider("sk-or-v1-abcdefghijklmnop", session=FakeSession(post_handler=lambda u, k: resp))
        with self.assertRaises(bot.ProviderError) as ctx:
            p.generate("s", "u")
        self.assertEqual(ctx.exception.kind, "auth")

    def test_openrouter_discovery_filters_free_text_models(self):
        def handler(url, kw):
            if url.endswith("/models"):
                return FakeResponse(200, {"data": [
                    {"id": "google/lyria-4", "architecture": {"output_modalities": ["audio"]}},
                    {"id": "x/paid-model", "architecture": {"output_modalities": ["text"]}},
                    {"id": "google/gemma-4-31b-it:free", "architecture": {"output_modalities": ["text"]}},
                    {"id": "deepseek/deepseek-v5:free", "architecture": {"output_modalities": ["text"]}},
                ]})
            if "deepseek/deepseek-v5:free" in kw["json"]["model"]:
                return FakeResponse(200, {"choices": [{"message": {"content": "• 발견 성공"}}]})
            return FakeResponse(404, {"error": {"message": "No endpoints found"}})

        p = bot.OpenRouterProvider("sk-or-v1-abcdefghijklmnop", session=FakeSession(post_handler=handler, get_handler=handler))
        text, model = p.generate("s", "u")
        self.assertEqual(model, "deepseek/deepseek-v5:free")
        self.assertEqual(text, "• 발견 성공")


class PoolTests(unittest.TestCase):
    def test_fallback_when_preferred_provider_is_rate_limited(self):
        limit = FakeResponse(429, {"error": {"message": "Rate limit per minute exceeded"}})
        or_provider = bot.OpenRouterProvider(
            "sk-or-v1-abcdefghijklmnop", session=FakeSession(post_handler=lambda u, k: limit)
        )
        gemini = bot.GeminiProvider(
            "AIzaTESTKEY123456", session=FakeSession(post_handler=lambda u, k: gemini_ok("• 결론: 폴백 성공"))
        )
        pool = bot.ProviderPool({"openrouter": or_provider, "gemini": gemini})
        sleeps: list[float] = []
        text, name, model = pool.complete(
            bot.ROLE_BY_KEY["claude"], "sys", "usr", sleep_fn=lambda s: sleeps.append(s)
        )
        self.assertEqual(name, "gemini")
        self.assertEqual(text, "• 결론: 폴백 성공")
        self.assertIn(2.0, sleeps)  # 한도 초과 시 잠깐 쉬고 한 번 더 시도
        # 한도 걸린 openrouter는 잠시 쿨다운 → 다음 역할은 바로 gemini
        order_live = [n for n in pool.order_for(bot.ROLE_BY_KEY["claude"]) if not pool._cooling(n)]
        self.assertEqual(order_live, ["gemini"])

    def test_all_providers_cooled_raises_rate_limit_fast(self):
        limit = FakeResponse(429, {"error": {"message": "Rate limit per minute"}})
        pool = bot.ProviderPool({
            "gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=FakeSession(post_handler=lambda u, k: limit))
        })
        with self.assertRaises(bot.ProviderError) as c1:
            pool.complete(bot.ROLES[0], "s", "u", sleep_fn=lambda s: None)
        self.assertEqual(c1.exception.kind, "rate_limit")
        with self.assertRaises(bot.ProviderError) as c2:
            pool.complete(bot.ROLES[1], "s", "u", sleep_fn=lambda s: None)
        self.assertEqual(c2.exception.kind, "rate_limit")


class MeetingFlowTests(unittest.TestCase):
    def test_dry_run_five_roles_and_bullet_format(self):
        engine = bot.MeetingEngine(None, mock=True)
        result = engine.run("이번 주 블로그 글감 정하기")
        self.assertFalse(result.aborted)
        self.assertTrue(result.mock)
        self.assertEqual([s.role.name for s in result.statements], ["뮤즈", "해이", "클로드", "지피티", "제미나이"])
        for st in result.statements:
            self.assertTrue(st.ok)
            self.assertTrue(3 <= len(st.lines) <= 4, f"{st.role.name}: {len(st.lines)}줄")
            for line in st.lines:
                self.assertTrue(line.startswith("• "), line)
                self.assertLessEqual(len(line), 145)
            self.assertEqual(st.provider, "mock")
        summary = result.summary
        self.assertIsNotNone(summary)
        self.assertIn("결론", summary.text)
        self.assertIn("다음 행동", summary.text)
        self.assertEqual(result.style_source, "local")

    def test_on_statement_callback_order(self):
        engine = bot.MeetingEngine(None, mock=True)
        seen: list[tuple[str, bool]] = []
        engine.run("테스트 안건", lambda st, is_sum: seen.append((st.role.name, is_sum)))
        self.assertEqual([n for n, _ in seen], ["뮤즈", "해이", "클로드", "지피티", "제미나이"])
        self.assertEqual([i for _, i in seen], [False, False, False, False, True])

    def test_empty_agenda_is_aborted(self):
        engine = bot.MeetingEngine(None, mock=True)
        result = engine.run("   ")
        self.assertTrue(result.aborted)
        self.assertEqual(result.statements, [])

    def test_engine_with_real_pool_normalizes_to_four_lines(self):
        long_reply = "1. 첫째 줄이에요\n2. 둘째 줄이에요\n3. 셋째 줄이에요\n4. 넷째 줄이에요\n5. 마지막 다음 행동"

        def handler(url, kw):
            if "gemini" in url:
                return gemini_ok(long_reply)
            return groq_ok(long_reply)

        pool = bot.ProviderPool({
            "gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=FakeSession(post_handler=handler)),
            "groq": bot.GroqProvider("gsk_TESTKEY1234567890", session=FakeSession(post_handler=handler)),
        })
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        result = engine.run("주제", sleep_fn=lambda s: None)
        self.assertFalse(result.aborted)
        self.assertEqual(len(result.statements), 5)
        for st in result.statements:
            self.assertEqual(len(st.lines), 4, st.role.name)
            self.assertTrue(all(line.startswith("• ") for line in st.lines))
        # 요약(제미나이)은 4줄로 줄일 때 '마지막 줄(다음 행동)'을 살린다
        self.assertIn("마지막 다음 행동", result.summary.lines[-1])
        self.assertEqual(set(result.providers_used()), {"gemini", "groq"})

    def test_two_consecutive_failures_abort_meeting(self):
        limit = FakeResponse(429, {"error": {"message": "Rate limit per minute"}})
        pool = bot.ProviderPool({
            "gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=FakeSession(post_handler=lambda u, k: limit))
        })
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        seen: list[tuple[str, bool]] = []
        result = engine.run("주제", lambda st, s: seen.append((st.role.name, st.ok)), sleep_fn=lambda s: None)
        self.assertTrue(result.aborted)
        self.assertIsNone(result.summary)
        self.assertEqual(len(result.statements), 2)
        self.assertEqual([(n, ok) for n, ok in seen], [("뮤즈", False), ("해이", False)])
        self.assertIn("한도", result.abort_reason)

    def test_prompt_contains_role_style_and_prior_speech(self):
        transcript = [bot.Statement(role=bot.ROLES[0], text="• 안건 정리: 테스트", lines=["• 안건 정리: 테스트"], ok=True)]
        system, user = bot.build_prompts(bot.ROLE_BY_KEY["claude"], 2, "테스트 안건", transcript, "STYLE-RULES-XYZ")
        self.assertIn("클로드", system)
        self.assertIn("STYLE-RULES-XYZ", system)
        self.assertIn("안건 정리: 테스트", user)
        self.assertIn("테스트 안건", user)
        self.assertIn("3~4줄", system)

    def test_normalize_bullets(self):
        self.assertEqual(
            bot.normalize_bullets("- 하나\n* 둘\n• 셋\n4) 넷", max_lines=4),
            ["• 하나", "• 둘", "• 셋", "• 넷"],
        )
        self.assertEqual(bot.normalize_bullets("• 가 • 나 • 다"), ["• 가", "• 나", "• 다"])
        five = "\n".join(f"• {i}번" for i in range(1, 6))
        self.assertEqual(bot.normalize_bullets(five, max_lines=4), ["• 1번", "• 2번", "• 3번", "• 4번"])
        self.assertEqual(
            bot.normalize_bullets(five, max_lines=4, keep_last=True),
            ["• 1번", "• 2번", "• 3번", "• 5번"],
        )
        self.assertEqual(bot.normalize_bullets(""), [])

    def test_clean_agenda(self):
        self.assertEqual(bot.clean_agenda("  여러   공백\n줄바꿈  "), "여러 공백 줄바꿈")
        self.assertEqual(len(bot.clean_agenda("가" * 500)), 400)


class TriggerTests(unittest.TestCase):
    def test_meeting_channel_any_top_level_message(self):
        self.assertEqual(
            bot.extract_agenda("오늘 점심 뭐 먹지?", channel_name="ai회의실"),
            "오늘 점심 뭐 먹지?",
        )
        self.assertEqual(
            bot.extract_agenda("오늘 점심 뭐 먹지?", channel_name="AI-회의실"),
            "오늘 점심 뭐 먹지?",
        )
        # 스레드 답장은 자동 시작하지 않음
        self.assertIsNone(bot.extract_agenda("고마워", channel_name="ai회의실", in_thread=True))
        # 다른 명령(!)은 무시
        self.assertIsNone(bot.extract_agenda("!출석", channel_name="ai회의실"))

    def test_prefix_anywhere(self):
        self.assertEqual(bot.extract_agenda("!회의 주간 계획 정하기", channel_name="잡담"), "주간 계획 정하기")
        self.assertEqual(bot.extract_agenda("!meeting: launch plan", channel_name="general"), "launch plan")
        self.assertEqual(bot.extract_agenda("!회의", channel_name="general"), "")
        self.assertIsNone(bot.extract_agenda("그냥 잡담", channel_name="general"))

    def test_mention_and_dm(self):
        self.assertEqual(
            bot.extract_agenda("<@U123> 이거 어때?", channel_name="general", bot_mentioned=True),
            "이거 어때?",
        )
        self.assertEqual(bot.extract_agenda("블로그 글감 추천해줘", is_dm=True), "블로그 글감 추천해줘")
        self.assertEqual(bot.extract_agenda("도움말", channel_name="general"), "도움말")

    def test_clean_slack_text(self):
        raw = "<@U1> 안녕 <https://example.com|링크> &amp; <#C1|ai회의실>"
        self.assertEqual(bot.clean_slack_text(raw), "안녕 링크 (https://example.com) & #ai회의실")

    def test_blocks_and_footer(self):
        st = bot.Statement(role=bot.ROLES[4], text="• 결론: 좋아요", lines=["• 결론: 좋아요"], ok=True)
        blocks = bot.statement_blocks(st, footer="✅ 5인 토론 끝 · 12초")
        self.assertEqual(blocks[0]["type"], "section")
        self.assertIn("제미나이", blocks[0]["text"]["text"])
        self.assertIn("결론: 좋아요", blocks[0]["text"]["text"])
        self.assertEqual(blocks[1]["type"], "context")
        self.assertIn("12초", blocks[1]["elements"][0]["text"])


class FakeSlackClient:
    """슬랙 API 대신 호출 내용을 기록하는 가짜 클라이언트."""

    def __init__(self, channel_name: str = "ai회의실"):
        self.posts: list[dict] = []
        self.reactions: list[dict] = []
        self.channel_name = channel_name
        self.fail_username = False

    def chat_postMessage(self, **kw):
        if self.fail_username and "username" in kw:
            raise Exception("missing_scope: chat:write.customize")
        self.posts.append(kw)
        return {"ok": True, "ts": f"1.{len(self.posts)}"}

    def reactions_add(self, **kw):
        self.reactions.append(kw)
        return {"ok": True}

    def conversations_info(self, channel):
        return {"channel": {"name": self.channel_name}}


class SlackFlowTests(unittest.TestCase):
    def setUp(self):
        bot._channel_cache.clear()
        bot._seen.clear()

    def _runtime(self, client, status=None):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        notifier = bot.SlackNotifier(client, mock=True)
        runtime = bot.OfficeRuntime(notifier, engine, status if status is not None else {"meetings_served": 0})
        return runtime, notifier

    def test_message_event_runs_five_speaker_thread(self):
        client = FakeSlackClient("ai회의실")
        status = {"meetings_served": 0}
        runtime, notifier = self._runtime(client, status)
        event = {"channel": "C1", "ts": "111.222", "text": "오늘 점심 뭐 먹지?", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, event, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        job = runtime.queue.get_nowait()
        runtime._process(job)
        runtime.queue.task_done()

        # 시작 안내 1개 + 5명 발언 = 6개, 모두 같은 스레드에 달린다
        self.assertEqual(len(client.posts), 6)
        ack = client.posts[0]
        self.assertIn("오늘 점심 뭐 먹지?", ack["text"])
        self.assertEqual(ack["thread_ts"], "111.222")
        speakers = client.posts[1:]
        self.assertEqual(
            [p["username"] for p in speakers],
            ["🎯 뮤즈 (팀장)", "🛠️ 해이 (실행)", "🧠 클로드 (분석)", "💡 지피티 (아이디어)", "📝 제미나이 (요약)"],
        )
        for p in speakers:
            self.assertEqual(p["thread_ts"], "111.222")
            self.assertIn("blocks", p)
            self.assertIn("• ", p["blocks"][0]["text"]["text"])
        self.assertIn("드라이런", speakers[-1]["blocks"][-1]["elements"][0]["text"])
        self.assertEqual([r["name"] for r in client.reactions], ["eyes", "white_check_mark"])
        self.assertEqual(status["meetings_served"], 1)
        self.assertTrue(status["last_meeting_summary"])

    def test_bot_messages_duplicates_and_other_channels_ignored(self):
        client = FakeSlackClient("ai회의실")
        runtime, notifier = self._runtime(client)
        base = {"channel": "C1", "ts": "2.1", "text": "안건", "user": "U1", "channel_type": "channel"}
        # 봇 메시지
        bot.handle_incoming(runtime, notifier, client, {**base, "bot_id": "B1"}, source="message", bot_user_id="UBOT")
        # 봇 멘션 중복(message는 무시 → app_mention만 처리)
        m = {**base, "text": "<@UBOT> 안건"}
        bot.handle_incoming(runtime, notifier, client, m, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 0)
        # 같은 이벤트가 두 번 와도 한 번만
        bot.handle_incoming(runtime, notifier, client, base, source="message", bot_user_id="UBOT")
        bot.handle_incoming(runtime, notifier, client, base, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        # 스레드 답장은 자동 시작 안 함
        t = {**base, "ts": "2.2", "text": "고마워", "thread_ts": "1.1"}
        bot.handle_incoming(runtime, notifier, client, t, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        # 다른 채널 잡담 무시, 다른 채널의 !회의는 시작
        client.channel_name = "잡담"
        bot.handle_incoming(runtime, notifier, client, {**base, "channel": "C2", "ts": "2.3", "text": "ㅋㅋ"}, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        bot.handle_incoming(runtime, notifier, client, {**base, "channel": "C2", "ts": "2.4", "text": "!회의 새 안건"}, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 2)

    def test_help_and_empty_topic_replies(self):
        client = FakeSlackClient("ai회의실")
        runtime, notifier = self._runtime(client)
        base = {"channel": "C1", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, {**base, "ts": "3.1", "text": "도움말"}, source="message", bot_user_id="UBOT")
        self.assertIn("사용법", client.posts[-1]["text"])
        self.assertEqual(runtime.queue.qsize(), 0)
        client.channel_name = "잡담"
        bot.handle_incoming(runtime, notifier, client, {**base, "channel": "C2", "ts": "3.2", "text": "!회의"}, source="message", bot_user_id="UBOT")
        self.assertIn("안건을 같이 적어 주세요", client.posts[-1]["text"])
        self.assertEqual(runtime.queue.qsize(), 0)

    def test_app_mention_starts_meeting_in_any_channel(self):
        client = FakeSlackClient("잡담")
        runtime, notifier = self._runtime(client)
        ev = {"channel": "C9", "ts": "4.1", "text": "<@UBOT> 환율 질문", "user": "U1"}
        bot.handle_incoming(runtime, notifier, client, ev, source="app_mention", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        self.assertEqual(runtime.queue.get_nowait()["agenda"], "환율 질문")

    def test_missing_customize_scope_falls_back_to_default_name(self):
        client = FakeSlackClient()
        client.fail_username = True
        notifier = bot.SlackNotifier(client)
        ok = notifier._post("C1", "안녕", thread_ts="1.1", username="🎯 뮤즈 (팀장)", icon_emoji=":dart:")
        self.assertTrue(ok)
        self.assertFalse(notifier.custom_ok)
        self.assertEqual(len(client.posts), 1)
        self.assertNotIn("username", client.posts[0])
        self.assertNotIn("icon_emoji", client.posts[0])

    def test_aborted_meeting_notifies_thread(self):
        client = FakeSlackClient()
        limit = FakeResponse(429, {"error": {"message": "Rate limit per minute"}})
        pool = bot.ProviderPool({
            "gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=FakeSession(post_handler=lambda u, k: limit))
        })
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        notifier = bot.SlackNotifier(client, mock=False)
        runtime = bot.OfficeRuntime(notifier, engine, {"meetings_served": 0})
        runtime._process({"channel": "C1", "ts": "5.1", "thread_ts": "5.1", "agenda": "테스트", "user": "U1"})
        texts = [p["text"] for p in client.posts]
        self.assertIn("토론을 시작해요", texts[0])  # 시작 안내
        all_text = " ".join(
            p.get("text", "") + " " + json.dumps(p.get("blocks", []), ensure_ascii=False)
            for p in client.posts
        )
        self.assertIn("답을 받지 못했어요", all_text)
        self.assertIn("회의를 여기서 멈췄어요", all_text)
        self.assertNotIn("white_check_mark", [r["name"] for r in client.reactions])


class HealthAndCliTests(unittest.TestCase):
    def test_health_server(self):
        import requests

        status = {
            "started_at": bot.utc_now_iso(), "_started_epoch": 0.0, "ai_mode": "mock",
            "ai_providers": [], "meetings_served": 0,
        }
        srv = bot.start_health_server(status, 0)  # 0 = 빈 포트 자동 배정
        self.assertIsNotNone(srv)
        try:
            r = requests.get(f"http://127.0.0.1:{srv.server_port}/health", timeout=5)
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertTrue(body["ok"])
            self.assertEqual(body["ai_mode"], "mock")
            self.assertNotIn("_started_epoch", body)
            r2 = requests.get(f"http://127.0.0.1:{srv.server_port}/", timeout=5)
            self.assertEqual(r2.status_code, 200)
        finally:
            srv.shutdown()

    def test_cli_check_and_dry_run(self):
        env = dict(os.environ)
        env["STYLE_PROMPT_URL"] = "off"
        for k in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
            env.pop(k, None)
        p1 = subprocess.run([sys.executable, str(HERE / "bot.py"), "--check"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(p1.returncode, 0, p1.stderr)
        self.assertIn("점검 완료", p1.stdout)
        self.assertIn("5인 역할", p1.stdout)

        p2 = subprocess.run([sys.executable, str(HERE / "bot.py"), "--dry-run", "주말 차박 계획"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(p2.returncode, 0, p2.stderr)
        out = p2.stdout
        for name in ("뮤즈", "해이", "클로드", "지피티", "제미나이"):
            self.assertIn(name, out)
        self.assertIn("드라이런(모의 응답)", out)
        self.assertEqual(out.count("• "), 16)  # 3+3+3+3+4줄
        self.assertIn("주말 차박 계획", out)

    def test_run_slack_without_tokens_exits_2(self):
        env_backup = {k: os.environ.get(k) for k in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN")}
        try:
            os.environ["SLACK_BOT_TOKEN"] = ""
            os.environ["SLACK_APP_TOKEN"] = ""
            self.assertEqual(bot.run_slack(), 2)
        finally:
            for k, v in env_backup.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class SecurityTests(unittest.TestCase):
    def test_no_hardcoded_secrets(self):
        patterns = [
            re.compile(r"xoxb-[0-9A-Za-z]{8,}"),
            re.compile(r"xapp-[0-9A-Za-z-]{8,}"),
            re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
            re.compile(r"gsk_[0-9A-Za-z]{20,}"),
            re.compile(r"sk-or-v1-[0-9a-f]{20,}"),
        ]
        files = ["bot.py", "render.yaml", "Dockerfile", "requirements.txt", "slack_manifest.json"]
        for name in files:
            content = (HERE / name).read_text(encoding="utf-8")
            for pat in patterns:
                self.assertIsNone(pat.search(content), f"{name} 에 실제 키처럼 보이는 값이 있음: {pat.pattern}")

    def test_render_yaml_mentions_env_names(self):
        text = (HERE / "render.yaml").read_text(encoding="utf-8")
        for key in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "GEMINI_API_KEY", "GROQ_API_KEY",
                    "OPENROUTER_API_KEY", "rootDir: slack-ai-office", "healthCheckPath: /health", "plan: free"):
            self.assertIn(key, text)

    def test_dockerfile_and_requirements(self):
        df = (HERE / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("python:3.12", df)
        self.assertIn("bot.py", df)
        req = (HERE / "requirements.txt").read_text(encoding="utf-8")
        for pkg in ("slack-bolt", "requests", "flask"):
            self.assertIn(pkg, req)


if __name__ == "__main__":
    unittest.main(verbosity=2)
