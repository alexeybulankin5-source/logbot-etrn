# -*- coding: utf-8 -*-
"""LogBot ЭТрН — веб-интерфейс (Streamlit)."""
import sys, pathlib
import streamlit as st
from sentence_transformers import SentenceTransformer

KB_DIR = pathlib.Path(__file__).parent
if str(KB_DIR) not in sys.path:
    sys.path.insert(0, str(KB_DIR))
from core.answering import Answerer

st.set_page_config(page_title="LogBot ЭТрН", page_icon="🚚", layout="wide")
st.title("LogBot ЭТрН")
st.caption("Ассистент по электронным перевозочным документам. Каждый вердикт несёт реквизиты нормы (NormTrace). "
           "Система не подписывает документы и не заменяет аккредитованного оператора ИС ЭПД.")

@st.cache_resource
def load():
    model = SentenceTransformer("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    return Answerer(KB_DIR, model)

ans = load()

st.subheader("1. Опишите ситуацию")
q = st.text_area("Текст вопроса", height=100,
                 placeholder="Например: перевезём груз на своей машине, доставка в договоре не выделена")

st.subheader("2. Комплект титулов (необязательно — для проверки красных флагов)")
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

if st.button("Получить вердикт", type="primary") and q.strip():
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

st.divider()
st.caption("Ответы носят справочный характер и не являются юридической консультацией. "
           "Перед подписанием документов сверяйте реквизиты норм с актуальными редакциями.")
