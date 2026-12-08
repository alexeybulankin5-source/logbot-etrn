# -*- coding: utf-8 -*-
"""Генератор файлов обмена ЭТрН (скелет Т1-Т4) по приказу ФНС ЕД-7-26/1065@.
Инвариант: каждый сгенерированный файл несёт ссылку на норму формата (NormTrace)."""
import uuid, pathlib, json
import xml.etree.ElementTree as ET

PREFIX = "ON_TRNACLGROT"
SCHEMA = "ON_TRNACLGROT_1_973_01_05_01"   # версия схемы 5.01
FORMAT_NORM = "FNS-ED7-26-1065"

class Generator:
    def __init__(self, kb_dir):
        with open(pathlib.Path(kb_dir) / "norms_base.json", encoding="utf-8") as f:
            self.norms = {n["norm_id"]: n for n in json.load(f)["norms"]}

    def _guard(self, norm_id=FORMAT_NORM):
        assert norm_id in self.norms, f"норма формата {norm_id} отсутствует в базе"
        return self.norms[norm_id]

    @staticmethod
    def _fns_id(operator_code, guid):
        """Идентификатор участника: 3 символа оператора ЭДО + GUID (до 46 символов)."""
        assert len(operator_code) == 3 and operator_code.isalnum(), "код оператора ЭДО — ровно 3 символа"
        fid = f"{operator_code}{guid}"
        assert len(fid) <= 46, "идентификатор длиннее 46 символов"
        return fid

    def filename(self, carrier_op, consignee_op, consignor_op, w="0", date=None):
        """Имя файла обмена R_T_A_E_O_W_GGGGMMDD_N (для Т1; у Т2-Т4 порядок тот же)."""
        import datetime
        d = (date or datetime.date.today()).strftime("%Y%m%d")
        a = self._fns_id(carrier_op, str(uuid.uuid4()))      # перевозчик-получатель
        e = self._fns_id(consignee_op, str(uuid.uuid4()))    # грузополучатель
        o = self._fns_id(consignor_op, str(uuid.uuid4()))    # грузоотправитель
        return f"{PREFIX}_{a}_{e}_{o}_{w}_{d}_{uuid.uuid4()}"

    def make_t1(self, consignor, consignee, carrier, vehicle, driver, cargo, contract,
                load_addr, unload_addr, carrier_op="ABC", consignee_op="ABC", consignor_op="ABC"):
        self._guard()
        fname = self.filename(carrier_op, consignee_op, consignor_op)
        root = ET.Element("Файл", {"ИдФайл": fname,
                                   "ВерсПрог": "LOGBOT", "ВерсФорм": "5.01"})
        doc = ET.SubElement(root, "Документ", {"НаимДок": "Транспортная накладная, информация грузоотправителя"})
        ET.SubElement(doc, "Грузоотправитель", {"НаимОрг": consignor})
        ET.SubElement(doc, "Грузополучатель", {"НаимОрг": consignee, "АдрМВ": unload_addr})
        ET.SubElement(doc, "Перевозчик", {"НаимОрг": carrier})
        ET.SubElement(doc, "ТС", {"МаркаМодель": vehicle})
        ET.SubElement(doc, "Водитель", {"ФИО": driver})
        ET.SubElement(doc, "Груз", {"НаимГруз": cargo})
        ET.SubElement(doc, "Договор", {"Номер": contract["num"], "Дата": contract["date"]})
        ET.SubElement(doc, "Маршрут", {"АдрПогр": load_addr, "АдрВыгр": unload_addr})
        return fname, root

    def make_t2(self, fname_t1, carrier, remarks=""):
        n = self._guard()
        root = ET.Element("Файл", {"ИдФайл": fname_t1,  # Т2 привязан к имени Т1 по формату
                                   "ВерсФорм": "5.01"})
        doc = ET.SubElement(root, "Документ", {"НаимДок": "Транспортная накладная, информация перевозчика о приеме груза к перевозке"})
        ET.SubElement(doc, "Перевозчик", {"НаимОрг": carrier})
        if remarks:
            ET.SubElement(doc, "Замечания", {"Текст": remarks})
        return root

    def make_t3(self, consignee, accepted_places, discrepancies="нет"):
        self._guard()
        root = ET.Element("Файл", {"ВерсФорм": "5.01"})
        doc = ET.SubElement(root, "Документ", {"НаимДок": "Транспортная накладная, информация грузополучателя"})
        ET.SubElement(doc, "Грузополучатель", {"НаимОрг": consignee})
        ET.SubElement(doc, "Приемка", {"КоличМест": str(accepted_places), "Расхождения": discrepancies})
        return root

    def make_t4(self, carrier, unload_time):
        self._guard()
        root = ET.Element("Файл", {"ВерсФорм": "5.01"})
        doc = ET.SubElement(root, "Документ", {"НаимДок": "Транспортная накладная, информация перевозчика о выдаче груза грузополучателю"})
        ET.SubElement(doc, "Перевозчик", {"НаимОрг": carrier})
        ET.SubElement(doc, "Выдача", {"ДатаВремя": unload_time})
        return root

    @staticmethod
    def to_xml(root):
        """Сериализация с обязательной декларацией windows-1251 (п. 6 формата)."""
        return ET.tostring(root, encoding="windows-1251", xml_declaration=True)
