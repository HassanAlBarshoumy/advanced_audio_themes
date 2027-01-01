# -*- coding: UTF-8 -*-
"""A thread must never be the first importer of a submodule.

A Windows CI job failed twice with:

    _frozen_importlib._DeadlockError: deadlock detected by
    _ModuleLock('globalPlugins.audiothemes.unspoken')

One thread was importing the package (holding the package's module lock and
asking for ``.unspoken``) while another thread held ``.unspoken`` and asked for
the package. NVDA does not slow down when this happens: it stops.

The rule these tests enforce: every submodule a worker thread touches is
imported at package import, so a thread only ever finds it in ``sys.modules``.
"""

import ast
import pathlib
import sys
import threading
import unittest

import nvda_runtime

#: Functions that run on a worker thread and must contain no relative import.
THREAD_PATHS = (
    ("globalPlugins/audiothemes/utils.py", "decodeSoundToFloat"),
    ("globalPlugins/audiothemes/phoneticPunctuation.py", "_load_cldr_emoji_data"),
    ("globalPlugins/audiothemes/optional_packs.py", "refresh_sound_caches"),
    ("globalPlugins/audiothemes/commands.py", "_ensureLoaded"),
    # The theme prefetch thread decodes every sound of a theme, and it is the
    # thread that reaches the FFmpeg fallback: a relative import of wav_decode
    # there deadlocked two prefetches against each other on the package lock.
    ("globalPlugins/audiothemes/unspoken/ffmpeg_utils.py", "decode_with_ffmpeg"),
    # The prefetch thread also drops a decoded sound from the shared cache when
    # a lazy sound is materialised.
    ("globalPlugins/audiothemes/handler.py", "_drop_unspoken_sound_cache_entry"),
    # The decode path of a WAV with more than two channels.
    ("globalPlugins/audiothemes/unspoken/wav_decode.py", "_normalize_channels"),
)


def relative_imports_in(path, function_name):
    tree = ast.parse(pathlib.Path(path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != function_name:
            continue
        found = []
        for inner in ast.walk(node):
            if isinstance(inner, ast.ImportFrom) and (inner.level or 0) > 0:
                found.append((inner.lineno, ("." * inner.level) + (inner.module or "")))
        return found
    raise AssertionError("no function %r in %s" % (function_name, path))


class TestNoThreadPathImportsASubmodule(unittest.TestCase):
    def test_every_thread_path_is_free_of_relative_imports(self):
        problems = []
        for path, function in THREAD_PATHS:
            for line, module in relative_imports_in(path, function):
                problems.append("%s:%d in %s imports %s" % (path, line, function, module))
        self.assertEqual([], problems, "a worker thread can import a submodule:\n" + "\n".join(problems))

    def test_the_check_would_catch_a_planted_import(self):
        import tempfile

        source = (
            "def decode():\n"
            "    from .unspoken import wav_decode\n"
            "    return wav_decode\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "planted.py"
            path.write_text(source, encoding="utf-8")
            self.assertEqual(1, len(relative_imports_in(path, "decode")))


class TestTheSubmodulesAreAlreadyLoaded(unittest.TestCase):
    def test_importing_the_package_loads_what_the_threads_use(self):
        with nvda_runtime.harness(build_plugin=False):
            # The modules a thread reaches on its own, with no main-thread
            # import before it: the prefetch thread, the thread pool, the CLDR
            # loader.
            for name in (
                "globalPlugins.audiothemes.unspoken",
                "globalPlugins.audiothemes.utils",
                "globalPlugins.audiothemes.phoneticPunctuation",
                "globalPlugins.audiothemes.emoji_cldr_data",
            ):
                self.assertIn(
                    name,
                    sys.modules,
                    "%s is not imported by the package: a thread can be its first importer" % name,
                )


class TestConcurrentImportsDoNotDeadlock(unittest.TestCase):
    def test_two_threads_importing_the_package_and_its_submodule_finish(self):
        import importlib

        errors = []
        started = threading.Barrier(2)

        def import_package():
            try:
                started.wait(timeout=5)
                importlib.import_module("globalPlugins.audiothemes")
            except BaseException as error:  # noqa: BLE001 - reported, not raised
                errors.append(("package", repr(error)))

        def import_submodule():
            try:
                started.wait(timeout=5)
                importlib.import_module("globalPlugins.audiothemes.unspoken")
            except BaseException as error:  # noqa: BLE001 - reported, not raised
                errors.append(("submodule", repr(error)))

        with nvda_runtime.harness(build_plugin=False):
            # Drop the submodule so both threads race for the same locks the
            # real failure raced for.
            for name in list(sys.modules):
                if name.startswith("globalPlugins.audiothemes.unspoken"):
                    del sys.modules[name]
            threads = [
                threading.Thread(target=import_package, daemon=True),
                threading.Thread(target=import_submodule, daemon=True),
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=20)
                self.assertFalse(thread.is_alive(), "an import deadlocked")
        self.assertEqual([], errors, errors)


if __name__ == "__main__":
    unittest.main()
