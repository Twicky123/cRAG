from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from server import Chat, Memory, RequestError


class MemoryTests(unittest.TestCase):
    def test_rollup_keeps_original_turns_and_browser_ownership(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "memory.db"
            memory = Memory(path)
            first = memory.create("browser-a")
            second = memory.create("browser-a")
            chat = Chat(SimpleNamespace(), memory)
            summaries = []
            prompts = []

            def instruction(task, data, tokens):
                if "older_turns" in data:
                    summaries.append(data)
                    return "The user allocated $450 per month."
                return "Standalone query"

            chat.instruction = instruction
            chat.search_plan = lambda summary, recent, question: question
            chat.retrieve = lambda query, mode: []
            chat.ollama = lambda messages, tokens: prompts.append(messages) or "Example answer"
            for index in range(8):
                chat.send("browser-a", first, f"Question {index}", "hybrid-hnsw")
            self.assertEqual(len(summaries), 1)
            self.assertEqual([t["user"] for t in summaries[0]["older_turns"]],
                             ["Question 0", "Question 1", "Question 2"])
            self.assertIn("Question 6", [m["content"] for m in prompts[-1]])
            self.assertIn("$450", prompts[-1][1]["content"])
            self.assertEqual(prompts[-1][-1]["content"], "Question 7")
            self.assertNotIn("$450", prompts[-1][0]["content"])
            self.assertEqual(len(Memory(path).read("browser-a", first)["turns"]), 8)
            self.assertEqual(memory.read("browser-a", second)["turns"], [])
            self.assertEqual(memory.list("browser-b"), [])
            with self.assertRaises(RequestError) as error:
                memory.read("browser-b", first)
            self.assertEqual(error.exception.status, 404)

    def test_memory_only_plan_retrieves_without_losing_memory(self):
        with TemporaryDirectory() as directory:
            memory = Memory(Path(directory) / "memory.db")
            cid = memory.create("browser-a")
            session, _, _ = memory.read("browser-a", cid, for_model=True)
            memory.save(session, "Remember $450", "I will remember.", {}, "", 0)
            chat = Chat(SimpleNamespace(), memory)
            chat.ollama = lambda messages, tokens, schema=None: (
                '{"needs_fiqa": false, "query": ""}' if schema else "$450"
            )
            searches = []
            chat.retrieve = lambda query, mode: searches.append(query) or []
            turn = chat.send("browser-a", cid, "How much did I say?", "hybrid-hnsw")
            self.assertEqual(turn["query"], "How much did I say?")
            self.assertEqual(len(searches), 1)
            self.assertEqual(turn["sources"], [])
            self.assertEqual(turn["answer"], "$450")

    def test_new_conversation_can_answer_a_greeting_without_fiqa(self):
        with TemporaryDirectory() as directory:
            memory = Memory(Path(directory) / "memory.db")
            cid = memory.create("browser-a")
            chat = Chat(SimpleNamespace(), memory)
            requests = []

            def respond(messages, tokens, schema=None):
                requests.append(messages)
                return '{"needs_fiqa": false, "query": ""}' if schema else "你好！"

            def unexpected_retrieval(*args):
                self.fail("A greeting in a new conversation should not search FiQA")

            chat.ollama = respond
            chat.retrieve = unexpected_retrieval
            turn = chat.send("browser-a", cid, "你好", "hybrid-hnsw")
            self.assertEqual(turn["answer"], "你好！")
            self.assertEqual(turn["sources"], [])
            self.assertEqual(len(requests), 1)
            self.assertIn("繁體中文", requests[-1][0]["content"])
            self.assertEqual(requests[-1][-1], {"role": "user", "content": "你好"})

    def test_followup_keeps_financial_topic_after_memory_detour(self):
        with TemporaryDirectory() as directory:
            memory = Memory(Path(directory) / "memory.db")
            chat = Chat(SimpleNamespace(), memory)
            chat.ollama = lambda *args: '{"needs_fiqa": false, "query": ""}'
            recent = [
                {"question": "What is an emergency fund?", "answer": "A cash reserve.",
                 "details": '{"query":"What is an emergency fund?","sources":[{"label":"S1"}]}'},
                {"question": "How much did I say?", "answer": "$437",
                 "details": '{"query":null,"sources":[]}'},
            ]
            self.assertIn("emergency fund", chat.search_plan("", recent, "What expenses can it cover?"))
            self.assertEqual(chat.search_plan("", recent, "What did I say it costs in fees?"), "What did I say it costs in fees?")


if __name__ == "__main__":
    unittest.main()
