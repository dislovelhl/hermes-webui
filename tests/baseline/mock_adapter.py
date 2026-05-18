"""MockAIAgent — drop-in for run_agent.AIAgent during baseline measurement.

Patched into api.streaming via tests/baseline/bootstrap/usercustomize.py.
Bypasses tool routing, journaling, real LLM calls. Drives token emission
purely through stream_delta_callback to measure WebUI HTTP+SSE+queue
overhead for the no-tool path (Step 1 scope).

Surface mirrors what api/streaming.py:_run_agent_streaming reads from the
real AIAgent: __init__ accepts callback kwargs (filtered via
inspect.signature at api/streaming.py:3533, so unknown kwargs are dropped),
run_conversation is the driving call (api/streaming.py:3900), result is a
dict with .get('messages')/.get('usage')/etc.
"""
import os
import time
from typing import Any, Optional


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


class MockAIAgent:
    """Deterministic mock substitute for the real AIAgent."""

    def __init__(self, *,
                 stream_delta_callback=None,
                 interim_assistant_callback=None,
                 status_callback=None,
                 tool_progress_callback=None,
                 tool_start_callback=None,
                 tool_complete_callback=None,
                 reasoning_callback=None,
                 clarify_callback=None,
                 **ignored):
        self.stream_delta_callback = stream_delta_callback
        self.interim_assistant_callback = interim_assistant_callback
        self.status_callback = status_callback
        self.tool_progress_callback = tool_progress_callback
        self.tool_start_callback = tool_start_callback
        self.tool_complete_callback = tool_complete_callback
        self.reasoning_callback = reasoning_callback
        self.clarify_callback = clarify_callback
        self._session_db = None
        self._last_error: Optional[str] = None
        self._credential_pool: Any = None
        self._client_kwargs: dict = {}
        self.api_key = None
        self.base_url = None
        self.model = "baseline-mock"
        self.reasoning_config = None
        self.reasoning_effort = None
        self.max_turns = 1
        self.image_input_mode = "text"
        self.token_count = _env_int("HERMES_BASELINE_TOKEN_COUNT", 64)
        self.first_token_delay_ms = _env_float("HERMES_BASELINE_FIRST_TOKEN_MS", 5.0)
        self.inter_token_delay_ms = _env_float("HERMES_BASELINE_INTER_TOKEN_MS", 8.0)
        fail_raw = os.environ.get("HERMES_BASELINE_FAIL_AT_TOKEN", "")
        self.fail_at_token = int(fail_raw) if fail_raw and fail_raw.lstrip("-").isdigit() else None
        self.fail_kind = os.environ.get("HERMES_BASELINE_FAIL_KIND", "raise")
        self.payload_token = os.environ.get("HERMES_BASELINE_PAYLOAD_TOKEN", "tok ")

    def run_conversation(self, *,
                          user_message=None,
                          system_message=None,
                          conversation_history=None,
                          task_id=None,
                          persist_user_message=None,
                          **ignored):
        emitted: list = []
        env_echo = {
            "baseline_env_echo": True,
            "task_id": task_id,
            "TERMINAL_CWD": os.environ.get("TERMINAL_CWD"),
            "HERMES_SESSION_KEY": os.environ.get("HERMES_SESSION_KEY"),
            "HERMES_HOME": os.environ.get("HERMES_HOME"),
            "HERMES_SESSION_ID": os.environ.get("HERMES_SESSION_ID"),
        }
        self._safe_call(self.stream_delta_callback, env_echo)
        time.sleep(self.first_token_delay_ms / 1000.0)
        for i in range(self.token_count):
            if self.fail_at_token is not None and i == self.fail_at_token:
                if self.fail_kind == "raise":
                    raise RuntimeError(f"baseline mock injected raise at token {i}")
                break
            delta = {
                "delta": self.payload_token,
                "token_index": i,
                "baseline_token": True,
            }
            self._safe_call(self.stream_delta_callback, delta)
            emitted.append(self.payload_token)
            if i < self.token_count - 1:
                time.sleep(self.inter_token_delay_ms / 1000.0)
        assistant_content = "".join(emitted)
        user_text = ""
        if isinstance(user_message, dict):
            user_text = str(user_message.get("content", "") or "")
        elif user_message is not None:
            user_text = str(user_message)
        return {
            "messages": [
                {"role": "user", "content": user_text},
                {"role": "assistant", "content": assistant_content},
            ],
            "usage": {
                "input_tokens": 0,
                "output_tokens": len(emitted),
                "total_tokens": len(emitted),
            },
        }

    def interrupt(self, reason: str = "") -> None:
        self._last_error = f"interrupted: {reason}"

    def switch_model(self, *args, **kwargs) -> None:
        pass

    def _apply_client_headers_for_base_url(self, *_a, **_k) -> None:
        pass

    def _replace_primary_openai_client(self, *, reason: str = "") -> bool:
        return False

    def _build_api_kwargs(self, *_a, **_k) -> dict:
        return {}

    def _run_codex_stream(self, *_a, **_k):
        return {}

    def _normalize_codex_response(self, *_a, **_k):
        return ({"role": "assistant", "content": ""}, {})

    def _anthropic_preserve_dots(self) -> bool:
        return False

    def _anthropic_messages_create(self, *_a, **_k):
        return {}

    def _ensure_primary_openai_client(self, *, reason: str = ""):
        return _NullClient()

    @staticmethod
    def _safe_call(cb, payload) -> None:
        if cb is None:
            return
        try:
            cb(payload)
        except Exception:
            pass


class _NullClient:
    class chat:
        class completions:
            @staticmethod
            def create(**_kwargs):
                return {"choices": [{"message": {"content": ""}}], "usage": {}}
