# -*- coding: utf-8 -*-
"""Сборка ответа LogBot: классификация + красные флаги + цитаты NormTrace.
Инвариант: answer всегда содержит citations; без них RuntimeError."""
import json, pathlib
import numpy as np

class Answerer:
    def __init__(self, kb_dir, model):
        import sys
        if str(kb_dir) not in sys.path:
            sys.path.insert(0, str(kb_dir))
        from core.normtrace import NormBase, log_unknown_query
        from core.validator import Validator
        self.kb_dir = pathlib.Path(kb_dir)
        self.normbase = NormBase(self.kb_dir / "kb")
        self.validator = Validator(self.kb_dir / "kb")
        self.log_unknown = lambda t: log_unknown_query(self.kb_dir, t)
        sc = json.load(open(self.kb_dir / "kb" / "scenarios.json", encoding="utf-8"))["scenarios"]
        self.by_cls = {s["cls_id"]: s for s in sc}
        ex = json.load(open(self.kb_dir / "kb" / "examples.json", encoding="utf-8"))["examples"]
        texts, labels = [], []
        for cls_id, phrases in ex.items():
            for p in phrases:
                texts.append(p); labels.append(cls_id)
        self.labels = np.array(labels)
        self.emb = np.load(self.kb_dir / "kb" / "ex_emb.npy")
        self.model = model
        self.THRESHOLD, self.MARGIN = 0.45, 0.04

    def _classify(self, text):
        q = self.model.encode([text], normalize_embeddings=True)[0]
        sims = self.emb @ q
        order = np.argsort(-sims)
        best_cls = self.labels[order[0]]
        second_i = next((int(i) for i in order if self.labels[i] != best_cls), None)
        margin = sims[order[0]] - (sims[second_i] if second_i is not None else -1.0)
        if sims[order[0]] < self.THRESHOLD or margin < self.MARGIN:
            self.log_unknown(text)
            return None
        return str(best_cls)

    def answer(self, text, bundle=None):
        cls_id = self._classify(text)
        if cls_id is None:
            # НЕ УВЕРЕН: не выдаём вердикт, только честный отказ и что уточнить
            cand = self.by_cls[str(self.labels[int(np.argmax(self.emb @ self.model.encode([text], normalize_embeddings=True)[0]))])]
            return {"status": "unsure", "cls_id": None,
                    "message": "Не уверен в сценарии. Уточните, пожалуйста:",
                    "questions": [
                        f"Если речь про \"{cand['name']}\" — подтвердите?",
                        "Доставка выделена в договоре отдельной услугой и тарифом?",
                        "Кто перевозит: своя машина, наёмный перевозчик или экспедитор?"],
                    "citations": []}

        s = self.by_cls[cls_id]
        citations = self.normbase.ensure_refs({"name": s["name"], "verdict_refs": s["verdict_refs"]})
        answer = {"status": "ok", "cls_id": cls_id, "name": s["name"],
                  "verdict": s["verdict"], "citations": citations}

        if bundle is not None:
            flags = self.validator.check(bundle)
            answer["flags"] = []
            for f in flags:
                ok_cit = self.normbase.ensure_refs({"name": f["flag"], "verdict_refs": f["norm_ids"]})
                answer["flags"].append({**f, "citations": ok_cit})
        # инвариант: вердикт без цитат не покидает систему
        if not answer["citations"]:
            raise RuntimeError("NormTrace violation: ответ без citations")
        return answer
