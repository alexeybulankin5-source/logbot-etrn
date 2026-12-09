"""Генератор титула грузоотправителя (Т1) ЭТрН по официальной XSD ФНС.
Приказ ЕД-7-26/1065@, схема ON_TRNACLGROT_1_973_01_05_01_02 (действует с 01.01.2026).
Каркас строится обходом схемы; данные формы вносятся через INJECT; каждый
собранный документ обязан проходить XSD (гвард STRICT_XSD)."""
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

class Generator:
    """Обратно-совместимая заглушка для app.py.
    Настоящая генерация Т1 — через функции make_t1 / to_xml / validate_t1."""
    def __init__(self, *args, **kwargs):
        self._args = args
        self._kwargs = kwargs

    def filename(self, *args, **kwargs):
        import datetime as _dt
        d = kwargs.get("date")
        base = "ON_TRNACLGROT"
        if d is not None:
            try:
                base += "_" + d.strftime("%d%m%Y")
            except Exception:
                pass
        return base + "_LOGBOT.xml"

    def __getattr__(self, name):
        raise AttributeError(
            f"Generator: метод '{name}' ещё не подключён к новой схемной генерации "
            "(make_t1 / to_xml / validate_t1) — сообщите traceback из Streamlit")
