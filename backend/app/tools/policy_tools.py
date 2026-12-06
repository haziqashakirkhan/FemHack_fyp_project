"""Policy retrieval tool backed by the sahulat_policies_faq.md RAG pipeline."""

from typing import Any

from app.services.policy_rag import get_policy_rag_service


def retrieve_policy(question: str, top_k: int = 3) -> dict[str, Any]:
    """Retrieve relevant policy sections from sahulat_policies_faq.md for a user question."""
    rag = get_policy_rag_service()
    matches = rag.retrieve(question, top_k=top_k)
    return {
        "question": question,
        "matches": matches,
        "source": "sahulat_policies_faq.md",
        "top_k": top_k,
    }
