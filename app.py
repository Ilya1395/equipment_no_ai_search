from io import BytesIO
from typing import List, Dict

import pandas as pd
import streamlit as st
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment

from utils.extractor import extract_all_characteristics
from utils.search import SEARCH_ENGINES, collect_sources


st.set_page_config(
    page_title="Поиск характеристик оборудования",
    page_icon="🔎",
    layout="wide",
)

CUSTOM_CSS = """
<style>
:root {
    --bg-main: #eaf7ff;
    --bg-panel: #d9ecff;
    --bg-card: #f5fbff;
    --bg-input: #b8dcff;
    --text-main: #0b2f5b;
    --text-soft: #174d83;
    --button-bg: #ffb6b6;
    --button-bg-hover: #ff9e9e;
    --button-border: #d77878;
}

html, body, [class*="css"] {
    color: var(--text-main) !important;
}

.stApp {
    background: linear-gradient(135deg, #eaf7ff 0%, #d9ecff 52%, #c7ddff 100%);
    color: var(--text-main) !important;
}

section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #d6ebff 0%, #c7ddff 100%) !important;
    color: var(--text-main) !important;
}

section[data-testid="stSidebar"] * {
    color: var(--text-main) !important;
}

.main-title {
    font-size: 1.55rem;
    line-height: 1.25;
    font-weight: 700;
    color: #063b73;
    margin-bottom: 0.1rem;
}

.subtitle {
    font-size: 1.0rem;
    color: #145488;
    margin-bottom: 1.3rem;
}

div[data-testid="stTextInput"] input,
div[data-testid="stSelectbox"] div[data-baseweb="select"] > div,
div[data-testid="stNumberInput"] input {
    background-color: var(--bg-input) !important;
    color: #061f3a !important;
    border: 1px solid #8bbbe9 !important;
    border-radius: 10px !important;
}

div[data-testid="stTextInput"] input::placeholder {
    color: #355f8a !important;
    opacity: 1 !important;
}

label, p, span, div, small, h1, h2, h3, h4, h5, h6 {
    color: var(--text-main) !important;
}

button[kind="primary"], .stButton > button, .stDownloadButton > button {
    background-color: var(--button-bg) !important;
    color: #3b1010 !important;
    border: 1px solid var(--button-border) !important;
    border-radius: 12px !important;
    font-weight: 700 !important;
}

button[kind="primary"]:hover, .stButton > button:hover, .stDownloadButton > button:hover {
    background-color: var(--button-bg-hover) !important;
    color: #240808 !important;
    border-color: #c75e5e !important;
}

[data-testid="stDataFrame"] * {
    color: #061f3a !important;
}

.result-table {
    border-collapse: collapse;
    width: 100%;
    background: #f8fcff;
    color: #061f3a;
    border: 1px solid #9fc7eb;
}
.result-table th {
    background: #b8dcff;
    color: #061f3a;
    padding: 8px;
    border: 1px solid #9fc7eb;
    text-align: left;
}
.result-table td {
    padding: 7px;
    border: 1px solid #c7ddff;
    color: #061f3a;
    vertical-align: top;
}
.result-table a {
    color: #003f8f !important;
    font-weight: 600;
}

div[data-testid="stAlert"] * {
    color: #061f3a !important;
}

hr {
    border-color: #9fc7eb;
}
</style>
"""

st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

st.markdown('<div class="main-title">Поиск характеристик моделей оборудования</div>', unsafe_allow_html=True)
st.markdown('<div class="subtitle">Поиск по открытым источникам характеристик</div>', unsafe_allow_html=True)

with st.sidebar:
    st.subheader("Настройки")
    search_engine = st.selectbox(
        "Поисковик",
        list(SEARCH_ENGINES.keys()),
        index=1,
        help="Выберите поисковую систему для поиска источников.",
    )
    max_sources = st.slider(
        "Количество источников для анализа",
        min_value=1,
        max_value=50,
        value=10,
        step=1,
    )
    show_sources = st.checkbox("Показывать найденные источники", value=True)
    manual_urls = st.text_area(
        "Дополнительные ссылки для анализа, необязательно",
        value="",
        placeholder="Каждая ссылка с новой строки. Например:\nhttps://example.ru/tovar/gnom-40-25",
        help="Используйте это поле, если поисковик не отдает ссылки серверу Streamlit или показывает защитную страницу.",
    )
    st.info("Версия без нейросетей: характеристики извлекаются словарем и регулярными выражениями.")

col1, col2, col3 = st.columns(3)
with col1:
    class_name = st.text_input("Класс", value="Насосы", placeholder="Например: Насосы")
with col2:
    subclass_name = st.text_input("Подкласс", value="Погружные", placeholder="Например: Погружные")
with col3:
    model_code = st.text_input("Код модели", value="ГНОМ 40-25", placeholder="Например: ГНОМ 40-25")


def dataframe_for_export(rows: List[Dict[str, str]]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["Класс", "Подкласс", "Код модели", "Характеристика", "Значение", "Ед. изм.", "Источник"])
    df_export = df.copy()
    df_export["Источник"] = df_export.apply(
        lambda r: f"{r.get('Источник', '')} - {r.get('Источник URL', '')}".strip(" -"), axis=1
    )
    return df_export[["Класс", "Подкласс", "Код модели", "Характеристика", "Значение", "Ед. изм.", "Источник"]]


def html_table(rows: List[Dict[str, str]]) -> str:
    def esc(x: str) -> str:
        import html
        return html.escape(str(x or ""))

    parts = [
        '<table class="result-table">',
        "<thead><tr>",
        "<th>Класс</th><th>Подкласс</th><th>Код модели</th><th>Характеристика</th><th>Значение</th><th>Ед. изм.</th><th>Источник</th>",
        "</tr></thead><tbody>",
    ]
    for row in rows:
        source_name = esc(row.get("Источник", ""))
        source_url = esc(row.get("Источник URL", ""))
        source_cell = f'<a href="{source_url}" target="_blank">{source_name}</a>' if source_url else source_name
        parts.append(
            "<tr>"
            f"<td>{esc(row.get('Класс'))}</td>"
            f"<td>{esc(row.get('Подкласс'))}</td>"
            f"<td>{esc(row.get('Код модели'))}</td>"
            f"<td>{esc(row.get('Характеристика'))}</td>"
            f"<td>{esc(row.get('Значение'))}</td>"
            f"<td>{esc(row.get('Ед. изм.'))}</td>"
            f"<td>{source_cell}</td>"
            "</tr>"
        )
    parts.append("</tbody></table>")
    return "".join(parts)


def to_xlsx(rows: List[Dict[str, str]]) -> bytes:
    df = dataframe_for_export(rows)
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Характеристики", index=False)

    output.seek(0)
    wb = load_workbook(output)
    ws = wb["Характеристики"]
    header_fill = PatternFill("solid", fgColor="B8DCFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = Font(bold=True, color="061F3A")
        cell.alignment = Alignment(horizontal="center")

    # Последний столбец: источник. Делаем гиперссылку, если URL есть в исходных rows.
    if rows:
        for idx, row in enumerate(rows, start=2):
            cell = ws.cell(row=idx, column=7)
            url = row.get("Источник URL", "")
            name = row.get("Источник", "")
            if url:
                cell.value = name or url
                cell.hyperlink = url
                cell.style = "Hyperlink"

    for column_cells in ws.columns:
        length = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[column_cells[0].column_letter].width = min(max(length + 2, 12), 48)

    final = BytesIO()
    wb.save(final)
    return final.getvalue()


run = st.button("Найти характеристики", type="primary", use_container_width=True)

if run:
    if not class_name.strip() or not subclass_name.strip() or not model_code.strip():
        st.warning("Заполните поля: Класс, Подкласс и Код модели.")
    else:
        with st.spinner("Идет поиск источников и извлечение характеристик без нейросети..."):
            try:
                sources = collect_sources(
                    engine=search_engine,
                    class_name=class_name.strip(),
                    subclass_name=subclass_name.strip(),
                    model_code=model_code.strip(),
                    max_results=max_sources,
                    manual_urls=manual_urls,
                )
            except TypeError as exc:
                # Защита на случай, если в GitHub случайно остался старый utils/search.py
                # без параметра manual_urls. Приложение не падает, а продолжает поиск.
                if "manual_urls" in str(exc):
                    sources = collect_sources(
                        engine=search_engine,
                        class_name=class_name.strip(),
                        subclass_name=subclass_name.strip(),
                        model_code=model_code.strip(),
                        max_results=max_sources,
                    )
                    st.warning(
                        "В репозитории обнаружена старая версия utils/search.py без поддержки ручных ссылок. "
                        "Загрузите новый файл utils/search.py из архива v11."
                    )
                else:
                    sources = []
                    st.error(f"Ошибка при поиске источников: {type(exc).__name__}: {exc}")
            except Exception as exc:
                sources = []
                st.error(f"Ошибка при поиске источников: {type(exc).__name__}: {exc}")

        if not sources:
            st.warning(
                "Не удалось найти доступные источники автоматически. Попробуйте другой поисковик или вставьте 1-5 прямых ссылок "
                "на страницы с характеристиками в поле «Дополнительные ссылки для анализа»."
            )
        else:
            if show_sources:
                with st.expander("Использованные источники", expanded=False):
                    for i, src in enumerate(sources, start=1):
                        found_text = "код модели найден" if src.model_code_found else "код модели не подтвержден в доступном тексте"
                        st.markdown(f"{i}. [{src.domain or src.title}]({src.url}) — {found_text}; {src.status}")

            rows = extract_all_characteristics(
                sources=sources,
                class_name=class_name.strip(),
                subclass_name=subclass_name.strip(),
                model_code=model_code.strip(),
            )

            if not rows:
                st.warning(
                    "Источники найдены, но характеристики не удалось извлечь шаблонами. "
                    "Так бывает, если данные находятся в PDF, картинках, закрытых таблицах или загружаются через JavaScript."
                )
            else:
                st.success(f"Найдено строк характеристик: {len(rows)}")
                st.markdown(html_table(rows), unsafe_allow_html=True)

                export_df = dataframe_for_export(rows)
                csv_bytes = export_df.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
                xlsx_bytes = to_xlsx(rows)

                dcol1, dcol2 = st.columns(2)
                with dcol1:
                    st.download_button(
                        "Скачать CSV",
                        data=csv_bytes,
                        file_name="equipment_characteristics.csv",
                        mime="text/csv",
                        use_container_width=True,
                    )
                with dcol2:
                    st.download_button(
                        "Скачать XLSX",
                        data=xlsx_bytes,
                        file_name="equipment_characteristics.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                    )
else:
    st.markdown(
        "Введите класс, подкласс и код модели, выберите поисковик и нажмите кнопку поиска. Если поисковик не отдаст источники, вставьте прямые ссылки в боковой панели. "
        "Нейросети и API-ключи в этой версии не используются."
    )
