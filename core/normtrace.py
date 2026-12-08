# -*- coding: utf-8 -*-
"""NormTrace: ни один вывод LogBot не выдаётся без привязки к норме.
Правило проекта: блок ответа без norm_id не покидает систему."""
import json, pathlib, datetime

class NormBase:
    def __init__(self, kb_dir):
        self.kb_dir = pathlib.Path(kb_dir)
        with open(self.kb_dir / "norms_base.json", encoding="utf-8") as f:
            self.norms = {n["norm_id"]: n for n in json.load(f)["norms"]}

    def get(self, norm_id):
        return self.norms.get(norm_id)

    def citation(self, norm_id):
        n = self.norms.get(norm_id)
        if n is None:
            return f"[?] {norm_id} — норма не найдена в базе (штрафной лог)"
        status = "" if n["status"] == "active" else " (НЕ ПОДТВЕРЖДЕНА)" if n["status"] == "to_verify" else " (pending)"
        dates = ""
        if n.get("valid_from"): dates += f" с {n['valid_from']}"
        if n.get("valid_to"):   dates += f" до {n['valid_to']}"
        return f"[{n['act']}, {n['ref']}{dates}]{status}"

    def ensure_refs(self, block):
        """Гвард: блок вывода обязан иметь верифицированные ссылки на нормы."""
        refs = block.get("verdict_refs") or block.get("norm_ids") or []
        if not refs:
            raise ValueError(f"NormTrace violation: блок '{block.get('name', block)}' без norm_id не покидает систему")
        missing = [r for r in refs if r not in self.norms]
        if missing:
            raise ValueError(f"NormTrace violation: нормы отсутствуют в базе: {missing}")
        return [self.citation(r) for r in refs]

    def is_expired(self, norm_id, on_date=None):
        n = self.norms.get(norm_id)
        if not n: return None
        d = on_date or datetime.date.today().isoformat()
        vf, vt = n.get("valid_from"), n.get("valid_to")
        return bool((vf and d < vf) or (vt and d > vt))

def log_unknown_query(kb_dir, text):
    p = pathlib.Path(kb_dir) / "data" / "unknown_queries.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now().isoformat()}\t{text}\n")
