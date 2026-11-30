#!/usr/bin/env python3
# © 2026 TechnoLibre (http://www.technolibre.ca)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

"""Unit tests for translator pure helpers (no audio / network).

Run: python -m unittest discover -s tests -p test_translator.py
Or:  python tests/test_translator.py

translator.py is loaded by its path under its own module name: the deck
tests install a stub `translator` in sys.modules, and the suite runs in
one process.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TRANSLATOR = Path(__file__).resolve().parents[1] / "translator.py"


def _load():
    spec = importlib.util.spec_from_file_location(
        "deck_translator_under_test", TRANSLATOR
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


translator = _load()


class _SettingsFixture:
    """Patch translator._load_settings to read from a per-test JSON dict."""

    def __init__(self, data=None):
        self.data = data or {}

    def __enter__(self):
        self._patch = mock.patch.object(
            translator, "_load_settings", return_value=self.data,
        )
        self._patch.start()
        return self

    def __exit__(self, *_):
        self._patch.stop()


class TestLocale(unittest.TestCase):
    def test_locale_short_fr(self):
        with mock.patch.dict(os.environ, {"LANG": "fr_CA.UTF-8"}, clear=False):
            self.assertEqual(translator._locale_short(), "fr")

    def test_locale_short_en(self):
        with mock.patch.dict(os.environ, {"LANG": "en_US.UTF-8"}, clear=False):
            self.assertEqual(translator._locale_short(), "en")

    def test_locale_short_no_underscore(self):
        with mock.patch.dict(os.environ, {"LANG": "C"}, clear=False):
            self.assertEqual(translator._locale_short(), "c")

    def test_locale_short_empty_falls_back(self):
        env = {k: v for k, v in os.environ.items() if k not in ("LANG", "LC_ALL")}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(translator._locale_short(), "en")

    def test_default_translate_target_known_locales(self):
        for code, expected in (
            ("fr_CA.UTF-8", "French"),
            ("es_ES", "Spanish"),
            ("de_DE.UTF-8", "German"),
            ("it_IT", "Italian"),
            ("pt_BR", "Portuguese"),
            ("en_US", "English"),
        ):
            with mock.patch.dict(os.environ, {"LANG": code}, clear=False):
                self.assertEqual(
                    translator.default_translate_target(),
                    expected, msg=code,
                )

    def test_default_translate_target_unknown_falls_back(self):
        with mock.patch.dict(os.environ, {"LANG": "ja_JP.UTF-8"}, clear=False):
            self.assertEqual(
                translator.default_translate_target(), "English",
            )


class TestSettingsReaders(unittest.TestCase):
    def test_stt_language_default_is_auto(self):
        with _SettingsFixture({}):
            self.assertEqual(translator.stt_language(), "auto")

    def test_stt_language_lowercased(self):
        with _SettingsFixture({"translator_stt_language": " FR "}):
            self.assertEqual(translator.stt_language(), "fr")

    def test_stt_model_size_default_is_tiny(self):
        with _SettingsFixture({}):
            self.assertEqual(translator.stt_model_size(), "tiny")

    def test_stt_model_size_validates_against_whitelist(self):
        with _SettingsFixture({"translator_stt_model": "huge"}):
            self.assertEqual(translator.stt_model_size(), "tiny")
        with _SettingsFixture({"translator_stt_model": "BASE"}):
            self.assertEqual(translator.stt_model_size(), "base")

    def test_llm_model_preference_default_empty(self):
        with _SettingsFixture({}):
            self.assertEqual(translator.llm_model_preference(), "")

    def test_llm_model_preference_strips(self):
        with _SettingsFixture({"translator_llm_model": "  llama:7b  "}):
            self.assertEqual(
                translator.llm_model_preference(), "llama:7b",
            )

    def test_recording_timeout_seconds_default_zero(self):
        with _SettingsFixture({}):
            self.assertEqual(translator.recording_timeout_seconds(), 0)

    def test_recording_timeout_seconds_invalid_falls_back(self):
        with _SettingsFixture({"translator_recording_timeout": "abc"}):
            self.assertEqual(translator.recording_timeout_seconds(), 0)
        with _SettingsFixture({"translator_recording_timeout": -5}):
            self.assertEqual(translator.recording_timeout_seconds(), 0)
        with _SettingsFixture({"translator_recording_timeout": 60}):
            self.assertEqual(translator.recording_timeout_seconds(), 60)


class TestPromptOverrides(unittest.TestCase):
    def test_load_prompt_overrides_filters_non_strings(self):
        with _SettingsFixture({
            "translator_prompts": {
                "translate": "Custom",
                "chat": 42,  # filtered out
                "extra": ["list"],  # filtered out
            },
        }):
            out = translator._load_prompt_overrides()
            self.assertEqual(out, {"translate": "Custom"})

    def test_get_prompt_template_uses_override(self):
        with _SettingsFixture({
            "translator_prompts": {"translate": "Override {text}"},
        }):
            self.assertEqual(
                translator.get_prompt_template("translate", wm_class=""),
                "Override {text}",
            )

    def test_get_prompt_template_falls_back_to_default(self):
        with _SettingsFixture({}):
            with mock.patch.dict(
                os.environ, {"LANG": "fr_CA"}, clear=False,
            ):
                template = translator.get_prompt_template(
                    "translate", wm_class="",
                )
                self.assertIn("French", template)
                self.assertIn("{text}", template)

    def test_per_app_override_wins_over_global(self):
        with _SettingsFixture({
            "translator_prompts": {"translate": "Global {text}"},
            "translator_prompts_per_app": {
                "Code": {"translate": "Code-specific {text}"},
            },
        }):
            self.assertEqual(
                translator.get_prompt_template(
                    "translate", wm_class="Code",
                ),
                "Code-specific {text}",
            )

    def test_per_app_override_skipped_when_class_unknown(self):
        with _SettingsFixture({
            "translator_prompts": {"translate": "Global {text}"},
            "translator_prompts_per_app": {
                "Code": {"translate": "Code-specific {text}"},
            },
        }):
            self.assertEqual(
                translator.get_prompt_template(
                    "translate", wm_class="Firefox",
                ),
                "Global {text}",
            )

    def test_per_app_filters_non_string_values(self):
        with _SettingsFixture({
            "translator_prompts_per_app": {
                "Code": {
                    "translate": "Yes {text}",
                    "chat": 42,
                },
            },
        }):
            with mock.patch.dict(
                os.environ, {"LANG": "en_US"}, clear=False,
            ):
                # translate: per-app wins
                self.assertEqual(
                    translator.get_prompt_template(
                        "translate", wm_class="Code",
                    ),
                    "Yes {text}",
                )
                # chat: filtered, falls back to default
                tmpl = translator.get_prompt_template(
                    "chat", wm_class="Code",
                )
                self.assertEqual(tmpl, "{text}")


class TestLLMPostprocess(unittest.TestCase):
    def _fake_backend(self, response="LLM response"):
        backend = mock.Mock()
        backend.chat.return_value = response
        return backend

    def test_off_mode_returns_original(self):
        backend = self._fake_backend()
        out = translator.llm_postprocess(
            "hello", translator.LLM_MODE_OFF, backend,
        )
        self.assertEqual(out, "hello")
        backend.chat.assert_not_called()

    def test_translate_mode_substitutes_text(self):
        backend = self._fake_backend("Bonjour")
        with _SettingsFixture({}):
            out = translator.llm_postprocess(
                "Hello", translator.LLM_MODE_TRANSLATE, backend,
            )
        self.assertEqual(out, "Bonjour")
        backend.chat.assert_called_once()
        prompt = backend.chat.call_args[0][0]
        self.assertIn("Hello", prompt)

    def test_falls_back_to_text_on_empty_response(self):
        backend = self._fake_backend("")
        with _SettingsFixture({}):
            out = translator.llm_postprocess(
                "Hello", translator.LLM_MODE_TRANSLATE, backend,
            )
        self.assertEqual(out, "Hello")

    def test_no_backend_returns_original(self):
        out = translator.llm_postprocess(
            "Hello", translator.LLM_MODE_TRANSLATE, None,
        )
        self.assertEqual(out, "Hello")

    def test_template_without_placeholder_appends_text(self):
        backend = self._fake_backend("Reply")
        with _SettingsFixture({
            "translator_prompts": {"translate": "Static template"},
        }):
            out = translator.llm_postprocess(
                "Hello", translator.LLM_MODE_TRANSLATE, backend,
            )
        prompt = backend.chat.call_args[0][0]
        self.assertEqual(out, "Reply")
        self.assertIn("Static template", prompt)
        self.assertIn("Hello", prompt)


class TestRecommendModel(unittest.TestCase):
    def test_xs_for_tiny_machines(self):
        self.assertEqual(
            translator.recommend_model({"ram_gb": 2, "gpu_vram_gb": 0}),
            "qwen2.5:0.5b-instruct",
        )

    def test_s_for_small(self):
        self.assertEqual(
            translator.recommend_model({"ram_gb": 8, "gpu_vram_gb": 0}),
            "qwen2.5:1.5b-instruct",
        )

    def test_m_for_medium(self):
        self.assertEqual(
            translator.recommend_model({"ram_gb": 16, "gpu_vram_gb": 0}),
            "llama3.2:3b-instruct",
        )

    def test_l_for_high_ram_or_gpu(self):
        self.assertEqual(
            translator.recommend_model({"ram_gb": 32, "gpu_vram_gb": 0}),
            "llama3.1:8b-instruct-q4_K_M",
        )
        self.assertEqual(
            translator.recommend_model({"ram_gb": 16, "gpu_vram_gb": 8}),
            "llama3.1:8b-instruct-q4_K_M",
        )

    def test_xl_for_big_gpu(self):
        self.assertEqual(
            translator.recommend_model({"ram_gb": 64, "gpu_vram_gb": 24}),
            "llama3.1:8b-instruct-q5_K_M",
        )


class TestCloudBackends(unittest.TestCase):
    def test_no_keys_means_no_cloud(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")}
        with mock.patch.dict(os.environ, env, clear=True):
            with _SettingsFixture({}):
                self.assertFalse(translator.cloud_backends_active())
                # Detected list excludes cloud entries
                self.assertNotIn(
                    "openai-chat",
                    [b.name for b in translator.detect_llm_backends()],
                )

    def test_env_key_activates_cloud(self):
        with mock.patch.dict(
            os.environ, {"OPENAI_API_KEY": "sk-test"}, clear=False,
        ):
            with _SettingsFixture({}):
                self.assertTrue(translator.cloud_backends_active())

    def test_settings_key_activates_cloud(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")}
        with mock.patch.dict(os.environ, env, clear=True):
            with _SettingsFixture({"translator_anthropic_api_key": "sk-ant"}):
                self.assertTrue(translator.cloud_backends_active())

    def test_anthropic_default_model(self):
        with mock.patch.dict(
            os.environ, {"ANTHROPIC_API_KEY": "sk-ant"}, clear=False,
        ):
            with _SettingsFixture({}):
                b = translator.AnthropicBackend()
                self.assertTrue(b.available)
                self.assertIn("claude", b.model)


class TestVAD(unittest.TestCase):
    def test_vad_enabled_default_false(self):
        with _SettingsFixture({}):
            self.assertFalse(translator.vad_enabled())

    def test_vad_enabled_true(self):
        with _SettingsFixture({"translator_vad_enabled": True}):
            self.assertTrue(translator.vad_enabled())

    def test_vad_silence_seconds_default(self):
        with _SettingsFixture({}):
            self.assertEqual(translator.vad_silence_seconds(), 2.0)

    def test_vad_silence_seconds_clamps_min(self):
        with _SettingsFixture({"translator_vad_silence_seconds": 0.1}):
            self.assertEqual(translator.vad_silence_seconds(), 0.5)

    def test_vad_silence_db_default(self):
        with _SettingsFixture({}):
            self.assertEqual(translator.vad_silence_db(), -30)

    def test_vad_silence_db_invalid_falls_back(self):
        with _SettingsFixture({"translator_vad_silence_db": "loud"}):
            self.assertEqual(translator.vad_silence_db(), -30)


class TestHistory(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False,
        )
        self._tmp.close()
        os.unlink(self._tmp.name)
        self._patch = mock.patch.object(
            translator, "HISTORY_FILE", self._tmp.name,
        )
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        try:
            os.unlink(self._tmp.name)
        except FileNotFoundError:
            pass

    def test_append_then_load(self):
        translator.append_history("hello", language="fr")
        translator.append_history("world", language="en")
        entries = translator.load_history()
        self.assertEqual([e["text"] for e in entries], ["hello", "world"])

    def test_empty_text_is_ignored(self):
        translator.append_history("")
        self.assertEqual(translator.load_history(), [])

    def test_ring_buffer_trims_to_max(self):
        for i in range(translator.HISTORY_MAX + 5):
            translator.append_history(f"msg{i}")
        entries = translator.load_history()
        self.assertEqual(len(entries), translator.HISTORY_MAX)
        self.assertEqual(entries[0]["text"], "msg5")
        self.assertEqual(entries[-1]["text"], f"msg{translator.HISTORY_MAX + 4}")

    def test_clear_removes_file(self):
        translator.append_history("hello")
        translator.clear_history()
        self.assertEqual(translator.load_history(), [])

    def test_load_handles_missing_file(self):
        self.assertEqual(translator.load_history(), [])

    def test_load_filters_invalid_entries(self):
        with open(self._tmp.name, "w") as f:
            json.dump({"entries": [
                {"text": "kept"},
                {"no_text": "dropped"},
                "not-a-dict",
                {"text": ""},
            ]}, f)
        entries = translator.load_history()
        self.assertEqual([e["text"] for e in entries], ["kept"])


class TestConfigPaths(unittest.TestCase):
    """settings.json and translator-history.json sit under the literal
    ~/.config/erplibre-home/, the directory where the deck program keeps
    settings.json: XDG_CONFIG_HOME does not move them. The module is
    loaded again under the sandbox HOME, since HISTORY_FILE is resolved
    at import and settings.json at each read."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name, "home")
        self.xdg = Path(tmp.name, "xdg")
        self.dot_config = self.home / ".config" / "erplibre-home"
        env = mock.patch.dict(
            os.environ,
            {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.xdg)},
        )
        env.start()
        self.addCleanup(env.stop)
        self.module = _load()

    def write_settings(self, directory, data):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "settings.json").write_text(
            json.dumps(data), encoding="utf-8"
        )

    def test_settings_are_read_from_dot_config(self):
        self.write_settings(self.dot_config, {"translator_stt_language": "fr"})
        self.write_settings(
            self.xdg / "erplibre-home", {"translator_stt_language": "de"}
        )
        self.assertEqual("fr", self.module.stt_language())

    def test_history_is_written_under_dot_config(self):
        history = self.dot_config / "translator-history.json"
        self.assertEqual(str(history), self.module.HISTORY_FILE)
        self.module.append_history("hello")
        self.assertEqual(
            ["hello"], [e["text"] for e in self.module.load_history()]
        )
        self.assertTrue(history.is_file())
        self.assertFalse(self.xdg.exists())


class TestInstallHint(unittest.TestCase):
    """install_hint names ERPLibre's make target only inside a checkout;
    on its own, the deck points at TRANSLATOR.md or the download."""

    def test_checkout_gives_the_make_target_and_where(self):
        self.assertEqual(
            translator.install_hint("whisper", repo_root="/erp"),
            "make streamdeck_translator_install_whisper (from /erp)",
        )
        self.assertEqual(
            translator.install_hint("ollama", repo_root="/erp"),
            "make streamdeck_translator_install_ollama (from /erp)",
        )
        self.assertEqual(
            translator.install_hint(
                "whisper", model_size="base", repo_root="/erp"
            ),
            "WHISPER_MODEL=base make streamdeck_translator_install_whisper"
            " (from /erp)",
        )

    def test_standalone_names_the_manual_steps(self):
        doc = str(TRANSLATOR.with_name("TRANSLATOR.md"))
        for layer, section in (
            ("whisper", "STT backends"),
            ("ollama", "LLM backends"),
        ):
            hint = translator.install_hint(layer, repo_root=None)
            self.assertNotIn("make ", hint)
            self.assertEqual(
                hint, f'manual steps in {doc}, section "{section}"'
            )

    def test_standalone_model_size_is_the_download_command(self):
        self.assertEqual(
            translator.install_hint(
                "whisper", model_size="small", repo_root=None
            ),
            "bash ~/.local/share/whisper.cpp/models/download-ggml-model.sh"
            " small",
        )

    def test_every_section_named_is_a_heading_of_the_doc(self):
        base = TRANSLATOR.with_name("TRANSLATOR.base.md").read_text(
            encoding="utf-8"
        )
        for _target, section in translator.INSTALL_STEPS.values():
            self.assertIn(f"### {section}\n", base)

    def test_the_tools_ask_install_hint_for_every_make_target(self):
        for name in (
            "translator_doctor.py",
            "translator_stream.py",
            "translator_test.py",
        ):
            text = TRANSLATOR.with_name(name).read_text(encoding="utf-8")
            self.assertNotIn("make streamdeck_translator_install", text)
            self.assertIn("translator.install_hint(", text)

    def test_default_reads_the_location_of_the_copy(self):
        """A copy outside any checkout is standalone; ERPLIBRE_ROOT makes
        it ERPLibre's, as paths.erplibre_root() decides."""
        with tempfile.TemporaryDirectory() as tmp:
            deck = Path(tmp, "elsewhere")
            (deck / "erplibre_streamdeck").mkdir(parents=True)
            root = TRANSLATOR.parent
            for rel in (
                "translator.py",
                "erplibre_streamdeck/__init__.py",
                "erplibre_streamdeck/paths.py",
            ):
                shutil.copy(root / rel, deck / rel)
            code = (
                "import sys; sys.path.insert(0, sys.argv[1]); "
                "import translator; print(translator.install_hint('whisper'))"
            )
            env = {
                k: v for k, v in os.environ.items() if k != "ERPLIBRE_ROOT"
            }
            alone = subprocess.run(
                [sys.executable, "-I", "-c", code, str(deck)],
                env=env, capture_output=True, text=True, check=True,
            ).stdout
            self.assertIn(str(deck / "TRANSLATOR.md"), alone)
            env["ERPLIBRE_ROOT"] = tmp
            inside = subprocess.run(
                [sys.executable, "-I", "-c", code, str(deck)],
                env=env, capture_output=True, text=True, check=True,
            ).stdout
            self.assertEqual(
                inside.strip(),
                f"make streamdeck_translator_install_whisper (from {tmp})",
            )


if __name__ == "__main__":
    unittest.main()
