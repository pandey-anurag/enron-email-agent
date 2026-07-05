"""Ollama LLM factory + live metrics callback shared by all agents."""
import os
import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult
from langchain_ollama import ChatOllama

DEFAULT_MODEL = os.getenv("AGENT_MODEL", "gemma4:latest")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


class _MetricsPrinter(BaseCallbackHandler):
    """Prints token/s and latency after each LLM call to stderr."""

    def __init__(self) -> None:
        self._t_start: dict[UUID, float] = {}

    def on_llm_start(self, serialized: dict, prompts: list[str], *, run_id: UUID, **kw: Any) -> None:
        self._t_start[run_id] = time.perf_counter()

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kw: Any) -> None:
        elapsed = time.perf_counter() - self._t_start.pop(run_id, time.perf_counter())
        for gen_list in response.generations:
            for gen in gen_list:
                info = getattr(gen, "generation_info", None) or {}
                # Ollama embeds these in generation_info when not streaming,
                # or in response.llm_output for the aggregate.
                out_tokens = info.get("eval_count") or 0
                eval_ns = info.get("eval_duration") or 0
                if not out_tokens:
                    # fallback: estimate from response metadata
                    meta = (response.llm_output or {})
                    out_tokens = meta.get("eval_count", 0)
                    eval_ns = meta.get("eval_duration", 0)

                tps = (out_tokens / (eval_ns / 1e9)) if eval_ns > 0 else (out_tokens / elapsed if elapsed > 0 else 0)
                print(
                    f"\033[90m[llm] {out_tokens} tok  {tps:.1f} tok/s  {elapsed * 1000:.0f} ms\033[0m",
                    flush=True,
                )


_metrics_printer = _MetricsPrinter()


def get_llm(model: str = DEFAULT_MODEL, temperature: float = 0, metrics: bool = True) -> ChatOllama:
    """Return a ChatOllama instance.

    Set AGENT_MODEL env var to switch models. Pass metrics=False to silence the
    per-call token/s output (useful in batch pipelines).
    """
    callbacks = [_metrics_printer] if metrics else []
    return ChatOllama(
        model=model,
        base_url=OLLAMA_BASE_URL,
        temperature=temperature,
        callbacks=callbacks,
    )
