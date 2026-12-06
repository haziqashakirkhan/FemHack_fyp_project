"""Task 6 tests: RAG loading, section retrieval, grounded answers, and unanswerable policy rejection."""

from app.agents.policy_agent import PolicySupportAgent
from app.services.llm_client import LLMClient
from app.services.policy_rag import PolicyRAGService, load_policy_sections
from app.tools.policy_tools import retrieve_policy


def test_load_all_six_faq_sections():
    """Verify sahulat_policies_faq.md splits cleanly into its 6 official sections."""
    sections = load_policy_sections()
    titles = [s.section for s in sections]
    assert titles == [
        "Refunds",
        "Cancellations & rescheduling",
        "Pricing",
        "Payments",
        "Safety",
        "Support hours & escalation",
    ]


def test_rag_retrieves_grounded_policy_answers():
    """Verify PolicySupportAgent retrieves real FAQ rules across all major topics."""
    agent = PolicySupportAgent(llm_client=LLMClient(api_key=""))

    # Refunds (no-show & card timeline)
    r1 = agent.handle("What happens if a provider does not arrive on time (no-show)?")
    assert "60 minutes" in r1.reply
    assert r1.data["retrieved_sections"][0]["section"] == "Refunds"

    # Cancellations
    r2 = agent.handle("What is the late cancellation fee for home services or health?")
    assert "PKR 200" in r2.reply
    assert any(s["section"] == "Cancellations & rescheduling" for s in r2.data["retrieved_sections"])

    # Pricing
    r3 = agent.handle("Can a provider charge above the confirmed quote?")
    assert "not allowed" in r3.reply.lower()

    # Payments
    r4 = agent.handle("Do you accept JazzCash, Easypaisa, and Raast?")
    assert "JazzCash" in r4.reply and "Raast" in r4.reply

    # Safety
    r5 = agent.handle("Can I request a female provider for home visits?")
    assert "female provider" in r5.reply.lower()

    # Support hours
    r6 = agent.handle("What are your human support hours?")
    assert "9am-9pm" in r6.reply


def test_rag_rejects_unanswerable_policy_questions():
    """Verify out-of-FAQ questions return empty matches and do not invent policy rules."""
    rag = PolicyRAGService()
    agent = PolicySupportAgent(llm_client=LLMClient(api_key=""), retriever=lambda q, k=3: retrieve_policy(q, k))

    for question in (
        "Does Sahulat cover pet insurance or flight tickets?",
        "Can I pay with Bitcoin cryptocurrency?",
        "What is the CEO's salary?",
    ):
        assert rag.retrieve(question) == []
        res = agent.handle(question)
        assert res.data["retrieved_sections"] == []
        assert "could not find information" in res.reply.lower()
