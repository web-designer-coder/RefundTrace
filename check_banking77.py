"""Explore PolyAI BANKING77 training labels only. Run with Python 3.9+.

Source and licence: https://github.com/PolyAI-LDN/task-specific-datasets/tree/master/banking_data
Casanueva et al. (2020), https://aclanthology.org/2020.nlp4convai-1.5/
No installation or API key needed. This downloads train.csv into memory.
"""
import csv
import hashlib
import io
import urllib.request
from collections import Counter

TRAIN = "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data/train.csv"
EXPECTED_SHA256 = "b06e26ac675513959a63135f11b94ea7786ed02da65db93a5650d8838cbc664b"
LABEL = "Refund_not_showing_up"


def main():
    with urllib.request.urlopen(TRAIN, timeout=30) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != EXPECTED_SHA256:
        raise ValueError("Upstream training file changed. Review the new version before comparing results.")
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    labels = Counter(row["category"] for row in rows)
    hits = Counter(row["category"] for row in rows if "refund" in row["text"].casefold())
    count = sum(hits.values())
    print(f"Training split only | {len(rows):,} rows | {len(labels)} labels")
    print(f"{count} rows contain the substring 'refund' ignoring case.")
    for label, n in hits.most_common():
        print(f"{label:42} {n:3} of {labels[label]:3}")
    print(f"Precision for {LABEL} = {hits[LABEL]}/{count} = {hits[LABEL]/count:.1%}")
    print(f"Recall for {LABEL} = {hits[LABEL]}/{labels[LABEL]} = {hits[LABEL]/labels[LABEL]:.1%}")
    print("Exploratory counts only. No test split, merchant outcomes or deployment estimates.")


if __name__ == "__main__":
    main()
