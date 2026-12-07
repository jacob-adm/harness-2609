"""What a long conversation keeps: the current task, nested context files, and room to answer."""
import pathlib
import tempfile
import unittest

from h2609.cli import build_agent
from h2609.compaction import Compaction
from h2609.models import ModelError, load_models
from h2609.provider import Response, ScriptedModel, text, tool_use

HOT = dict(input_tokens=90_000, output_tokens=0)   # over the threshold of a 100,000-token window


def read(n, path="a.txt", **usage):
    return Response([tool_use(f"c{n}", "read_file", path=path, offset=n)], "tool_use", **usage)


def said(words="done", **usage):
    return Response([text(words)], **usage)


class LongSessions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name).resolve()
        (self.dir / ".git").mkdir()
        (self.dir / "pkg").mkdir()
        (self.dir / "pkg" / "AGENTS.md").write_text("PKG RULE")
        for name in ("a.txt", "pkg/b.txt"):
            (self.dir / name).write_text("x\n")

    def agent(self, *script, tail=2):
        model = ScriptedModel(list(script))
        model.context_window = 100_000
        agent = build_agent(model, self.dir, sandbox=False)
        agent.compaction.keep_tail = tail
        return agent, model

    def test_req14_a_later_task_survives_every_compaction_word_for_word(self):
        agent, model = self.agent(said("first done"),
                                  read(1), read(2), read(3, **HOT), said("SUMMARY ONE"),
                                  read(4), read(5, **HOT), said("SUMMARY TWO"), said())
        agent.run("the first task")
        result = agent.run("the second task, in these words", keep=True)
        self.assertEqual((result.status, agent.compaction.count), ("answered", 2))
        users = [b["text"] for m in model.requests[-1]["messages"] if m["role"] == "user"
                 for b in m["content"] if b["type"] == "text"]
        self.assertEqual(users.count("the second task, in these words"), 1)
        self.assertEqual(users[0], "the first task")
        self.assertIn("SUMMARY TWO", users[1])

    def test_req14_a_finished_later_task_is_summarised_like_the_rest(self):
        agent, model = self.agent(said(), said(), read(1), read(2), read(3, **HOT), said("SUMMARY"), said())
        for task in ("one", "task two, finished", "task three, current"):
            agent.run(task, keep=True)
        last = str(model.requests[-1]["messages"])
        self.assertNotIn("task two, finished", last)
        self.assertIn("task three, current", last)

    def test_req10_a_nested_file_lost_to_compaction_is_surfaced_again(self):
        agent, model = self.agent(read(1, "pkg/b.txt"), read(2), read(3, **HOT), said("SUMMARY"),
                                  read(4, "pkg/b.txt"), read(5, "pkg/b.txt"), said())
        agent.run("task")
        self.assertEqual([str(r["messages"]).count("PKG RULE") for r in model.requests if "SUMMARY" in str(r["messages"])],
                         [0, 1, 1])

    def test_req10_a_nested_file_still_in_the_tail_is_not_repeated(self):
        agent, model = self.agent(read(1), read(2), read(3, "pkg/b.txt", **HOT), said("SUMMARY"),
                                  read(4, "pkg/b.txt"), said())
        agent.run("task")
        self.assertEqual(str(model.requests[-1]["messages"]).count("PKG RULE"), 1)

    def test_req16_an_answer_cut_off_by_the_window_is_not_a_final_answer(self):
        cut = Response([text("half an ans")], "model_context_window_exceeded", input_tokens=99_000, output_tokens=1_000)
        agent, _ = self.agent(read(1), read(2), cut, said("SUMMARY"), said("whole answer"))
        result = agent.run("task")
        self.assertEqual((result.status, result.text, agent.compaction.count), ("answered", "whole answer", 1))


class Buffer(unittest.TestCase):
    def threshold(self, window, **options):
        """The smallest conversation that is compacted."""
        done = []
        compaction = Compaction(**options)
        compaction.compact = lambda agent: done.append(agent.context_tokens)
        for tokens in range(0, window, 500):
            agent = type("Agent", (), {"context_tokens": tokens, "model": type("M", (), {"context_window": window})})
            compaction.before_turn(agent)
        return done[0]

    def test_req13_the_buffer_is_fixed_and_a_small_window_has_a_smaller_default(self):
        self.assertEqual([self.threshold(w) for w in (200_000, 100_000, 64_000)], [184_000, 84_000, 48_000])
        self.assertEqual(self.threshold(32_000), 24_000)                          # a quarter, stated in REQ-13
        self.assertEqual(self.threshold(32_000, buffer_tokens=12_000), 20_000)    # configured: used as it is

    def test_req13_the_buffer_is_read_from_the_model_data(self):
        model = ScriptedModel([])
        model.info = {"compaction_buffer": 12_000}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build_agent(model, pathlib.Path(tmp), sandbox=False).compaction.buffer_tokens, 12_000)
            own = pathlib.Path(tmp) / "models.json"
            own.write_text('{"models": {"m": {"provider": "openai-compatible", "base_url": "http://x", "context_window": 8000, '
                           '"max_tokens": 100, "compaction_buffer": 8000}}}')
            with self.assertRaisesRegex(ModelError, "compaction_buffer"):
                load_models(own)


if __name__ == "__main__":
    unittest.main()
