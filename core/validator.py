# -*- coding: utf-8 -*-
"""Валидатор красных флагов: проверка комплекта титулов ЭТрН.
Каждое правило несёт norm_id — без него гвард NormTrace не пропустит флаг."""
import json, pathlib

class Validator:
    def __init__(self, kb_dir):
        with open(pathlib.Path(kb_dir) / "norms_base.json", encoding="utf-8") as f:
            self.norms = {n["norm_id"]: n for n in json.load(f)["norms"]}

    def _flag(self, code, text, norm_ids):
        for nid in norm_ids:
            assert nid in self.norms, f"флаг {code} ссылается на неизвестную норму {nid}"
        return {"flag": code, "text": text, "norm_ids": norm_ids,
                "citations": [self.norms[nid]["act"] + ", " + self.norms[nid]["ref"] for nid in norm_ids]}

    def check(self, bundle):
        """bundle: {"titles": [{"type": "T1"|"T2"|"T3", "mass_kg": float|None, "sender": str, "receiver": str}, ...],
                    "carrier_in_registry": bool|None, "gos_sopka_fix": bool|None,
                    "point_in_1855r": bool|None}"""
        flags = []
        titles = bundle.get("titles", [])
        types = [t["type"] for t in titles]

        # --- П1: последовательность титулов ---
        expected = ["T1", "T2", "T3"]
        got = [t for t in types if t in expected]
        if len(got) != len(set(got)):
            flags.append(self._flag("SEQ-DUP", "Дубликат титула: один и тот же титул встречается дважды", ["PP-931"]))
        if got and got != [t for t in expected if t in got]:
            # порядок с нарушением очерёдности
            order_ok = all(types.index(a) < types.index(b)
                           for i, a in enumerate(expected) for b in expected[i+1:]
                           if a in types and b in types)
            if not order_ok:
                flags.append(self._flag("SEQ-ORDER",
                    "Нарушена очерёдность титулов: файл ГО — первым, файл грузополучателя — последним",
                    ["PP-931"]))
        if "T3" in types and "T1" not in types:
            flags.append(self._flag("SEQ-T3-NO-T1",
                "Титул 3 (грузополучатель) есть, а титул 1 (грузоотправитель) не найден — первичным должен быть файл ГО",
                ["PP-931"]))

        # --- П2: сверка масс между титулами ---
        masses = {t["type"]: t.get("mass_kg") for t in titles}
        pairs = [("T1", "T2"), ("T2", "T3")]
        for a, b in pairs:
            ma, mb = masses.get(a), masses.get(b)
            if ma is not None and mb is not None and abs(ma - mb) > 0.001:
                flags.append(self._flag(f"MASS-{a}-{b}",
                    f"Масса груза не сходится между {a} ({ma} кг) и {b} ({mb} кг): признаки недостоверных сведений о грузе",
                    ["KOAP-12-21-1"]))

        # --- П3: перевозчик вне реестра (с 01.03.2027) ---
        if bundle.get("carrier_in_registry") is False:
            flags.append(self._flag("REG-NOT-IN",
                "Перевозчик не включён в реестр на «ГосЛог» — деятельность вне реестра после 01.03.2027",
                ["FZ-520", "KOAP-11-14-3"]))

        # --- П4: перечни бумажных исключений ---
        if bundle.get("gos_sopka_fix") is False:
            flags.append(self._flag("PAPER-NOSOPKA",
                "Ссылка на сбой для бумажной ТрН без фиксации ГосСОПКА не является основанием",
                ["MT-262"]))
        if bundle.get("point_in_1855r") is False:
            flags.append(self._flag("PAPER-NET1855",
                "Вхождение в перечень 1855-р не подтверждено: по п. 6 приказа 262 перечень не исчерпывающий ('в том числе'), требуется иное подтверждение отсутствия доступа к интернету",
                ["MT-262", "RP-1855-R"]))
        return flags
