"""Small OpenAI-compatible client with no framework dependency."""

from __future__ import annotations

import json
import os
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .planner import ContextChunk


class ProviderError(RuntimeError):
    """A provider request failed without exposing credentials."""


class OpenAICompatibleClient:
    """Call any provider exposing the OpenAI chat-completions shape."""

    def __init__(self, *, endpoint: str, model: str, api_key_env: str = "OPENAI_API_KEY", timeout_seconds: float = 90) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds

    def complete(self, task: str, chunks: tuple[ContextChunk, ...]) -> str:
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            raise ProviderError(f"Missing API key in environment variable {self.api_key_env}")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are a coding agent. Make the smallest safe change supported by the supplied evidence. If evidence is insufficient, say so."},
                {"role": "user", "content": _compile_prompt(task, chunks)},
            ],
        }
        request = Request(
            self.endpoint + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode())
        except HTTPError as error:
            raise ProviderError(f"Provider returned HTTP {error.code}") from error
        except (URLError, TimeoutError) as error:
            raise ProviderError("Provider request failed") from error
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError("Provider response did not contain a chat completion") from error
        if not isinstance(content, str):
            raise ProviderError("Provider response content was not text")
        return content


def _compile_prompt(task: str, chunks: Iterable[ContextChunk]) -> str:
    evidence = []
    for chunk in chunks:
        location = chunk.source_path
        if chunk.start_line:
            location += f":{chunk.start_line}-{chunk.end_line or chunk.start_line}"
        evidence.append(f"<evidence path=\"{location}\">\n{chunk.text}\n</evidence>")
    return f"Task:\n{task}\n\nEvidence:\n" + "\n\n".join(evidence)
