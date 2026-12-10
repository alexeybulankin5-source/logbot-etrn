# -*- coding: utf-8 -*-
"""Пересборка эмбеддинг-кэша базы знаний.
Запускать ПОСЛЕ любой правки kb/examples.json или kb/scenarios.json:
    python tools/rebuild_emb.py
Порядок строк в ex_emb.npy должен совпадать с порядком examples.json,
его строит core/answering.py (iter по dict в порядке вставки).
"""
import json, pathlib, sys
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent

def main():
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    ex = json.load(open(ROOT / "kb" / "examples.json", encoding="utf-8"))["examples"]
    texts, labels = [], []
    for cls_id, phrases in ex.items():
        for p in phrases:
            texts.append(p); labels.append(cls_id)
    emb = model.encode(texts, normalize_embeddings=True)
    assert emb.shape[0] == len(labels), "рассинхрон emb и labels недопустим"
    np.save(ROOT / "kb" / "ex_emb.npy", emb)
    print(f"PASS ex_emb.npy пересобран: {emb.shape[0]} строк под {len(set(labels))} сценариям")

if __name__ == "__main__":
    main()
