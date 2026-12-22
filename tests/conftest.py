import pytest


@pytest.fixture(autouse=True)
def offline_providers(monkeypatch):
    # Integration tests must stay local even on a configured developer machine.
    from service import ai_provider
    from service.connectors import zendesk

    # Regression: a Compose shell with LOCAL_AI=1 bypassed mocked provider failure paths.
    # Tests requiring a particular model or search route opt in with monkeypatch.
    for key in (
        "LOCAL_AI",
        "POLICY_SEARCH_MODE",
        "OPENAI_NATIVE_TOOLS",
        "OPENAI_API_KEY",
        "OPENAI_API_KEY_FILE",
        "ZENDESK_SUBDOMAIN",
        "ZENDESK_EMAIL",
        "ZENDESK_API_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ai_provider, "_ENV", {})
    monkeypatch.setattr(zendesk, "_ENV", {})
