from service import ai_provider
from service.ai_assist import PASSAGES, assist


def test_assist_returns_policy_citations_and_abstains_on_unknown():
    result = assist("The provider failed my refund but support told me it was complete.")
    assert result["predicted_intent"] == "refund_failed"
    assert result["citations"]
    assert {item["id"] for item in result["citations"]} <= {p["id"] for p in PASSAGES}
    assert result["human_review_required"] is True
    vague = assist("Hello, I need help.")
    assert vague["needs_review"] is True


def test_llm_provider_falls_back_cleanly_without_a_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(ai_provider, "_ENV", {})
    assert ai_provider.generate_investigation({"case": {}}) is None


def test_invalid_embeddings_fall_back(monkeypatch):
    monkeypatch.setattr(ai_provider, "policy_embeddings", lambda: [[float("nan")]] * len(PASSAGES))
    monkeypatch.setattr(ai_provider, "embedding_query", lambda text: [1])
    result = assist("The refund failed.")
    assert result["retrieval_backend"] == "tfidf-local"
    assert result["citations"] and result["human_review_required"]
