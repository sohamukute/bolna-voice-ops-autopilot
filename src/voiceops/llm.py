"""Pluggable LLM provider layer with prompt-cache simulation, field-level retries, and ledger logging.

Supports:
- mock (default zero-key deterministic structured mode; labeled ESTIMATED / MOCK_SYNTHETIC)
- gemini (REST API via GEMINI_API_KEY)
- openai (SDK via OPENAI_API_KEY)
- anthropic (SDK via ANTHROPIC_API_KEY)

Live providers fail loudly if selected without their API key; never silently fake a live call.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from voiceops.config import CACHE_MIN_PREFIX_TOKENS, compute_cost_usd
from voiceops.contracts import MASTFailureMode
from voiceops.control_plane import BudgetGovernor, BuiltPrompt, record_mast_event
from voiceops.models import TokenLedgerEntry

T = TypeVar("T", bound=BaseModel)


def approx_tokens(text: str) -> int:
    """Fast transparent token estimator (~4 chars/token) used in mock mode."""
    return max(1, (len(text) + 3) // 4)


@dataclass
class LLMCallResult:
    parsed_json: dict[str, Any]
    input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    output_tokens: int
    reasoning_tokens: int
    latency_ms: float
    cost_usd: float
    cost_label: str  # "MEASURED" | "ESTIMATED"


class LLMProvider:
    def __init__(
        self,
        provider_mode: str,
        session: Session,
        run_id: str,
        prompt_version: str,
        governor: BudgetGovernor,
    ) -> None:
        self.provider_mode = provider_mode
        self.session = session
        self.run_id = run_id
        self.prompt_version = prompt_version
        self.governor = governor
        self._seen_prefixes: set[str] = set()

        if provider_mode == "gemini" and not os.getenv("GEMINI_API_KEY"):
            raise RuntimeError("VOICEOPS_LLM_PROVIDER=gemini requires GEMINI_API_KEY to be set.")
        if provider_mode == "openai" and not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("VOICEOPS_LLM_PROVIDER=openai requires OPENAI_API_KEY to be set.")
        if provider_mode == "anthropic" and not os.getenv("ANTHROPIC_API_KEY"):
            raise RuntimeError("VOICEOPS_LLM_PROVIDER=anthropic requires ANTHROPIC_API_KEY to be set.")

    def _mock_cache_accounting(self, built: BuiltPrompt, model: str) -> tuple[int, int, int, int]:
        prefix_tok = approx_tokens(built.stable_prefix)
        tail_tok = approx_tokens(built.append_history + built.volatile_tail)
        total_in = prefix_tok + tail_tok
        # Realistic provider KV cache minimum (OpenAI/Gemini implicit caching >= 1024 tokens).
        cache_key = f"{model}:{built.prefix_hash}"
        if prefix_tok >= CACHE_MIN_PREFIX_TOKENS:
            if cache_key in self._seen_prefixes:
                return total_in, prefix_tok, 0, total_in
            self._seen_prefixes.add(cache_key)
            return total_in, 0, prefix_tok, total_in
        return total_in, 0, 0, total_in

    def _call_live_gemini(
        self,
        model: str,
        built: BuiltPrompt,
        schema_json: dict[str, Any] | None = None,
        extra_user_msg: str = "",
    ) -> tuple[dict[str, Any], int, int, int, int]:
        api_key = os.environ["GEMINI_API_KEY"]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        schema_hint = (
            "\n\n[REQUIRED_JSON_SCHEMA]\nReturn ONLY a single JSON object matching this exact schema (no extra keys, no markdown):\n"
            + json.dumps(schema_json, separators=(",", ":"))
            if schema_json
            else ""
        )
        user_text = (
            (built.append_history + "\n" if built.append_history else "")
            + built.volatile_tail
            + schema_hint
            + (f"\n\n[REPAIR_REQUEST]\n{extra_user_msg}" if extra_user_msg else "")
        )
        payload = {
            "systemInstruction": {"parts": [{"text": built.stable_prefix}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
        last_exc: Exception | None = None
        resp = None
        for attempt in range(3):
            try:
                resp = httpx.post(url, params={"key": api_key}, json=payload, timeout=60.0)
                if resp.status_code in (429, 503):
                    time.sleep(1.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                break
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(1.0 * (attempt + 1))
        if resp is None or resp.status_code >= 400:
            code = resp.status_code if resp is not None else "no_response"
            raise RuntimeError(f"Gemini API call failed ({model}, http={code}): {str(last_exc)[:200]}")

        data = resp.json()
        text_out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        if text_out.startswith("```"):
            text_out = text_out.strip("`").removeprefix("json").strip()
        usage = data.get("usageMetadata", {})
        in_tok = int(usage.get("promptTokenCount", approx_tokens(built.full_text)))
        cached_tok = int(usage.get("cachedContentTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", approx_tokens(text_out)))
        reas_tok = int(usage.get("thoughtsTokenCount", 0))
        return json.loads(text_out), in_tok, cached_tok, out_tok, reas_tok

    def _call_live_openai(self, model: str, built: BuiltPrompt) -> tuple[dict[str, Any], int, int, int, int]:
        import openai

        client = openai.OpenAI()
        completion = client.chat.completions.create(
            model=model,
            temperature=0.1,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": built.stable_prefix},
                {"role": "user", "content": built.append_history + "\n" + built.volatile_tail},
            ],
        )
        text_out = completion.choices[0].message.content or "{}"
        usage = completion.usage
        in_tok = usage.prompt_tokens if usage else approx_tokens(built.full_text)
        cached_tok = (
            getattr(usage.prompt_tokens_details, "cached_tokens", 0)
            if usage and getattr(usage, "prompt_tokens_details", None)
            else 0
        )
        out_tok = usage.completion_tokens if usage else approx_tokens(text_out)
        reas_tok = (
            getattr(usage.completion_tokens_details, "reasoning_tokens", 0)
            if usage and getattr(usage, "completion_tokens_details", None)
            else 0
        )
        return json.loads(text_out), in_tok, cached_tok, out_tok, reas_tok

    def _call_live_anthropic(self, model: str, built: BuiltPrompt) -> tuple[dict[str, Any], int, int, int, int]:
        import anthropic

        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=model,
            max_tokens=1800,
            system=[{"type": "text", "text": built.stable_prefix, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": built.append_history + "\n" + built.volatile_tail}],
        )
        text_out = msg.content[0].text
        in_tok = msg.usage.input_tokens + getattr(msg.usage, "cache_read_input_tokens", 0)
        cached_tok = getattr(msg.usage, "cache_read_input_tokens", 0)
        out_tok = msg.usage.output_tokens
        return json.loads(text_out), in_tok, cached_tok, out_tok, 0

    def invoke_structured(
        self,
        *,
        step_key: str,
        agent_name: str,
        model: str,
        built_prompt: BuiltPrompt,
        schema_cls: type[T],
        mock_fn: Callable[[], dict[str, Any]],
        tool_calls: int = 0,
        inject_bad_field: tuple[str, Any] | None = None,
        reasoning_hint_tokens: int = 0,
        max_field_retries: int = 2,
    ) -> tuple[T, LLMCallResult]:
        """Invoke LLM returning strictly validated Pydantic model with field-level retry only."""
        est_headroom = approx_tokens(built_prompt.full_text) + 600
        self.governor.check_token_headroom(est_headroom)

        t0 = time.perf_counter()
        if self.provider_mode == "mock":
            in_tok, cached_tok, cache_write_tok, _ = self._mock_cache_accounting(built_prompt, model)
            raw = mock_fn()
            out_tok = approx_tokens(json.dumps(raw, separators=(",", ":")))
            reas_tok = reasoning_hint_tokens
            # Realistic simulated latency reflects KV cache TTFT savings + model tier.
            base_lat = 190.0 if "lite" in model or "mini" in model or "haiku" in model else 640.0
            cache_speedup = 0.42 if cached_tok > 0 else 1.0
            latency_ms = round(base_lat * cache_speedup + (out_tok * 1.4), 1)
            cost_label = "ESTIMATED"
        elif self.provider_mode == "gemini":
            schema_json = schema_cls.model_json_schema()
            raw, in_tok, cached_tok, out_tok, reas_tok = self._call_live_gemini(
                model, built_prompt, schema_json=schema_json
            )
            cache_write_tok = 0
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            cost_label = "MEASURED"
        elif self.provider_mode == "openai":
            raw, in_tok, cached_tok, out_tok, reas_tok = self._call_live_openai(model, built_prompt)
            cache_write_tok = 0
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            cost_label = "MEASURED"
        elif self.provider_mode == "anthropic":
            raw, in_tok, cached_tok, out_tok, reas_tok = self._call_live_anthropic(model, built_prompt)
            cache_write_tok = 0
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            cost_label = "MEASURED"
        else:
            raise ValueError(f"Unsupported VOICEOPS_LLM_PROVIDER: {self.provider_mode}")

        # Optional deliberate schema violation to verify field-level retry (not full-run restart).
        good_snapshot = dict(raw)
        if inject_bad_field is not None:
            bad_k, bad_v = inject_bad_field
            raw[bad_k] = bad_v

        retries = 0
        parsed: T | None = None
        last_err: Exception | None = None
        for attempt in range(max_field_retries + 1):
            try:
                parsed = schema_cls.model_validate(raw)
                break
            except ValidationError as exc:
                last_err = exc
                if attempt >= max_field_retries:
                    break
                retries += 1
                bad_fields = [str(e["loc"][0]) for e in exc.errors() if e.get("loc")]
                record_mast_event(
                    session=self.session,
                    run_id=self.run_id,
                    step_key=step_key,
                    agent_name=agent_name,
                    mode=MASTFailureMode.FM_1_1,
                    severity="medium",
                    detail=f"Schema validation failed on field(s) {bad_fields}: {exc.errors()[0]['msg']}",
                    resolution=f"Field-level retry #{retries} repairing only {bad_fields} (prefix preserved, zero full-run restart).",
                    caught=True,
                )
                # Repair ONLY failing fields (mock patches from snapshot; live Gemini repairs via targeted retry).
                if self.provider_mode == "mock":
                    for fk in bad_fields:
                        if fk in good_snapshot:
                            raw[fk] = good_snapshot[fk]
                        else:
                            raw.pop(fk, None)
                    in_tok += 95
                    out_tok += 32
                elif self.provider_mode == "gemini":
                    err_brief = json.dumps(
                        [{"field": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()[:5]]
                    )
                    repaired, r_in, r_cached, r_out, r_reas = self._call_live_gemini(
                        model,
                        built_prompt,
                        schema_json=schema_cls.model_json_schema(),
                        extra_user_msg=(
                            f"Previous JSON failed validation: {err_brief}. "
                            f"Previous JSON: {json.dumps(raw)[:1800]}. Return corrected JSON only."
                        ),
                    )
                    raw = repaired
                    in_tok += r_in
                    cached_tok += r_cached
                    out_tok += r_out
                    reas_tok += r_reas
                else:
                    for fk in bad_fields:
                        raw.pop(fk, None)

        if parsed is None:
            cost_usd = compute_cost_usd(model, in_tok, cached_tok, cache_write_tok, out_tok, reas_tok)
            self.session.add(
                TokenLedgerEntry(
                    run_id=self.run_id,
                    step_key=step_key,
                    agent_name=agent_name,
                    model=model,
                    provider_mode=self.provider_mode,
                    prompt_version=self.prompt_version,
                    prefix_hash=built_prompt.prefix_hash,
                    input_tokens=in_tok,
                    cached_input_tokens=cached_tok,
                    cache_write_tokens=cache_write_tok,
                    output_tokens=out_tok,
                    reasoning_tokens=reas_tok,
                    tool_calls=tool_calls,
                    retries=retries,
                    latency_ms=latency_ms,
                    success=False,
                    cost_usd=cost_usd,
                    cost_label=cost_label,
                )
            )
            self.session.flush()
            raise RuntimeError(f"Agent {agent_name} failed schema validation after retries: {last_err}")

        cost_usd = compute_cost_usd(model, in_tok, cached_tok, cache_write_tok, out_tok, reas_tok)
        total_tok = in_tok + out_tok + reas_tok
        self.governor.record_usage(total_tok, cost_usd)

        self.session.add(
            TokenLedgerEntry(
                run_id=self.run_id,
                step_key=step_key,
                agent_name=agent_name,
                model=model,
                provider_mode=self.provider_mode,
                prompt_version=self.prompt_version,
                prefix_hash=built_prompt.prefix_hash,
                input_tokens=in_tok,
                cached_input_tokens=cached_tok,
                cache_write_tokens=cache_write_tok,
                output_tokens=out_tok,
                reasoning_tokens=reas_tok,
                tool_calls=tool_calls,
                retries=retries,
                latency_ms=latency_ms,
                success=True,
                cost_usd=cost_usd,
                cost_label=cost_label,
            )
        )
        self.session.flush()

        return parsed, LLMCallResult(
            parsed_json=parsed.model_dump(mode="json"),
            input_tokens=in_tok,
            cached_input_tokens=cached_tok,
            cache_write_tokens=cache_write_tok,
            output_tokens=out_tok,
            reasoning_tokens=reas_tok,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            cost_label=cost_label,
        )
