"""Build the runbook retrieval index (`python -m triage.build_index`).

Default backend: Lehmus embeddings. `--backend tfidf` (also used automatically in mock
mode) builds a local TF-IDF index that needs no API key.
"""
from __future__ import annotations

import argparse
import json
import pickle

import numpy as np

from . import config, lehmus
from .runbooks import all_runbooks, index_text


def build(backend: str = "lehmus") -> dict:
    rbs = all_runbooks()
    ids = list(rbs)
    texts = [index_text(rbs[i]) for i in ids]
    config.INDEX_DIR.mkdir(parents=True, exist_ok=True)
    if backend == "lehmus":
        vecs = np.asarray(lehmus.embed(texts), dtype=np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
        np.save(config.INDEX_DIR / "runbooks.npy", vecs)
        meta = {"backend": "lehmus", "model": config.models()["embedding"], "ids": ids, "dim": int(vecs.shape[1])}
        (config.INDEX_DIR / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    else:
        from sklearn.feature_extraction.text import TfidfVectorizer
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
        mat = vec.fit_transform(texts)
        with open(config.INDEX_DIR / "tfidf.pkl", "wb") as fh:
            pickle.dump({"vectorizer": vec, "matrix": mat, "ids": ids}, fh)
        meta = {"backend": "tfidf", "ids": ids}
        (config.INDEX_DIR / "tfidf_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["lehmus", "tfidf", "both"], default="both")
    a = ap.parse_args()
    if a.backend in ("tfidf", "both"):
        print("tfidf index:", build("tfidf")["backend"])
    if a.backend in ("lehmus", "both"):
        m = build("lehmus")
        print(f"lehmus index: {len(m['ids'])} runbooks, dim {m['dim']}")


if __name__ == "__main__":
    main()
