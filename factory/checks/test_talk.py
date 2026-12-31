"""Runs the real talk.py with a scripted agent that logs what it was given."""
import hashlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TALK = os.path.join(os.path.dirname(HERE), "talk.py")
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import talk

# Reply number N is given to call number N; the log has one line per call.
AGENT = r'''
import json, os, sys
home = sys.argv[1]
log = os.path.join(home, "log")
with open(log, "a", encoding="utf-8") as f:
    f.write(json.dumps(json.loads(sys.stdin.buffer.read().decode("utf-8"))) + "\n")
with open(log, encoding="utf-8") as f:
    number = len(f.readlines())
with open(os.path.join(home, "script"), encoding="utf-8") as f:
    reply = json.load(f)[number - 1]
if "create" in reply:
    with open(reply["create"], "w") as f:
        f.write("чужое")
sys.stderr.write(reply.get("err", ""))
sys.stdout.buffer.write(reply["out"].encode("utf-8", "surrogateescape"))
sys.exit(reply.get("code", 0))
'''
PROMPT = "Ответь «да», если согласен, или напиши, что не так."


def order(path="normal", **more):
    fields = dict(task="Make a report", for_whom="an accountant", done_when="the file opens",
                  check="python3 test_x.py", if_wrong="wrong taxes", importance="high", urgency="by Friday",
                  path=path, why="money", kind="feature", size="small", undo="easy")
    fields.update(more)
    return fields


def without(field):
    fields = order()
    del fields[field]
    return fields


def raw(text, **more):
    return dict(out=text, **more)


def ask(text):
    return raw(json.dumps({"ask": text}))


def offer(path="normal", say="Сделаю отчёт и проверю", **more):
    return raw(json.dumps({"say": say, "order": order(path, **more)}))


class Result:
    pass


class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = os.path.join(temporary.name, "agent")
        self.out = os.path.join(temporary.name, "out")
        os.mkdir(self.home)
        os.mkdir(self.out)
        self.file = os.path.join(self.out, "order.json")
        with open(os.path.join(self.home, "agent.py"), "w", encoding="utf-8") as f:
            f.write(AGENT)

    def talk(self, script, lines, agent=None, env=None):
        with open(os.path.join(self.home, "script"), "w", encoding="utf-8") as f:
            json.dump(script, f)
        log = os.path.join(self.home, "log")
        if os.path.exists(log):
            os.remove(log)
        command = shlex.join([sys.executable, os.path.join(self.home, "agent.py"), self.home])
        environment = dict(os.environ, TALK_AGENT=command if agent is None else agent, **(env or {}))
        data = lines if isinstance(lines, bytes) else "".join(x + "\n" for x in lines).encode()
        done = subprocess.run([sys.executable, TALK, "talk", self.file], input=data,
                              capture_output=True, env=environment, timeout=60)
        r = Result()
        r.code, r.out, r.err = done.returncode, done.stdout.decode(), done.stderr.decode()
        r.calls = []
        if os.path.exists(log):
            with open(log, encoding="utf-8") as f:
                r.calls = [json.loads(x)["turns"] for x in f]
        assert r.err == "", r.err
        return r

    def check(self, path=None):
        done = subprocess.run([sys.executable, TALK, "check", path or self.file],
                              capture_output=True, timeout=60)
        text = done.stdout.decode()
        assert done.stderr == b"", done.stderr
        assert text.endswith("\n") and len(text.splitlines()) == 1, text
        return done.returncode, json.loads(text)

    def refused(self, path=None):
        code, answer = self.check(path)
        assert code == 2 and list(answer) == ["ask"], (code, answer)
        assert re.search("[а-я]", answer["ask"]) and not re.search("[A-Za-z]", answer["ask"]), answer
        return answer["ask"]

    def record(self):
        with open(self.file, encoding="utf-8") as f:
            return json.load(f)

    def store(self, value):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(value, f)

    def nothing_written(self):
        assert os.listdir(self.out) == [], os.listdir(self.out)


class Rules(unittest.TestCase):
    def test_yes(self):
        for line in ("да", " ДА! ", "Да.", "дА"):
            assert talk.is_yes(line) is True, line
        for line in ("да, но...", "да!!", "да.!", "да да", "", " ", ".", "да?", "ага", "yes", "da",
                     None, ["да"], 1):
            assert talk.is_yes(line) is False, line

    def test_path_named(self):
        for text in ("Строгим путём", "строгим путем", "путь — лёгкий", 'путь "ответ"', "Strict",
                     "режим light.", "NORMAL", "the answer", "пути обычного", "по обычному пути",
                     "Путь: строгий", "легкие пути", "путь ответа", "путь\n«лёгкий»",
                     "пойдём **строгим** путём", "`обычный` путь", "режим _strict_",
                     "легкии\u0306 путь", "путе\u0308м строгим"):
            assert talk.names_path(text), text

    def test_ordinary_speech(self):
        for text in ("проверим строго", "обычный файл", "короткий ответ", "путь к файлу", "",
                     "Файл обычный. Путь к нему прежний", "daylight", "строгий выбранный путь",
                     "normally", "ответственный путь", "необычный путь", "лёгкий путник", None, 5):
            assert not talk.names_path(text), text

    def test_order_never_raises(self):
        for value in (None, 1, "x", [], {}, [[]], order(path=[]), order(path={}), order(task=None)):
            for offered in ([], None, 3, [[]], [{}], ["strict", None]):
                assert talk.order_problem(value, offered) is not None
        assert talk.order_problem(order(), []) is None

    def test_strictness(self):
        bad = lambda path, offered, **more: talk.order_problem(order(path, **more), offered) is not None
        assert bad("light", ["strict"])
        assert bad("normal", ["strict"])
        assert bad("light", ["normal"])
        assert bad("light", ["strict", "light"]), "compared with the last, not the strongest"
        assert bad("light", ["strict", "answer"])
        assert bad("light", ["strict"], lowered="  ")
        assert not bad("light", ["strict"], lowered="так хочет")
        assert not bad("strict", ["light", "normal"])
        assert bad("answer", ["strict"])
        assert not bad("light", ["answer"])

    def test_import_is_silent(self):
        with tempfile.TemporaryDirectory() as empty:
            done = subprocess.run([sys.executable, "-B", "-c",
                                   "import sys; sys.path.insert(0, sys.argv[1]); import talk", os.path.dirname(HERE)],
                                  cwd=empty, capture_output=True)
            assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
            assert os.listdir(empty) == []


class Conversation(Base):
    def test_whole_way(self):
        r = self.talk([ask("Для кого?"), offer("strict", say="Сделаю и проверю строго")],
                      ["Нужен отчёт", "Для бухгалтера", " Да! "])
        assert r.code == 0, r.out
        assert r.out.index("Для кого?") < r.out.index("Сделаю и проверю строго") < r.out.index(PROMPT)
        assert r.out.count(PROMPT) == 1, "an ask must not invite a yes"
        assert r.calls[0] == [{"who": "owner", "text": "Нужен отчёт"}]
        assert r.calls[1] == r.calls[0] + [{"who": "agent", "text": "Для кого?"},
                                           {"who": "owner", "text": "Для бухгалтера"}]
        saved = self.record()
        assert set(saved) == {"order", "say", "turns", "offered", "approved"}
        assert saved["order"] == order("strict") and saved["offered"] == ["strict"]
        assert saved["turns"] == r.calls[1] + [{"who": "agent", "text": "Сделаю и проверю строго"},
                                               {"who": "owner", "text": " Да! "}]
        canonical = json.dumps({"order": saved["order"], "say": saved["say"]}, sort_keys=True,
                               separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        assert saved["approved"]["digest"] == hashlib.sha256(canonical).hexdigest()
        assert saved["approved"]["words"] == " Да! " and saved["approved"]["at"] > 1e9
        assert os.listdir(self.out) == ["order.json"]
        assert self.check() == (0, order("strict"))

    def test_only_a_plain_yes_to_an_offer(self):
        r = self.talk([offer(), offer("strict", say="Теперь тщательнее"), ask("Точно?"), ask("Да")],
                      ["Отчёт", "да, но тщательнее", "да да", "да"])
        assert r.code == 4 and len(r.calls) == 4
        assert r.calls[1][-1] == {"who": "owner", "text": "да, но тщательнее"}
        self.nothing_written()

    def test_yes_belongs_to_the_last_offer(self):
        r = self.talk([offer(say="Первое"), offer("strict", say="Второе")], ["Отчёт", "нет", "да"])
        saved = self.record()
        assert r.code == 0 and saved["say"] == "Второе" and saved["order"]["path"] == "strict"
        assert saved["offered"] == ["normal", "strict"]

    def test_input_ends(self):
        for lines in ([], ["Отчёт"], ["Отчёт", "Для меня"], ["Отчёт", "Для меня", "нет"]):
            r = self.talk([ask("Для кого?"), offer(), ask("Почему?")], lines)
            assert r.code == 4, lines
            self.nothing_written()

    def test_existing_file(self):
        for make in (lambda: self.store("old"), lambda: os.symlink("nowhere", self.file)):
            make()
            r = self.talk([offer()], ["Отчёт", "да"])
            assert r.code == 2 and r.calls == [] and r.out.strip()
            if os.path.exists(self.file):
                assert self.record() == "old"
            else:
                assert os.readlink(self.file) == "nowhere"
            os.remove(self.file)

    def test_file_appears_during_the_talk(self):
        r = self.talk([dict(offer(), create=self.file)], ["Отчёт", "да"])
        assert r.code == 2 and r.out.count("\n") >= 3
        with open(self.file) as f:
            assert f.read() == "чужое"
        assert os.listdir(self.out) == ["order.json"]

    def test_no_directory(self):
        self.file = os.path.join(self.out, "none", "order.json")
        r = self.talk([offer()], ["Отчёт", "да"])
        assert r.code == 2 and r.calls == []

    def start(self):
        with open(os.path.join(self.home, "script"), "w", encoding="utf-8") as f:
            json.dump([offer()], f)
        command = shlex.join([sys.executable, os.path.join(self.home, "agent.py"), self.home])
        p = subprocess.Popen([sys.executable, TALK, "talk", self.file], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=dict(os.environ, TALK_AGENT=command))
        p.stdout.readline()
        return p

    def test_interrupted(self):
        p = self.start()
        p.send_signal(signal.SIGINT)
        out, err = p.communicate(timeout=60)
        assert (p.returncode, err) == (4, b""), err
        self.nothing_written()

    def finish_without_reader(self, p, data):
        p.stdout.close()
        p.stdin.write(data.encode())
        p.stdin.close()
        err = p.stderr.read()
        p.stderr.close()
        assert err == b"", err
        return p.wait(timeout=60)

    def test_offer_nobody_could_read_is_not_approved(self):
        assert self.finish_without_reader(self.start(), "Отчёт\nда\n") == 4
        self.nothing_written()

    def test_reader_gone_after_the_offer(self):
        p = self.start()
        p.stdin.write("Отчёт\n".encode())
        p.stdin.flush()
        p.stdout.readline(), p.stdout.readline()
        assert self.finish_without_reader(p, "да\n") == 0
        assert self.check()[0] == 0

    def test_foreign_locale_and_broken_input(self):
        r = self.talk([ask("Для кого?"), offer()], "Отчёт\nя ".encode() + b"\xff\r\n" + "да\r\n".encode(),
                      env={"LC_ALL": "C", "PYTHONIOENCODING": "ascii", "PYTHONUTF8": "0"})
        assert r.code == 0 and "Для кого?" in r.out
        assert self.record()["approved"]["words"] == "да"


class BadAnswers(Base):
    def test_each_kind(self):
        def answer(value):
            return raw(json.dumps(value))
        kinds = {
            "exit code": dict(ask("ТАЙНА"), code=1, err="ТАЙНА"),
            "not JSON": raw("ТАЙНА"),
            "nothing": raw(""),
            "two objects": raw('{"ask": "ТАЙНА"}\n{"ask": "ТАЙНА"}'),
            "not UTF-8": raw('{"ask": "ТАЙНА \udcff"}'),
            "deep": raw("[" * 100000),
            "list": answer(["ТАЙНА"]),
            "both": answer({"ask": "ТАЙНА", "say": "ТАЙНА", "order": order()}),
            "say alone": answer({"say": "ТАЙНА"}),
            "extra key": answer({"ask": "ТАЙНА", "approved": "да"}),
            "ask is not text": answer({"ask": ["ТАЙНА"]}),
            "blank ask": answer({"ask": " \n"}),
            "blank say": offer(say=" "),
            "lone surrogate": answer({"ask": "ТАЙНА \ud800"}),
            "surrogate in a field": offer(say="ТАЙНА", task="\ud800"),
            "surrogate in a name": offer(say="ТАЙНА", **{"\ud800": "x"}),
            "order is not an object": answer({"say": "ТАЙНА", "order": "ТАЙНА"}),
            "unknown field": offer(say="ТАЙНА", approved="да"),
            "wrong path": offer("Strict", say="ТАЙНА"),
            "order in Russian": offer(task="ТАЙНА: сделать отчёт"),
            "path in ask": ask("ТАЙНА: строгий путь?"),
            "path in say": offer(say="ТАЙНА light"),
            "lowered is not text": offer(say="ТАЙНА", lowered=5),
        }
        for field in order():
            kinds["no " + field] = answer({"say": "ТАЙНА", "order": without(field)})
            kinds["blank " + field] = offer(say="ТАЙНА", **{field: " "}) if field != "path" \
                else offer(" ", say="ТАЙНА")
        for name, bad in kinds.items():
            r = self.talk([bad, offer()], ["Отчёт", "да"])
            assert r.code == 0, (name, r.out)
            assert "ТАЙНА" not in r.out, name
            assert len(r.calls) == 2 and len(r.calls[1]) == 2, name
            assert r.calls[1][1]["who"] == "program" and r.calls[1][1]["text"].strip(), name
            assert r.calls[1][1]["text"] not in r.out, name
            if name.startswith(("no ", "blank ")):
                assert name.split()[1] in r.calls[1][1]["text"], name
            assert self.record()["offered"] == ["normal"], name
            assert self.check()[0] == 0, name
            os.remove(self.file)

    def test_three_in_a_row(self):
        r = self.talk([raw("x")] * 3 + [offer()], ["Отчёт", "да"])
        assert r.code == 3 and len(r.calls) == 3 and r.out.strip()
        self.nothing_written()

    def test_count_starts_again(self):
        x = raw("x")
        r = self.talk([x, x, ask("Для кого?"), x, x, offer(), x, x, offer()],
                      ["Отчёт", "Для меня", "нет", "да"])
        assert r.code == 0 and len(r.calls) == 9

    def test_agent_cannot_start(self):
        for command in ("", "   ", "/nowhere/agent", "'unclosed"):
            assert self.talk([], ["Отчёт", "да"], agent=command).code == 3, command
            self.nothing_written()

    def test_lowering(self):
        r = self.talk([offer("strict"), offer("light", say="ТАЙНА"),
                       offer("light", say="Проще", lowered="in a hurry"),
                       offer("light", say="ТАЙНА"), offer("light", say="Ещё проще", lowered="in a hurry")],
                      ["Отчёт", "проще", "ещё проще", "да"])
        assert r.code == 0 and "ТАЙНА" not in r.out
        for call in (2, 4):
            reason = r.calls[call][-1]
            assert reason["who"] == "program" and "strict" in reason["text"] and "lowered" in reason["text"]
        assert self.record()["offered"] == ["strict", "light", "light"]
        assert self.check() == (0, order("light", lowered="in a hurry"))


class Check(Base):
    def setUp(self):
        super().setUp()
        assert self.talk([offer("strict"), offer("light", lowered="in a hurry")],
                         ["Отчёт", "проще", "да"]).code == 0
        self.good = self.record()

    def altered(self, change):
        value = json.loads(json.dumps(self.good))
        change(value)
        self.store(value)
        return value

    def test_not_a_record(self):
        self.refused(self.out)
        self.refused(os.path.join(self.out, "none"))
        for data in (b"", b"\xff\xfe", b"[" * 200000, b'{"order":' * 200000, b"{", b"null", b"[]",
                     b"{}", b'"x"', b"1" * 5000, b"NaN"):
            with open(self.file, "wb") as f:
                f.write(data)
            self.refused()

    def test_wrong_values(self):
        for key in self.good:
            self.altered(lambda v: v.pop(key))
            self.refused()
            for wrong in (None, 1, "", "x", [], {}, [[]], [{}], [None], True):
                self.altered(lambda v: v.update({key: wrong}))
                self.refused()
        for part in ("order", "approved"):
            for key in self.good[part]:
                if key not in talk.RATING:  # an order from before it is still an order
                    self.altered(lambda v: v[part].pop(key))
                    self.refused()
                for wrong in (None, "", " ", [], {}, ["light"], "\ud800", True):
                    self.altered(lambda v: v[part].update({key: wrong}))
                    self.refused()

    def test_altered_text(self):
        for key in self.good["order"]:
            self.altered(lambda v: v["order"].update({key: "strict" if key == "path" else "другое"}))
            self.refused()
        self.altered(lambda v: v.update(say="другое"))
        self.refused()
        self.altered(lambda v: v["order"].update(extra="x"))
        self.refused()

    def test_time(self):
        for at in (float("nan"), float("inf"), "1", -1):
            self.altered(lambda v: v["approved"].update(at=at))
            self.refused()

    def test_words(self):
        for words in ("да, но", "yes", "да!!"):
            self.altered(lambda v: v["approved"].update(words=words))
            self.refused()

    def test_offered(self):
        for offered in (["strict"], ["light", "strict"], ["strict", "x", "light"]):
            self.altered(lambda v: v.update(offered=offered))
            self.refused()

    def test_lowered_is_needed_even_with_a_right_digest(self):
        def change(v):
            del v["order"]["lowered"]
            v["approved"]["digest"] = talk.digest(v["order"], v["say"])
        self.altered(change)
        self.refused()

    def test_one_line_whatever_the_text(self):
        def change(v):
            v["order"]["task"] = "раз\nдва\u2028три\x85"
            v["approved"]["digest"] = talk.digest(v["order"], v["say"])
        value = self.altered(change)
        assert self.check() == (0, value["order"])


class Words(Base):
    def test_owner_sees_no_latin(self):
        seen = [self.talk([raw("x")] * 3, ["Отчёт"]).out,
                self.talk([offer()], ["Отчёт"]).out,
                self.talk([offer()], ["Отчёт", "да"]).out,
                self.talk([offer()], ["Отчёт", "да"]).out]
        self.file = os.path.join(self.out, "none", "x")
        seen.append(self.talk([offer()], []).out)
        for arguments in ([], ["talk"], ["other", "x"]):
            done = subprocess.run([sys.executable, TALK] + arguments, capture_output=True)
            assert done.returncode == 2 and done.stderr == b""
            seen.append(done.stdout.decode())
        for text in seen:
            assert text.strip() and not re.search("[A-Za-z]", text), text


if __name__ == "__main__":
    unittest.main()
