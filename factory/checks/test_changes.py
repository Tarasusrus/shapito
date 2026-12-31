"""The way round the strictness rule, early input, a hanging agent, control characters, --after."""
import json
import os
import pty
import re
import select
import shlex
import subprocess
import sys
import time
import tty
import unittest

import test_talk as base
from test_talk import PROMPT, TALK, ask, offer, order, talk

HANG = "import time; time.sleep(30)"
CHILD = "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])"


class Base(base.Base):
    def prepare(self, script):
        with open(os.path.join(self.home, "script"), "w", encoding="utf-8") as f:
            json.dump(script, f)
        log = os.path.join(self.home, "log")
        if os.path.exists(log):
            os.remove(log)
        return dict(os.environ, TALK_AGENT=shlex.join(
            [sys.executable, os.path.join(self.home, "agent.py"), self.home]))

    def calls(self):
        log = os.path.join(self.home, "log")
        if not os.path.exists(log):
            return []
        with open(log, encoding="utf-8") as f:
            return [json.loads(x)["turns"] for x in f]

    def agent(self, code):
        """A command that logs a call, then runs code."""
        path = os.path.join(self.home, "other.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write("open(%r, 'a').write('x')\n" % os.path.join(self.home, "count") + code)
        return shlex.join([sys.executable, path])


class Rating(Base):
    def test_a_new_order_needs_it_an_old_one_does_not(self):
        bare = {k: v for k, v in order().items() if k not in talk.RATING}
        assert talk.order_problem(bare, []) is None
        for field, values in talk.RATING.items():
            for value in values:
                assert talk.order_problem({**bare, field: value}, []) is None
            for value in ("", "huge", None, []):
                assert talk.order_problem({**bare, field: value}, []) == ("rating", field), value
        by = {"model": "m", "prompts": {"understand.md": "P@4"}}
        say = "Сделаю отчёт и проверю"
        r = self.talk([base.raw(json.dumps({"say": say, "order": bare, "by": by})),
                       base.raw(json.dumps({"say": say, "order": {**bare, "kind": "fix", "size": "large", "undo": "hard"}, "by": by}))],
                      ["Отчёт", "да"])
        assert r.code == 0 and '"kind", exactly one of: fix, feature' in r.calls[1][-1]["text"], r.calls
        with open(self.file, encoding="utf-8") as f:
            record = json.load(f)
        assert (record["order"]["size"], record["by"]) == ("large", by)
        assert "large" not in r.out and "hard" not in r.out, "it is not for the owner to read"


class Strictness(Base):
    def test_rule(self):
        bad = lambda path, offered, **more: talk.order_problem(order(path, **more), offered)
        for top in ("strict", "normal"):
            for offered in ([top], [top, "light"], [top, "answer"]):
                assert bad("answer", offered) == ("weaker", "lowered"), offered
                assert bad("answer", offered, lowered=" \n") == ("weaker", "lowered"), offered
                assert bad("answer", offered, lowered="так хочет") is None, offered
        assert bad("answer", ["light"]) is None
        for path in talk.PATHS:
            assert bad(path, ["answer"]) is None, path
        assert bad("spec", ["strict"]) is None and bad("strict", ["spec"]) is None and bad("light", ["strict", "spec"]), "requirements first are not a weaker check"
        for stakes in ("", "answer", "высокая", None, []):
            assert talk.order_problem({**order("spec"), "stakes": stakes}, []) == ("stakes", "stakes"), stakes
        assert bad("spec", ["strict"], stakes="light") == ("weaker", "lowered"), "nor is a lighter check later hidden by requirements"
        assert bad("spec", ["strict"], stakes="strict") is None and bad("spec", ["strict"], stakes="light", lowered="так хочет") is None
        assert bad("light", ["strict", "answer"]), "answer must not wash the strict offer away"

    def test_talk_and_check(self):
        r = self.talk([offer("normal"), offer("answer", say="ТАЙНА"),
                       offer("answer", say="Просто отвечу", lowered="in a hurry")],
                      ["Отчёт", "проще", "да"])
        assert r.code == 0 and "ТАЙНА" not in r.out and "lowered" in r.calls[2][-1]["text"]
        assert self.check()[0] == 0
        value = self.record()
        for change in (lambda o: o.pop("lowered"), lambda o: o.update(lowered=" ")):
            changed = json.loads(json.dumps(value))
            change(changed["order"])
            changed["approved"]["digest"] = talk.digest(changed["order"], changed["say"])
            self.store(changed)
            self.refused()

    def test_requirements_say_how_strictly_they_will_be_built(self):
        r = self.talk([offer("spec", say="ТАЙНА"), offer("spec", stakes="strict"), offer("normal", say="ТАЙНА"),
                       offer("spec", stakes="normal", lowered="in a hurry")], ["Магазин", "проще", "да"])
        assert r.code == 0 and "ТАЙНА" not in r.out, r.out
        assert '"stakes"' in r.calls[1][-1]["text"] and "lowered" in r.calls[3][-1]["text"]
        assert self.record()["offered"] == ["strict", "spec", "normal", "spec"] and self.check()[0] == 0
        value = self.record()  # an order from before the field
        value["order"].pop("stakes")
        value["approved"]["digest"] = talk.digest(value["order"], value["say"])
        self.store(value)
        assert self.check()[0] == 0


class Terminal(Base):
    def begin(self, script, raw_mode=False):
        self.master, slave = pty.openpty()
        self.addCleanup(lambda: self.master is None or os.close(self.master))
        if raw_mode:
            tty.setraw(slave)
        self.p = subprocess.Popen([sys.executable, TALK, "talk", self.file], stdin=slave,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  env=self.prepare(script))
        os.close(slave)
        self.addCleanup(self.stop, self.p)
        self.wait_for("Что нужно сделать?\n")

    def stop(self, p):
        p.kill()
        p.wait()
        p.stdout.close()
        p.stderr.close()

    def wait_for(self, text):
        seen, until = b"", time.monotonic() + 30
        while text.encode() not in seen:
            assert select.select([self.p.stdout], [], [], until - time.monotonic())[0], seen.decode()
            data = os.read(self.p.stdout.fileno(), 65536)
            assert data, seen.decode()
            seen += data

    def write(self, text):
        """Write all, reading the echo so that the terminal does not stop."""
        data = text.encode()
        while data:
            readable, writable, _ = select.select([self.master], [self.master], [], 30)
            assert readable or writable
            if readable:
                os.read(self.master, 65536)
            if writable:
                data = data[os.write(self.master, data[:256]):]

    def end(self):
        code = self.p.wait(timeout=30)
        assert self.p.stderr.read() == b""
        return code

    def early(self, text, raw_mode=False):
        self.begin([offer(say="Первое"), offer(say="Второе")], raw_mode)
        self.write(text)
        self.wait_for(PROMPT)
        time.sleep(0.5)
        assert self.p.poll() is None, "approved by a yes from before the offer"
        assert len(self.calls()) == 1, "early input was taken as an answer"
        self.write("иначе\n")
        self.wait_for(PROMPT)
        assert self.calls()[1][-1]["text"] == "иначе" and len(self.calls()[1]) == 3
        self.write("да\n")
        assert self.end() == 0
        assert self.record()["say"] == "Второе"

    def test_waiting_in_the_terminal(self):
        self.early("Отчёт\nда\n")

    def test_waiting_in_the_program(self):
        self.early("Отчёт\nда\n", raw_mode=True)

    def test_unfinished_line(self):
        self.early("Отчёт\nда")

    def test_long_paste(self):
        self.early("Отчёт\n" + "да\n" * 6000)

    def test_early_line_still_answers_a_question(self):
        self.begin([ask("Для кого?"), offer()])
        self.write("Отчёт\nДля меня\n")
        self.wait_for(PROMPT)
        assert self.calls()[1][-1] == {"who": "owner", "text": "Для меня"}

    def test_closed_terminal(self):
        for raw_mode in (False, True):
            self.begin([offer()], raw_mode)
            self.write("Отчёт\nда\n")
            os.close(self.master)
            self.master = None
            assert self.end() == 4
            self.nothing_written()

    def test_closed_terminal_is_also_the_output(self):
        master, slave = pty.openpty()
        p = subprocess.Popen([sys.executable, TALK, "talk", self.file], stdin=slave, stdout=slave,
                             stderr=subprocess.PIPE, env=self.prepare([offer()]))
        os.close(slave)
        os.read(master, 100)
        os.close(master)
        err = p.communicate(timeout=30)[1]
        assert (p.returncode, err) == (4, b""), err
        self.nothing_written()


class Hanging(Base):
    def test_hangs(self):
        for code in (HANG, CHILD + "\n" + HANG):
            started = time.monotonic()
            r = self.talk([], ["Отчёт", "да"], agent=self.agent(code), env={"TALK_TIMEOUT": "1"})
            assert r.code == 3 and 3 <= time.monotonic() - started < 10, code
            count = os.path.join(self.home, "count")
            assert os.path.getsize(count) == 3
            os.remove(count)
            self.nothing_written()

    def test_child_holds_the_output(self):
        started = time.monotonic()
        r = self.talk([], ["Отчёт", "да"],
                      agent=self.agent(CHILD + "\nprint(%r)" % offer()["out"]))
        assert r.code == 0 and time.monotonic() - started < 10

    def test_wrong_timeout_means_the_default(self):
        for value in ("abc", "", "0", "-1", "nan", "inf"):
            r = self.talk([offer()], ["Отчёт", "да"], env={"TALK_TIMEOUT": value})
            assert r.code == 0, value
            os.remove(self.file)


class Control(Base):
    def test_refused(self):
        for c in "\x1b\r\0\x07\x7f\x85\x9b\u061c\u200e\u200f\u202e\u2066\u2069":
            for field, bad in (("ask", ask("ТАЙНА" + c)), ("say", offer(say="ТАЙНА" + c))):
                r = self.talk([bad, offer()], ["Отчёт", "да"])
                assert r.code == 0 and "ТАЙНА" not in r.out, (field, c)
                assert '"%s"' % field in r.calls[1][-1]["text"], (field, c)
                os.remove(self.file)

    def test_allowed(self):
        text = "Раз\n\tдва 👩\u200d💻"
        r = self.talk([ask(text), offer(say=text)], ["Отчёт \x1b[A", "мне", "да"])
        assert r.code == 0 and r.out.count(text) == 2
        assert self.check()[0] == 0


class After(Base):
    QUESTION = "ТАЙНА: what about light?\n"

    def setUp(self):
        super().setUp()
        self.old = os.path.join(self.home, "old.json")
        self.question = os.path.join(self.home, "question")
        assert self.talk([offer("strict", say="Старое")], ["Отчёт", "да"]).code == 0
        os.rename(self.file, self.old)
        with open(self.old, "rb") as f:
            self.before = f.read()
        self.ask_with(self.QUESTION.encode())

    def ask_with(self, data):
        with open(self.question, "wb") as f:
            f.write(data)

    def after(self, script, lines, old=None, question=None):
        done = subprocess.run([sys.executable, TALK, "talk", self.file, "--after", old or self.old,
                               question or self.question], input="".join(x + "\n" for x in lines).encode(),
                              capture_output=True, timeout=30, env=self.prepare(script))
        assert done.stderr == b"", done.stderr
        return done.returncode, done.stdout.decode()

    def test_whole_way(self):
        code, out = self.after([ask("Чем считать?"), offer("light", say="НЕЛЬЗЯ"),
                                offer("strict", say="Новое")], ["Рублями", "да"])
        assert code == 0 and out.startswith("Чем считать?\n"), out
        assert "ТАЙНА" not in out and "НЕЛЬЗЯ" not in out
        old, calls = json.loads(self.before), self.calls()
        assert calls[0] == old["turns"] + [{"who": "factory", "text": self.QUESTION}]
        new = self.record()
        assert new["say"] == "Новое" and new["offered"] == ["strict", "strict"]
        assert self.check()[0] == 0
        with open(self.old, "rb") as f:
            assert f.read() == self.before
        first, self.file = self.file, os.path.join(self.out, "third.json")
        assert self.after([offer("strict")], ["да"], old=first)[0] == 0

    def test_old_yes_does_not_count(self):
        code, out = self.after([offer("strict")], [])
        assert code == 4 and PROMPT in out
        code, out = self.after([ask("Чем считать?"), offer("strict")], ["да"])
        assert code == 4 and len(self.calls()) == 2
        self.nothing_written()

    def refuses(self, **files):
        code, out = self.after([offer("strict")], ["да"], **files)
        assert code == 2 and self.calls() == [], out
        assert re.search("[а-я]", out) and not re.search("[A-Za-z{]", out), out
        self.nothing_written()

    def test_bad_old(self):
        self.refuses(old=os.path.join(self.home, "none"))
        value = json.loads(self.before)
        value["order"]["task"] = "другое"
        with open(self.old, "w", encoding="utf-8") as f:
            json.dump(value, f)
        self.refuses()

    def test_bad_question(self):
        pipe = os.path.join(self.home, "pipe")
        os.mkfifo(pipe)
        for path in (os.path.join(self.home, "none"), self.home, pipe):
            self.refuses(question=path)
        for data in (b"", b" \n\t", b"\xff\xfe"):
            self.ask_with(data)
            self.refuses()

    def test_new_exists(self):
        self.store("чужое")
        code, _ = self.after([offer("strict")], ["да"])
        assert code == 2 and self.calls() == [] and self.record() == "чужое"


if __name__ == "__main__":
    unittest.main()
