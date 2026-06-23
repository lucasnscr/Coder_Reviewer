from __future__ import annotations

from patchpilot_core.config import get_config
from patchpilot_core.models import AppSettings, CodingResult, ReviewResult, RunRecord, ValidationResult
from patchpilot_integrations.openai_client import OpenAICompatibleClient


class GalileoStructuredReviewer:
    def __init__(self) -> None:
        self.config = get_config()
        self.client = OpenAICompatibleClient()

    def review(
        self,
        run: RunRecord,
        diff_text: str,
        validation: ValidationResult,
        coding_result: CodingResult,
        settings: AppSettings,
    ) -> ReviewResult:
        profile = settings.models.review_profile
        if profile is None:
            return ReviewResult(
                decision="blocked",
                blocking_issues=["Reviewer profile is not configured."],
                final_summary="The run cannot complete because the reviewer is unavailable.",
            )

        trimmed_diff = diff_text[: self.config.REVIEW_MAX_DIFF_CHARS]
        system_prompt = (
            "You are Galileo, a strict structured code reviewer. "
            "Return valid JSON only with keys: decision, findings, missing_tests, "
            "blocking_issues, action_items, final_summary. "
            "Decide 'approved', 'changes_requested', or 'blocked'."
        )
        user_prompt = (
            f"Objective:\n{run.objective}\n\n"
            f"Implementation summary:\n{coding_result.summary}\n\n"
            f"Validation status: {validation.status}\n"
            f"Validation output:\n{validation.output[:6000]}\n\n"
            f"Diff:\n{trimmed_diff or '(no diff)'}"
        )
        payload = self._review_with_optional_litellm(profile, system_prompt, user_prompt)
        return ReviewResult.model_validate(payload)

    def _review_with_optional_litellm(self, profile, system_prompt: str, user_prompt: str) -> dict:
        try:
            from litellm import completion

            response = completion(
                model=profile.model_name,
                api_base=profile.base_url,
                api_key=profile.api_key or None,
                temperature=profile.temperature,
                max_tokens=profile.max_tokens,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = response.choices[0].message.content
            return self.client._parse_json(content)
        except Exception:
            return self.client.request_json(
                profile=profile,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
            )
