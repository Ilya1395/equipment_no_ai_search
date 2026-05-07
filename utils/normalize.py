import re
from typing import Tuple

UNIT_ALIASES = {
    "квт": "кВт", "kw": "кВт", "kvt": "кВт", "киловатт": "кВт", "киловатта": "кВт", "киловатт": "кВт",
    "вт": "Вт", "w": "Вт", "ватт": "Вт",
    "кг": "кг", "kg": "кг", "килограмм": "кг", "килограмма": "кг", "килограммов": "кг",
    "г": "г", "g": "г", "гр": "г", "грамм": "г",
    "т": "т", "ton": "т", "тонна": "т", "тонн": "т",
    "м3/ч": "м3/ч", "м³/ч": "м3/ч", "м3/час": "м3/ч", "м³/час": "м3/ч", "куб.м/ч": "м3/ч", "куб.м/час": "м3/ч", "м куб/ч": "м3/ч",
    "м3/мин": "м3/мин", "м³/мин": "м3/мин", "м3/минуту": "м3/мин", "куб.м/мин": "м3/мин",
    "л/с": "л/с", "l/s": "л/с", "л/сек": "л/с", "литр/с": "л/с",
    "л/мин": "л/мин", "l/min": "л/мин", "литр/мин": "л/мин",
    "м": "м", "m": "м", "метр": "м", "метра": "м", "метров": "м",
    "мм": "мм", "mm": "мм", "миллиметр": "мм", "миллиметра": "мм", "миллиметров": "мм",
    "см": "см", "cm": "см", "сантиметр": "см",
    "в": "В", "v": "В", "вольт": "В",
    "кв": "кВ", "kv": "кВ", "киловольт": "кВ",
    "а": "А", "amp": "А", "ампер": "А",
    "гц": "Гц", "hz": "Гц", "герц": "Гц",
    "об/мин": "об/мин", "rpm": "об/мин", "об.мин": "об/мин", "мин-1": "об/мин",
    "бар": "бар", "bar": "бар",
    "па": "Па", "pa": "Па", "кпа": "кПа", "kpa": "кПа", "мпа": "МПа", "mpa": "МПа",
    "°c": "°C", "c": "°C", "с": "°C", "град": "°C", "градус": "°C",
    "%": "%",
    "ip": "IP",
}


def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_number(value: str) -> str:
    value = normalize_spaces(value)
    value = value.replace(",", ".")
    value = re.sub(r"(?<=\d)\s+(?=\d)", "", value)
    return value


def normalize_unit(unit: str) -> str:
    unit = normalize_spaces(unit).strip(".,;:()[]{}")
    unit = unit.replace("^3", "3").replace("³", "3")
    unit_low = unit.lower()
    unit_low = unit_low.replace(" ", "")
    unit_low = unit_low.replace("час", "ч")
    return UNIT_ALIASES.get(unit_low, UNIT_ALIASES.get(unit.lower(), unit))


def split_value_unit(raw: str) -> Tuple[str, str]:
    raw = normalize_spaces(raw)
    m = re.search(r"([-+]?\d+(?:[\s.,]\d+)?(?:\s*[-–—]\s*\d+(?:[\s.,]\d+)?)?)\s*([A-Za-zА-Яа-яЁё°%³^0-9/.-]+(?:\s*/\s*[A-Za-zА-Яа-яЁё]+)?)?", raw)
    if not m:
        return raw, ""
    value = normalize_number(m.group(1))
    unit = normalize_unit(m.group(2) or "")
    return value, unit
