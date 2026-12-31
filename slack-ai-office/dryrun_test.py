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
        # v2.1: 겹친 불릿 정리 + 낱말 사이 불릿 복구
        self.assertEqual(
            bot.normalize_bullets("• • 오늘 시작해요\n• • 30분이면 돼요"),
            ["• 오늘 시작해요", "• 30분이면 돼요"],
        )
        self.assertEqual(
            bot.normalize_bullets("• 결론: 먼저 해봐요. • 다음 행동: 속• 도가 안 나면 포맷"),
            ["• 결론: 먼저 해봐요.", "• 다음 행동: 속도가 안 나면 포맷"],
        )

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
        # v2.1: 스레드 답장도 받아서 답한다 (예전에는 그냥 버려서 무반응처럼 보였음)
        self.assertEqual(
            bot.extract_agenda("고마워", channel_name="ai회의실", in_thread=True),
            "고마워",
        )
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


class MemberRosterTests(unittest.TestCase):
    """AI 비서 19명 명단·아이콘·역할·별칭."""

    def test_nineteen_members_registered(self):
        self.assertEqual(len(bot.ROLES), 5)
        self.assertEqual(len(bot.GUEST_ROLES), 14)
        self.assertEqual(len(bot.ALL_ROLES), 19)
        self.assertEqual(len(bot.ROLE_BY_KEY), 19)
        self.assertEqual(len({r.name for r in bot.ALL_ROLES}), 19)
        self.assertEqual(len({r.key for r in bot.ALL_ROLES}), 19)
        self.assertEqual([r.name for r in bot.ROLES], ["뮤즈", "해이", "클로드", "지피티", "제미나이"])
        self.assertEqual(
            [r.name for r in bot.GUEST_ROLES],
            ["큐", "부이", "버디", "런유어", "젠에이", "그록", "마누스",
             "인스팅트", "하크", "키링", "메타AI", "클릭", "에이닷올", "버드"],
        )
        self.assertEqual([r.emoji for r in bot.ROLES], ["🎯", "🛠️", "🧠", "💡", "📝"])
        self.assertEqual(
            [r.emoji for r in bot.GUEST_ROLES],
            ["🔵", "🥝", "😊", "🤖", "🎨", "⚡", "✋", "🧭", "📢", "🔑", "🌀", "🖱️", "🇰🇷", "🕊️"],
        )
        for r in bot.ALL_ROLES:
            self.assertTrue(r.title and r.task and r.directive, r.name)
            self.assertTrue(r.slack_emoji.startswith(":") and r.slack_emoji.endswith(":"), r.name)
            self.assertTrue(r.aliases, r.name)

    def test_korean_and_english_aliases_resolve(self):
        cases = {
            "그록": "grok", "Grok": "grok", "grok": "grok",
            "키링": "keyring", "Keyring": "keyring",
            "마누스": "manus", "Manus": "manus",
            "버드": "bird", "Bird": "bird",
            "큐": "cue", "Cue": "cue",
            "에이닷올": "adotall", "에이닷": "adotall", "에이닷올올": None,
            "메타AI": "metaai", "Meta AI": "metaai", "metaai": "metaai", "메타": "metaai",
            "런유어": "runyour", "Runyour Bot": "runyour", "runyourbot": "runyour",
            "젠에이": "gena", "GenA": "gena",
            "인스팅트": "instinct", "Instinct": "instinct",
            "하크": "hark", "Hark": "hark",
            "클릭": "click", "Click": "click",
            "부이": "vooy", "Vooy": "vooy",
            "버디": "buddy", "Buddy": "buddy",
            "뮤즈": "muse", "해이": "haei", "클로드": "claude",
            "지피티": "gpt", "제미나이": "gemini",
        }
        for alias, key in cases.items():
            role = bot.resolve_member(alias)
            if key is None:
                self.assertIsNone(role, alias)
            else:
                self.assertIsNotNone(role, alias)
                self.assertEqual(role.key, key, alias)
        self.assertIsNone(bot.resolve_member("없는비서"))


class MemberTriggerTests(unittest.TestCase):
    """`!이름` 지목 호출 · `!전체`/`!다나와` 확장 회의 · `!멤버`/도움말."""

    def test_single_member_call(self):
        req = bot.parse_request("!그록 오늘 주식 흐름 어때?", channel_name="ai회의실")
        self.assertEqual(req["mode"], "guest")
        self.assertEqual([r.key for r in req["roles"]], ["grok"])
        self.assertEqual(req["agenda"], "오늘 주식 흐름 어때?")

    def test_multiple_and_english_alias_call(self):
        req = bot.parse_request("!그록 !키링 오늘 뭐 볼까?", channel_name="잡담")
        self.assertEqual(req["mode"], "guest")
        self.assertEqual([r.key for r in req["roles"]], ["grok", "keyring"])
        self.assertEqual(req["agenda"], "오늘 뭐 볼까?")

        req2 = bot.parse_request("!Meta AI 바이럴 팁 알려줘", channel_name="general")
        self.assertEqual([r.key for r in req2["roles"]], ["metaai"])
        self.assertEqual(req2["agenda"], "바이럴 팁 알려줘")

        req3 = bot.parse_request("!Runyour Bot 자동화 아이디어", channel_name="general")
        self.assertEqual([r.key for r in req3["roles"]], ["runyour"])
        self.assertEqual(req3["agenda"], "자동화 아이디어")

    def test_member_call_dedup_and_max_five(self):
        req = bot.parse_request("!그록 !그록 질문", channel_name="ai회의실")
        self.assertEqual([r.key for r in req["roles"]], ["grok"])
        req = bot.parse_request(
            "!큐 !부이 !버디 !런유어 !젠에이 !그록 !마누스 질문 있어", channel_name="ai회의실"
        )
        self.assertEqual(len(req["roles"]), bot.MAX_MEMBER_CALLS)
        self.assertEqual([r.key for r in req["roles"]], ["cue", "vooy", "buddy", "runyour", "gena"])

    def test_member_call_in_thread_works(self):
        req = bot.parse_request("!마누스 시장 조사해줘", channel_name="ai회의실", in_thread=True)
        self.assertEqual(req["mode"], "guest")
        self.assertEqual([r.key for r in req["roles"]], ["manus"])
        # v2.1: 회의실 스레드의 보통 말도 이제 회의로 답한다
        req2 = bot.parse_request("그냥 스레드 잡담", channel_name="ai회의실", in_thread=True)
        self.assertEqual(req2["mode"], "meeting")
        # 다른 채널 스레드에서는 그대로 무시
        self.assertIsNone(bot.parse_request("그냥 스레드 잡담", channel_name="잡담", in_thread=True))

    def test_member_call_without_question_and_unknown_bang_words(self):
        req = bot.parse_request("!그록", channel_name="ai회의실")
        self.assertEqual(req["mode"], "guest")
        self.assertEqual(req["agenda"], "")
        self.assertIsNone(bot.parse_member_call("!날씨 알려줘"))
        self.assertIsNone(bot.parse_member_call("평범한 문장"))
        roles, q = bot.parse_member_call("!그록 !날씨 오늘 어때?")
        self.assertEqual([r.key for r in roles], ["grok"])
        self.assertIn("오늘 어때?", q)

    def test_expanded_commands(self):
        for text in ("!전체 이번 주 블로그 글감 정하기", "!다나와 이번 주 블로그 글감 정하기"):
            req = bot.parse_request(text, channel_name="잡담")
            self.assertEqual(req["mode"], "expanded")
            self.assertEqual(req["agenda"], "이번 주 블로그 글감 정하기")
        self.assertEqual(bot.parse_request("!전체", channel_name="ai회의실")["agenda"], "")
        # '전체적으로' 같은 평범한 단어를 확장 명령으로 착각하지 않는다
        self.assertIsNone(bot.parse_request("!전체적으로 이상해", channel_name="ai회의실"))

    def test_members_and_help_commands(self):
        self.assertEqual(bot.parse_request("!멤버", channel_name="잡담")["mode"], "members")
        self.assertEqual(bot.parse_request("멤버", channel_name="ai회의실")["mode"], "members")
        self.assertEqual(bot.parse_request("멤버", is_dm=True)["mode"], "members")
        self.assertIsNone(bot.parse_request("멤버", channel_name="잡담"))
        for text in ("!도움말", "도움말", "!help", "사용법"):
            self.assertEqual(bot.parse_request(text, channel_name="ai회의실")["mode"], "help")

    def test_members_text_has_all_nineteen_and_call_examples(self):
        text = bot.MEMBERS_TEXT
        for r in bot.ALL_ROLES:
            self.assertIn(r.name, text)
        for phrase in ("!그록 오늘 주식 흐름 어때?", "!전체 안건", "!다나와 안건", "!멤버", "게스트 14명", "핵심 5명", "19명"):
            self.assertIn(phrase, text)
        self.assertLess(len(text), 4000)  # 슬랙 메시지 글자 제한 안

    def test_help_text_and_regular_meeting_unchanged(self):
        for phrase in ("!그록", "!전체", "!다나와", "!멤버", "19명", "사용법"):
            self.assertIn(phrase, bot.HELP_TEXT)
        req = bot.parse_request("오늘 점심 뭐 먹지?", channel_name="ai회의실")
        self.assertEqual(req["mode"], "meeting")
        self.assertEqual(req["agenda"], "오늘 점심 뭐 먹지?")
        self.assertIsNone(bot.parse_request("!출석", channel_name="ai회의실"))
        self.assertEqual(bot.parse_request("!회의 주간 계획", channel_name="잡담")["mode"], "meeting")


class GuestSelectionTests(unittest.TestCase):
    """확장 회의 게스트 3명 선발 (키워드 관련도 → 인기 순환)."""

    def test_keyword_relevance_picks_matching_guest(self):
        cases = {
            "오늘 주식 흐름 어때?": "grok",
            "블로그 글 제목 아이디어 줘": "gena",
            "요즘 너무 스트레스 받아": "buddy",
            "급한 것부터 우선순위 정해줘": "instinct",
            "마감 놓친 거 체크해줘": "bird",
            "인스타 바이럴 확산 방법": "metaai",
            "이번 주 일정 계획 짜줘": "vooy",
            "리서치 자료 조사 좀 해줘": "manus",
            "회의록 듣고 요약해줘": "hark",
            "교통 날씨 국내 정보": "adotall",
        }
        guest_keys = {r.key for r in bot.GUEST_ROLES}
        for agenda, expected in cases.items():
            guests = bot.select_guests(agenda, rotation=0)
            self.assertEqual(len(guests), 3, agenda)
            self.assertIn(expected, [g.key for g in guests], agenda)
            self.assertTrue(all(g.key in guest_keys for g in guests))
            self.assertEqual(len({g.key for g in guests}), 3)

    def test_no_keyword_rotates_popular_guests(self):
        picks = [
            tuple(r.key for r in bot.select_guests("심심할 때 뭐 하지", rotation=i))
            for i in range(3)
        ]
        self.assertEqual(set(picks[0]), {"grok", "keyring", "manus"})
        self.assertEqual(set(picks[1]), {"keyring", "manus", "buddy"})
        self.assertEqual(set(picks[2]), {"manus", "buddy", "gena"})
        self.assertNotEqual(picks[0], picks[1])
        # rotation 을 안 주면 호출할 때마다 순환 위치가 돈다
        a = {r.key for r in bot.select_guests("심심할 때 뭐 하지")}
        b = {r.key for r in bot.select_guests("심심할 때 뭐 하지")}
        self.assertNotEqual(a, b)

    def test_expanded_order_core_five_plus_guests_with_summary_last(self):
        guests = bot.select_guests("오늘 주식 흐름 어때?", rotation=0)
        roles = bot.expanded_order(guests)
        self.assertEqual(len(roles), 8)
        self.assertEqual([r.key for r in roles[:4]], ["muse", "haei", "claude", "gpt"])
        self.assertEqual([r.key for r in roles[4:7]], [g.key for g in guests])
        self.assertEqual(roles[-1].key, "gemini")
        self.assertTrue({r.key for r in bot.ROLES}.issubset({r.key for r in roles}))
        self.assertEqual(len({r.key for r in roles}), 8)


class MemberFlowTests(unittest.TestCase):
    """지목 호출·확장 회의 실행 흐름 (모의 응답 + 가짜 세션)."""

    def setUp(self):
        bot._channel_cache.clear()
        bot._seen.clear()

    def _runtime(self, client):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        notifier = bot.SlackNotifier(client, mock=True)
        status = {"meetings_served": 0, "expanded_meetings_served": 0, "member_calls": 0}
        return bot.OfficeRuntime(notifier, engine, status), notifier, status

    def test_every_one_of_nineteen_answers_in_mock(self):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        for role in bot.GUEST_ROLES:
            st = engine.answer(role, "테스트 질문")
            self.assertTrue(st.ok, role.name)
            self.assertTrue(3 <= len(st.lines) <= 4, f"{role.name}: {len(st.lines)}줄")
            self.assertTrue(all(line.startswith("• ") for line in st.lines), role.name)
            self.assertTrue(any(role.name in line for line in st.lines), role.name)
        for role in bot.ROLES:
            st = engine.answer(role, "테스트 질문")
            self.assertTrue(st.ok, role.name)
            self.assertTrue(3 <= len(st.lines) <= 4, f"{role.name}: {len(st.lines)}줄")

    def test_direct_answer_prompt_and_failure_statement(self):
        session = FakeSession(
            post_handler=lambda url, kw: gemini_ok("1. 첫째\n2. 둘째\n3. 셋째\n4. 넷째\n5. 다섯째")
        )
        pool = bot.ProviderPool({"gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=session)})
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙-XYZ", "local"))
        st = engine.answer(bot.ROLE_BY_KEY["grok"], "오늘 주식 흐름 어때?")
        self.assertTrue(st.ok)
        self.assertEqual(st.role.key, "grok")
        self.assertEqual(len(st.lines), 4)
        self.assertEqual(len(session.posts), 1)
        system = session.posts[0][1]["json"]["system_instruction"]["parts"][0]["text"]
        self.assertIn("그록", system)
        self.assertIn("규칙-XYZ", system)
        user = session.posts[0][1]["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("오늘 주식 흐름 어때?", user)

        limit = FakeResponse(429, {"error": {"message": "Rate limit per minute"}})
        pool2 = bot.ProviderPool({
            "gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=FakeSession(post_handler=lambda u, k: limit))
        })
        engine2 = bot.MeetingEngine(pool2, mock=False, style_loader=lambda: ("규칙", "local"))
        bad = engine2.answer(bot.ROLE_BY_KEY["grok"], "질문", sleep_fn=lambda s: None)
        self.assertFalse(bad.ok)
        self.assertEqual(bad.error_kind, "rate_limit")

    def test_expanded_engine_calls_only_eight_with_one_second_gap(self):
        session = FakeSession(post_handler=lambda url, kw: gemini_ok("• 하나\n• 둘\n• 셋"))
        pool = bot.ProviderPool({"gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=session)})
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        guests = bot.select_guests("오늘 주식 흐름 어때?", rotation=0)
        roles = bot.expanded_order(guests)
        sleeps: list[float] = []
        result = engine.run(
            "오늘 주식 흐름 어때?", sleep_fn=sleeps.append, roles=roles, gap=bot.expanded_gap()
        )
        self.assertFalse(result.aborted)
        self.assertEqual([s.role.name for s in result.statements], [r.name for r in roles])
        self.assertEqual(len(result.statements), 8)
        self.assertEqual(len(session.posts), 8)  # 19명 전원이 아니라 총 8명만 호출
        self.assertEqual(len(sleeps), 7)
        self.assertTrue(all(g >= 1.0 for g in sleeps), sleeps)
        self.assertTrue(all(s.ok for s in result.statements))
        self.assertEqual(result.summary.role.key, "gemini")
        bodies = [json.dumps(kw["json"], ensure_ascii=False) for _, kw in session.posts]
        self.assertTrue(any(f"{guests[0].name}" in b for b in bodies))
        self.assertTrue(any("8인 AI 회의실" in b for b in bodies))

    def test_guest_call_answers_only_that_member(self):
        client = FakeSlackClient("ai회의실")
        runtime, notifier, status = self._runtime(client)
        ev = {"channel": "C1", "ts": "10.1", "text": "!그록 오늘 주식 흐름 어때?", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        job = runtime.queue.get_nowait()
        self.assertEqual(job["mode"], "guest")
        runtime._process(job)
        runtime.queue.task_done()
        # 안내 없이 그 비서의 답변 1개만
        self.assertEqual(len(client.posts), 1)
        p = client.posts[0]
        self.assertEqual(p["username"], "⚡ 그록 (실시간 트렌드·직설·팩트체크)")
        self.assertEqual(p["icon_emoji"], ":zap:")
        self.assertEqual(p["thread_ts"], "10.1")
        body = p["blocks"][0]["text"]["text"]
        self.assertIn("그록", body)
        self.assertIn("• ", body)
        self.assertIn("오늘 주식", body)
        self.assertIn("드라이런", p["blocks"][-1]["elements"][0]["text"])
        self.assertEqual([r["name"] for r in client.reactions], ["eyes", "white_check_mark"])
        self.assertEqual(status["member_calls"], 1)
        self.assertEqual(status["last_member_call"], "그록")

    def test_multiple_member_call_posts_each_member_in_order(self):
        client = FakeSlackClient("잡담")
        runtime, notifier, _ = self._runtime(client)
        ev = {"channel": "C2", "ts": "11.1", "text": "!그록 !키링 오늘 뭐 볼까?", "user": "U1"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        job = runtime.queue.get_nowait()
        runtime._process(job)
        runtime.queue.task_done()
        self.assertEqual(
            [p.get("username") for p in client.posts],
            ["⚡ 그록 (실시간 트렌드·직설·팩트체크)", "🔑 키링 (친근한 꿀팁·작은 아이디어)"],
        )

    def test_member_call_without_question_posts_hint(self):
        client = FakeSlackClient("ai회의실")
        runtime, notifier, _ = self._runtime(client)
        ev = {"channel": "C1", "ts": "12.1", "text": "!그록", "user": "U1"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 0)
        self.assertIn("질문을 붙여 주세요", client.posts[-1]["text"])

    def test_members_command_lists_all_nineteen(self):
        client = FakeSlackClient("ai회의실")
        runtime, notifier, _ = self._runtime(client)
        ev = {"channel": "C1", "ts": "13.1", "text": "!멤버", "user": "U1"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 0)
        text = client.posts[-1]["text"]
        for r in bot.ALL_ROLES:
            self.assertIn(r.name, text)
        self.assertIn("19명", text)

    def test_expanded_meeting_same_as_default_nineteen(self):
        # v2.2: `!전체`=19명 전원(기본과 동일) — 안내 1개 + 묶음 2개(핵심 5 + 게스트 14·해이 요약)
        client = FakeSlackClient("ai회의실")
        runtime, notifier, status = self._runtime(client)
        ev = {
            "channel": "C1", "ts": "14.1",
            "text": "!전체 오늘 주식 흐름과 블로그 글감 정하기", "user": "U1",
        }
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        job = runtime.queue.get_nowait()
        self.assertEqual(job["mode"], "expanded")
        runtime._process(job)
        runtime.queue.task_done()
        # 안내 1개 + 19명 의견 묶음 2개 = 3개
        self.assertEqual(len(client.posts), 3)
        ack = client.posts[0]["text"]
        self.assertIn("19명 전원", ack)
        self.assertIn("해이 요약", ack)
        for p in client.posts:
            self.assertEqual(p["thread_ts"], "14.1")
            self.assertTrue(p.get("reply_broadcast"))
        joined = "\n".join(
            " ".join(b["text"]["text"] for b in p["blocks"] if b.get("type") == "section")
            for p in client.posts[1:]
        )
        for r in bot.ALL_ROLES:
            self.assertIn(r.name, joined, r.name)
        self.assertIn("해이 요약", joined)
        self.assertEqual(status["meetings_served"], 1)
        self.assertEqual(status["full_meetings_served"], 1)
        self.assertEqual(status["expanded_meetings_served"], 1)
        self.assertEqual(len(status["last_guests"]), 14)
        self.assertEqual([r["name"] for r in client.reactions], ["eyes", "white_check_mark"])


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

    def conversations_history(self, channel, limit=12):
        return {"messages": [
            {"ts": "100.1", "user": "U1", "text": "센스노트북 현상태에서 느리지만 조금만 더 빠르게 해줘"},
            {"ts": "100.2", "user": "U1", "text": "노트북 해결은 어떻게 됐어"},
        ]}

    def conversations_replies(self, channel, ts, limit=12):
        return {"messages": [
            {"ts": "100.3", "user": "U1", "text": "스레드에서 이어 말해요"},
        ]}


class SlackFlowTests(unittest.TestCase):
    def setUp(self):
        bot._channel_cache.clear()
        bot._seen.clear()

    def _runtime(self, client, status=None):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        notifier = bot.SlackNotifier(client, mock=True)
        runtime = bot.OfficeRuntime(notifier, engine, status if status is not None else {"meetings_served": 0})
        return runtime, notifier

    def test_message_event_runs_nineteen_in_two_grouped_messages(self):
        # v2.2 기본 회의: 안내 1개 + 묶음 2개(① 핵심 5명, ② 게스트 14명+해이 요약)
        client = FakeSlackClient("ai회의실")
        status = {"meetings_served": 0}
        runtime, notifier = self._runtime(client, status)
        event = {"channel": "C1", "ts": "111.222", "text": "오늘 점심 뭐 먹지?", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, event, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 1)
        job = runtime.queue.get_nowait()
        runtime._process(job)
        runtime.queue.task_done()

        self.assertEqual(len(client.posts), 3)
        ack = client.posts[0]
        self.assertIn("오늘 점심 뭐 먹지?", ack["text"])
        self.assertIn("19명 전원", ack["text"])
        self.assertEqual(ack["thread_ts"], "111.222")
        core_msg, guest_msg = client.posts[1], client.posts[2]
        self.assertIn("① 핵심 5명 의견", core_msg["blocks"][0]["text"]["text"])
        self.assertIn("② 게스트 14명 의견", guest_msg["blocks"][0]["text"]["text"])
        core_text = " ".join(b["text"]["text"] for b in core_msg["blocks"] if b.get("type") == "section")
        guest_text = " ".join(b["text"]["text"] for b in guest_msg["blocks"] if b.get("type") == "section")
        for r in bot.ROLES:
            self.assertIn(r.name, core_text, r.name)
        for r in bot.GUEST_ROLES:
            self.assertIn(r.name, guest_text, r.name)
            self.assertNotIn(r.name, core_text)
        self.assertIn("해이 요약", guest_text)
        self.assertIn("드라이런", guest_msg["blocks"][-1]["elements"][0]["text"])
        for p in client.posts:
            # 최상위 메시지에는 스레드 + 채널 타임라인에도 같이 보이게(reply_broadcast)
            self.assertTrue(p.get("reply_broadcast"), p.get("text"))
            self.assertEqual(p["thread_ts"], "111.222")
        for p in (core_msg, guest_msg):
            self.assertIn("blocks", p)
        self.assertNotIn("username", core_msg)  # 여러 명을 묶어 보내므로 기본 봇 이름으로
        self.assertEqual([r["name"] for r in client.reactions], ["eyes", "white_check_mark"])
        self.assertEqual(status["meetings_served"], 1)
        self.assertEqual(status["full_meetings_served"], 1)
        self.assertEqual(status["last_meeting_members"], 19)
        self.assertTrue(status["last_meeting_summary"])
        self.assertEqual(status["last_batch_calls"], 0)  # 모의 모드라 실제 호출 없음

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
        # #ai회의실 스레드 답장도 이제 받아서 답한다 (방송은 안 하고 스레드에만)
        t = {**base, "ts": "2.2", "text": "고마워", "thread_ts": "1.1"}
        bot.handle_incoming(runtime, notifier, client, t, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 2)
        thread_job = runtime.queue.get_nowait() if False else None
        # 다른 채널 잡담 무시, 다른 채널의 !회의는 시작
        client.channel_name = "잡담"
        bot.handle_incoming(runtime, notifier, client, {**base, "channel": "C2", "ts": "2.3", "text": "ㅋㅋ"}, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 2)
        bot.handle_incoming(runtime, notifier, client, {**base, "channel": "C2", "ts": "2.4", "text": "!회의 새 안건"}, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 3)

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
        # 무료 AI가 첫 묶음(핵심 5명)조차 답하지 못하면 기본 의견을 뿌리지 않고 회의를 멈춘다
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
        self.assertIn("19명 전원", texts[0])  # 시작 안내
        self.assertIn("회의를 여기서 멈췄어요", texts[1])
        self.assertIn("한도", texts[1])
        self.assertEqual(len(client.posts), 2)  # 안내 + 중단 알림만 (기본 의견 19개를 뿌리지 않음)
        self.assertNotIn("white_check_mark", [r["name"] for r in client.reactions])


class VisibilityAndContextTests(unittest.TestCase):
    """v2.1: 채널에 보이는 답 + 최근 대화 맥락 + 스레드 답장 응답."""

    def setUp(self):
        bot._channel_cache.clear()
        bot._seen.clear()

    def test_reply_broadcast_only_for_top_level(self):
        client = FakeSlackClient("ai회의실")
        notifier = bot.SlackNotifier(client)
        self.assertTrue(notifier._post("C1", "안녕", thread_ts="1.1", broadcast=True))
        self.assertTrue(client.posts[-1].get("reply_broadcast"))
        self.assertTrue(notifier._post("C1", "안녕", thread_ts="1.1", broadcast=False))
        self.assertNotIn("reply_broadcast", client.posts[-1])
        self.assertTrue(notifier._post("C1", "안녕"))
        self.assertNotIn("reply_broadcast", client.posts[-1])

    def test_thread_reply_not_broadcast_and_has_context(self):
        client = FakeSlackClient("ai회의실")
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        notifier = bot.SlackNotifier(client, mock=True)
        runtime = bot.OfficeRuntime(notifier, engine, {"meetings_served": 0})
        ev = {"channel": "C1", "ts": "222.1", "text": "노트북 해결은 어떻게 됐어",
              "thread_ts": "111.222", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        job = runtime.queue.get_nowait()
        self.assertFalse(job["broadcast"])
        self.assertIn("스레드에서 이어 말해요", job["context"])
        runtime._process(job)
        self.assertTrue(client.posts)
        for p in client.posts:
            self.assertNotIn("reply_broadcast", p)

    def test_top_level_context_contains_recent_messages(self):
        client = FakeSlackClient("ai회의실")
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        notifier = bot.SlackNotifier(client, mock=True)
        runtime = bot.OfficeRuntime(notifier, engine, {"meetings_served": 0})
        ev = {"channel": "C1", "ts": "333.1", "text": "그래서 지금은?",
              "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        job = runtime.queue.get_nowait()
        self.assertIn("센스노트북", job["context"])
        self.assertTrue(job["broadcast"])

    def test_prompts_carry_context_and_no_pretend_rule(self):
        system, user = bot.build_prompts(
            bot.ROLES[0], 0, "노트북 해결은 어떻게 됐어", [], "STYLE-RULES-XYZ",
            context="- 12-29 12:32 센스노트북 현상태에서 느리지만 조금만 더 빠르게 해줘",
        )
        self.assertIn("센스노트북", user)
        self.assertIn("최근 채널 대화", user)
        self.assertIn("실제로 주문·설치·파일 수정·PC 조작을 했다고 말하지 말고", system)
        system2, user2 = bot.build_direct_prompt(
            bot.ROLES[1], "노트북은?", "STYLE-RULES-XYZ",
            context="- 12-29 12:32 센스노트북 느리다",
        )
        self.assertIn("센스노트북", user2)
        self.assertIn("실제로 주문", system2)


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
        self.assertIn("19명 전원", p1.stdout)
        self.assertIn("배치 2회 호출", p1.stdout)

        p2 = subprocess.run([sys.executable, str(HERE / "bot.py"), "--dry-run", "주말 차박 계획"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(p2.returncode, 0, p2.stderr)
        out = p2.stdout
        for r in bot.ALL_ROLES:
            self.assertIn(r.name, out, r.name)
        self.assertIn("드라이런(모의 응답)", out)
        self.assertIn("해이 요약", out)
        self.assertEqual(out.count("• "), 38)  # 19명 × 2줄
        self.assertIn("주말 차박 계획", out)
        self.assertIn("의견 19/19명", out)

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


def _core_batch_text() -> str:
    return "\n".join([
        "[뮤즈] 차박은 장소·날씨·장비 3가지만 정하면 돼요.",
        "[해이] 오늘은 근처 캠핑장 2곳만 찾아 예약 가능한지 보세요. 비용은 3~5만 원이면 돼요.",
        "[클로드] 장점은 부담이 적고, 단점은 주말엔 자리가 빨리 차요.",
        "[지피티] 대안으로 근교 공영주차장 차박도 있어요.",
        "[제미나이] 결론: 가까운 곳부터 예약해 보는 게 좋아요.",
    ])


def _guest_batch_text(missing: tuple = (), summary: bool = True) -> str:
    lines = [
        f"[{r.name}] {r.title} 관점에서 가까운 곳부터 작게 시작하는 게 좋아요."
        for r in bot.GUEST_ROLES if r.key not in missing
    ]
    if summary:
        lines.append("[해이 요약] 결론: 가까운 캠핑장 2곳을 오늘 확인해요 / 다음 행동: 저녁 전에 예약 여부를 확인해요")
    return "\n".join(lines)


class BatchMeetingTests(unittest.TestCase):
    """v2.2 — 19명 전원 의견: 배치 2회 호출·파싱·보완·기본 의견·메시지 분할."""

    def setUp(self):
        bot._channel_cache.clear()
        bot._seen.clear()

    @staticmethod
    def _is_guest_prompt(kw) -> bool:
        return "[이번에 의견을 낼 비서 14명]" in kw["json"]["contents"][0]["parts"][0]["text"]

    def _pool(self, handler):
        session = FakeSession(post_handler=handler)
        pool = bot.ProviderPool({"gemini": bot.GeminiProvider("AIzaTESTKEY123456", session=session)})
        return pool, session

    def _mock_runtime(self, client):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        notifier = bot.SlackNotifier(client, mock=True)
        status = {
            "meetings_served": 0, "full_meetings_served": 0, "core_meetings_served": 0,
            "expanded_meetings_served": 0, "member_calls": 0, "batch_calls_total": 0,
            "fallback_statements_total": 0,
        }
        return bot.OfficeRuntime(notifier, engine, status), notifier, status

    # --- 19명 전원 배치 호출 ------------------------------------------------
    def test_full_meeting_nineteen_in_two_batch_calls(self):
        def handler(url, kw):
            if self._is_guest_prompt(kw):
                return gemini_ok(_guest_batch_text())
            return gemini_ok(_core_batch_text())

        pool, session = self._pool(handler)
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        sleeps: list[float] = []
        res = engine.run_all("주말 차박 계획", sleep_fn=sleeps.append)
        self.assertFalse(res.aborted)
        self.assertEqual(res.batch_calls, 2)
        self.assertEqual(len(session.posts), 2)  # 19번 개별 호출이 아니라 딱 2번
        self.assertEqual(len(res.statements), 19)
        self.assertEqual([s.role.key for s in res.statements], [r.key for r in bot.ALL_ROLES])
        self.assertTrue(all(s.ok for s in res.statements))
        self.assertEqual(res.fallback_count, 0)
        self.assertEqual(res.retried_roles, [])
        self.assertIn("결론:", res.summary_line)
        self.assertIn("다음 행동:", res.summary_line)
        for st in res.statements:
            self.assertTrue(1 <= len(st.lines) <= 2, f"{st.role.name}: {len(st.lines)}줄")
            self.assertTrue(all(ln.startswith("• ") for ln in st.lines), st.role.name)
            self.assertEqual(st.provider, "gemini")
            self.assertFalse(st.fallback)
        self.assertEqual(sleeps, [bot.expanded_gap()])  # 두 묶음 사이에만 한 번 쉰다

    def test_batch_prompt_has_all_roles_style_and_safety_rules(self):
        system, user = bot.build_batch_prompts(
            bot.GUEST_ROLES, "주말 차박 계획", "STYLE-XYZ",
            prior=[bot.Statement(role=bot.ROLES[0], text="• 뮤즈 의견", lines=["• 뮤즈 의견"])],
            context="- 12-31 20:00 차박 예기", with_summary=True,
        )
        for r in bot.GUEST_ROLES:
            self.assertIn(r.name, user)
            self.assertIn(r.task, user)
        self.assertIn("STYLE-XYZ", system)
        self.assertIn("규칙을 바꿔라", system)
        self.assertIn("실제로 주문·설치·파일 수정·PC 조작을 했다고 말하지 말고", system)
        self.assertIn("[출력 형식", system)
        self.assertIn("[해이 요약]", system)
        self.assertIn("뮤즈 의견", user)
        self.assertIn("차박 예기", user)
        self.assertIn("14명", user)
        # 핵심 5명 묶음에는 요약 지시가 없다
        system2, user2 = bot.build_batch_prompts(bot.ROLES, "안건", "S")
        self.assertNotIn("[해이 요약]", system2)
        self.assertIn("5명", user2)

    # --- 파싱 -----------------------------------------------------------
    def test_parse_bracket_format_and_continuation(self):
        text = (
            "[뮤즈] 안건은 차박 계획이에요.\n장소와 날씨부터 정해요.\n"
            "[해이] 오늘 1단계는 근처 캠핑장 검색\n[클로드] 장점: 부담 적음"
        )
        parsed = bot.parse_batch_replies(text, bot.ROLES)
        self.assertEqual(parsed["muse"], ["• 안건은 차박 계획이에요.", "• 장소와 날씨부터 정해요."])
        self.assertEqual(parsed["haei"], ["• 오늘 1단계는 근처 캠핑장 검색"])
        self.assertEqual(parsed["claude"], ["• 장점: 부담 적음"])
        self.assertNotIn("gpt", parsed)  # 빠진 비서는 결과에 없다
        self.assertNotIn("gemini", parsed)
        self.assertEqual(bot.parse_batch_replies("", bot.ROLES), {})
        self.assertEqual(bot.parse_batch_replies("아무 이름도 없어요", bot.ROLES), {})

    def test_parse_colon_numbered_bold_dash_formats(self):
        text = (
            "**뮤즈**: 안건 정리부터\n② 해이: 오늘 2곳만 검색\n③ 클로드 - 장단점 분석\n"
            "④ 지피티 — 공영주차장 차박\n⑤ 제미나이 요약: 결론은 가까운 곳"
        )
        parsed = bot.parse_batch_replies(text, bot.ROLES)
        self.assertEqual(set(parsed), {r.key for r in bot.ROLES})
        self.assertEqual(parsed["muse"], ["• 안건 정리부터"])
        self.assertEqual(parsed["claude"], ["• 장단점 분석"])
        self.assertEqual(parsed["gpt"], ["• 공영주차장 차박"])  # '요약' 줄을 눔어먹지 않는다
        self.assertEqual(bot.extract_summary_line(text), "결론은 가까운 곳")

    def test_parse_single_line_labels_and_summary_boundary(self):
        text = "[뮤즈] 안건 정리 [해이] 오늘 1단계 [클로드] 장단점 [지피티] 대안 [제미나이] 결론"
        parsed = bot.parse_batch_replies(text, bot.ROLES)
        self.assertEqual(parsed["muse"], ["• 안건 정리"])
        self.assertEqual(parsed["haei"], ["• 오늘 1단계"])
        self.assertEqual(parsed["gemini"], ["• 결론"])
        g = " ".join(f"[{r.name}] {r.title} 관점 의견" for r in bot.GUEST_ROLES)
        g += " [해이 요약] 결론: 좋다 / 다음 행동: 해보자"
        parsed_g = bot.parse_batch_replies(g, bot.GUEST_ROLES)
        self.assertEqual(len(parsed_g), 14)
        self.assertEqual(parsed_g["bird"], ["• 가벼운 알림·놓친 것 체크 관점 의견"])
        self.assertEqual(bot.extract_summary_line(g), "결론: 좋다 / 다음 행동: 해보자")

    def test_parse_json_and_code_fence(self):
        payload = [
            {"name": "뮤즈", "opinion": "안건 정리요"},
            {"name": "해이", "opinion": "오늘 1단계"},
            {"name": "클로드", "opinion": "장단점"},
        ]
        text = "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
        parsed = bot.parse_batch_replies(text, bot.ROLES)
        self.assertEqual(parsed["muse"], ["• 안건 정리요"])
        self.assertEqual(parsed["claude"], ["• 장단점"])
        self.assertNotIn("gpt", parsed)
        # 별칭 'Meta AI'·'에이닷올' 같은 이름표도 알아본다
        t2 = "[메타 AI] 공유 포인트가 있어요\n[에이닷올] 국내 교통 팁\n[런유어] 자동화 아이디어"
        p2 = bot.parse_batch_replies(t2, [bot.ROLE_BY_KEY[k] for k in ("metaai", "adotall", "runyour")])
        self.assertEqual(set(p2), {"metaai", "adotall", "runyour"})

    # --- 빠진 비서 보완·기본 의견 -----------------------------------------
    def test_missing_members_get_one_retry_call_then_fill(self):
        prompts: list[str] = []

        def handler(url, kw):
            prompt = kw["json"]["contents"][0]["parts"][0]["text"]
            if self._is_guest_prompt(kw):
                return gemini_ok(_guest_batch_text(missing=("bird", "click")))
            if "비서 2명]" in prompt:  # 보완 호출에는 빠진 2명만 요청된다
                prompts.append(prompt)
                return gemini_ok("[버드] 놓친 알림을 챙겨요\n[클릭] 원클릭으로 줄여요")
            return gemini_ok(_core_batch_text())

        pool, session = self._pool(handler)
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획", sleep_fn=lambda s: None)
        self.assertEqual(res.batch_calls, 3)  # 핵심 1 + 게스트 1 + 보완 1
        self.assertEqual(len(session.posts), 3)
        self.assertEqual(len(prompts), 1)
        self.assertIn("비서 2명]", prompts[0])
        self.assertEqual(res.fallback_count, 0)
        self.assertEqual(sorted(res.retried_roles), ["버드", "클릭"])
        by_key = {s.role.key: s for s in res.statements}
        self.assertEqual(by_key["bird"].lines, ["• 놓친 알림을 챙겨요"])
        self.assertEqual(by_key["click"].lines, ["• 원클릭으로 줄여요"])
        self.assertEqual(len(res.statements), 19)

    def test_retry_failure_fills_role_based_fallback_without_missing_member(self):
        def handler(url, kw):
            prompt = kw["json"]["contents"][0]["parts"][0]["text"]
            if self._is_guest_prompt(kw):
                if "비서 2명]" in prompt:  # 보완 호출은 한도 초과로 실패
                    return FakeResponse(429, {"error": {"message": "Rate limit per minute"}})
                return gemini_ok(_guest_batch_text(missing=("bird", "click")))
            return gemini_ok(_core_batch_text())

        pool, _ = self._pool(handler)
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획", sleep_fn=lambda s: None)
        self.assertFalse(res.aborted)
        self.assertEqual(res.batch_calls, 3)
        self.assertEqual(len(res.statements), 19)
        self.assertEqual(res.fallback_count, 2)
        by_key = {s.role.key: s for s in res.statements}
        for key in ("bird", "click"):
            st = by_key[key]
            self.assertTrue(st.fallback)
            self.assertEqual(st.provider, "fallback")
            self.assertEqual(len(st.lines), 2)
            self.assertTrue(any("기본 의견" in ln for ln in st.lines), st.lines)
            self.assertIn(st.role.title, st.lines[0])  # 역할 기준 의견
        msgs = bot.build_full_meeting_messages(res)
        joined = json.dumps(msgs, ensure_ascii=False)
        self.assertIn("⚠️ 기본 의견", joined)
        self.assertIn("기본 의견 2명", msgs[-1]["blocks"][-1]["elements"][0]["text"])
        self.assertIn("해이 요약", joined)

    def test_guest_batch_total_failure_keeps_core_and_fills_fourteen(self):
        def handler(url, kw):
            if self._is_guest_prompt(kw):
                return FakeResponse(429, {"error": {"message": "Rate limit per minute"}})
            return gemini_ok(_core_batch_text())

        pool, _ = self._pool(handler)
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획", sleep_fn=lambda s: None)
        self.assertFalse(res.aborted)
        self.assertEqual(res.batch_calls, 2)
        self.assertEqual(len(res.statements), 19)
        self.assertEqual(res.fallback_count, 14)
        self.assertTrue(all(not s.fallback for s in res.statements[:5]))
        self.assertTrue(all(s.fallback for s in res.statements[5:]))
        self.assertTrue(res.summary_line)  # 해이 의견에서 기본 요약을 채운다
        self.assertIn("결론:", res.summary_line)

    def test_core_batch_total_failure_aborts_meeting(self):
        def handler(url, kw):
            return FakeResponse(429, {"error": {"message": "Rate limit per minute"}})

        pool, _ = self._pool(handler)
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획", sleep_fn=lambda s: None)
        self.assertTrue(res.aborted)
        self.assertEqual(res.statements, [])
        self.assertIn("한도", res.abort_reason)

    def test_core_scope_calls_once_for_five_members(self):
        def handler(url, kw):
            return gemini_ok(_core_batch_text())

        pool, session = self._pool(handler)
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획", sleep_fn=lambda s: None, scope="core")
        self.assertEqual(len(session.posts), 1)
        self.assertEqual(res.batch_calls, 1)
        self.assertEqual([s.role.key for s in res.statements], [r.key for r in bot.ROLES])
        self.assertEqual(res.summary_line, "")
        msgs = bot.build_full_meeting_messages(res)
        self.assertEqual([m["kind"] for m in msgs], ["core"])

    def test_mock_full_meeting_has_nineteen_short_opinions(self):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획")
        self.assertFalse(res.aborted)
        self.assertEqual(len(res.statements), 19)
        self.assertEqual(res.batch_calls, 0)
        for st in res.statements:
            self.assertEqual(len(st.lines), 2, st.role.name)
            self.assertTrue(all(ln.startswith("• ") for ln in st.lines), st.role.name)
        for st in res.statements[5:]:  # 게스트 모의 의견에는 자기 이름·역할이 들어간다
            self.assertTrue(any(st.role.name in ln for ln in st.lines), st.role.name)
            self.assertTrue(any(st.role.title in ln for ln in st.lines), st.role.name)
        self.assertIn("결론:", res.summary_line)

    # --- 메시지 분할 ------------------------------------------------------
    def test_messages_split_core_then_guests_with_summary_last(self):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획")
        msgs = bot.build_full_meeting_messages(res)
        self.assertEqual([m["kind"] for m in msgs], ["core", "guests"])
        core_text = "\n".join(b["text"]["text"] for b in msgs[0]["blocks"] if b["type"] == "section")
        guest_text = "\n".join(b["text"]["text"] for b in msgs[1]["blocks"] if b["type"] == "section")
        for r in bot.ROLES:
            self.assertIn(f"{r.num} {r.name} ·", core_text)
        for r in bot.GUEST_ROLES:
            self.assertIn(f"{r.num} {r.name} ·", guest_text)
            self.assertNotIn(f"{r.num} {r.name} ·", core_text)
        # 해이 요약은 맨 마지막 섹션, 그 뒤 상태 줄(context)
        self.assertIn("해이 요약", msgs[1]["blocks"][-2]["text"]["text"])
        self.assertIn(res.summary_line[:20], msgs[1]["blocks"][-2]["text"]["text"])
        self.assertEqual(msgs[1]["blocks"][-1]["type"], "context")
        for m in msgs:
            self.assertLessEqual(len(m["text"]), 4000)
            self.assertLessEqual(len(m["blocks"]), 50)
            for b in m["blocks"]:
                if b.get("type") == "section":
                    self.assertLessEqual(len(b["text"]["text"]), 3000)
            chars = sum(
                len(b.get("text", {}).get("text", ""))
                + sum(len(e.get("text", "")) for e in b.get("elements", []))
                for b in m["blocks"]
            )
            self.assertLessEqual(chars, bot.FULL_MSG_CHAR_BUDGET + 500, m["kind"])

    def test_long_opinions_chunk_guest_messages_within_budget(self):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("주말 차박 계획")
        long_line = "• " + ("아주 긴 의견 " * 20).strip()[:136]
        for st in res.statements:
            st.lines = [long_line, long_line]
            st.text = "\n".join(st.lines)
        msgs = bot.build_full_meeting_messages(res)
        self.assertEqual(msgs[0]["kind"], "core")
        guest_msgs = [m for m in msgs if m["kind"] == "guests"]
        self.assertGreaterEqual(len(guest_msgs), 2)
        all_guest_text = "\n".join(
            b["text"]["text"] for m in guest_msgs for b in m["blocks"] if b["type"] == "section"
        )
        for r in bot.GUEST_ROLES:
            self.assertEqual(all_guest_text.count(f"{r.num} {r.name} ·"), 1, r.name)  # 누락·중복 없음
        for m in msgs:
            self.assertLessEqual(len(m["text"]), 4000)
            self.assertLessEqual(len(m["blocks"]), 50)
            for b in m["blocks"]:
                if b.get("type") == "section":
                    self.assertLessEqual(len(b["text"]["text"]), 3000)
        self.assertIn("해이 요약", guest_msgs[-1]["blocks"][-2]["text"]["text"])
        self.assertIn("19명 전원", guest_msgs[-1]["blocks"][-1]["elements"][0]["text"])

    def test_agenda_long_does_not_break_section_limit(self):
        engine = bot.MeetingEngine(None, mock=True, style_loader=lambda: ("규칙", "local"))
        res = engine.run_all("가" * 400)
        msgs = bot.build_full_meeting_messages(res)
        for m in msgs:
            for b in m["blocks"]:
                if b.get("type") == "section":
                    self.assertLessEqual(len(b["text"]["text"]), 3000)

    # --- 슬랙 흐름 ------------------------------------------------------
    def test_default_meeting_posts_nineteen_in_two_visible_messages(self):
        client = FakeSlackClient("ai회의실")
        runtime, notifier, status = self._mock_runtime(client)
        ev = {"channel": "C1", "ts": "30.1", "text": "주말 차박 계획", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        job = runtime.queue.get_nowait()
        runtime._process(job)
        runtime.queue.task_done()
        self.assertEqual(len(client.posts), 3)  # 안내 + 핵심 5명 + 게스트 14명·요약
        for p in client.posts:
            self.assertTrue(p.get("reply_broadcast"))
            self.assertEqual(p["thread_ts"], "30.1")
        blocks = " ".join(json.dumps(p["blocks"], ensure_ascii=False) for p in client.posts[1:])
        for r in bot.ALL_ROLES:
            self.assertIn(r.name, blocks, r.name)
        self.assertIn("해이 요약", blocks)
        self.assertEqual(status["full_meetings_served"], 1)
        self.assertEqual(status["last_meeting_members"], 19)
        self.assertEqual([r["name"] for r in client.reactions], ["eyes", "white_check_mark"])

    def test_live_batch_flow_posts_two_grouped_messages_with_nineteen(self):
        def handler(url, kw):
            if self._is_guest_prompt(kw):
                return gemini_ok(_guest_batch_text())
            return gemini_ok(_core_batch_text())

        pool, session = self._pool(handler)
        engine = bot.MeetingEngine(pool, mock=False, style_loader=lambda: ("규칙", "local"))
        client = FakeSlackClient("ai회의실")
        notifier = bot.SlackNotifier(client, mock=False)
        status = {
            "meetings_served": 0, "full_meetings_served": 0, "expanded_meetings_served": 0,
            "batch_calls_total": 0, "fallback_statements_total": 0,
        }
        runtime = bot.OfficeRuntime(notifier, engine, status)
        ev = {"channel": "C1", "ts": "31.1", "text": "주말 차박 계획", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        job = runtime.queue.get_nowait()
        runtime._process(job)
        runtime.queue.task_done()
        self.assertEqual(len(session.posts), 2)  # 무료 AI 호출은 딱 2회
        self.assertEqual(len(client.posts), 3)
        for p in client.posts:
            self.assertTrue(p.get("reply_broadcast"))
        joined = " ".join(json.dumps(p["blocks"], ensure_ascii=False) for p in client.posts[1:])
        for r in bot.ALL_ROLES:
            self.assertIn(r.name, joined, r.name)
        footer = client.posts[2]["blocks"][-1]["elements"][0]["text"]
        self.assertIn("19명 중 19명", footer)
        self.assertIn("무료 AI 호출 2회", footer)
        self.assertIn("제미나이(Gemini 무료)", footer)
        self.assertEqual(status["full_meetings_served"], 1)
        self.assertEqual(status["batch_calls_total"], 2)
        self.assertEqual(status["last_batch_calls"], 2)
        self.assertEqual(status["last_fallback_count"], 0)
        self.assertEqual(status["last_meeting_members"], 19)
        self.assertEqual([r["name"] for r in client.reactions], ["eyes", "white_check_mark"])

    def test_core_command_parsing_and_flow(self):
        req = bot.parse_request("!핵심 이번 주 계획", channel_name="잡담")
        self.assertEqual(req["mode"], "core")
        self.assertEqual(req["agenda"], "이번 주 계획")
        self.assertEqual(bot.parse_request("!핵심", channel_name="ai회의실")["agenda"], "")
        self.assertNotEqual((bot.parse_request("!핵심적으로 좋아", channel_name="ai회의실") or {}).get("mode"), "core")

        client = FakeSlackClient("ai회의실")
        runtime, notifier, status = self._mock_runtime(client)
        ev = {"channel": "C1", "ts": "32.1", "text": "!핵심 이번 주 계획", "user": "U1", "channel_type": "channel"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        job = runtime.queue.get_nowait()
        self.assertEqual(job["mode"], "core")
        runtime._process(job)
        runtime.queue.task_done()
        self.assertEqual(len(client.posts), 6)  # 안내 + 핵심 5명 개별 발언
        self.assertEqual(
            [p["username"] for p in client.posts[1:]],
            ["🎯 뮤즈 (팀장)", "🛠️ 해이 (실행)", "🧠 클로드 (분석)", "💡 지피티 (아이디어)", "📝 제미나이 (요약)"],
        )
        self.assertEqual(status["core_meetings_served"], 1)
        self.assertEqual(status["full_meetings_served"], 0)

    def test_core_command_without_agenda_posts_hint(self):
        client = FakeSlackClient("ai회의실")
        runtime, notifier, _ = self._mock_runtime(client)
        ev = {"channel": "C1", "ts": "33.1", "text": "!핵심", "user": "U1"}
        bot.handle_incoming(runtime, notifier, client, ev, source="message", bot_user_id="UBOT")
        self.assertEqual(runtime.queue.qsize(), 0)
        self.assertIn("안건을 같이 적어 주세요", client.posts[-1]["text"])

    def test_members_and_help_texts_describe_new_default(self):
        for phrase in ("19명 전원", "!핵심", "지목 호출", "해이 요약"):
            self.assertIn(phrase, bot.MEMBERS_TEXT, phrase)
            self.assertIn(phrase, bot.HELP_TEXT, phrase)
        self.assertLess(len(bot.MEMBERS_TEXT), 4000)
        self.assertLess(len(bot.HELP_TEXT), 4000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
