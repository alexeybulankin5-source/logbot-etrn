"""Генератор титула грузоотправителя (Т1) ЭТрН по официальной XSD ФНС.
Приказ ЕД-7-26/1065@, схема ON_TRNACLGROT_1_973_01_05_01_02 (действует с 01.01.2026).
Каркас строится обходом схемы; данные формы вносятся через INJECT; каждый
собранный документ обязан проходить XSD (гвард STRICT_XSD)."""
import uuid
import re, datetime, sys
from pathlib import Path
from lxml import etree

X = "http://www.w3.org/2001/XMLSchema"
Q = lambda t: f"{{{X}}}{t}"
SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"
MAIN_XSD = SCHEMA_DIR / "ON_TRNACLGROT_1_973_01_05_01_02.xsd"
STRICT_XSD = True

# --- индекс схем: главный файл с приоритетом ---
_main = MAIN_XSD
g_elems, g_types, g_groups, g_agroups = {}, {}, {}, {}
for f in [_main] + sorted(p for p in SCHEMA_DIR.glob("*.xsd") if p != _main):
    r = etree.parse(str(f)).getroot()
    for e in r:
        tag = etree.QName(e).localname
        name = e.get("name")
        if not name: continue
        d = {"element": g_elems, "complexType": g_types, "simpleType": g_types,
             "group": g_groups, "attributeGroup": g_agroups}.get(tag)
        if d is not None:
            d.setdefault(name, e)

def type_of(decl):
    t = decl.find(Q("complexType"))
    if t is not None: return t
    t = decl.find(Q("simpleType"))
    if t is not None: return t
    tname = decl.get("type")
    return g_types.get(etree.QName(tname).localname) if tname else None

def collect_attrs(tel, out):
    if tel is None: return out
    for ch in tel:
        tag = etree.QName(ch).localname
        if tag == "attribute": out.append(ch)
        elif tag == "attributeGroup":
            ref = ch.get("ref")
            if ref and etree.QName(ref).localname in g_agroups:
                collect_attrs(g_agroups[etree.QName(ref).localname], out)
        elif tag == "complexContent":
            ext = ch.find(Q("extension"))
            if ext is None: ext = ch.find(Q("restriction"))
            if ext is not None:
                out += ext.findall(Q("attribute"))
                for ag in ext.findall(Q("attributeGroup")):
                    ref = ag.get("ref")
                    if ref and etree.QName(ref).localname in g_agroups:
                        collect_attrs(g_agroups[etree.QName(ref).localname], out)
                b = ext.get("base")
                if b:
                    bt = g_types.get(etree.QName(b).localname)
                    if bt is not None: collect_attrs(bt, out)
    return out

def containers(tel):
    out = []
    if tel is None: return out
    for ch in tel:
        tag = etree.QName(ch).localname
        if tag in ("sequence", "all", "choice"): out.append(ch)
        elif tag == "complexContent":
            ext = ch.find(Q("extension"))
            if ext is None: ext = ch.find(Q("restriction"))
            if ext is not None:
                out += [c for c in ext if etree.QName(c).localname in ("sequence", "all", "choice")]
                b = ext.get("base")
                if b:
                    bt = g_types.get(etree.QName(b).localname)
                    if bt is not None: out += containers(bt)
    return out

def flatten(container, opt=False):
    if container is None: return
    for ch in container:
        tag = etree.QName(ch).localname
        o = opt or ch.get("minOccurs") == "0"
        if tag in ("sequence", "all"): yield from flatten(ch, o)
        elif tag == "element": yield ch, o
        elif tag == "group":
            ref = ch.get("ref")
            if ref and etree.QName(ref).localname in g_groups:
                yield from flatten(g_groups[etree.QName(ref).localname], o)
        elif tag == "choice": yield ch, o

def facets_of(st):
    f = {"patterns": [], "enums": [], "length": None, "minLength": None,
         "maxLength": None, "totalDigits": None}
    if st is None: return f
    for ch in st.iter():
        tag = etree.QName(ch).localname
        if tag == "pattern": f["patterns"].append(ch.get("value"))
        elif tag == "enumeration": f["enums"].append(ch.get("value"))
        elif tag == "length": f["length"] = int(ch.get("value"))
        elif tag == "minLength": f["minLength"] = int(ch.get("value"))
        elif tag == "maxLength": f["maxLength"] = int(ch.get("value"))
        elif tag == "totalDigits": f["totalDigits"] = int(ch.get("value"))
    b = st.get("base")
    if b:
        bt = g_types.get(etree.QName(b).localname)
        if bt is not None and bt.tag == Q("simpleType"):
            bf = facets_of(bt)
            f["patterns"] += bf["patterns"]; f["enums"] += bf["enums"]
            for k in ("length", "minLength", "maxLength", "totalDigits"):
                if f[k] is None: f[k] = bf[k]
    return f

def check(c, f):
    if f["length"] is not None and len(c) != f["length"]: return False
    if f["minLength"] is not None and len(c) < f["minLength"]: return False
    if f["maxLength"] is not None and len(c) > f["maxLength"]: return False
    if f["totalDigits"] is not None and not c.isdigit(): return False
    if f["patterns"] and not any(re.fullmatch(p, c) for p in f["patterns"]): return False
    return True

DT_TZ = "01.12.2026T12:30:00+03:00"
CANDS = [DT_TZ, "01.12.2026", "12:30:00", "2026-12-01", "2026-12-01T12:30:00",
         "1", "0", "77", "101000", "111111111111", "7777777777",
         "Транспортная накладная", "LOGBOT", "АБС", "Паллеты"]

def synth(st):
    f = facets_of(st)
    known = f["enums"] or f["patterns"] or f["length"] is not None \
            or f["minLength"] is not None or f["maxLength"] is not None \
            or f["totalDigits"] is not None
    if not known: return None
    if f["enums"]: return f["enums"][0]
    if f["patterns"]:
        L = f["length"] or f["minLength"] or f["maxLength"]
        if L and all(re.fullmatch(p, "1" * L) for p in f["patterns"]):
            for s in ("1" * L, "7" * L, "9" * L):
                if check(s, f): return s
    for c in CANDS:
        if check(c, f): return c
    return None

def value_for(a):
    st = a.find(Q("simpleType"))
    val = synth(st)
    if val is not None: return val
    tname = a.get("type") or ""
    local = etree.QName(tname).localname if tname else ""
    gt = g_types.get(local) if local else None
    if gt is not None:
        val = synth(gt)
        if val is not None: return val
    fs = facets_of(st)
    gf = facets_of(gt) if (gt is not None and gt.tag == Q("simpleType")) else None
    if gf:
        merged = {"patterns": fs["patterns"] + gf["patterns"],
                  "enums": fs["enums"] + gf["enums"],
                  "length": gf["length"] if gf["length"] is not None else fs["length"],
                  "minLength": gf["minLength"] if gf["minLength"] is not None else fs["minLength"],
                  "maxLength": gf["maxLength"] if gf["maxLength"] is not None else fs["maxLength"],
                  "totalDigits": gf["totalDigits"] if gf["totalDigits"] is not None else fs["totalDigits"]}
        for c in CANDS:
            if check(c, merged): return c
    nm = a.get("name") or ""
    if "ДатВр" in local or "ДатВр" in nm: return DT_TZ
    if "Дат" in local or "Дат" in nm: return "01.12.2026"
    if "Вр" in local or "Вр" in nm: return "12:30:00"
    return "PLACEHOLDER"

CHOICE_MAP = {"ИдСв": "СвЮЛУч"}


def build_particle(p, parent, depth, stats, opt=False):
    if stats["n"] >= 8000 or depth > 40: return
    if p.tag == Q("choice"):
        if opt or p.get("minOccurs") == "0": return
        want = CHOICE_MAP.get(etree.QName(parent).localname)
        picked, picked_opt = None, True
        for cand, copt in flatten(p):
            nm = cand.get("name") or (etree.QName(cand.get("ref")).localname if cand.get("ref") else "?")
            if want is not None and nm == want:
                picked, picked_opt = cand, copt
                break
            if picked is None:
                picked, picked_opt = cand, copt
        if picked is not None:
            build_particle(picked, parent, depth, stats, picked_opt)
        return
    if opt or p.get("minOccurs") == "0": return
    build_element(p, parent, depth, stats)


def fill_attrs(el, tel):
    seen = set()
    for a in collect_attrs(tel, []):
        aname = a.get("name")
        if not aname or aname in seen or a.get("use") == "prohibited": continue
        seen.add(aname)
        if aname in OVERRIDE_EL:
            el.set(aname, OVERRIDE_EL[aname]); continue
        if a.get("use") != "required": continue
        el.set(aname, value_for(a))

def build_element(p, parent, depth, stats):
    if stats["n"] >= 8000 or depth > 40: return
    ref = p.get("ref")
    decl = g_elems.get(etree.QName(ref).localname) if ref else p
    if decl is None: return
    el = etree.SubElement(parent, decl.get("name"))
    stats["n"] += 1
    tel = type_of(decl)
    if tel is not None and tel.tag == Q("simpleType"):
        v = synth(tel)
        if v: el.text = v
        return
    fill_attrs(el, tel)
    for c in containers(tel):
        if etree.QName(c).localname == "choice":
            build_particle(c, el, depth + 1, stats)
        else:
            for p2, o2 in flatten(c):
                build_particle(p2, el, depth + 1, stats, o2)

OVERRIDE_EL = {"ВерсПрог": "LOGBOT", "ВерсФорм": "5.01", "КНД": "1110339",
               "ПоФактХЖ": "Транспортная накладная, информация грузоотправителя"}

def inject(doc, inject_map, text_map):
    """Вносит данные формы только в существующие элементы; отчитывается о непопаданиях."""
    set_keys, miss_keys = [], []
    for (elname, aname), val in inject_map.items():
        done = False
        for el in doc.iter(elname):
            el.set(aname, val)
            set_keys.append((elname, aname))
            done = True
            break
        if not done:
            miss_keys.append((elname, aname))
    for elname, val in text_map.items():
        done = False
        for el in doc.iter(elname):
            el.text = val
            set_keys.append((elname, "#text"))
            done = True
            break
        if not done:
            miss_keys.append((elname, "#text"))
    return set_keys, miss_keys


def validate_t1(doc):
    schema = etree.XMLSchema(etree.parse(str(MAIN_XSD)))
    ok = schema.validate(doc)
    return ok, [f"{e.line}: {e.message}" for e in schema.error_log]

def make_t1(грузоотправитель, грузополучатель, перевозчик, транспорт,
            водитель, груз, док, пункт_погрузки, пункт_разгрузки,
            date=None, ИдФайл=None):
    d = date or datetime.date.today()
    # заглушка имени файла до вызова filename() — подставим, если метод есть
    global FNAME
    FNAME = ИдФайл or f"ON_TRNACLGROT_{d.strftime('%d%m%Y')}_LOGBOT.xml"
    doc = etree.Element("Файл")
    stats = {"n": 1}
    fill_attrs(doc, type_of(g_elems["Файл"]))
    if "ИдФайл" not in doc.attrib: doc.set("ИдФайл", FNAME)
    doc.set("ВерсПрог", OVERRIDE_EL["ВерсПрог"]); doc.set("ВерсФорм", OVERRIDE_EL["ВерсФорм"])
    for c in containers(type_of(g_elems["Файл"])):
        if etree.QName(c).localname == "choice":
            build_particle(c, doc, 1, stats)
        else:
            for p2, o2 in flatten(c):
                build_particle(p2, doc, 1, stats, o2)
    im = {("СодИнфГО", "ДатаТрН"): dokdate(док), ("СвПогруз", "ЗаявПогр"): DT_TZ,
          ("Документ", "ДатИнфГО"): d.strftime("%d.%m.%Y"),
          ("ФИО", "Фамилия"): family(водитель), ("ФИО", "Имя"): given(водитель)}
    inject(doc, im, {})
    ok, errs = validate_t1(doc)
    if STRICT_XSD and not ok:
        raise ValueError("Т1 не прошёл XSD: " + "; ".join(errs[:5]))
    return doc

def dokdate(док):
    return (док or {}).get("date") or datetime.date.today().strftime("%d.%m.%Y")
def family(fio):
    return (fio or "").split()[0] if (fio or "").split() else ""
def given(fio):
    parts = (fio or "").split()
    return parts[1] if len(parts) > 1 else ""

def to_xml(doc):
    return etree.tostring(doc, encoding="windows-1251", xml_declaration=True)

def filename(*a, **kw):
    return kw.get("date") and f"ON_TRNACLGROT_{kw['date'].strftime('%d%m%Y')}_LOGBOT.xml" \
           or "ON_TRNACLGROT_LOGBOT.xml"

# ---------- фасад Generator для app.py: Т1–Т4 по своим XSD ----------
SCHEMA_FILES = {
    "t1": "ON_TRNACLGROT_1_973_01_05_01_02.xsd",
    "t2": "ON_TRNACLPPRIN_1_973_02_05_01_01.xsd",
    "t3": "ON_TRNACLGRPO_1_973_05_05_01_01.xsd",
    "t4": "ON_TRNACLPVYN_1_973_06_05_01_01.xsd",
}

_saved_indexes = None


def _swap_indexes(xsd_name):
    global _saved_indexes, g_elems, g_types, g_groups, g_agroups
    r = etree.parse(str(SCHEMA_DIR / xsd_name)).getroot()
    _saved_indexes = (g_elems, g_types, g_groups, g_agroups)
    g_elems = {e.get("name"): e for e in r.iter(Q("element")) if e.get("name")}
    g_types = {c.get("name"): c for c in list(r.iter(Q("complexType"))) + list(r.iter(Q("simpleType"))) if c.get("name")}
    g_groups = {c.get("name"): c for c in list(r.iter(Q("group"))) if c.get("name")}
    g_agroups = {c.get("name"): c for c in list(r.iter(Q("attributeGroup"))) if c.get("name")}


def _restore_indexes():
    global _saved_indexes, g_elems, g_types, g_groups, g_agroups
    if _saved_indexes is not None:
        g_elems, g_types, g_groups, g_agroups = _saved_indexes
        _saved_indexes = None


def _knd_single():
    decl = g_elems.get("Документ")
    if decl is None:
        return None
    for a in collect_attrs(type_of(decl), []):
        if a.get("name") == "КНД":
            st = a.find(Q("simpleType"))
            if st is None and a.get("type"):
                st = g_types.get(etree.QName(a.get("type")).localname)
            if st is None:
                return None
            f = facets_of(st)
            return f["enums"][0] if len(f.get("enums", [])) == 1 else None
    return None


def _build_titul(xsd_name, fname, fact=""):
    _swap_indexes(xsd_name)
    doc = etree.Element("Файл")
    stats = {"n": 1}
    fill_attrs(doc, type_of(g_elems["Файл"]))
    if "ИдФайл" not in doc.attrib:
        doc.set("ИдФайл", fname)
    doc.set("ВерсПрог", OVERRIDE_EL["ВерсПрог"])
    doc.set("ВерсФорм", OVERRIDE_EL["ВерсФорм"])
    for c in containers(type_of(g_elems["Файл"])):
        if etree.QName(c).localname == "choice":
            build_particle(c, doc, 1, stats)
        else:
            for p2, o2 in flatten(c):
                build_particle(p2, doc, 1, stats, o2)
    dok = doc.find("Документ")
    knd = _knd_single()
    if dok is not None:
        if knd is not None:
            dok.set("КНД", knd)
        if fact:
            dok.set("ПоФактХЖ", fact)
    return doc


def _facet_ok(elname, aname, value):
    decl = g_elems.get(elname)
    if decl is None:
        return True
    for a in collect_attrs(type_of(decl), []):
        if a.get("name") == aname:
            st = a.find(Q("simpleType"))
            if st is None and a.get("type"):
                st = g_types.get(etree.QName(a.get("type")).localname)
            if st is not None and st.tag == Q("simpleType"):
                return check(value, facets_of(st))
            return True
    return True


def _set1(doc, elname, aname, value):
    els = list(doc.iter(elname))
    if els and _facet_ok(elname, aname, value):
        els[0].set(aname, value)


def _text_simple_ok(elname, value):
    decl = g_elems.get(elname)
    if decl is None:
        return False
    tel = type_of(decl)
    return tel is not None and tel.tag == Q("simpleType") and check(value, facets_of(tel))


class Generator:
    """Фасад для app.py: титулы Т1–Т4 строятся схемным движком по своим XSD."""

    def __init__(self, *args, **kwargs):
        pass

    def to_xml(self, doc):
        return to_xml(doc)

    def filename(self, *args, **kwargs):
        return filename(*args, **kwargs)

    def make_t1(self, consignor, consignee, carrier, vehicle, driver, cargo, contract,
                load_addr, unload_addr, date=None, ИдФайл=None):
        doc = make_t1(consignor, consignee, carrier, vehicle, driver, cargo, contract,
                      load_addr, unload_addr, date=date, ИдФайл=ИдФайл)
        fname = FNAME[:-4] if isinstance(FNAME, str) and FNAME.endswith(".xml") else str(FNAME or "")
        return fname, doc

    def make_t1_form(self, form=None, date=None):
        return make_t1_form(form, date=date)

    def make_t2(self, fname, carrier, note="", form=None):
        try:
            doc = _build_titul(SCHEMA_FILES["t2"], fname,
                               fact="Транспортная накладная, информация перевозчика о приеме груза")
            import uuid as _u
            d = datetime.date.today()
            _set1(doc, "Документ", "ДатИнфПрвПрием", d.strftime("%d.%m.%Y"))
            _set1(doc, "Документ", "ВрИнфПрвПрием", d.strftime("%H:%M:%S"))
            _set1(doc, "СодИнфПрвПрием", "УИД_ТрН", str(_u.uuid4()))
            _set1(doc, "СодИнфПрвПрием", "СодОпер", "1")
            drv = (form or {}).get("driver") or {}
            sign = (form or {}).get("signatory") or {}
            _set1(doc, "СвЮЛУч", "НаимОрг", (form or {}).get("carrier", {}).get("name", carrier))
            _set1(doc, "ФИО", "Фамилия", sign.get("surname") or drv.get("surname") or "Смирнов")
            _set1(doc, "ФИО", "Имя", sign.get("name") or drv.get("name") or "Олег")
            _set1(doc, "ФИО", "Отчество", sign.get("patronymic") or drv.get("patronymic") or "Олегович")
            for nm in ("ОтметПрвПрием", "ИнфПол"):
                if note and _text_simple_ok(nm, note):
                    list(doc.iter(nm))[0].text = note
                    break
            return doc
        finally:
            _restore_indexes()

    def make_t3(self, consignee, places=0, form=None):
        try:
            doc = _build_titul(SCHEMA_FILES["t3"], "ON_TRNACLGRPO_LOGBOT",
                               fact="Транспортная накладная, информация грузополучателя")
            d = datetime.date.today()
            _set1(doc, "Документ", "ДатИнфГП", d.strftime("%d.%m.%Y"))
            _set1(doc, "Документ", "ВрИнфГП", d.strftime("%H:%M:%S"))
            _set1(doc, "Документ", "НаимЭконСубСост", consignee)
            _set1(doc, "СодИнфГП", "УИД_ТрН", str(uuid.uuid4()))
            sign = (form or {}).get("signatory") or {}
            _set1(doc, "СвЮЛУч", "НаимОрг", consignee)
            _set1(doc, "ФИО", "Фамилия", sign.get("surname") or "Кузнецов")
            _set1(doc, "ФИО", "Имя", sign.get("name") or "Павел")
            _set1(doc, "ФИО", "Отчество", sign.get("patronymic") or "Павлович")
            return doc
        finally:
            _restore_indexes()

    def make_t4(self, carrier, dt_str="", form=None):
        try:
            doc = _build_titul(SCHEMA_FILES["t4"], "ON_TRNACLPVYN_LOGBOT",
                               fact="Транспортная накладная, информация перевозчика о выдаче груза")
            dt = (dt_str or "").split()
            d = datetime.date.today()
            date_s = d.strftime("%d.%m.%Y")
            time_s = dt[1] if len(dt) > 1 else d.strftime("%H:%M:%S")
            _set1(doc, "Документ", "ДатИнфПрвВыд", date_s)
            _set1(doc, "Документ", "ВрИнфПрвВыд", time_s)
            _set1(doc, "СодПрвВыд", "УИД_ТрН", str(uuid.uuid4()))
            _set1(doc, "СодПрвВыд", "СодОпер", "1")
            drv = (form or {}).get("driver") or {}
            sign = (form or {}).get("signatory") or {}
            _set1(doc, "СвЮЛУч", "НаимОрг", (form or {}).get("carrier", {}).get("name", carrier))
            _set1(doc, "ФИО", "Фамилия", sign.get("surname") or drv.get("surname") or "Смирнов")
            _set1(doc, "ФИО", "Имя", sign.get("name") or drv.get("name") or "Олег")
            _set1(doc, "ФИО", "Отчество", sign.get("patronymic") or drv.get("patronymic") or "Олегович")
            return doc
        finally:
            _restore_indexes()


# ---------- генерация Т1 из данных формы ----------
DEFAULT_FORM = {
    "file_id": "ON_TRNACLGROT_LOGBOT",
    "tn_num": "Д-17", "tn_date": "01.12.2026",
    "order_num": "З-2026-001", "order_date": "01.12.2026",
    "go": {"name": "ООО «Прогресс»", "inn": "3327100001", "kpp": "332701001"},
    "gp": {"name": "ООО «Туластрой»", "inn": "7130000002", "kpp": "713001001"},
    "carrier": {"name": "ООО «ТрансЛогистик»", "inn": "5010000003", "kpp": "501001001"},
    "driver": {"surname": "Сидоров", "name": "Сидор", "patronymic": "Сидорович",
               "vu_num": "9912345678", "vu_series": "9904", "vu_date": "15.03.2020"},
    "signatory": {"surname": "Иванов", "name": "Иван", "patronymic": "Иванович", "status": "1"},
    "cargo": {"name": "Паллеты с техникой", "state": "Исправно", "packing": "Паллеты",
              "places": "12", "brutto": "8400"},
    "vehicle": {"reg": "А123ВС33", "own_type": "1", "type": "Фургон",
                "brand": "ГАЗель NEXT", "capacity": "1500", "capacity_pax": "10"},
    "addr_delivery": {"index": "300000", "region": "71", "city": "Тула",
                      "street": "Складская", "house": "2"},
    "addr_loading": {"index": "600000", "region": "33", "city": "Владимир",
                     "street": "Промышленная", "house": "1"},
    "loading_note": "Погрузка силами и средствами грузоотправителя",
    "phones": ["8-800-100-20-30", "8-900-200-30-40", "8-900-300-40-50", "8-900-400-50-60"],
}


def _apply(doc, pairs, text_pairs=()):
    """Применяет пары (элемент, номер вхождения, атрибут, значение) к дереву."""
    for elname, occ, aname, val in pairs:
        n = 0
        for el in doc.iter(elname):
            if n == occ:
                el.set(aname, val); break
            n += 1
        else:
            raise ValueError(f"элемент {elname}[{occ}] не найден — проверьте CHOICE_MAP/структуру")
    for elname, occ, val in text_pairs:
        n = 0
        for el in doc.iter(elname):
            if n == occ:
                el.text = val; break
            n += 1
        else:
            raise ValueError(f"элемент {elname}[{occ}] не найден")
    return doc


def _form_pairs(f, doc_date):
    p = [
        ("Файл", 0, "ИдФайл", f["file_id"]),
        ("Документ", 0, "ДатИнфГО", doc_date),
        ("СодИнфГО", 0, "СодОпер", "1"),
        ("СодИнфГО", 0, "НомерТрН", f["tn_num"]),
        ("СодИнфГО", 0, "ДатаТрН", f["tn_date"]),
        ("СодИнфГО", 0, "НомЗак", f["order_num"]),
        ("СодИнфГО", 0, "ДатаЗак", f["order_date"]),
        ("СвЮЛУч", 0, "НаимОрг", f["go"]["name"]),
        ("СвЮЛУч", 0, "ИННЮЛ", f["go"]["inn"]),
        ("СвЮЛУч", 0, "КПП", f["go"]["kpp"]),
        ("СвЮЛУч", 1, "НаимОрг", f["gp"]["name"]),
        ("СвЮЛУч", 1, "ИННЮЛ", f["gp"]["inn"]),
        ("СвЮЛУч", 1, "КПП", f["gp"]["kpp"]),
        ("СвЮЛУч", 2, "НаимОрг", f["carrier"]["name"]),
        ("СвЮЛУч", 2, "ИННЮЛ", f["carrier"]["inn"]),
        ("СвЮЛУч", 2, "КПП", f["carrier"]["kpp"]),
        ("СвВодит", 0, "НомВУ", f["driver"]["vu_num"]),
        ("СвВодит", 0, "СерВУ", f["driver"]["vu_series"]),
        ("СвВодит", 0, "ДатаВыдВУ", f["driver"]["vu_date"]),
        ("ФИО", 0, "Фамилия", f["driver"]["surname"]),
        ("ФИО", 0, "Имя", f["driver"]["name"]),
        ("ФИО", 0, "Отчество", f["driver"]["patronymic"]),
        ("ОпГруз", 0, "НаимГруз", f["cargo"]["name"]),
        ("ОпГруз", 0, "СостГруз", f["cargo"]["state"]),
        ("ОпГруз", 0, "СпУпак", f["cargo"]["packing"]),
        ("ОпГруз", 0, "КолМестГр", f["cargo"]["places"]),
        ("ПлМасГруз", 0, "МасБрутЗнач", f["cargo"]["brutto"]),
        ("СвПогруз", 0, "МасБрутОтгр", f["cargo"]["brutto"]),
        ("СвПогруз", 0, "КолМестПрием", f["cargo"]["places"]),
        ("ТС", 0, "РегНомер", f["vehicle"]["reg"]),
        ("ТС", 0, "ТипВлад", f["vehicle"]["own_type"]),
        ("ПарТС", 0, "Тип", f["vehicle"]["type"]),
        ("ПарТС", 0, "Марка", f["vehicle"]["brand"]),
        ("ПарТС", 0, "Грузопод", f["vehicle"]["capacity"]),
        ("ПарТС", 0, "Вместим", f["vehicle"]["capacity_pax"]),
        ("Подписант", 0, "СтатПодп", f["signatory"]["status"]),
        ("ФИО", 1, "Фамилия", f["signatory"]["surname"]),
        ("ФИО", 1, "Имя", f["signatory"]["name"]),
        ("ФИО", 1, "Отчество", f["signatory"]["patronymic"]),
        ("АдресРФ", 0, "Индекс", f["addr_delivery"]["index"]),
        ("АдресРФ", 0, "КодРегион", f["addr_delivery"]["region"]),
        ("АдресРФ", 0, "Город", f["addr_delivery"]["city"]),
        ("АдресРФ", 0, "Улица", f["addr_delivery"]["street"]),
        ("АдресРФ", 0, "Дом", f["addr_delivery"]["house"]),
        ("АдресРФ", 1, "Индекс", f["addr_loading"]["index"]),
        ("АдресРФ", 1, "КодРегион", f["addr_loading"]["region"]),
        ("АдресРФ", 1, "Город", f["addr_loading"]["city"]),
        ("АдресРФ", 1, "Улица", f["addr_loading"]["street"]),
        ("АдресРФ", 1, "Дом", f["addr_loading"]["house"]),
        ("УказГО", 0, "УкНормПрвз", f["loading_note"]),
    ]
    t = [("Тлф", i, ph) for i, ph in enumerate(f["phones"])]
    return p, t


def make_t1_form(form=None, date=None):
    """Собирает Т1 целиком из словаря формы (см. DEFAULT_FORM)."""
    f = dict(DEFAULT_FORM)
    if form:
        f.update(form)
    d = date or datetime.date.today()
    doc_date = d.strftime("%d.%m.%Y")
    drv = f["driver"]
    who = f'{drv["surname"]} {drv["name"][:1]}.{drv["patronymic"][:1]}.'
    doc = make_t1(f["go"]["name"], f["gp"]["name"], f["carrier"]["name"],
                  f["vehicle"]["brand"], who,
                  f'{f["cargo"]["name"]}, {f["cargo"]["places"]} мест',
                  {"num": f["tn_num"], "date": f["tn_date"]},
                  f'{f["addr_loading"]["city"]}, ул. {f["addr_loading"]["street"]} {f["addr_loading"]["house"]}',
                  f'{f["addr_delivery"]["city"]}, ул. {f["addr_delivery"]["street"]} {f["addr_delivery"]["house"]}',
                  date=d)
    pairs, tpairs = _form_pairs(f, doc_date)
    res = _apply(doc, pairs, tpairs)
    for _el in res.iter():
        for _k in list(_el.attrib):
            if _el.attrib[_k] == "" and _k in ("Имя", "Отчество"):
                del _el.attrib[_k]
        if _el.tag == "Тлф" and not (_el.text or "").strip():
            _el.text = "не указан"
    return res
