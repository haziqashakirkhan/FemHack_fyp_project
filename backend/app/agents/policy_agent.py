"""Policy & Support specialist agent: answers strictly from retrieved Sahulat FAQ context."""

from typing import Any, Callable

from app.agents.base import AgentResult
from app.services.llm_client import LLMClient
from app.tools.policy_tools import retrieve_policy


class PolicySupportAgent:
    """Specialist agent for Sahulat refunds, cancellations, pricing, payments, safety, and support."""

    name = "policy_agent"

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        retriever: Callable[[str, int], dict[str, Any]] | None = None,
    ):
        self.llm = llm_client or LLMClient()
        self.retriever = retriever or retrieve_policy

    def handle(self, message: str, top_k: int = 3) -> AgentResult:
        retrieval = self.retriever(message, top_k)
        matches = retrieval.get("matches", [])
        tool_calls = [
            {
                "tool": "retrieve_policy",
                "args": {"question": message, "top_k": top_k},
                "match_count": len(matches),
            }
        ]

        if not matches:
            return AgentResult(
                agent_name=self.name,
                reply=(
                    "I could not find information about that in Sahulat's official Help Centre policy FAQ. "
                    "Please contact human support (9am-9pm) so an agent can assist you without guessing."
                ),
                llm_mode="fallback",
                tool_calls=tool_calls,
                data={"retrieved_sections": []},
            )

        context_blocks = [f"## {m['section']}\n{m['content']}" for m in matches]
        context_text = "\n\n".join(context_blocks)
        fallback = "According to Sahulat's Help Centre policy:\n" + "\n\n".join(
            f"[{m['section']}] {m['content']}" for m in matches
        )

        gen = self.llm.generate(
            system_prompt=(
                "Answer the user's policy question using ONLY the provided Sahulat FAQ sections. "
                "If the answer is not in the provided sections, state that clearly and do not invent rules."
            ),
            user_prompt=f"Question: {message}\n\nPolicy Context:\n{context_text}",
            fallback_text=fallback,
        )
        return AgentResult(
            agent_name=self.name,
            reply=gen.text,
            llm_mode=gen.llm_mode,
            tool_calls=tool_calls,
            data={"retrieved_sections": matches},
        )
