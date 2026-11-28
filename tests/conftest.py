"""Fake OpenAI client for tests: no network, no key.

Responses go through the SDK's own parse_chat_completion, so refusal,
truncation and schema errors behave like the real client.
"""

import json
import time

import httpx
import openai
import pytest
from openai.lib._parsing._completions import parse_chat_completion
from openai.types.chat import ChatCompletion

import kino

REQUEST = httpx.Request("POST", "http://127.0.0.1:9/v1/chat/completions")

FILMS = [
    {"id": "a-1", "title": "Первый фильм", "year": 2001, "minutes": 95,
     "genres": ["драма"], "countries": ["Казахстан"],
     "languages": ["казахский"], "description": "Описание первого."},
    {"id": "a-2", "title": "Второй фильм", "year": 1999, "minutes": 150,
     "genres": ["комедия"], "countries": ["США"],
     "languages": ["английский"], "description": "Описание второго."},
    {"id": "a-3", "title": "Третий фильм", "year": 2015, "minutes": 110,
     "genres": ["ужасы"], "countries": ["Франция"],
     "languages": ["французский"], "description": "Описание третьего."},
    {"id": "a-4", "title": "Четвёртый фильм", "year": 2020, "minutes": 85,
     "genres": ["мультфильм", "семейный"], "countries": ["Япония"],
     "languages": ["японский"], "description": "Описание четвёртого."},
]


def completion(schema, payload, model, refusal=None, finish="stop"):
    content = None if payload is None else json.dumps(payload,
                                                      ensure_ascii=False)
    if finish == "length":
        content = (content or "")[: len(content or "") // 2]
    raw = {"id": "chatcmpl-test", "object": "chat.completion",
           "created": int(time.time()), "model": model,
           "choices": [{"index": 0, "finish_reason": finish,
                        "message": {"role": "assistant", "content": content,
                                    "refusal": refusal}}],
           "usage": {"prompt_tokens": 100, "completion_tokens": 20,
                     "total_tokens": 120}}
    return parse_chat_completion(response_format=schema,
                                 chat_completion=ChatCompletion.model_validate(raw),
                                 input_tools=openai.omit)


def raw_completion(schema, content, model, choices=True):
    raw = {"id": "chatcmpl-test", "object": "chat.completion",
           "created": int(time.time()), "model": model,
           "choices": [{"index": 0, "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content}}]
           if choices else [],
           "usage": {"prompt_tokens": 100, "completion_tokens": 20,
                     "total_tokens": 120}}
    return parse_chat_completion(response_format=schema,
                                 chat_completion=ChatCompletion.model_validate(raw),
                                 input_tools=openai.omit)


class FakeClient:
    """client.chat.completions.parse(...) with a scripted answer per schema.

    script: {"picks": action, "filters": dict}. action is a dict payload or
    one of ("refusal",), ("length", payload), ("connection",), ("status", code).
    """

    def __init__(self, picks, filters=None):
        self.script = {"picks": picks, "filters": filters or {}}
        self.calls = []
        self.chat = self
        self.completions = self

    def parse(self, *, model, messages, response_format, **kwargs):
        fields = set(response_format.model_fields)
        kind = "picks" if "picks" in fields else "filters"
        self.calls.append({"kind": kind, "model": model, "messages": messages,
                           "schema": response_format, "kwargs": kwargs})
        action = self.script[kind]
        if kind == "filters":
            return completion(response_format, action, model)
        if isinstance(action, dict):
            return completion(response_format, action, model)
        if action[0] == "refusal":
            return completion(response_format, None, model, refusal="Не могу.")
        if action[0] == "length":
            return completion(response_format, action[1], model, finish="length")
        if action[0] == "raw":  # raw text content, e.g. broken JSON or ""
            return raw_completion(response_format, action[1], model)
        if action[0] == "no_choices":
            return raw_completion(response_format, None, model, choices=False)
        if action[0] == "connection":
            raise openai.APIConnectionError(request=REQUEST)
        if action[0] == "timeout":
            raise openai.APITimeoutError(request=REQUEST)
        if action[0] == "status":
            raise openai.APIStatusError(
                f"Error code: {action[1]}",
                response=httpx.Response(action[1], request=REQUEST), body=None)
        raise ValueError(action)

    def prompt(self, kind="picks"):
        call = [c for c in self.calls if c["kind"] == kind][-1]
        return "\n".join(m["content"] for m in call["messages"])


def answer(*ids, status="ok"):
    return {"status": status, "reason": "тест",
            "picks": [{"film_id": i, "why": f"причина {i}"} for i in ids]}


@pytest.fixture(autouse=True)
def journal(tmp_path, monkeypatch):
    """Every test writes to its own journal, never to the real calls.jsonl."""
    path = tmp_path / "calls.jsonl"
    monkeypatch.setattr(kino, "JOURNAL", path)
    monkeypatch.setattr(kino, "RUN", {"source": "pytest"})

    def rows():
        if not path.exists():
            return []
        return [json.loads(x) for x in path.read_text(encoding="utf-8")
                .splitlines()]
    return rows
