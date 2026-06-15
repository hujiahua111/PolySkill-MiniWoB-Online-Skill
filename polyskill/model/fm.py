"""Unified litellm-backed foundation-model client for PolySkill.

Routes all four supported models through litellm:
  - provider="openai"     -> "<name>"            (OPENAI_API_KEY)
  - provider="anthropic"  -> "anthropic/<name>"  (ANTHROPIC_API_KEY)
  - provider in {"local","oss","openai-compatible"} ->
        "openai/<served-name>" with api_base/api_key from env
        (POLYSKILL_OSS_API_BASE / POLYSKILL_OSS_API_KEY) — SGLang or OpenRouter.
"""
from __future__ import annotations
import os, base64, json
from pathlib import Path
from typing import Any, Optional, Union, List
from io import BytesIO

import litellm

# Map paper model names -> the name your OSS endpoint actually serves. Override via env if needed.
_OSS_NAME_MAP = {
    "qwen3-coder-480b-a35b": os.getenv("POLYSKILL_QWEN_SERVED_NAME", "qwen3-coder-480b-a35b"),
    "glm-4.5": os.getenv("POLYSKILL_GLM_SERVED_NAME", "glm-4.5"),
}
_OSS_PROVIDERS = {"local", "oss", "openai-compatible", "openai_compatible", "sglang", "vllm", "openrouter"}


def _image_to_data_url(img) -> str:
    if isinstance(img, str) and os.path.exists(img):
        with open(img, "rb") as f:
            raw = f.read()
        return "data:image/png;base64," + base64.b64encode(raw).decode()
    # PIL.Image
    buf = BytesIO(); img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


class FoundationModel:
    def __init__(self, provider: str, name: str, temperature: float = 0.0,
                 max_tokens: int = 512, timeout: int = 120, num_responses: int = 1,
                 **kwargs: Any):
        self.provider = provider
        self.name = name
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.num_responses = num_responses
        self.extra = kwargs

    def _model_string(self) -> str:
        p = self.provider.lower()
        if p == "openai":
            return self.name
        if p == "anthropic":
            return self.name if self.name.startswith("anthropic/") else f"anthropic/{self.name}"
        if p in _OSS_PROVIDERS:
            served = _OSS_NAME_MAP.get(self.name, self.name)
            return f"openai/{served}"
        # default: pass through (lets litellm route, e.g. "openrouter/...")
        return self.name

    def _provider_kwargs(self) -> dict:
        p = self.provider.lower()
        if p in _OSS_PROVIDERS:
            base = os.getenv("POLYSKILL_OSS_API_BASE")
            key = os.getenv("POLYSKILL_OSS_API_KEY", "EMPTY")
            kw = {"api_key": key}
            if base:
                kw["api_base"] = base
            return kw
        return {}

    def _build_messages(self, messages=None, prompt=None, images=None) -> List[dict]:
        if messages is not None:
            return messages
        content: Union[str, list]
        if images:
            content = [{"type": "text", "text": prompt or ""}]
            for im in images:
                content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(im)}})
        else:
            content = prompt or ""
        return [{"role": "user", "content": content}]

    def generate(self, messages: Optional[List[dict]] = None, prompt: Optional[str] = None,
                 images: Optional[list] = None, max_tokens: Optional[int] = None,
                 temperature: Optional[float] = None, n: Optional[int] = None,
                 return_raw: bool = False, **kwargs) -> Union[str, tuple, Any]:
        msgs = self._build_messages(messages=messages, prompt=prompt, images=images)
        debug_dir = os.getenv("POLYSKILL_DEBUG_LOG_DIR")
        debug_payload = None
        if debug_dir:
            debug_payload = {
                "kind": "foundation_model_call",
                "provider": self.provider,
                "name": self.name,
                "model": self._model_string(),
                "messages": msgs,
                "prompt": prompt,
                "temperature": self.temperature if temperature is None else temperature,
                "max_tokens": self.max_tokens if max_tokens is None else max_tokens,
            }
        call = dict(model=self._model_string(), messages=msgs,
                    temperature=self.temperature if temperature is None else temperature,
                    max_tokens=self.max_tokens if max_tokens is None else max_tokens,
                    timeout=self.timeout, **self._provider_kwargs(), **kwargs)
        n = n if n is not None else self.num_responses
        if n and n > 1:
            call["n"] = n
        resp = None
        result = ""
        last_empty = False
        for attempt in range(3):
            resp = litellm.completion(**call)
            if return_raw:
                break

            texts = [c.message.content for c in resp.choices]
            result = texts if n and n > 1 else texts[0]
            if result:
                last_empty = False
                break
            last_empty = True
        if resp is None:
            resp = litellm.completion(**call)
        if return_raw:
            if debug_dir and debug_payload is not None:
                out_dir = Path(debug_dir).expanduser()
                out_dir.mkdir(parents=True, exist_ok=True)
                idx = len(list(out_dir.glob("fm_call_*.json"))) + 1
                debug_payload["response"] = str(resp)
                debug_payload["return_raw"] = True
                (out_dir / f"fm_call_{idx:04d}.json").write_text(
                    json.dumps(debug_payload, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8",
                )
            return resp

        if debug_dir and debug_payload is not None:
            out_dir = Path(debug_dir).expanduser()
            out_dir.mkdir(parents=True, exist_ok=True)
            idx = len(list(out_dir.glob("fm_call_*.json"))) + 1
            debug_payload["response"] = result
            debug_payload["empty_response_after_retries"] = last_empty
            debug_payload["return_raw"] = False
            (out_dir / f"fm_call_{idx:04d}.json").write_text(
                json.dumps(debug_payload, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )

        return result

    # Back-compat helper used by inducers expecting a `.completion(...)` object.
    def completion(self, **kwargs):
        kwargs.setdefault("model", self._model_string())
        for k, v in self._provider_kwargs().items():
            kwargs.setdefault(k, v)
        return litellm.completion(**kwargs)
