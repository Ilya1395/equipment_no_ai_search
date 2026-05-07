import re
from typing import Dict, List, Tuple

from .normalize import normalize_spaces, normalize_unit, normalize_number, split_value_unit
from .search import SourceDocument

# Словарь можно расширять под отрасль. Извлечение выполняется без нейросети.
CHARACTERISTICS: Dict[str, List[str]] = {
    "Производительность": ["производительность", "подача", "расход", "q"],
    "Напор": ["напор", "высота подъема", "высота подачи", "h"],
    "Мощность": ["мощность", "мощность двигателя", "потребляемая мощность", "p"],
    "Масса": ["масса", "вес", "масса нетто", "вес нетто"],
    "Напряжение": ["напряжение", "питание", "электропитание"],
    "Частота": ["частота", "частота тока"],
    "Сила тока": ["ток", "номинальный ток", "сила тока"],
    "Диаметр": ["диаметр", "диаметр патрубка", "условный проход", "dn", "ду"],
    "Длина": ["длина"],
    "Ширина": ["ширина"],
    "Высота": ["высота"],
    "Габариты": ["габариты", "размеры", "габаритные размеры"],
    "Давление": ["давление", "рабочее давление", "максимальное давление"],
    "Температура": ["температура", "температура среды", "температура жидкости"],
    "Частота вращения": ["частота вращения", "скорость вращения", "обороты", "число оборотов"],
    "Степень защиты": ["степень защиты", "ip"],
    "Класс защиты": ["класс защиты", "класс изоляции"],
    "Материал": ["материал", "материал корпуса", "материал рабочего колеса"],
    "КПД": ["кпд", "эффективность"],
    "Глубина погружения": ["глубина погружения", "максимальная глубина"],
    "Максимальный размер частиц": ["размер частиц", "проход частиц", "максимальный размер частиц"],
}

UNITS_PATTERN = r"(?:кВт|Вт|кг|г|т|м3/ч|м³/ч|м3/час|м³/час|куб\.м/ч|куб\.м/час|м3/мин|м³/мин|л/с|л/мин|м|мм|см|В|кВ|А|Гц|об/мин|rpm|бар|Па|кПа|МПа|°C|%|IP\s?\d{2}|[A-Za-zА-Яа-яЁё°%³^0-9/.-]+)"
VALUE_PATTERN = r"[-+]?\d+(?:[\s.,]\d+)?(?:\s*[-–—]\s*\d+(?:[\s.,]\d+)?)?"


def _alias_regex(alias: str) -> str:
    # q, h, p лучше искать как отдельные условные обозначения, а не внутри слов.
    if len(alias) <= 2 or alias.lower() in {"q", "h", "p", "dn", "ду", "ip"}:
        return rf"(?<![A-Za-zА-Яа-яЁё0-9]){re.escape(alias)}(?![A-Za-zА-Яа-яЁё0-9])"
    return re.escape(alias)


def _context_around_model(text: str, model_code: str, radius: int = 12000) -> str:
    def norm_for_find(s: str) -> str:
        return re.sub(r"\s+", " ", s or "")

    text = norm_for_find(text)
    # Ищем сначала прямое вхождение, затем более мягкое.
    idx = text.lower().find(model_code.lower())
    if idx >= 0:
        start = max(0, idx - radius)
        end = min(len(text), idx + len(model_code) + radius)
        return text[start:end]
    return text[: min(len(text), radius * 2)]


def _extract_material_like(text: str, alias: str) -> List[Tuple[str, str]]:
    pattern = rf"(?:{_alias_regex(alias)})\s*[:：\-–—]?\s*([А-Яа-яA-Za-z0-9 ,.;/\-()]+)"
    out = []
    for m in re.finditer(pattern, text, flags=re.IGNORECASE):
        value = normalize_spaces(m.group(1))[:90]
        value = re.split(r"(?:\.|;|\n|\r)", value)[0].strip(" ,;:-")
        if 2 <= len(value) <= 90 and not re.search(r"(купить|цена|доставка|корзина)", value, flags=re.IGNORECASE):
            out.append((value, ""))
    return out


def _extract_for_alias(text: str, alias: str) -> List[Tuple[str, str]]:
    alias_re = _alias_regex(alias)
    patterns = [
        rf"(?:{alias_re})\s*[:：=\-–—]?\s*({VALUE_PATTERN})\s*({UNITS_PATTERN})?",
        rf"(?:{alias_re})[^\d]{{0,45}}({VALUE_PATTERN})\s*({UNITS_PATTERN})?",
        rf"({VALUE_PATTERN})\s*({UNITS_PATTERN})\s*(?:{alias_re})",
    ]
    found: List[Tuple[str, str]] = []
    for pattern in patterns:
        for m in re.finditer(pattern, text, flags=re.IGNORECASE):
            raw_value = m.group(1) or ""
            raw_unit = m.group(2) or ""
            value = normalize_number(raw_value)
            unit = normalize_unit(raw_unit)
            if not value:
                continue
            # Отсекаем очевидные номера телефонов, годы и артикулы без единиц.
            digits = re.sub(r"\D", "", value)
            if len(digits) >= 7 and not unit:
                continue
            if not unit and len(digits) == 4 and digits.startswith(("19", "20")):
                continue
            found.append((value, unit))
    return found


def extract_characteristics_from_source(
    source: SourceDocument,
    class_name: str,
    subclass_name: str,
    model_code: str,
) -> List[Dict[str, str]]:
    context = _context_around_model(source.text, model_code)
    rows: List[Dict[str, str]] = []
    seen = set()

    for characteristic, aliases in CHARACTERISTICS.items():
        extracted: List[Tuple[str, str]] = []
        for alias in aliases:
            if characteristic in {"Материал", "Степень защиты", "Класс защиты"}:
                extracted.extend(_extract_material_like(context, alias))
            extracted.extend(_extract_for_alias(context, alias))

        for value, unit in extracted:
            value = normalize_spaces(value)
            unit = normalize_unit(unit)
            key = (characteristic.lower(), value.lower(), unit.lower(), source.url)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "Класс": class_name,
                    "Подкласс": subclass_name,
                    "Код модели": model_code,
                    "Характеристика": characteristic,
                    "Значение": value,
                    "Ед. изм.": unit,
                    "Источник": source.domain or source.title,
                    "Источник URL": source.url,
                }
            )
            # Не берем слишком много одинаковых вариантов одной характеристики с одной страницы.
            if len([r for r in rows if r["Характеристика"] == characteristic]) >= 3:
                break

    return rows


def extract_all_characteristics(
    sources: List[SourceDocument],
    class_name: str,
    subclass_name: str,
    model_code: str,
) -> List[Dict[str, str]]:
    all_rows: List[Dict[str, str]] = []
    global_seen = set()
    # Сначала источники, где код модели подтвержден, затем остальные.
    ordered_sources = sorted(sources, key=lambda s: not s.model_code_found)
    for source in ordered_sources:
        rows = extract_characteristics_from_source(source, class_name, subclass_name, model_code)
        for row in rows:
            key = (
                row["Характеристика"].lower(),
                row["Значение"].lower(),
                row["Ед. изм."].lower(),
                row["Источник URL"],
            )
            if key not in global_seen:
                global_seen.add(key)
                all_rows.append(row)
    return all_rows
