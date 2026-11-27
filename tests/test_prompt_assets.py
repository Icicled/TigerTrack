"""Offline tests for trusted prompt assets; no API or optional SDK required."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src import prompt_loader
from src.response_examples import EXAMPLES, GENERAL_EXAMPLE, STYLE_INSTRUCTION, build_style_instruction
from src.response_constraints import OPERATING_CONSTRAINTS


class PromptAssetsTests(unittest.TestCase):
    def test_all_text_assets_nonempty(self):
        for name in ("baseline_system.txt", "enhanced/request_parser.txt",
                     "enhanced/conversation_context.txt", "enhanced/operating_constraints.txt",
                     "enhanced/response_generation.txt", "enhanced/personality.txt",
                     "enhanced/general_example.txt"):
            with self.subTest(name=name):
                self.assertTrue(prompt_loader.load_prompt(name))

    def test_missing_and_blank_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(prompt_loader, "PROMPT_ROOT", Path(folder)):
            with self.assertRaises(FileNotFoundError):
                prompt_loader.load_prompt("missing.txt")
            (Path(folder) / "empty.txt").write_text("  ", encoding="utf-8")
            with self.assertRaises(ValueError):
                prompt_loader.load_prompt("empty.txt")

    def test_invalid_examples_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(prompt_loader, "PROMPT_ROOT", Path(folder)):
            path = Path(folder) / "examples.json"
            for value in ("{", "[]", "{}", '{"a": 1}', '{"a": " "}'):
                path.write_text(value, encoding="utf-8")
                with self.subTest(value=value), self.assertRaises(ValueError):
                    prompt_loader.load_examples("examples.json")

    def test_missing_required_example_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(prompt_loader, "PROMPT_ROOT", Path(folder)):
            (Path(folder) / "examples.json").write_text('{"one": "example"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "two"):
                prompt_loader.load_examples("examples.json", required_keys={"one", "two"})

    def test_dynamic_selection_unchanged(self):
        route = {"intent": "PREREQUISITE_ELIGIBILITY"}
        result = {"status": "RAG_EVIDENCE_RETRIEVED"}
        expected = STYLE_INSTRUCTION + "\n\nFICTIONAL STYLE EXAMPLES\n\n" + EXAMPLES["rag_general"] + "\n\n" + EXAMPLES["rag_prereq"]
        self.assertEqual(build_style_instruction(route, result), expected)
        self.assertNotIn(EXAMPLES["rag_degree"], expected)
        self.assertEqual(OPERATING_CONSTRAINTS, prompt_loader.load_prompt("enhanced/operating_constraints.txt"))
