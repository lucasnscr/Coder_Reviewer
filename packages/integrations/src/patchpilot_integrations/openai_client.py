from __future__ import annotations

import json
import re

import httpx

from patchpilot_core.models import ModelProfile


class OpenAICompatibleClient:
    def request_json(self, *, profile: ModelProfile, system_prompt: str, user_prompt: str) -> dict:
        payload = {
            "model": profile.model_name,
            "temperature": profile.temperature,
            "max_tokens": profile.max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if profile.api_key:
            headers["Authorization"] = f"Bearer {profile.api_key}"
        response_format_payload = {**payload, "response_format": {"type": "json_object"}}
        try:
            data = self._post(profile.base_url, headers, response_format_payload)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code >= 500:
                raise
            data = self._post(profile.base_url, headers, payload)

        content = data["choices"][0]["message"]["content"]
        return self._parse_json(content)

    @staticmethod
    def _post(base_url: str, headers: dict[str, str], payload: dict) -> dict:
        response = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def _parse_json(content: str) -> dict:
        text = content.strip()
        if text.startswith("```"):
            match = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
            if match:
                text = match.group(1).strip()
        return json.loads(text)
