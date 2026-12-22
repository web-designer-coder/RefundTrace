"""Reproducible holdout evaluation for intent routing and policy retrieval."""

import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

from service.ai_assist import ROWS, THRESHOLD, assist, intent_features, rules_intent

ROOT = Path(__file__).resolve().parents[1]
labels = [row["label"] for row in ROWS]
texts = [row["text"] for row in ROWS]
pipeline = make_pipeline(
    intent_features(),
    LogisticRegression(max_iter=1000, class_weight="balanced", random_state=17),
)
folds = StratifiedKFold(n_splits=4, shuffle=True, random_state=17)
probabilities = cross_val_predict(pipeline, texts, labels, cv=folds, method="predict_proba")
predicted = np.unique(labels)[probabilities.argmax(axis=1)]
rules = [rules_intent(text) for text in texts]
hybrid = [
    rule if rule != "other" and prob.max() < THRESHOLD else pred
    for rule, pred, prob in zip(rules, predicted, probabilities)
]
retrieval = json.loads((ROOT / "fixtures" / "retrieval_eval.json").read_text())
ranks = []
for row in retrieval:
    result = assist(row["query"], offline=True)
    ranks.append(
        next(
            (
                i + 1
                for i, source in enumerate(result["citations"])
                if source["id"] == row["expected"]
            ),
            0,
        )
    )
report = {
    "dataset": {
        "intent_examples": len(texts),
        "retrieval_queries": len(retrieval),
        "classes": sorted(set(labels)),
    },
    "intent": {
        "tfidf_logistic_macro_f1_4fold": round(f1_score(labels, predicted, average="macro"), 4),
        "hybrid_macro_f1": round(f1_score(labels, hybrid, average="macro"), 4),
        "keyword_baseline_macro_f1": round(f1_score(labels, rules, average="macro"), 4),
        "evaluation": "stratified 4-fold cross-validation; fixed random seed 17",
    },
    "retrieval": {
        "recall_at_1": round(sum(rank == 1 for rank in ranks) / len(ranks), 4),
        "recall_at_2": round(sum(0 < rank <= 2 for rank in ranks) / len(ranks), 4),
        "mrr": round(sum(1 / rank if rank else 0 for rank in ranks) / len(ranks), 4),
        "ranks": ranks,
    },
    "limitations": [
        "Synthetic, small, English-only examples. These scores do not predict merchant performance.",
        "Intent confidence is not calibrated. Low-confidence and other intents require human review.",
        "Retrieval returns policy excerpts. No generative model or payment tool is enabled.",
    ],
}
print(json.dumps(report, indent=2))
if (
    report["intent"]["tfidf_logistic_macro_f1_4fold"] < 0.66
    or report["intent"]["hybrid_macro_f1"] < report["intent"]["keyword_baseline_macro_f1"]
    or report["retrieval"]["recall_at_1"] < 1
):
    raise SystemExit("Regression on the fixed synthetic intent or policy examples")
