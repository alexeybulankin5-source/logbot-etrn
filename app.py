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

# ===== КОД ДОСТУПА К ПРИЛОЖЕНИЮ =====
_APP_CODE = st.secrets.get("APP_CODE", "")
if _APP_CODE:
    if st.session_state.get("_access_ok") != _APP_CODE:
        st.title("ЛогБот")
        st.markdown("Приложение защищено. Введите код доступа, выданный владельцем проекта.")
        _code = st.text_input("Код доступа", type="password")
        if st.button("Войти"):
            if _code == _APP_CODE:
                st.session_state["_access_ok"] = _APP_CODE
                st.rerun()
            else:
                st.error("Неверный код. Запросите его у владельца проекта.")
        st.stop()
# ===== КОНЕЦ БЛОКА ДОСТУПА =====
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

    with st.expander("🆔 Идентификаторы ЭДО / ЭПД участников"):
        st.markdown("""
        **Зачем это поле.** Идентификатор участника — то, по чему оператор и ГИС ЭПД находят
        компанию в документообороте. Без него контрагенты не смогут отправить вам ЭТрН или заказ-заявку.
        **Не путайте два идентификатора.** ID ЭДО — для бухгалтерских документов (УПД, акты,
        счета-фактуры). ID ЭПД — для перевозочных (ЭТрН, заказы-заявки). Это разные значения,
        даже если оба выдал один оператор. Если у вас уже есть договор на ЭДО — для перевозок
        скорее всего понадобится ещё и ID ЭПД.
        **Формат задаёт оператор.** Примеры: Диадок — 2BM-…; СБИС (Тензор) — 2BE…; ЭДО Лайт — 2LT-….
        Первые символы — префикс оператора: по ним сразу видно, у кого заведён ящик участника.
        **Важно.** ID перевозчика не должен совпадать с ID грузоотправителя: если компания везёт
        груз собственными силами, для роли перевозчика нужна вторая учётная запись ЭДО.
        **Где взять:** в личном кабинете вашего оператора либо запросить у контрагента при настройке обмена.
        """)
        try:
            import json as _json
            from pathlib import Path as _P
            _pf = _P("kb/edo_ids.json")
            _profile = _json.loads(_pf.read_text(encoding="utf-8")) if _pf.exists() else {}
        except Exception:
            _profile = {}
        id_gos = st.text_input("ID ЭПД грузоотправителя", value=_profile.get("id_gos", ""),
                               key="id_gos", help="Заполнен из профиля проекта kb/edo_ids.json, если он задан")
        id_perev = st.text_input("ID ЭПД перевозчика", value=_profile.get("id_perev", ""),
                                 key="id_perev", help="Не должен совпадать с ID отправителя; при самоперевозке — вторая учётная запись")
        id_gpol = st.text_input("ID ЭПД грузополучателя", value=_profile.get("id_gpol", ""),
                                key="id_gpol", help="Для маркетплейсов возьмите FNS-ID из кабинета площадки")
        _prefixes = {"2BM": "Диадок (СКБ Контур)", "2BE": "СБИС / Тензор", "2LT": "ЭДО Лайт"}
        for _label, _val in (("грузоотправителя", id_gos), ("перевозчика", id_perev), ("грузополучателя", id_gpol)):
            if _val.strip():
                _op = next((name for pref, name in _prefixes.items()
                            if _val.upper().startswith(pref)), None)
                if _op:
                    st.caption(f"Префикс ID {_label} распознан: {_op}. Формат сверьте в личном кабинете оператора.")
                else:
                    st.caption(f"Префикс ID {_label} не входит в список известных операторов — сверьте формат в личном кабинете.")
        if id_gos.strip() and id_perev.strip() and id_gos.strip() == id_perev.strip():
            st.error("ID перевозчика совпадает с ID грузоотправителя — при самоперевозке нужна вторая учётная запись ЭДО.")
        import json as _json, urllib.request as _urllib, uuid as _uuid
        st.markdown("**🔍 Автопоиск ID по ИНН** — сервис ОФД Маркет (edo.ofdru.ru). "
                    "Первые 100 проверок бесплатны, далее по тарифу; данные справочные.")
        _inn = (st.text_input("ИНН контрагента (10 или 12 цифр)", key="inn_search") or "").strip()
        if st.button("Найти ID и оператора по ИНН", key="btn_edo_search"):
            if not _inn.isdigit() or len(_inn) not in (10, 12):
                st.error("ИНН должен содержать 10 или 12 цифр.")
            else:
                try:
                    _klyuch = st.secrets["OFDRU_KEY"]
                except Exception:
                    _klyuch = None
                if not _klyuch:
                    st.warning("Ключ OFDRU_KEY не задан в Secrets — заполните поля ID вручную или из профиля.")
                else:
                    try:
                        _zapros = _urllib.Request(
                            "https://edo.ofdru.ru/api/v1/proverka?inn=" + _inn,
                            headers={"Authorization": "Bearer " + _klyuch,
                                     "Idempotency-Key": str(_uuid.uuid4()),
                                     "Accept": "application/json"})
                        with _urllib.urlopen(_zapros, timeout=30) as _otvet:
                            _dannye = _json.loads(_otvet.read().decode("utf-8"))
                    except Exception as _e:
                        st.warning(f"Сервис не ответил ({_e}). Заполните ID вручную или из профиля.")
                    else:
                        if _dannye.get("stage") == "error":
                            st.warning(f"Сервис вернул отказ: {_dannye.get(chr(107)+chr(111)+chr(100))}. Заполните ID вручную.")
                        elif not _dannye.get("nayden"):
                            st.info("Действующий ЭДО у этого ИНН не найден. Уточните идентификатор у контрагента.")
                        else:
                            _podr = _dannye.get("podrobno") or []
                            if not _podr:
                                st.info("Запись найдена, но идентификаторы не заполнены в справочнике.")
                            else:
                                _varianty = [
                                    f"{e.get('id', '')} — {e.get('operator') or 'оператор не определён'}"
                                    + (" (основной)" if e.get("osnovnoy") else "")
                                    for e in _podr
                                ]
                                _vibor = st.radio("Найденные идентификаторы:", _varianty, key="edo_choice")
                                _kuda = st.radio("Куда подставить:",
                                                 ("Грузоотправитель", "Перевозчик", "Грузополучатель"),
                                                 key="edo_target")
                                _id_izbr = _podr[_varianty.index(_vibor)].get("id", "")
                                def _ustanovit(idpolja=_kuda, idznach=_id_izbr):
                                    _karta = {"Грузоотправитель": "id_gos",
                                              "Перевозчик": "id_perev",
                                              "Грузополучатель": "id_gpol"}
                                    st.session_state[_karta[idpolja]] = idznach
                                st.button("Подставить в поле", key="btn_edo_set", on_click=_ustanovit)
                                st.caption(f"Найдено: {_dannye.get('nazvanie') or 'название не получено'}. "
                                           "Данные справочные — сверяйте ID с оператором. Это ID ЭДО "
                                           "(бухгалтерские документы); для ЭПД уточните у оператора из реестра «ГосЛог».")
        st.caption("Если поля пустые — заполните файл kb/edo_ids.json в проекте, и при следующем запуске значения подставятся автоматически.")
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


# ===== АННОТАЦИЯ ПРОЕКТА + ИНСТРУКЦИЯ =====
with st.sidebar.expander("ℹ️ О проекте", expanded=False):
    st.markdown("""
**ЛогБот** — помощник по электронным перевозочным документам (ЭПД) и электронной транспортной накладной (ЭТрН).

Проект отвечает на практические вопросы участников грузоперевозок: когда обязательна электронная транспортная накладная, в каких случаях допускается бумажная, какие документы оформляет экспедитор, что грозит за неприменение ЭПД. Ответы опираются на действующие нормы — 259-ФЗ, приказы Минтранса, постановления Правительства, форматы ФНС, — а база правил обновляется автоматически по мере изменения законодательства.
""")

with st.sidebar.expander("📖 Как пользоваться", expanded=True):
    st.markdown("""
**Вкладка «Вердикт по вопросу»** — основная. Опишите свою ситуацию и получите ответ, обязательны ли электронные документы именно в ней.

1. Наберите вопрос текстом — например: «перевожу груз из Владимира в Казань, нужна ли ЭТрН?»
2. При необходимости уточните три пункта-переключателя ниже поля ввода:
   - «Перевозчик в реестре «ГосЛог»?» — влияет на допустимость работы с ЭПД;
   - «Сбой зафиксирован ГосСОПКА?» — сбой платформы может оправдать бумажный документ;
   - «Пункт в перечне 1855-р (нет интернета)?» — для населённых пунктов без связи.
3. Нажмите **«Получить вердикт»** — увидите ответ со ссылкой на нормы, на которые он опирается.
4. Внутри вкладки есть раскладка **«Титулы ЭТрН и флаги»** — покажет, из каких титулов состоит электронная накладная и какие флаги выставлены в вашем случае.

**Вкладка «Собрать титулы Т1–Т4»** — конструктор комплекта электронных документов.

1. Раскройте «Реквизиты участников, ТС и водительского удостоверения» и заполните данные.
2. Раскройте «🆔 Идентификаторы ЭДО / ЭПД участников» — поля заполнятся автоматически, при необходимости скорректируйте (подробности ниже).
3. Нажмите **«Собрать комплект»** — получите заготовки титулов Т1–Т4 с заполненными полями.

> **Важно понимать:** модуль не создаёт накладную за всех участников. Каждый участник перевозки оформляет и подписывает свой титул в своей системе или у своего оператора ЭДО — чужой титул подписать нельзя, подпись должна стоять под собственным документом стороны. Задача модуля — показать структуру комплекта и подготовить данные для **вашего** титула: обычно это Т1 грузоотправителя. Остальные титулы в заготовке — справочные: по ним вы видите, какие данные запросить у перевозчика и грузополучателя, чтобы комплект собрался без возвратов.


**🆔 Идентификаторы ЭДО / ЭПД участников** — экспандер на вкладке «Собрать титулы Т1–Т4».

Идентификатор — код, по которому оператор и государственная система находят компанию
в электронном документообороте. Без него контрагенты не смогут направить вам ЭТрН или
заказ-заявку. Не путайте два идентификатора: **ID ЭДО** — для бухгалтерских документов
(УПД, акты, счета-фактуры), **ID ЭПД** — для перевозочных (ЭТрН, заказы-заявки). Это разные
значения, даже если оба выдал один оператор: при наличии договора на ЭДО для перевозок,
скорее всего, понадобится ещё и ID ЭПД.

Поля заполняются тремя способами, от приоритетного к резервному:

1. **Автоподстановка из профиля** — значения хранятся в файле настроек проекта, заполняются
   один раз и подставляются при каждом запуске приложения.
2. **Автопоиск по ИНН** — введите ИНН контрагента и нажмите «Найти ID и оператора»: сервис
   покажет идентификаторы контрагента с названиями операторов, найденный ID подставляется
   в поле одной кнопкой. Первые 100 проверок бесплатны, далее — по тарифу (3 рубля за проверку).
3. **Ручной ввод** — из личного кабинета вашего оператора либо от контрагента.

На что обращать внимание:

- первые символы идентификатора — префикс оператора: Диадок (2BM), СБИС/Тензор (2BE),
  ЭДО Лайт (2LT) — ЛогБот распознаёт их и подсказывает, у кого заведён ящик; другой префикс —
  сверьте формат в личном кабинете оператора;
- ID перевозчика не должен совпадать с ID грузоотправителя: при самоперевозке нужна вторая
  учётная запись ЭДО — ЛогБот проверит совпадение и предупредит;
- результат автопоиска — справочные данные: ID мог устареть, если контрагент сменил оператора;
  найденный идентификатор относится к бухгалтерскому ЭДО, для перевозочных документов уточните
  ID ЭПД у оператора из реестра «ГосЛог».

Поля необязательные: если оставить их пустыми, комплект соберётся без идентификаторов —
их подставит сервис оператора.
**Блоки внизу сайдбара:**

- **«Сигналы мониторинга»** — если нормативка изменилась, здесь появится перечень изменений с датами. База при этом обновляется автоматически.
- **«Диагностика нормативных источников»** — кнопка «Проверить доступность» показывает, доступен ли источник нормативки прямо сейчас. Это техническая проверка; на ваши ответы она не влияет.
""")

# ===== КАК ФОРМИРУЕТСЯ НАКЛАДНАЯ И ЗАГРУЗКА ОПЕРАТОРУ ЭДО =====
with st.sidebar.expander("📄 Как формируется накладная и загрузка в ЭДО"):
    st.markdown("""
**Что такое ЭТрН.** Это не один файл, а цепочка титулов — каждый участник перевозки заполняет и подписывает свою часть. Титулы идут строго последовательно, пропускать или менять местами их нельзя.

**Кто какой титул заполняет и подписывает:**

- **Т1 — грузоотправитель.** Создаёт накладную: участники, груз, транспорт, водитель, пункты погрузки и выгрузки. Подписывает УКЭП (руководитель или сотрудник с МЧД).
- **Т2 — перевозчик.** Подтверждает приём груза при погрузке: состояние, вес, замечания. Водитель фиксирует приём простой подписью (ПЭП) через мобильное приложение, а итоговую силу титулу придаёт подпись перевозчика (УКЭП или УНЭП).
- **Т3 — грузополучатель.** Подтверждает приёмку после доставки: состояние груза, расхождения, замечания или отказ. Подписывает УКЭП или УНЭП («Госключ»). Подписание Т3 для грузополучателя бесплатно.
- **Т4 — перевозчик.** Фиксирует выдачу груза и завершает документооборот.

Дополнительно (по ситуации): Т5 — стоимость перевозки, Т6 — подтверждение стоимости грузоотправителем, Т7 — переадресовка, Т8 — замена водителя или транспортного средства.

**Как комплект попадает к оператору ЭДО:**

1. Напрямую в государственную систему (ГИС ЭПД) попасть нельзя — документы передаются только через аккредитованного оператора из реестра Минтранса.
2. Заготовки титулов, которые собирает модуль на вкладке «Собрать титулы Т1–Т4», — это подготовленные данные. Их переносят в сервис оператора (личный кабинет или интеграция с учётной системой), где каждый участник подписывает **свой** титул электронной подписью — накладную нельзя собрать и подписать за всех участников разом, каждая сторона делает свою часть.
3. Порядок передачи в систему: первым уходит Т1 грузоотправителя, за ним Т2 перевозчика (парный файл со ссылкой на Т1), затем Т3 грузополучателя, последним — Т4. После приёма Т2 система формирует QR-код — его показывает инспектору ГИБДД вместо бумажной накладной.
4. Если участники перевозки работают у разных операторов — это не помеха: операторы обмениваются документами через роуминг.
5. После подписания Т4 обмен по накладной завершён; комплект хранится в системе оператора и доступен участникам и контролирующим органам.

**Если допущена ошибка.** Исправить уже отправленный титул нельзя — оформляется исправленный файл обмена, в котором указываются номер, дата и идентификатор исходного документа (порядок задан постановлением Правительства № 931).
""")
    st.caption("Правила обмена ЭПД — постановление Правительства РФ от 21.05.2022 № 931.")


with st.sidebar.expander("❓ Если ответ не подошёл", expanded=False):
    st.markdown("""
Переформулируйте вопрос подробнее: укажите маршрут, тип груза, кто оформляет документы (грузоотправитель, перевозчик, экспедитор). Чем конкретнее вопрос, тем точнее вердикт. Если ответ ссылается на норму — откройте указанный документ и пункт: они приводятся в ответе.
""")
    st.caption("Есть вопрос по работе модуля? Напишите владельцу проекта.")







# ===== КРАСИВЫЙ ИНТЕРФЕЙС: триколорная тема LOGBOT_CSS =====
st.markdown("""
<style>
    /* Верхняя панель приложения — флаг РФ: белый, синий, красный */
    header[data-testid="stHeader"] {
        background: linear-gradient(to bottom,
            #ffffff 0% 33%, #0039a6 33% 66%, #d52b1e 66% 100%) !important;
        background-attachment: fixed;
    }
    /* Общий фон */
    .stApp { background: #f6f8fb; }
    h1, h2, h3 { font-family: "Segoe UI", sans-serif; }
    h1, h2 { color: #0039a6; }
    /* Шапка: белая карточка с триколорной полосой снизу */
    .logbot-header {
        background: #ffffff; color: #0039a6;
        border-radius: 0 0 16px 16px;
        padding: 22px 28px 18px 28px; margin: -12px -12px 18px -12px;
        box-shadow: 0 2px 8px rgba(0,57,166,0.10);
        position: relative; overflow: hidden;
    }
    .logbot-header h1 { color: #0039a6; font-size: 1.6rem; margin: 0; }
    .logbot-header p  { color: #44546c; font-size: 0.95rem; margin: 6px 0 6px 0; }
    .logbot-header::after {
        content: ""; position: absolute; left: 0; right: 0; bottom: 0; height: 8px;
        background: linear-gradient(to bottom,
            #ffffff 0% 33%, #0039a6 33% 66%, #d52b1e 66% 100%);
    }
    /* Карточки-метрики с синей полосой сверху */
    div[data-testid="stMetric"] {
        background: #ffffff; border: 1px solid #dfe6f0; border-top: 4px solid #0039a6;
        border-radius: 12px; padding: 16px 18px;
        box-shadow: 0 1px 4px rgba(0,57,166,0.08);
    }
    div[data-testid="stMetricLabel"] p { color: #5a6b82; font-weight: 600; }
    div[data-testid="stMetricValue"]  { color: #0039a6; }
    /* Сайдбар */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #ffffff 0%, #f2f6fc 100%);
        border-right: 1px solid #dfe6f0;
    }
    section[data-testid="stSidebar"] .st-expander {
        border: 1px solid #c9d6ea; border-radius: 10px;
        background: #ffffff; padding: 4px 10px;
    }
    /* Кнопки: синие, при наведении — красные */
    .stButton > button {
        background: #0039a6; color: #ffffff; border: none;
        border-radius: 10px; padding: 8px 20px; font-weight: 600;
        transition: background 0.2s ease;
    }
    .stButton > button:hover { background: #d52b1e; }
    /* Таблицы и датафреймы */
    .stDataFrame, .stTable {
        border: 1px solid #dfe6f0; border-radius: 10px; overflow: hidden;
    }
    /* Поле ввода вопроса */
    div[data-testid="stTextArea"] textarea,
    div[data-testid="stTextInput"] input {
        border: 1px solid #c9d6ea; border-radius: 10px;
    }
    div[data-testid="stTextArea"] textarea:focus,
    div[data-testid="stTextInput"] input:focus {
        border-color: #0039a6; box-shadow: 0 0 0 2px rgba(0,57,166,0.15);
    }
</style>
""", unsafe_allow_html=True)
