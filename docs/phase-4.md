# Phase 4 · Intent and policy retrieval

The API exposes an authenticated local assistant at `POST /v1/cases/assist` and a case-specific investigation at `POST /v1/cases/{id}/investigate`. It classifies a message into five synthetic intents, retrieves policy passages, and returns cited source evidence. When an OpenAI key is configured, the Responses API can produce a bounded finding and draft with citations restricted to supplied case and policy sources. The draft still requires reviewer action. Without a key, it returns extractive local guidance. It never triggers a payment or sends a message.

## Models and evaluation

The intent baseline uses TF-IDF features with logistic regression. It was compared to a simple keyword rules baseline on 40 synthetic examples using stratified four-fold cross-validation with a fixed seed. The classifier macro F1 is **0.6698**, below the rules baseline at **0.7196**. Confidence is uncalibrated, so this model is a reviewer hint and should not control queue routing.

The policy retriever uses TF-IDF over six locally authored synthetic policy passages. On 12 synthetic query and citation pairs, recall@1 and recall@3 are both **1.0**, and mean reciprocal rank is **1.0**. See the [evaluation output](phase-4-evaluation.json) and [reproducible script](../scripts/evaluate_ai.py).

## Grounding and limits

Responses include source IDs, headings, excerpts, and relevance scores. The assistant returns policy text directly rather than generating new policy claims. The policy and evaluation data are synthetic, small, and English-only. These scores do not establish performance on real merchant conversations. No external model API or customer data is used.

## Verify

The embedding and generation providers use explicit configuration, bounded request timeouts, cached policy embeddings, and an output-token cap. Test mocks cover provider adapter contracts. This workspace currently has no OpenAI, Stripe, or Zendesk credentials, so live external calls have not been verified.

Run `rtk proxy uv run --frozen pytest -q`, `rtk proxy uv run ruff check service tests scripts`, and `rtk proxy uv run python -m scripts.evaluate_ai` from the project directory. The latest full local result is **34 tests passed**, with clean Ruff checks.
