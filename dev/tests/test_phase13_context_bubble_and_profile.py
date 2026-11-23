"""
test_phase13_context_bubble_and_profile.py | Verifies Modern Agent Context Bubble setup, Core Necessity Instructions allotment, and built-in temper-disabled Format 105 AI_Profile_v2 profile | 10108 | 2026-11-23 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 4f8c1d2e-9a7b-4e3f-8c1a-2b5d6e7f8a90
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent_core.engines.lib_bejson_modern_agent_ai_core_transport import AICoreProviderTransport
from agent_core.provider.lib_bejson_modern_agent_context_bubble import (
    CORE_NECESSITY_ALLOTMENT_NAME,
    MODERN_AGENT_PROFILE_FILENAME,
    MODERN_AGENT_PROFILE_NAME,
    build_builtin_modern_agent_profile_document,
    compile_modern_agent_profile,
    ensure_builtin_modern_agent_profile,
    setup_modern_agent_context_bubble,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import CredentialResolverInterface


class _DummyCredentialResolver(CredentialResolverInterface):
    def resolve(self) -> tuple[str, str]:
        return ("x-goog-api-key", "test-dummy-key")


class Phase13ContextBubbleAndProfileTests(unittest.TestCase):
    def test_builtin_profile_is_valid_105_with_temper_disabled(self) -> None:
        profile_doc = build_builtin_modern_agent_profile_document()
        self.assertEqual(profile_doc["Format"], "BEJSON")
        self.assertEqual(profile_doc["Format_Version"], "105")
        self.assertEqual(profile_doc["Records_Type"], ["AI_Profile_v2"])

        import lib_bejson_AI_Core_profiles as profiles_module

        self.assertTrue(profiles_module.ai_profiles_validate(profile_doc))
        row = profiles_module.ai_profiles_row(profile_doc)
        self.assertEqual(row["Name"], MODERN_AGENT_PROFILE_NAME)
        self.assertEqual(row["Job"], "Systems_Engineer")
        self.assertIsNone(row["Starting_Temper"])
        self.assertIsNone(row["Stability"])
        self.assertIsNone(row["Irritations"])
        self.assertIsNone(row["Pleasures"])
        self.assertFalse(row["Emotional_Expression_Enabled"])
        self.assertEqual(row["Emotional_Expression_Intensity"], 0.0)

    def test_compiled_profile_omits_temper_and_affective_blocks(self) -> None:
        compiled = compile_modern_agent_profile(build_builtin_modern_agent_profile_document())
        self.assertIn("Assigned Job: Systems_Engineer", compiled)
        self.assertIn("Name: Modern_Agent (Autonomous_System_Executor)", compiled)
        self.assertNotIn("AFFECTIVE", compiled.upper())
        self.assertNotIn("TEMPER:", compiled.upper())
        self.assertNotIn("IRRITATIONS", compiled.upper())

    def test_context_bubble_setup_registers_core_necessities_and_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            root_path = Path(temp_root)
            context_dir = root_path / "context"
            config_dir = root_path / "config"
            profiles_dir = root_path / "profiles"

            paths = setup_modern_agent_context_bubble(
                context_dir=context_dir,
                config_dir=config_dir,
                profiles_dir=profiles_dir,
                rebuild_interval=5,
            )
            self.assertTrue(paths["config"].is_file())
            self.assertTrue(paths["policy"].is_file())
            self.assertTrue(paths["core_necessities"].is_file())
            self.assertTrue(paths["profile"].is_file())
            self.assertEqual(paths["profile"].name, MODERN_AGENT_PROFILE_FILENAME)

            import lib_bejson_AI_Core_context_bubble as bubble_module

            registered = bubble_module.ai_bubble_registered_names()
            self.assertIn(CORE_NECESSITY_ALLOTMENT_NAME, registered)
            self.assertIn("profile", registered)
            self.assertLessEqual(len(registered), bubble_module.BUBBLE_MAX_ALLOTMENTS)

            prepared = bubble_module.ai_bubble_prepare(
                context_dir=context_dir,
                config_dir=config_dir,
                user_msg="Inspect workspace state.",
            )
            bubble_text = prepared["text"]
            self.assertIn("[CONTEXT BUBBLE]", bubble_text)
            self.assertIn("Core Necessity Instructions", bubble_text)
            self.assertIn("Workspace Confinement", bubble_text)
            self.assertIn("Modern_Agent (Autonomous_System_Executor)", bubble_text)
            self.assertNotIn("AFFECTIVE", bubble_text.upper())
            self.assertNotIn("TEMPER:", bubble_text.upper())

    def test_ai_core_transport_wires_context_bubble_preprocessor(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            root_path = Path(temp_root)
            context_dir = root_path / "context"
            config_dir = root_path / "config"
            profiles_dir = root_path / "profiles"

            transport = AICoreProviderTransport(
                credential_resolver=_DummyCredentialResolver(),
                ai_core_config_path=root_path / "ai_core_config.105a.bejson",
                context_bubble_enabled=True,
                context_bubble_context_dir=context_dir,
                context_bubble_config_dir=config_dir,
                context_bubble_profiles_dir=profiles_dir,
            )
            self.assertTrue(transport.dispatcher.preprocessor.bubble_enabled)
            self.assertEqual(transport.dispatcher.preprocessor.bubble_context_dir, context_dir)
            self.assertEqual(transport.dispatcher.preprocessor.bubble_config_dir, config_dir)

            processed = transport.dispatcher.preprocessor.process(
                {"messages": [{"role": "user", "content": "Hello"}]}
            )
            system_text = processed.get("system_instruction", "")
            self.assertIn("[CONTEXT BUBBLE]", system_text)
            self.assertIn("Core Necessity Instructions", system_text)
            self.assertIn("Modern_Agent (Autonomous_System_Executor)", system_text)
            self.assertNotIn("AFFECTIVE", system_text.upper())

    def test_ensure_builtin_profile_persists_valid_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            profiles_dir = Path(temp_root) / "profiles"
            saved_path = ensure_builtin_modern_agent_profile(profiles_dir)
            self.assertTrue(saved_path.is_file())
            import lib_bejson_AI_Core_profiles as profiles_module

            loaded = profiles_module.ai_profiles_load(saved_path)
            self.assertTrue(profiles_module.ai_profiles_validate(loaded))


if __name__ == "__main__":
    unittest.main()
