"""Формирование производных реестров ТЕ из действующего Markdown."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from sections import extract_sections

HERE = Path(__file__).resolve().parent
GUID = "4d38f941-3e6d-4646-9c50-0cee4da079a4"
RECORD = ("Идентификатор записи | Смысловой идентификатор | Наименование | "
          "Способ введения | Непосредственные основания | Дата вывода")
ALIAS = "Идентификатор имени | Имя | Именуемое содержание | Запись"
NAME = "Идентификатор | Имя | Формулировка"
QUESTION = "Q-N | Вопрос | Статус"
CHANGE = "Предмет | Изменение | Статус и основание"
LEVELS = ("Основание", "Начало", "Проекции", "Абстракции")
METHODS = {"Постулат", "Определение", "Вывод", "Именуемое содержание",
           "Методологическое положение", "Метод", "Соглашение", "Различение",
           "Условие модели", "Принцип, принятый Автором", "Применение принципа"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(pattern, value, line):
    match = re.fullmatch(pattern, value)
    require(match, f"Строка {line}. Не распознано «{value[:95]}»")
    return match.groups()


def tables(lines, start, end, header, multiple=False):
    """Границы секций и номера строк заданы от единицы, концевые строки исключены."""
    width = len(header.split(" | "))
    count = 0
    i = start
    while i < end - 1:
        s = lines[i]
        if not s.startswith("|"):
            require(not s.endswith("|"), f"Строка {i+1}. Повреждённая таблица")
            i += 1
            continue
        require(s == f"| {header} |" and lines[i+1] == "|" + "---|" * width,
                f"Строка {i+1}. Ожидается таблица «{header}»")
        count += 1
        i += 2
        first = i
        while i < end - 1 and lines[i].startswith("|"):
            s = lines[i]
            cells = s[2:-2].split(" | ")
            require(s.startswith("| ") and s.endswith(" |") and len(cells) == width
                    and all(c.strip() for c in cells), f"Строка {i+1}. Повреждённая запись")
            yield i + 1, cells
            i += 1
        require(i > first and not lines[i].strip(), f"Строка {i+1}. Обрыв таблицы «{header}»")
    require(count and (multiple or count == 1), f"Проверьте число таблиц «{header}»")


def index_anchors(lines):
    anchors = {}
    for n, line in enumerate(lines, 1):
        for key in re.findall(r'<a id="([^"]+)"></a>', line):
            require(key not in anchors, f"Строка {n}. Повтор якоря #{key}")
            anchors[key] = n
    for n, line in enumerate(lines, 1):
        for link in re.findall(r"\]\(#([^)]*)\)", line):
            require(link in anchors, f"Строка {n}. Не найдено #{link}")
    return anchors


def unit_link(cell, n):
    unit, anchor = parse(r"\[([A-Z0-9-]+(?:_RC?)?)\]\(#(unit-[a-z0-9-]+)\)", cell, n)
    require(anchor == "unit-" + unit.split("_")[0].lower(), f"Строка {n}. Подмена ссылки {unit}")
    return unit, anchor


def read_record(n, cells, level):
    key, label, title_cell, method, raw, date = cells
    number, = parse(r'<a id="rv-([0-9]{3,})"></a>РВ-\1', key, n)
    unit, anchor = unit_link(label, n)
    title, status = parse(r"(.+)<br>\*\*(К|ПИ|И)\*\*", title_cell, n)
    if "_" in unit:
        require(status == ("ПИ" if unit.endswith("_RC") else "И"),
                f"Строка {n}. Противоречие суффикса и статуса {unit}")
    require(method in METHODS, f"Строка {n}. Неизвестный способ введения «{method}»")
    require((method == "Вывод") == (date != "—"), f"Строка {n}. Проверьте графу даты")
    require((method == "Постулат") == (raw == "—"),
            f"Строка {n}. Проверьте основания и способ введения")
    bases = []
    if raw != "—":
        for text in raw.split("<br>"):
            name, num = parse(r"\[([A-Z0-9_-]+) / РВ-([0-9]{3,})\]\(#rv-\2\)", text, n)
            pair = [name, "РВ-" + num]
            require(pair not in bases, f"Строка {n}. Повтор основания {name}")
            bases.append(pair)
    return dict(line=n, level=level, id="РВ-" + number, unit=unit, anchor=anchor,
                title=title, status=status, method=method, bases=bases, date=date)


def derivation(lines, anchors):
    split = lines.index("#### Имена, связанные с записями ранее введённого содержания") + 1
    starts = [anchors[f"derivation-{i}"] for i in range(1, len(LEVELS)+1)] + [split]
    records, aliases = [], []
    by_id, units = {}, {}
    for level, heading in enumerate(LEVELS, 1):
        start = starts[level-1]
        require(lines[start] == "#### " + heading, f"Неверный уровень {level}")
        for n, cells in tables(lines, start, starts[level], RECORD):
            row = read_record(n, cells, level)
            rid, unit = row["id"], row["unit"]
            require(rid not in by_id and unit not in units, f"Строка {n}. Повтор {rid} или {unit}")
            by_id[rid] = row
            units[unit] = rid
            records.append(row)

    for n, (key, title, target, link) in tables(lines, split, anchors["sec-semantic"], ALIAS):
        name, anchor = unit_link(key, n)
        text, dst = parse(r"\[(.+)\]\(#([^)]+)\)", target, n)
        num, = parse(r"\[РВ-([0-9]{3,})\]\(#rv-\1\)", link, n)
        rid = "РВ-" + num
        row = by_id[rid]
        require(name.startswith("N-") and name not in units and dst == row["anchor"]
                and text == f'{row["title"]} ({row["unit"]})', f"Строка {n}. Ошибка привязки {name}")
        aliases.append(dict(line=n, id=name, anchor=anchor, title=title, target_text=text,
                            target_anchor=dst, record=rid))
        units[name] = rid

    # Порядок задаётся положением строки. Номер РВ не используется как порядковый.
    for row in records:
        for unit, rid in row["bases"]:
            require(units.get(unit) == rid and by_id[rid]["line"] < row["line"],
                    f'Строка {row["line"]}. Неверная пара или порядок основания {unit} / {rid}')
    expected = [r["line"] for r in records + aliases]
    actual = [n for n in range(anchors["derivation-register"], anchors["sec-semantic"])
              if lines[n-1].startswith("|") and not lines[n-1].startswith(("|---", "| Идентификатор "))]
    require(expected == actual, "Изменился состав таблиц последовательности вывода")
    return records, aliases


def names(lines, anchors, records, aliases, changes):
    membership, = [s for s in lines if s.startswith("**Смысловая принадлежность имён.**")]
    foundation = set(re.findall(r"N-\d+(?:_RC?)?", membership.split(" относятся к Основанию.")[0]))
    limits = " ".join(c["change"] for c in changes if c["subject"] == "Пределы наполнения реестра")
    abstract_status, = [s for s in lines if "Канонический статус имён" in s and "§ 0.4" in s]
    indexed = {r["unit"]: r for r in records if r["unit"].startswith("N-")}
    indexed.update({a["id"]: a for a in aliases})
    result, seen = [], set()
    for n, (uid, label, definition) in tables(lines, anchors["sec-0-4"], anchors["sec-0-5"],
                                                NAME, multiple=True):
        parse(r"N-[0-9]+(?:_RC?)?", uid, n)
        require(uid not in seen, f"Строка {n}. Повтор имени {uid}")
        seen.add(uid)
        anchor, title = parse(r'(?:<a id="([^"]+)"></a>)?(.+)', label, n)
        scope = ("withdrawn" if n > anchors["names-withdrawn"] else
                 "proposal" if n > anchors["names-proposals"] else "register")
        reference = indexed.pop(uid, None)
        rid = status = level = None
        if scope == "register":
            level = 1 if uid in foundation else 3 if n > anchors["names-projections"] else 4
        if reference:
            require(scope == "register" and reference["anchor"] == anchor and reference["title"] == title,
                    f"Строка {n}. Расхождение с реестром порядка вывода для {uid}")
            rid = reference.get("record", reference["id"])
            status = reference.get("status")
            require(reference.get("level", level) == level, f"Строка {n}. Неверный уровень {uid}")
        else:
            require(not anchor and (scope != "register" or f"({uid}·{level})" in limits),
                    f"Строка {n}. Нет привязки {uid}")
        if scope == "register" and not status:
            # Для привязок статус имени определяется отдельно от статуса содержания.
            if uid.endswith(("_R", "_RC")):
                status = "ПИ" if uid.endswith("_RC") else "И"
            elif level == 1 or f"«{title}» ({uid}·4)" in abstract_status:
                status = "К"
            else:
                raise ValueError(f"Строка {n}. Требуется уточнение статуса имени {uid}")
        result.append(dict(line=n, id=uid, scope=scope, level=level, anchor=anchor, title=title,
                           definition=definition, record=rid, status=status))
    require(not indexed, f"Нет имён в § 0.4 — {list(indexed)}")
    return result


def questions(lines, anchors):
    items, seen = [], set()
    for n, (label, text, status) in tables(lines, anchors["sec-5-1"], anchors["sec-5-2"], QUESTION):
        tag, uid = parse(r'(?:<a id="([^"]+)"></a>)?(Q-[0-9]+(?:_RC?)?)', label, n)
        require(uid not in seen, f"Строка {n}. Повтор вопроса {uid}")
        seen.add(uid)
        state, = parse(r"〔(открыто|частично закрыто)〕(?: .+)?", status, n)
        items.append(dict(line=n, id=uid, inline_anchor=tag, question=text, status=status, state=state))
    end = anchors["sec-5-2"]
    for row in items:
        match = re.fullmatch(r"\[.+\]\(#([^)]+)\)", row["question"])
        if match:
            start = anchors[match[1]]
            require(items[-1]["line"] < start < end and lines[start].startswith("**" + row["id"] + "·"),
                    f'Не найдено продолжение {row["id"]}')
            stop = next((i for i in range(start+1, end) if lines[i].startswith("<a id=")), end-1)
            row["detail"] = dict(anchor=match[1], line=start+1, markdown="\n".join(lines[start:stop]).rstrip("\n"))
    return items


def question_impact(lines, anchors):
    start = anchors["sec-5-2"]
    stop = lines.index("---", start)
    return dict(anchor="sec-5-2", line=start+1, markdown="\n".join(lines[start:stop]).rstrip("\n"))


def build(filename, source):
    edition, presentation = parse(r"TE_(\d+\.\d+\.\d+)_(CF|C|P)\.md", filename, 1)
    lines = source.splitlines()
    require(lines[2].strip() == f"**Редакция:** {edition}."
            and lines[4].startswith(f"**Представление:** {presentation} "), "Проверьте редакцию и имя файла")
    anchors = index_anchors(lines)
    records, aliases = derivation(lines, anchors)
    changes = [dict(line=n, subject=s, change=c, status=t)
               for n, (s, c, t) in tables(lines, anchors["sec-0-3"], anchors["sec-0-4"], CHANGE)]
    for row in changes:
        counts = re.search(r"Приняты (\d+) записей, (\d+) пар непосредственных оснований", row["change"])
        if not counts:
            counts = re.search(r"Реестр содержит (\d+) записей, (\d+) пар(?:у|ы)? непосредственных оснований", row["change"])
        if counts:
            require((len(records), sum(len(r["bases"]) for r in records)) == tuple(map(int, counts.groups())),
                    "Число записей или оснований расходится с § 0.3")
    return dict(schema_version=1, guid=GUID, source=dict(file=filename, edition=edition,
                presentation=presentation, sha256=hashlib.sha256(source.encode()).hexdigest()),
                records=records, aliases=aliases, names=names(lines, anchors, records, aliases, changes),
                questions=questions(lines, anchors), question_impact=question_impact(lines, anchors),
                deviations=changes, anchors=anchors,
                **extract_sections(lines, edition))


def current(root):
    pointer = (root / "TE_CURRENT.md").read_text(encoding="utf-8")
    files = re.findall(r"\*\*(?:Единственный действующий текст|Чистое представление канона)\*\* — \[(TE_[0-9.]+_[CP]\.md)\]\(\1\)", pointer)
    require(len(files) == 1, "Не определён единственный действующий текст в TE_CURRENT.md")
    return root / files[0]


def serialize(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", help="по умолчанию из TE_CURRENT.md")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="создать новый файл .json без перезаписи")
    mode.add_argument("--check", type=Path, help="сверить с указанным файлом .json")
    args = parser.parse_args()
    path = args.source or current(HERE.parents[1])
    data = build(path.name, path.read_text(encoding="utf-8"))
    payload = serialize(data)
    if args.output:
        require(args.output.suffix == ".json", "Выходной файл должен иметь расширение .json")
        with args.output.open("xb") as file:
            file.write(payload)
    else:
        target = args.check or HERE / f"{path.stem}_REGISTERS.json"
        require(target.read_bytes() == payload, f"{target.name} расходится с результатом генерации")
    print(f'{path.name} — {len(data["records"])} записей, '
          f'{sum(len(r["bases"]) for r in data["records"])} пар. SHA-256 JSON {hashlib.sha256(payload).hexdigest()}')


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError) as error:
        sys.exit(f"Ошибка формирования — {error}")
