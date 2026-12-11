# -*- coding: utf-8 -*-
"""LogBot ЭТрН — веб-интерфейс (Streamlit)."""
import sys, pathlib, io, re, traceback, zipfile
import streamlit as st
from sentence_transformers import SentenceTransformer

KB_DIR = pathlib.Path(__file__).parent
if str(KB_DIR) not in sys.path:
    sys.path.insert(0, str(KB_DIR))
from core.answering import Answerer
from core.generator import Generator

st.set_page_config(page_title="LogBot ЭТрН", page_icon="🚚", layout="wide")
st.title("LogBot ЭТрН")
st.caption("Ассистент по электронным перевозочным документам. Каждый вердикт несёт реквизиты нормы (NormTrace). "
           "Система не подписывает документы и не заменяет аккредитованного оператора ИС ЭПД.")

@st.cache_resource
def load():
    model = SentenceTransformer("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    return Answerer(KB_DIR, model), Generator(KB_DIR / "kb")

ans, gen = load()

tab_q, tab_g = st.tabs(["Вердикт по вопросу", "Собрать титулы Т1–Т4"])

# ---------- вкладка 1: классификатор + валидатор ----------
with tab_q:
    q = st.text_area("Текст вопроса", height=100,
                     placeholder="Например: перевезём груз на своей машине, доставка в договоре не выделена")
    with st.expander("Титулы ЭТрН и флаги"):
        n_titles = st.number_input("Сколько титулов?", min_value=0, max_value=5, value=0)
        titles = []
        for i in range(n_titles):
            c1, c2, c3, c4 = st.columns([1, 2, 2, 2])
            ttype = c1.selectbox(f"Тип {i+1}", ["T1", "T2", "T3"], key=f"t{i}")
            mass = c2.number_input("Масса, кг", min_value=0.0, value=1000.0, key=f"m{i}")
            sender = c3.text_input("Отправитель", value="ООО А", key=f"s{i}")
            receiver = c4.text_input("Получатель", value="ООО Б", key=f"r{i}")
            titles.append({"type": ttype, "mass_kg": float(mass),
                           "sender": sender, "receiver": receiver})
        TRISTATE = ["не проверять", "да", "нет"]
        reg = st.selectbox("Перевозчик в реестре «ГосЛог»?", TRISTATE, 0)
        sopka = st.selectbox("Сбой зафиксирован ГосСОПКА?", TRISTATE, 0)
        net1855 = st.selectbox("Пункт в перечне 1855-р (нет интернета)?", TRISTATE, 0)

    def tri(v):
        return None if v == "не проверять" else (v == "да")

    if st.button("Получить вердикт", type="primary", key="btn_q") and q.strip():
        bundle = None
        if titles or any(v != "не проверять" for v in (reg, sopka, net1855)):
            bundle = {"titles": titles, "carrier_in_registry": tri(reg),
                      "gos_sopka_fix": tri(sopka), "point_in_1855r": tri(net1855)}
        r = ans.answer(q.strip(), bundle=bundle)
        if r["status"] == "unsure":
            st.warning(r["message"])
            for question in r["questions"]:
                st.markdown(f"- {question}")
        else:
            st.success(f"Сценарий: {r['name']} ({r['cls_id']})")
            st.markdown("### Вердикт")
            st.write(r["verdict"])
            st.markdown("### Реквизиты норм")
            for cit in r["citations"]:
                st.markdown(f"- {cit}")
            if r.get("flags"):
                st.markdown("### Красные флаги")
                for f in r["flags"]:
                    st.error(f"**{f['flag']}**: {f['text']}")
                    for cit in f["citations"]:
                        st.markdown(f"  - {cit}")
            else:
                st.info("Красных флагов не выявлено.")

# ---------- вкладка 2: генератор титулов ----------

def _split_fio(s):
    parts = (s or "").split()
    if len(parts) >= 3: return {"surname": parts[0], "name": parts[1], "patronymic": " ".join(parts[2:])}
    if len(parts) == 2: return {"surname": parts[0], "name": parts[1], "patronymic": ""}
    return {"surname": s or "", "name": "", "patronymic": ""}

def _split_cargo(s):
    m = re.search(r"(\d+)\s*(?:мест|паллет)", s or "")
    return {"name": (s or "").split(",")[0].strip() or "Груз",
            "state": "Исправно", "packing": "Паллеты",
            "places": m.group(1) if m else "1", "brutto": "1000"}

def _parse_addr(s):
    city = (s or "").split(",")[0].replace("г.", "").strip() or "Город"
    street, house = "", ""
    for part in (s or "").split(",")[1:]:
        part = part.strip()
        if "ул." in part: street = part.replace("ул.", "").strip()
        elif part.split()[:1] and part.split()[0].isdigit(): house = part.strip()
    return {"index": "000000", "region": "77", "city": city, "street": street or "Неизвестная", "house": house or "1"}

with tab_g:
    st.caption("Скелет файлов обмена по приказу ФНС ЕД-7-26/1065@ (версия схемы 5.01). "
               "Файлы предназначены для отладки и ознакомления со структурой; "
               "подписание возможно только через аккредитованного оператора ИС ЭПД.")
    c1, c2 = st.columns(2)
    consignor = c1.text_input("Грузоотправитель", "ООО А")
    consignee = c2.text_input("Грузополучатель", "ООО Б")
    carrier = c1.text_input("Перевозчик", "Перевозчик ООО В")
    vehicle = c2.text_input("Транспортное средство", "ГАЗель NEXT")
    driver = c1.text_input("Водитель", "Иванов И.И.")
    cargo = c2.text_input("Груз", "Паллеты с техникой, 12 мест")
    with st.expander("Реквизиты участников, ТС и водительского удостоверения"):
        c1, c2, c3 = st.columns(3)
        inn_go = c1.text_input("ИНН грузоотправителя", "")
        kpp_go = c1.text_input("КПП грузоотправителя", "")
        inn_gp = c2.text_input("ИНН грузополучателя", "")
        kpp_gp = c2.text_input("КПП грузополучателя", "")
        inn_carr = c3.text_input("ИНН перевозчика", "")
        kpp_carr = c3.text_input("КПП перевозчика", "")
        c1, c2, c3 = st.columns(3)
        vu_series = c1.text_input("Серия ВУ", "")
        vu_num = c2.text_input("Номер ВУ", "")
        vu_date = c3.text_input("Дата выдачи ВУ (ДД.ММ.ГГГГ)", "")
        reg_num = st.text_input("Госномер ТС", "")
    c1, c2 = st.columns(2)
    contract_num = c1.text_input("Договор, номер", "Д-17")
    contract_date = c2.text_input("Договор, дата", "01.12.2026")
    load_addr = c1.text_input("Адрес погрузки", "г. Владимир, ул. Промышленная 1")
    unload_addr = c2.text_input("Адрес выгрузки", "г. Тула, ул. Складская 2")

    if st.button("Собрать комплект", type="primary", key="btn_g"):
        drv = _split_fio(driver)
        if not drv["name"]:
            st.error("Укажите ФИО подписанта полностью — схема требует атрибут «Имя».")
            st.stop()
        errs = []
        for label, val in (("ИНН грузоотправителя", inn_go), ("ИНН грузополучателя", inn_gp),
                           ("ИНН перевозчика", inn_carr)):
            if val.strip() and not re.fullmatch(r"\d{10}(\d{2})?", val.strip()):
                errs.append(f"{label}: 10 или 12 цифр")
        for label, val in (("КПП грузоотправителя", kpp_go), ("КПП грузополучателя", kpp_gp),
                           ("КПП перевозчика", kpp_carr)):
            if val.strip() and not re.fullmatch(r"\d{9}", val.strip()):
                errs.append(f"{label}: 9 цифр")
        if vu_num.strip() and not re.fullmatch(r"\d{6,12}", vu_num.strip()):
            errs.append("Номер ВУ: от 6 до 12 цифр")
        if vu_series.strip() and not re.fullmatch(r"[0-9А-ЯЁ]{2,4}", vu_series.strip()):
            errs.append("Серия ВУ: 2–4 цифры или буквы")
        if vu_date.strip() and not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", vu_date.strip()):
            errs.append("Дата выдачи ВУ: формат ДД.ММ.ГГГГ")
        if errs:
            st.error("Проверьте реквизиты: " + "; ".join(errs))
            st.stop()
        form = {
            "tn_num": contract_num, "tn_date": contract_date,
            "order_num": contract_num, "order_date": contract_date,
            "go": {"name": consignor, "inn": inn_go.strip() or "0000000000", "kpp": kpp_go.strip() or "000000000"},
            "gp": {"name": consignee, "inn": inn_gp.strip() or "0000000000", "kpp": kpp_gp.strip() or "000000000"},
            "carrier": {"name": carrier, "inn": inn_carr.strip() or "0000000000", "kpp": kpp_carr.strip() or "000000000"},
            "driver": {**drv, "vu_num": vu_num.strip() or "0000000000", "vu_series": vu_series.strip() or "0000", "vu_date": vu_date.strip() or "01.01.2026"},
            "signatory": {**drv, "status": "1"},
            "cargo": _split_cargo(cargo),
            "vehicle": {"reg": reg_num.strip() or "А000АА00", "own_type": "1", "type": "Фургон",
                        "brand": vehicle, "capacity": "1500", "capacity_pax": "10"},
            "addr_delivery": _parse_addr(unload_addr),
            "addr_loading": _parse_addr(load_addr),
            "loading_note": "Погрузка силами и средствами грузоотправителя",
        }
        try:
            t1 = gen.make_t1_form(form, date=None)
            fname = t1.get("ИдФайл", "ON_TRNACLGROT_LOGBOT")
            t2 = gen.make_t2(fname, carrier, "погрузка без замечаний", form=form)
            t3 = gen.make_t3(consignee, int(form["cargo"]["places"]), form=form)
            t4 = gen.make_t4(carrier, "", form=form)
        except Exception as ex:
            st.error(f"Сборка не удалась: {ex}\n{traceback.format_exc()}")
            st.stop()
        st.success(f"Комплект собран. Имя файла обмена: {fname[:60]}…")

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, root in [("T1", t1), ("T2", t2), ("T3", t3), ("T4", t4)]:
                z.writestr(f"{fname}_{name}.xml", gen.to_xml(root))
        st.download_button("Скачать комплект Т1–Т4 (zip)",
                           data=buf.getvalue(),
                           file_name=f"{fname}_komplekt.zip",
                           mime="application/zip")
        st.markdown("Опорная норма формата: приказ ФНС России от 09.12.2021 № ЕД-7-26/1065@ (версия схемы 5.01).")

st.divider()
st.caption("Ответы носят справочный характер и не являются юридической консультацией. "
           "Перед подписанием документов сверяйте реквизиты норм с актуальными редакциями.")


# ===== ДИАГНОСТИКА НОРМАТИВНЫХ ИСТОЧНИКОВ (v1) =====
with st.sidebar.expander("Диагностика нормативных источников"):
    if st.button("Проверить доступность"):
        import requests as _rq, datetime as _dt
        _UA = {"User-Agent": "Mozilla/5.0 (compatible; LogBot-norm-monitor/1.0)"}
        _targets = [
            ("проверка сети (example.com)", "https://example.com"),
            ("Минтранс ГИС ЭПД", "https://transport.gov.ru/gis-epd"),
            ("Росавтотранс НПА", "https://rosavtotransport.ru/ru/activities/npa/pravo/"),
            ("pravo.gov.ru (публикации)", "https://publication.pravo.gov.ru/"),
        ]
        st.caption(f"проверка {_dt.date.today()}, сервер Streamlit Cloud")
        for _name, _url in _targets:
            try:
                _r = _rq.get(_url, headers=_UA, timeout=10)
                st.write(f"{_name}: **HTTP {_r.status_code}**, {len(_r.content)} байт")
            except Exception as _e:
                st.write(f"{_name}: **сбой** — {type(_e).__name__}")
        st.caption("HTTP 200 = источник доступен с серверов Streamlit; "
                   "timeout/451 = гео-ограничение, мониторинг нужен с российского IP")


# ===== СИГНАЛЫ МОНИТОРИНГА ИЗМЕНЕНИЙ НОРМАТИВКИ (v1) =====
import json as _json, pathlib as _pl
_kb_dir = _pl.Path(__file__).resolve().parent / "kb"
def _load(name, default):
    try:
        return _json.loads((_kb_dir / name).read_text(encoding="utf-8"))
    except Exception:
        return default
_queue = _load("change_queue.json", [])
_state = _load("monitor_state_manual.json", {})
_last = ""
for _s in _state.get("sources", {}).values():
    if _s.get("checked_at", "") > _last:
        _last = _s["checked_at"]
with st.sidebar.expander(f"Сигналы мониторинга ({len(_queue)})"):
    if _last:
        st.caption(f"последняя сверка источников: {_last}")
    if not _queue:
        st.caption("Очередь пуста — изменений нормативки не зафиксировано.")
    for _i, _it in enumerate(_queue, 1):
        _who = _it.get("norm_id") or _it.get("source", "?")
        st.write(f"{_i}. **{_who}** — {_it.get('reason', '')} ({_it.get('found_at', '')})")
    st.caption("Сигналы создаёт ежемесячная сверка нормативных источников (Colab, ячейка 39б). "
               "Обработанные записи удаляются из change_queue.json после обновления норм.")
    st.caption("Проверить источники можно в блоке «Диагностика нормативных источников» выше.")


# ===== ИНСТРУКЦИЯ МОДУЛЯ (сайдбар) =====
with st.sidebar.expander("📖 Инструкция: как работать с модулем"):
    st.markdown("""
**1. Задайте вопрос боту.**
Формулируйте как в жизни: «перевожу груз из Владимира в Казань, нужна ли электронная транспортная накладная?». Бот ответит по нормам из базы и покажет, на какие НПА опирается.

**2. Если ответ ссылается на норму** — в ответе видно `norm_id`, документ и пункт. Проверитьоригинал первоисточник можно по `source_url` из базы.

**3. Сигналы мониторинга** (ниже в сайдбаре) показывают, что изменилось в нормативке. Если счётчик больше нуля — загляните внутрь: там перечень сигналов с датами.

**4. Ежемесячная рутина (для владельца модуля):**
- 1-го числа сохранить три страницы госсайтов (Ctrl+S, «только HTML»);
- запустить в Colab ячейку 39б — сверку с baseline;
- при сигналах обновить нормы в `kb/norms_base.json` (ветка `norms-update`),
  обработанные записи удалить из `kb/change_queue.json`;
- закоммитить и запушить — приложение обновится само.

**5. Диагностика нормативных источников** — технический блок: показывает, отвечают ли госсайты из текущей среды. Из зарубежных облаков они недоступны (451/таймаут) — это норма, сверка идёт вручную через Colab.

**6. Сроки действия норм.** У записей базы есть `valid_to`. Воркер GitHub Actions ежедневно напоминает об истекающих сроках — следите за Issue в репозитории.
""")
    st.caption("Последнее обновление инструкции: 2026-12-11")


# ===== КРАСИВЫЙ ИНТЕРФЕЙС: стили LOGBOT_CSS =====
st.markdown("""
<style>
    /* Общий фон и типографика */
    .stApp { background: linear-gradient(180deg, #f7f9fc 0%, #eef2f7 100%); }
    h1, h2, h3 { font-family: "Segoe UI", sans-serif; }
    /* Шапка приложения */
    .logbot-header {
        background: linear-gradient(135deg, #1f4e8c 0%, #3d7bd6 100%);
        color: #ffffff; border-radius: 0 0 16px 16px;
        padding: 22px 28px; margin: -12px -12px 18px -12px;
    }
    .logbot-header h1 { color: #ffffff; font-size: 1.6rem; margin: 0; }
    .logbot-header p  { color: #dbe8ff; font-size: 0.95rem; margin: 4px 0 0 0; }
    /* Карточки-метрики */
    div[data-testid="stMetric"] {
        background: #ffffff; border: 1px solid #e3e9f2; border-radius: 12px;
        padding: 16px 18px; box-shadow: 0 1px 3px rgba(31,78,140,0.08);
    }
    div[data-testid="stMetricLabel"] p { color: #5a6b82; font-weight: 600; }
    div[data-testid="stMetricValue"]  { color: #1f4e8c; }
    /* Сайдбар */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #ffffff 0%, #f2f6fb 100%);
        border-right: 1px solid #e3e9f2;
    }
    section[data-testid="stSidebar"] .st-expander {
        border: 1px solid #dfe7f2; border-radius: 10px;
        background: #ffffff; padding: 4px 10px;
    }
    /* Кнопки */
    .stButton > button {
        background: #1f4e8c; color: #ffffff; border: none;
        border-radius: 10px; padding: 8px 20px; font-weight: 600;
    }
    .stButton > button:hover { background: #3d7bd6; }
    /* Таблицы и датафреймы */
    .stDataFrame, .stTable {
        border: 1px solid #e3e9f2; border-radius: 10px; overflow: hidden;
    }
</style>
""", unsafe_allow_html=True)
