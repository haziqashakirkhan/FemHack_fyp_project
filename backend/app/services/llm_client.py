"""Groq LLM wrapper with explicit deterministic fallback mode."""

from dataclasses import dataclass
from typing import Optional

from app.core.config import get_settings
from app.core.logging_config import configure_logging

logger = configure_logging()


@dataclass
class LLMGenerationResult:
    """Result from LLM generation explicitly tagged with execution mode."""

    text: str
    llm_mode: str  # "groq" | "fallback"
    model: Optional[str] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    error_type: Optional[str] = None


class LLMClient:
    """Thin wrapper around Groq Chat API with safe offline fallback."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.groq_api_key).strip()
        self.model = model or settings.groq_model

    @property
    def is_groq_enabled(self) -> bool:
        return bool(self.api_key)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        fallback_text: str,
        temperature: float = 0.1,
    ) -> LLMGenerationResult:
        """
        Generate a response via Groq if GROQ_API_KEY is configured; otherwise return fallback_text.

        Always reports exact `llm_mode` so fallback responses are never mislabeled as LLM output.
        """
        if not self.is_groq_enabled:
            return LLMGenerationResult(text=fallback_text, llm_mode="fallback", model=None)

        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            from langchain_groq import ChatGroq

            for candidate_model in dict.fromkeys([self.model, "openai/gpt-oss-20b"]):
                try:
                    llm = ChatGroq(
                        api_key=self.api_key,
                        model=candidate_model,
                        temperature=temperature,
                        max_tokens=512,
                    )
                    response = llm.invoke(
                        [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
                    )
                    content = str(response.content).strip()
                    if content:
                        usage = getattr(response, "usage_metadata", None) or {}
                        if not usage and isinstance(getattr(response, "response_metadata", None), dict):
                            usage = response.response_metadata.get("token_usage") or {}
                        p_tok = usage.get("input_tokens") or usage.get("prompt_tokens")
                        c_tok = usage.get("output_tokens") or usage.get("completion_tokens")
                        t_tok = usage.get("total_tokens")
                        return LLMGenerationResult(
                            text=content,
                            llm_mode="groq",
                            model=candidate_model,
                            prompt_tokens=int(p_tok) if p_tok is not None else None,
                            completion_tokens=int(c_tok) if c_tok is not None else None,
                            total_tokens=int(t_tok) if t_tok is not None else None,
                        )
                except Exception as model_exc:
                    if "NotFoundError" in type(model_exc).__name__ and candidate_model != "openai/gpt-oss-20b":
                        logger.warning("Configured Groq model '%s' unavailable; retrying with openai/gpt-oss-20b", candidate_model)
                        continue
                    raise

            return LLMGenerationResult(text=fallback_text, llm_mode="fallback", model=None)
        except Exception as exc:
            err_name = type(exc).__name__
            logger.warning("Groq call failed; using deterministic fallback: %s", err_name)
            return LLMGenerationResult(text=fallback_text, llm_mode="fallback", model=None, error_type=err_name)
