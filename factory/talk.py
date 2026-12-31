"""Stands between the owner, an agent that understands requests, and the factory.

talk FILE   holds the conversation and writes the order the owner approved;
talk NEW --after OLD QUESTION
            goes on from the approved order OLD with the factory's question from the file
            QUESTION, and writes the newly approved order to NEW;
check FILE  tells the factory whether FILE holds such an order.

TALK_AGENT is the agent's command, TALK_TIMEOUT the seconds it has for one answer.

Only this program records the owner's yes. The digest shows that the order is the one
that was approved; it is not a signature and does not stop a person who edits FILE
on purpose.
"""
import errno
import hashlib
import json
import math
import os
import re
import secrets
import select
import shlex
import subprocess
import sys
import tempfile

import tongue
import termios
import time
import unicodedata

REQUIRED = ("task", "for_whom", "done_when", "check", "if_wrong", "importance", "urgency", "path", "why")
RATING = {"kind": ("fix", "feature", "refactor", "tests", "docs", "other"), "size": ("small", "medium", "large"),
          "undo": ("easy", "hard")}  # what is expected of the work, to be compared with what came out; it decides nothing
OPTIONAL = ("lowered", "red", "stakes", *RATING)  # red: why the check cannot pass before the work is done;
# stakes: how strictly what is built from the requirements will be checked, for the path "spec"
PATHS = ("strict", "answer", "normal", "light", "spec")
STRENGTH = {"light": 1, "normal": 2, "strict": 3}  # "answer" is outside the scale
MAX_BAD = 3
TIMEOUT = 180  # seconds for one answer of the agent
QUIET = 0.05  # seconds without input after which a paste is over

# --- rules: the only copy, for talk and for check; no input or output, nothing raised ---

_ADJECTIVE = "(?:(?:легк|строг)(?:ий|ого|ому|им|ом|ие|их|ими)|обычн(?:ый|ого|ому|ым|ом|ые|ых|ыми))"
_NAME = "(?:" + _ADJECTIVE + "|ответ(?:а|у|ом|е|ы|ов|ам|ами|ах)?)"
_WAY = "пут(?:ь|и|ем|ей|ям|ями|ях)"
_BETWEEN = r"[\s\"'«»„“”‘’‹›:,\-‐‑‒–—―−]+"
_WORDS = tuple(p for p in PATHS if p != "spec")  # calc.spec.js is not our word
_NAMED = re.compile(r"\b(?:" + "|".join(_WORDS)
                     + "|" + _NAME + _BETWEEN + _WAY
                    + "|" + _WAY + _BETWEEN + _NAME + r")\b")
# Direction marks, embeddings, overrides and isolates. Not all of Cf: emoji need the joiner.
_DIRECTION = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
# Markup such as **строгий** or _strict_ does not separate or join words.
_MARKUP = re.compile(r"[*`]|(?<!\w)_+|_+(?!\w)")


def is_yes(line):
    return isinstance(line, str) and line.strip().lower() in ("да", "да.", "да!")


def names_path(text):
    """Whether a text for the owner names one of the factory's paths."""
    if not isinstance(text, str):
        return False
    text = unicodedata.normalize("NFC", text).lower().replace("ё", "е")
    return _NAMED.search(_MARKUP.sub(" ", text)) is not None


def text_problem(value):
    """None or a code: "type", "encoding", "blank"."""
    if not isinstance(value, str):
        return "type"
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return "encoding"
    return None if value.strip() else "blank"


def has_control(text):
    """Whether a text to show could command the terminal or reorder what the owner reads."""
    return any(c in _DIRECTION or (unicodedata.category(c) == "Cc" and c not in "\n\t")
               for c in text)


def strongest(offered):
    """The strongest path of the scale among those offered, or None."""
    known = [p for p in offered if isinstance(p, str) and p in STRENGTH] \
        if isinstance(offered, (list, tuple)) else []
    return max(known, key=STRENGTH.get, default=None)


def order_problem(order, offered):
    """None or (code, field). offered: the paths shown to the owner in this conversation."""
    if not isinstance(order, dict):
        return "object", None
    for field in REQUIRED:
        if field not in order:
            return "missing", field
        problem = text_problem(order[field])
        if problem:
            return problem, field
    for field in order:
        if field not in REQUIRED and field not in OPTIONAL:
            return "unknown", field
    if text_problem(order.get("red", "")) in ("type", "encoding"):
        return text_problem(order["red"]), "red"
    lowered = text_problem(order.get("lowered", ""))
    if lowered in ("type", "encoding"):
        return lowered, "lowered"
    if order["path"] not in PATHS:
        return "path", "path"
    if "stakes" in order and (not isinstance(order["stakes"], str) or order["stakes"] not in STRENGTH):
        return "stakes", "stakes"
    for field, values in RATING.items():
        if field in order and order[field] not in values:
            return "rating", field
    top = strongest(offered)
    # "spec" builds nothing yet: what counts is how strictly it will be built. Orders from before `stakes` do not say it.
    # "answer" needs a reason exactly where "light" does.
    level = order.get("stakes", top) if order["path"] == "spec" else order["path"]
    if top and STRENGTH.get(level, STRENGTH["light"]) < STRENGTH[top] and lowered:
        return "weaker", "lowered"
    return None


def digest(order, say):
    text = json.dumps({"order": order, "say": say}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


# --- the same problems in words: for the agent and for the owner ---

FOR_AGENT = {
    "object": '"order" must be a JSON object.',
    "missing": 'The order has no field "{field}"; it is required.',
    "type": '"{field}" must be a text.',
    "encoding": '"{field}" holds characters that cannot be written as UTF-8.',
    "blank": '"{field}" must not be blank.',
    "control": '"{field}" holds control characters or characters that change the direction of the '
               'text. Of these only a line break and a tab are allowed.',
    "unknown": 'The order has an unknown field "{field}". Allowed: ' + ", ".join(REQUIRED)
               + ", and optionally " + ", ".join(OPTIONAL) + ".",
    "path": '"path" must be exactly one of: ' + ", ".join(PATHS) + ".",
    "stakes": 'An order with the path "spec" needs "stakes", exactly one of: ' + ", ".join(STRENGTH) + ".",
    "rating": 'The order needs "{field}", exactly one of: {values}.',
    "weaker": 'The path (for "spec" its "stakes") of the order is weaker than "{top}", which was already offered to the owner. '
              'Either offer "{top}" or say in the field "lowered" why the owner wanted less.',
    "english": '"{field}" is read by the agents only: write it in English, words of the product in quotes. '
               'Only "say" and "ask" are for the owner, in Russian.',
    "named": '"{field}" names a path of the factory. The owner must not see these names: do not use '
             'the words ' + ", ".join(_WORDS) + ' or «лёгкий», «обычный», «строгий», «ответ» next to '
             '«путь». Say in plain words what will be done and how it is checked.',
}
FIELD_FOR_OWNER = {
    "task": "что нужно сделать",
    "for_whom": "для кого это",
    "done_when": "когда считать работу готовой",
    "check": "какой командой проверить работу",
    "red": "почему проверка сейчас не проходит",
    "if_wrong": "чем грозит ошибка",
    "importance": "насколько это важно",
    "urgency": "насколько это срочно",
    "path": "насколько строго проверять",
    "stakes": "насколько строго проверять",
    "why": "почему проверять именно так",
    "lowered": "почему проверка слабее, чем предлагалось",
}
UNREADABLE = "В заказе не удаётся прочитать, {field}. Опиши это заново."
FOR_OWNER = {
    "object": "В записи нет самого заказа. Что нужно сделать?",
    "missing": "В заказе не сказано, {field}. Напиши, пожалуйста.",
    "blank": "В заказе не сказано, {field}. Напиши, пожалуйста.",
    "type": UNREADABLE,
    "encoding": UNREADABLE,
    "path": UNREADABLE,
    "stakes": UNREADABLE,
    "rating": "В заказе не удаётся прочитать, какой работы ждать. Оформи заказ заново.",
    "unknown": "В заказе есть лишняя запись, которую я не понимаю. Оформи заказ заново.",
    "weaker": "Проверка в заказе слабее, чем предлагалось раньше, а причина не записана. "
              "Почему достаточно более слабой проверки?",
}
PROMPT = "Ответь «да», если согласен, или напиши, что не так."


def for_agent(code, field=None, offered=()):
    text = FOR_AGENT[code].format(field=field, top=strongest(offered), values=", ".join(RATING.get(field, ())))
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


# --- the agent ---

def timeout():
    try:
        seconds = float(os.environ.get("TALK_TIMEOUT", ""))
    except ValueError:
        return TIMEOUT
    return seconds if 0 < seconds < math.inf else TIMEOUT


def run_agent(turns):
    """Return (exit code, output). Files, not pipes: a child of the agent that keeps a pipe
    open would keep us waiting for its end."""
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as printed:
        given.write(json.dumps({"turns": turns}, ensure_ascii=False).encode("utf-8"))
        given.seek(0)
        done = subprocess.run(shlex.split(os.environ.get("TALK_AGENT", "")) or [""], stdin=given,
                              stdout=printed, stderr=subprocess.DEVNULL, timeout=timeout())
        size = os.fstat(printed.fileno()).st_size
        return done.returncode, os.pread(printed.fileno(), size, 0)


def call_agent(turns, offered):
    """Return (answer, None) or (None, the reason for the agent)."""
    try:
        code, output = run_agent(turns)
    except subprocess.TimeoutExpired as late:
        return None, "The agent gave no answer in %g seconds and was stopped." % late.timeout
    except (OSError, ValueError):
        return None, "The agent's command could not be started."
    if code != 0:
        return None, "The agent ended with exit code %d; it must be 0." % code
    try:
        answer = json.loads(output.decode("utf-8"))
    except (ValueError, RecursionError):
        return None, "The output was not one JSON object in UTF-8. Print the object and nothing else."
    if not isinstance(answer, dict) or set(answer) - {"by"} not in ({"ask"}, {"say", "order"}):
        return None, 'The answer must be a JSON object: either {"ask": "..."} or ' \
                     '{"say": "...", "order": {...}}, with no other keys.'
    field = "ask" if "ask" in answer else "say"
    code = text_problem(answer[field]) or ("control" if has_control(answer[field]) else None) \
        or ("named" if names_path(answer[field]) else None)
    if code:
        return None, for_agent(code, field)
    if field == "say":
        problem = order_problem(answer["order"], offered)
        if not problem and answer["order"]["path"] == "spec" and "stakes" not in answer["order"]:
            problem = "stakes", "stakes"  # asked of new orders only
        if not problem:
            problem = next((("rating", field) for field in RATING if field not in answer["order"]), None)  # these too
        if problem:
            return None, for_agent(*problem, offered)
        for name, text in answer["order"].items():
            if name != "check" and not tongue.english(text):
                return None, for_agent("english", name)
    return answer, None


# --- the conversation ---

def show(text):
    print(text, flush=True)


def silence():
    """After a broken pipe: keep Python from failing again when it flushes stdout at exit."""
    os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


class Input:
    """The owner's lines. Holds the only buffer, so that discard() can empty it."""

    def __init__(self):
        self.terminal = os.isatty(0)  # asked once: a closed terminal no longer says yes
        self.buffer = b""
        self.ended = False

    def line(self):
        """The next line, or None at the end of the input."""
        while b"\n" not in self.buffer and not self.ended:
            try:
                data = os.read(0, 65536)
            except OSError:  # the terminal is gone
                data = b""
            self.buffer += data
            self.ended = not data
        if not self.buffer:
            return None
        line, _, self.buffer = self.buffer.partition(b"\n")
        return line.decode("utf-8", "replace").rstrip("\r\n")

    def discard(self):
        """Throw away what a terminal has sent so far; other input is kept."""
        if not self.terminal:
            return
        self.buffer = b""
        try:
            termios.tcflush(0, termios.TCIFLUSH)
            while select.select([0], [], [], QUIET)[0]:  # the rest of a long paste
                if not os.read(0, 65536):  # a closed terminal stays "ready" for ever
                    self.ended = True
                    return
            termios.tcflush(0, termios.TCIFLUSH)  # select does not see an unfinished line
        except (OSError, termios.error):
            self.ended = True


def write_new(path, record):
    """Write whole or not at all; raise FileExistsError rather than overwrite."""
    temporary = os.path.join(os.path.dirname(path) or ".", ".talk-" + secrets.token_hex(8))
    try:
        with open(temporary, "x", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=1)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.link(temporary, path)  # unlike os.replace, fails if path has appeared meanwhile
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def finish(path, record):
    try:
        write_new(path, record)
    except FileExistsError:
        show("Файл для заказа появился, пока мы говорили. Я его не тронул, заказ не записан.")
        return 2
    except OSError:
        show("Не получилось записать заказ. Он не сохранён.")
        return 2
    try:
        show("Записал. Заказ принят.")
    except OSError:
        silence()  # the order is already approved and written
    return 0


def read_question(path):
    """The text of the factory's question, or None if there is none to ask."""
    try:
        if not os.path.isfile(path):  # opening a pipe would wait for ever
            return None
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, ValueError):
        return None
    return None if text_problem(text) else text


def talk(path, old=None, question=None):
    """old and question: files, for a conversation that goes on after an approved order."""
    if os.path.lexists(path):
        show("Файл для заказа уже есть, я его не трогаю. Укажи другой.")
        return 2
    folder = os.path.dirname(path) or "."
    if not os.path.basename(path) or not os.path.isdir(folder) or not os.access(folder, os.W_OK):
        show("В этом месте нельзя записать заказ. Укажи другое.")
        return 2
    turns, offered, bad = [], [], 0
    owner_next = old is None
    if owner_next:
        show("Что нужно сделать?")
    else:
        record, problem = load_record(old)
        if problem:  # not shown: it asks the owner things, and nobody would read the answer
            show("Прежний заказ не прошёл проверку, продолжить его нельзя. Оформи заказ заново.")
            return 2
        text = read_question(question)
        if text is None:
            show("Вопрос по прежнему заказу не найден, пуст или не читается. Разговор не начат.")
            return 2
        turns, offered = record["turns"] + [{"who": "factory", "text": text}], record["offered"]
    owner = Input()
    answer = None
    while True:
        if owner_next:
            line = owner.line()
            if line is None:
                show("Разговор прервался до согласия. Заказ не записан.")
                return 4
            turns.append({"who": "owner", "text": line})
            if answer and "order" in answer and is_yes(line):
                order, say = answer["order"], answer["say"]
                return finish(path, {
                    "order": order, "say": say, "turns": turns, "offered": offered, **({"by": answer["by"]} if "by" in answer else {}),
                    "approved": {"at": time.time(), "words": line, "digest": digest(order, say)}})
        owner_next = True
        while True:
            answer, reason = call_agent(turns, offered)
            if answer:
                bad = 0
                break
            turns.append({"who": "program", "text": reason})
            bad += 1
            if bad == MAX_BAD:
                show("Не получилось разобрать просьбу. Заказ не записан, попробуй позже.")
                return 3
        text = answer.get("ask") or answer["say"]
        show(text)
        turns.append({"who": "agent", "text": text})
        if "order" in answer:
            order = answer["order"]
            offered += ([order["stakes"]] if order["path"] == "spec" else []) + [order["path"]]
            owner.discard()  # before PROMPT, or a quick honest yes could be lost
            show(PROMPT)


# --- the check before any work ---

def is_turn(turn):
    return isinstance(turn, dict) and turn.get("who") in ("owner", "agent", "program", "factory") \
        and text_problem(turn.get("text")) in (None, "blank")


def is_time(at):
    return isinstance(at, (int, float)) and not isinstance(at, bool) and 0 < at < math.inf


def record_problem(record):
    """None or an explanation for the owner."""
    if not isinstance(record, dict):
        return "Это не похоже на записанный заказ. Оформи заказ заново."
    order, say, offered = record.get("order"), record.get("say"), record.get("offered")
    problem = order_problem(order, offered)
    if problem:
        code, field = problem
        return FOR_OWNER[code].format(field=FIELD_FOR_OWNER.get(field))
    if text_problem(say):
        return "В записи нет описания, с которым ты соглашался. Оформи заказ заново."
    turns = record.get("turns")
    if not isinstance(turns, list) or not turns or not all(map(is_turn, turns)):
        return "В записи нет разговора о заказе или он испорчен. Оформи заказ заново."
    if not isinstance(offered, list) or not offered or not all(p in PATHS for p in offered):
        return "В записи не видно, какую проверку тебе предлагали. Оформи заказ заново."
    if offered[-1] != order["path"]:
        return "Проверка в заказе не та, что тебе предлагали последней. Оформи заказ заново."
    approved = record.get("approved")
    if not isinstance(approved, dict) or not is_yes(approved.get("words")):
        return "В записи нет твоего ясного «да». Ты согласен с этим заказом? Оформи его заново."
    if not is_time(approved.get("at")):
        return "В записи не видно, когда ты согласился. Оформи заказ заново."
    if approved.get("digest") != digest(order, say):
        return "Заказ отличается от того, с которым ты согласился. Оформи его заново."
    return None


def load_record(path):
    """Return (record, None) or (None, an explanation for the owner)."""
    if not os.path.exists(path):
        return None, "Записанного заказа нет. Что нужно сделать?"
    try:
        if not os.path.isfile(path):  # opening a pipe would wait for ever
            raise OSError
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        problem = record_problem(record)
    except (OSError, ValueError, RecursionError):
        problem = "Запись заказа не читается. Оформи заказ заново."
    return (None, problem) if problem else (record, None)


def check(path):
    record, problem = load_record(path)
    if problem:
        show(json.dumps({"ask": problem}, ensure_ascii=False))
        return 2
    show(json.dumps(record["order"]))  # escaped: some readers also break lines at U+2028
    return 0


def main(arguments):
    sys.stdout.reconfigure(encoding="utf-8")
    command = arguments[0] if arguments else None
    try:
        if len(arguments) == 2 and command == "talk":
            return talk(arguments[1])
        if len(arguments) == 5 and command == "talk" and arguments[2] == "--after":
            return talk(arguments[1], arguments[3], arguments[4])
        if len(arguments) == 2 and command == "check":
            return check(arguments[1])
        problem = "Программа запущена неправильно: нужны действие и файл заказа."
        show(json.dumps({"ask": problem}, ensure_ascii=False) if command == "check" else problem)
        return 2
    except KeyboardInterrupt:
        return 4 if command == "talk" else 2
    except OSError as error:  # nobody reads us any more, so nobody can agree
        if error.errno not in (errno.EPIPE, errno.EIO):  # a closed pipe, a closed terminal
            raise
        silence()
        return 4 if command == "talk" else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
