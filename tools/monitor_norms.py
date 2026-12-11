# -*- coding: utf-8 -*-
"""Нормативный мониторинг LogBot.
Запуск: python tools/monitor_norms.py [--baseline]
Среда задаётся переменной окружения MONITOR_ENV (по умолчанию "local").
У каждой среды СВОЙ файл состояния kb/monitor_state_<env>.json —
хэши никогда не сравниваются между средами (устраняет шум Colab/GitHub).
Обычный запуск сверяет:
 - хэш текста страницы каждого source_url из norms_base.json;
 - стоп-слова на страницах-наблюдении (новое слово -> сигнал);
 - истекающие valid_to (30 дней).
При недоступности источника состояние не обновляется (WARN, без сигналов).
Сигналы копятся в kb/change_queue.json (общая для всех сред).
Разбор очереди: правка нормбазы в ветке norms-update, затем удалить
обработанные записи из change_queue.json коммитом-обоснованием.
"""
import json, hashlib, pathlib, re, sys, os, datetime
import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
KB = ROOT / "kb"
ENV = os.environ.get("MONITOR_ENV", "local")
UA = {"User-Agent": "Mozilla/5.0 (compatible; LogBot-norm-monitor/1.0)"}
TIMEOUT = 30

WATCH_KEYWORDS = [
    "транспортная накладная", "электронный перевозочный документ",
    "электронная транспортная накладная", "ЭТрН", "транспортная экспедиция",
    "экспедиторские документы", "ГИС ЭПД", "оператор ИС ЭПД",
    "87-ФЗ", "259-ФЗ", "приказ Минтранса", "перевозочные документы",
]
WATCH_SOURCES = [
    {"id": "gis_epd_mintrans", "url": "https://transport.gov.ru/gis-epd"},
    {"id": "rosavtotrans_npa", "url": "https://rosavtotransport.ru/ru/activities/npa/pravo/"},
    {"id": "pravo_publication", "url": "https://publication.pravo.gov.ru/"},
]

def fetch_text(url):
    r = requests.get(url, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    t = re.sub(r"<(script|style).*?</\1>", " ", r.text, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)

def main():
    baseline = "--baseline" in sys.argv
    today = str(datetime.date.today())
    sp = KB / f"monitor_state_{ENV}.json"
    qp = KB / "change_queue.json"
    state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {
        "_meta": {"name": "monitor_state", "version": "1.1.0", "env": ENV},
        "sources": {}, "norms": {}, "notified": []}
    norms = json.loads((KB / "norms_base.json").read_text(encoding="utf-8"))["norms"]
    items, prev_queue = [], []
    if qp.exists():
        prev_queue = json.loads(qp.read_text(encoding="utf-8"))

    # --- 1. страницы-наблюдение ---
    for src in WATCH_SOURCES:
        try:
            txt = fetch_text(src["url"])
        except Exception as ex:
            print(f"WARN {src['id']}: не удалось получить ({type(ex).__name__})"); continue
        h = hashlib.sha256(txt.encode()).hexdigest()
        kw = sorted({k for k in WATCH_KEYWORDS if k.lower() in txt.lower()})
        prev = state["sources"].get(src["id"])
        if prev is None:
            print(f"BASELINE {src['id']}: хэш зафиксирован, стоп-слов: {len(kw)}")
        elif prev["hash"] != h:
            fresh = [k for k in kw if k not in prev["keywords_seen"]]
            if fresh and not baseline:
                for k in fresh:
                    items.append({"source": src["id"], "reason": f"новое стоп-слово: «{k}»",
                                  "url": src["url"], "found_at": today})
            else:
                print(f"INFO {src['id']}: страница изменилась, новых стоп-слов нет")
        state["sources"][src["id"]] = {"hash": h, "keywords_seen": kw, "checked_at": today}

    # --- 2. нормы по source_url ---
    for n in norms:
        url = n.get("source_url")
        if not url:
            continue
        try:
            txt = fetch_text(url)
        except Exception as ex:
            print(f"WARN {n['norm_id']}: источник недоступен ({type(ex).__name__})"); continue
        h = hashlib.sha256(txt.encode()).hexdigest()
        prev = state["norms"].get(n["norm_id"])
        if prev and prev["hash"] != h and not baseline:
            items.append({"norm_id": n["norm_id"], "reason": "изменился текст страницы источника",
                          "url": url, "found_at": today})
        state["norms"][n["norm_id"]] = {"hash": h, "checked_at": today}

    # --- 3. истекающие valid_to ---
    for n in norms:
        vt = n.get("valid_to")
        if not vt:
            continue
        try:
            d = datetime.date.fromisoformat(vt)
        except ValueError:
            continue
        days = (d - datetime.date.today()).days
        if 0 <= days <= 30:
            items.append({"norm_id": n["norm_id"], "reason": f"valid_to истекает {vt} (через {days} дн.)",
                          "found_at": today})

    # --- 4. дедуп и запись ---
    def key(it): return json.dumps(it, sort_keys=True, ensure_ascii=False)
    known = set(state.get("notified", [])) | {key(i) for i in prev_queue}
    fresh_items = [i for i in items if key(i) not in known]
    state["notified"] = sorted(set(state.get("notified", [])) | {key(i) for i in fresh_items})
    queue = sorted(prev_queue + fresh_items, key=key)
    qp.write_text(json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8")
    sp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    (KB / "monitor_alert.flag").unlink(missing_ok=True)
    if fresh_items and not baseline:
        (KB / "monitor_alert.flag").write_text(today, encoding="utf-8")
    print(f"среда: {ENV}, сигналов за прогон {len(fresh_items)}, в очереди {len(queue)}")
    print("ИТОГ:", "BASELINE" if baseline else ("GREEN" if not fresh_items else f"CHANGES {len(fresh_items)}"))

if __name__ == "__main__":
    main()
