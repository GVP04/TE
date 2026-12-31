"""Реестры дна, указатель § 3.1 и справочные разделы действующей редакции ТЕ."""

import re
from itertools import pairwise


_BASES = ("Принимаемое основание | Единицы", "basis units")
_LEVELS = ("Тип или структурный адрес | Основание | Начало | Проекции | Абстракции",
           "type_or_address foundation beginning projections abstractions")
_DIRECTIONS = ("Прикладное направление | Статус А — разработка | Статус Б — редакция | Версия",
               "direction development_status edition_status version")
_SOURCES = ("Номер | Автор | Наименование и ссылка | Издание, редакция или дата | GUID ресурса",
            "number author title_and_link edition guid")


def _rows(lines, indexes, schema):
    header, keys = schema
    fields = keys.split()
    if (len(indexes) < 3 or indexes[-1] - indexes[0] + 1 != len(indexes)
            or lines[indexes[0] - 1].strip() or lines[indexes[-1] + 1].strip()):
        raise ValueError(f"Нет цельной таблицы «{header}» с записями")
    start = indexes[0]
    if lines[start] != f"| {header} |" or not re.fullmatch(
            rf"\|(?: *--- *\|){{{len(fields)}}}", lines[start + 1]):
        raise ValueError(f"Строка {start + 1}. Нарушена структура таблицы «{header}»")
    rows = []
    for i in indexes[2:]:
        cells = [s.strip() for s in lines[i][1:-1].split("|")]
        if not lines[i].endswith("|") or len(cells) != len(fields) or not all(cells):
            raise ValueError(f"Строка {i + 1}. Некорректная запись таблицы «{header}»")
        row = dict(zip(fields, cells))
        if "guid" in row:
            if not re.fullmatch(r"`[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}`", row["guid"], re.I):
                raise ValueError(f"Строка {i + 1}. Некорректный GUID ресурса")
            row["guid"] = row["guid"][1:-1]
        rows.append({"line": i + 1, **row})
    return rows


def extract_sections(lines: list[str], edition: str = "3.5.0") -> dict:
    """Номера строк считаются от единицы. Статусы из соседних разделов не переносятся."""
    def anchor(name):
        tag = f'<a id="{name}"></a>'
        if lines.count(tag) != 1:
            raise ValueError(f"Отсутствующий или неоднозначный якорь #{name}")
        return lines.index(tag)

    def section(name, following, schema=None, children=()):
        first, end = anchor(name) + 1, anchor(following)
        if first >= end or not re.match(r"^#{3,5} ", lines[first]):
            raise ValueError(f"Неверные границы раздела #{name}")
        data = {"anchor": name, "line": first + 1, "heading": lines[first]}
        text, table = [], []
        for i in range(first + 1, end):
            s = lines[i]
            if s.startswith("|"):
                table.append(i)
            elif s.startswith(("#", "<a id=")) or s.endswith("|"):
                raise ValueError(f"Строка {i + 1}. Неожиданная структура раздела #{name}")
            elif s.strip():
                text.append({"line": i + 1, "markdown": s})
        if text:
            data["text"] = text
        if schema:
            data["rows"] = _rows(lines, table, schema)
        elif table or (not text and not children):
            raise ValueError(f"Изменён формат описательного раздела #{name}")
        if children:
            data["subsections"] = [section(a, b) for a, b in pairwise((following, *children))]
        return data

    registers = {
        "foundation": section("bottom-foundation", "foundation-summary", _BASES),
        "beginning": section("bottom-beginning", "beginning-summary", _BASES),
        "projections": section("bottom-projections", "projections-summary",
                               _BASES if edition == "3.6.0" else None),
        "abstractions": section("sec-iv", "sec-4-1",
                                children=("sec-4-2", "sec-4-3", "abstractions-processes")),
        "applications": section("bottom-applications", "semantic-summary"),
    }
    headings = {i for i, s in enumerate(lines, 1) if s.startswith("#") and "Реестр дна" in s}
    if headings != {r["line"] for r in registers.values()}:
        raise ValueError("Изменён состав реестров дна")
    return {
        "bottom_registers": registers,
        "bottom_draft": None if edition == "3.6.0" else section("draft-bottom", "draft-terms"),
        "level_index": section("sec-3-1", "sec-3-2", _LEVELS),
        "application_register": section("application-registry", "adapter-folding-4plus", _DIRECTIONS),
        "sources": section("sec-0-6", "sec-iii", _SOURCES),
    }
