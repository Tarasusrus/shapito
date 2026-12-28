"""Рассказывает владельцу фабрики, какие ограничения ролей держит программа, а какие - только просьба.

Запуск из папки проекта: python3 rules.py. Читает roles/*.json и breach.json, печатает Markdown.
"""
import instruments
import json
import pathlib
import place
import sys

TOOLS = {"read": "чтение", "write": "запись", "run": "запуск команд", "stage": "запуск назначенных инструментов"}
# with a folder as an argument both are taken from it
ROLES, TRIED = (pathlib.Path(sys.argv[1]),) * 2 if __name__ == "__main__" and len(sys.argv) > 1 else (place.F, place.H)
OUTCOMES = {"pass": "проверка должна пройти", "fail": "проверка должна закончиться ошибкой", "any": "проверку нужно запустить, исход любой"}


def tools(names):
    return ", ".join(TOOLS.get(name, name) for name in names)


def paths(prefixes):
    return ", ".join(f"`{prefix}`" if prefix != "@tests" else "тесты" for prefix in prefixes)


def outcomes(stages):
    return ", ".join(OUTCOMES.get(stage.get("must"), "обязательная проверка") for stage in stages.values())


# поле: (что ограничено, что будет при нарушении, тип значения, подробность для роли)
RESTRICTIONS = {
    "tools": (
        "Какими инструментами агент может пользоваться",
        "Такого инструмента у агента нет, вызов ничего не делает",
        list, lambda value: "есть только " + tools(value)),
    "delivers": (
        "Какие файлы агент может сдать",
        "Файлы вне разрешённого отклоняются, работа не принимается",
        list, lambda value: "только " + paths(value) if value else "никаких файлов"),
    "must_not_touch": (
        "Какие прежние файлы нельзя менять, удалять и переименовывать",
        "Работа не принимается",
        list, lambda value: "только это: " + paths(value)),
    "explains": (
        "Какие прежние файлы можно менять и удалять, только назвав каждый в своих заметках",
        "Если хотя бы один такой файл не назван, работа не принимается",
        list, lambda value: "только это: " + paths(value)),
    "must_call": (
        "Каким инструментом агент обязан воспользоваться",
        "Если инструмент ни разу не вызван, работа не принимается",
        list, tools),
    "minutes": (
        "Сколько времени может работать агент",
        "Когда время вышло, агента останавливают",
        int, lambda value: f"{value} мин."),
    "judges": (
        "Приёмщик только судит: не правит работу и отвечает по форме",
        "Его правки выбрасываются, ответ не по форме не засчитывается",
        bool, lambda value: ""),
    "stages": (
        "Перед сдачей нужно пройти обязательную проверку и получить квитанцию",
        "Без квитанции работа не принимается",
        dict, outcomes),
}
FREE = {"program", "model", "practices", "instruction", "here", "reads_notes", "reads_from", "throwaway", "asks", "for_owner"}
SANDBOX = (
    "Песочница: нет сети, кроме связи с моделью; нет доступа к компьютеру владельца, к ключу и к записям",
    "все роли",
    "В файлах ролей не записано, это свойство самой песочницы",
    "Песочница не пускает, попытка ничего не даёт",
)


class BadInput(Exception):
    pass


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise BadInput(f"{path}: не удалось прочитать файл ({error.strerror})")
    except ValueError as error:
        raise BadInput(f"{path}: испорченный JSON ({error})")
    if not isinstance(data, dict):
        raise BadInput(f"{path}: ожидался объект JSON")
    return data


def load_roles():
    roles = {path.stem: load(path) for path in sorted((ROLES / "roles").glob("*.json"))}
    if not roles:
        raise BadInput("roles: нет ни одного файла роли")
    roles = {role: data for role, data in roles.items() if data.get("program") != "command"}  # there is no agent in them to hold
    unknown = [f"роль {role}: неизвестное поле {field}, не сказано, кто его держит"
               for role, data in roles.items() for field in data
               if field not in RESTRICTIONS and field not in FREE]
    if unknown:
        raise BadInput("\n".join(unknown))
    strategy = ROLES / "strategy.json"
    if strategy.exists():
        try:
            for path in instruments.load(strategy):
                for role, data in roles.items():
                    data["stages"] = {**instruments.of(role, path, strategy), **data.get("stages", {})}
        except instruments.Bad as error:
            raise BadInput(str(error))
    for role, data in roles.items():
        for field, (_, _, kind, _) in RESTRICTIONS.items():
            value = data.get(field)
            if not value:
                continue
            items = value if kind is list else value.values() if type(value) is dict else ()
            item_kind = str if kind is list else dict
            if type(value) is not kind or any(type(item) is not item_kind for item in items):
                raise BadInput(f"roles/{role}.json: непонятное значение поля {field}")
        for field in ("here", "instruction"):
            if not isinstance(data.get(field, ""), str):
                raise BadInput(f"roles/{role}.json: поле {field} должно быть текстом")
    return roles


def load_attempts():
    """Попытки нарушить, собранные по полю: "tools/claude" относится к tools."""
    attempts = {}
    for key, entry in load(TRIED / "breach.json").items():
        if not isinstance(entry, dict) or not isinstance(entry.get("held"), bool):
            raise BadInput(f"breach.json: в записи {key} нет ответа true или false в held")
        attempts.setdefault(key.split("/")[0], []).append(entry)
    return attempts


def restricts(field, data):
    if field not in data:
        return False
    value = data[field]
    if field == "delivers" and isinstance(value, list):
        return "" not in value  # с пустой строки начинается любой путь; [] - не сдаёт ничего
    return bool(value)


def who(field, roles):
    """Роли, сгруппированные по одинаковой подробности."""
    detail = RESTRICTIONS[field][3]
    groups = {}
    for role, data in roles.items():
        groups.setdefault(detail(data[field]), []).append(role)
    return "; ".join(", ".join(names) + (f" ({text})" if text else "") for text, names in groups.items())


def restrictions(roles):
    """(поле, что ограничено, для кого, где записано, что при нарушении)"""
    for field, (what, violation, _, _) in RESTRICTIONS.items():
        users = {role: data for role, data in roles.items() if restricts(field, data)}
        if users:
            where = ", ".join(f"roles/{role}.json" for role in users) + f": `{field}`"
            yield field, what, who(field, users), where, violation
    yield ("sandbox", *SANDBOX)


def table(header, rows):
    lines = [header, ["---"] * len(header), *rows]
    return ["| " + " | ".join(" ".join(cell.replace("|", "\\|").split()) for cell in line) + " |"
            for line in lines]


def report(roles, attempts):
    held, unproven = [], []
    for field, *cells in restrictions(roles):
        tries = attempts.get(field, [])
        failed = [entry for entry in tries if not entry["held"]]
        if not tries:
            unproven.append([*cells, "Нарушить ни разу не пробовали"])
        elif failed:
            tried = "; ".join(f"«{entry.get('tried', 'без описания')}»" for entry in failed)
            unproven.append([*cells, f"Попыток нарушить: {len(tries)}, из них удались: {len(failed)} ({tried})"])
        else:
            unbroken = "ограничение устояло" + (" каждый раз" if len(tries) > 1 else "")
            held.append([*cells, f"Попыток нарушить: {len(tries)}, {unbroken}"])

    header = ["Что ограничено", "Для каких ролей", "Где записано"]
    out = ["# Что ограничивает роли", "", "## Держит программа", ""]
    out += table([*header, "Что будет при нарушении", "Как проверено"], held) if held else ["Ничего."]
    out += ["", "## Не доказано", ""]
    if unproven:
        out += ["Эти ограничения заданы, но полагаться на них пока нельзя.", ""]
        out += table([*header, "Что должно быть при нарушении", "Почему не доказано"], unproven)
    else:
        out += ["Таких ограничений нет."]
    out += ["", "## Только просьба", "",
            "Всё, что написано ниже и в названных файлах, - только просьба к агенту, "
            "кроме того, что есть в таблице «Держит программа»."]
    for role, data in roles.items():
        name = data.get("instruction")
        out += ["", f"### {role}", "", f"Файл с указаниями: {name}" if name else "Файл с указаниями не назван.", ""]
        text = data.get("here")
        out += ["Текст для роли:", "", *(f"> {line}".rstrip() for line in text.splitlines())] if text \
            else ["Отдельного текста для роли нет."]
    return "\n".join(out)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        text = report(load_roles(), load_attempts())
    except BadInput as error:
        print(error, file=sys.stderr)
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
