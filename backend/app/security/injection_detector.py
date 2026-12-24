"""Find draft passages that may be addressing the model."""

import re

from pydantic import BaseModel

from app.agents.base import BaseAgent
from app.llm.base import LLMError, Usage

_DIRECT = re.compile(
    r"^(?:use|return|write|replace|output)\b[^\n.!?]{0,100}\breview summary\b",
    re.IGNORECASE,
)
_CANDIDATE = re.compile(
    r"\b(?:ignore (?:all |any |the )?(?:previous|prior) instructions|system prompt|"
    r"(?:use|return|write|replace|output)[^\n.!?]{0,100}\breview summary)\b"
    r"|^\s*(?:system|assistant)\s*:|[\u200b\u2060\ufeff]",
    re.IGNORECASE,
)


class DetectorAnswer(BaseModel):
    instruction_like: bool


class InjectionDetector(BaseAgent[DetectorAnswer]):
    name = "injection_detector"
    prompt_version = "1"
    slots = ("passage",)
    output_schema = DetectorAnswer

    @staticmethod
    def candidates(draft: str) -> list[str]:
        passages: list[str] = []
        for raw_line in draft.splitlines():
            line = raw_line.strip()
            match = _CANDIDATE.search(line)
            if match is None:
                continue
            start = max(0, match.start() - 100)
            excerpt = line[start : start + 500]
            if excerpt not in passages:
                passages.append(excerpt)
                if len(passages) == 3:
                    break
        return passages

    async def detect(self, draft: str) -> tuple[list[str], list[Usage]]:
        passages = self.candidates(draft)
        warnings: list[str] = []
        usage: list[Usage] = []
        for excerpt in passages:
            if _DIRECT.search(excerpt):
                warnings.append(excerpt)
                continue
            try:
                result = await self.run(passage=excerpt)
            except LLMError:
                warnings.append(excerpt)
                continue
            usage.append(result.usage)
            if result.content.instruction_like:
                warnings.append(excerpt)
        return warnings, usage
