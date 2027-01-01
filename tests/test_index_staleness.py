# -*- coding: UTF-8 -*-
"""The GitNexus index must describe the code it is asked about.

The published index went stale silently: the workflow that builds it ran only
for a few paths, so a commit touching the manifest or the documentation left
the index behind, and every query answered about a tree that no longer existed.
Nothing noticed, because nothing compared the two commits.

These tests hold the three pieces of the fix together:

* the check itself (``scripts/check_index_freshness.py``) fails on a mismatch
  and on a manifest it cannot read, and passes only on an exact match;
* the workflow calls that script in both places instead of carrying its own
  copy of the comparison, so the tested code is the code that runs;
* the workflow rebuilds on every push (no path filter) and checks the published
  index every day.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import support

SCRIPT = support.ROOT / "scripts" / "check_index_freshness.py"
REWRITE = support.ROOT / "scripts" / "rewrite_index_paths.py"
LOOKUP = support.ROOT / "scripts" / "gitnexus-lookup.sh"
WORKFLOW = support.ROOT / ".github" / "workflows" / "gitnexus-index.yml"


def load_script(path=None, name="check_index_freshness"):
    spec = importlib.util.spec_from_file_location(name, path or SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FreshnessCheckCase(unittest.TestCase):
    def setUp(self):
        self.module = load_script()
        self.directory = tempfile.mkdtemp()

    def manifest(self, payload):
        path = os.path.join(self.directory, "gitnexus-index.json")
        with open(path, "w", encoding="utf-8") as handle:
            if isinstance(payload, str):
                handle.write(payload)
            else:
                json.dump(payload, handle)
        return path

    def run_check(self, path, head):
        return self.module.main(
            ["check_index_freshness.py", "--manifest", path, "--head", head]
        )


class TestTheCheckCatchesStaleness(FreshnessCheckCase):
    def test_an_index_built_on_another_commit_is_refused(self):
        path = self.manifest({"commit": "a" * 40})
        self.assertEqual(1, self.run_check(path, "b" * 40))

    def test_an_index_built_on_head_passes(self):
        path = self.manifest({"commit": "c" * 40})
        self.assertEqual(0, self.run_check(path, "c" * 40))

    def test_the_failure_names_both_commits(self):
        path = self.manifest({"commit": "1234567890" + "a" * 30})
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--manifest",
                path,
                "--head",
                "abcdef1234" + "b" * 30,
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("12345678", result.stdout)
        self.assertIn("abcdef12", result.stdout)
        self.assertIn("stale", result.stdout)

    def test_a_manifest_without_a_commit_is_never_fresh(self):
        path = self.manifest({"size_mb": 94})
        self.assertEqual(1, self.run_check(path, "c" * 40))

    def test_an_unreadable_manifest_is_never_fresh(self):
        path = self.manifest("this is not json")
        self.assertEqual(1, self.run_check(path, "c" * 40))

    def test_a_missing_manifest_is_never_fresh(self):
        self.assertEqual(1, self.run_check(os.path.join(self.directory, "absent.json"), "c" * 40))

    def test_an_empty_head_is_never_fresh(self):
        path = self.manifest({"commit": "c" * 40})
        self.assertEqual(1, self.run_check(path, ""))

    def test_the_check_reads_head_from_the_checkout_when_it_is_not_given(self):
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(support.ROOT),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        path = self.manifest({"commit": head})
        self.assertEqual(0, self.run_check(path, ""))

    def test_a_short_commit_is_not_treated_as_a_match(self):
        path = self.manifest({"commit": "c" * 12})
        self.assertEqual(1, self.run_check(path, "c" * 40))


class TestTheWorkflowUsesTheCheck(unittest.TestCase):
    def workflow(self):
        return WORKFLOW.read_text(encoding="utf-8")

    def test_the_publish_job_runs_the_check_before_publishing(self):
        text = self.workflow()
        self.assertIn("check_index_freshness.py --manifest gitnexus-index.json", text)
        self.assertLess(
            text.index("Verify the artifact is built on HEAD"),
            text.index("Publish to the rolling tag"),
        )

    def test_the_daily_job_runs_the_check_against_the_default_branch(self):
        text = self.workflow()
        self.assertIn("check_index_freshness.py", text)
        self.assertIn("defaultBranchRef", text)
        self.assertIn("0 4 * * *", text)

    def test_the_workflow_keeps_no_second_copy_of_the_comparison(self):
        text = self.workflow()
        self.assertNotIn('if [ "$built" != "$head" ]', text)
        self.assertNotIn("print(json.load(", text)

    def test_every_push_rebuilds_the_index(self):
        # A path filter is what let the index go stale; there must be none.
        text = self.workflow()
        push_block = text.split("push:", 1)[1].split("workflow_dispatch:", 1)[0]
        self.assertNotIn("paths:", push_block)
        self.assertIn("branches: [main, master]", push_block)


class TestADownloadedIndexBelongsToThisCheckout(unittest.TestCase):
    """A downloaded index records the CI paths; the CLI refuses it as foreign."""

    def setUp(self):
        self.module = load_script(REWRITE, "rewrite_index_paths")
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, ".gitnexus"))

    def write_manifest(self, name, payload):
        path = os.path.join(self.root, name)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        return path

    def test_the_recorded_paths_move_to_the_checkout(self):
        rewritten = self.module.rewrite(
            {
                "repoPath": "/home/runner/work/advanced_audio_themes/advanced_audio_themes",
                "storagePath": "/home/runner/work/advanced_audio_themes/advanced_audio_themes/.gitnexus",
                "lastCommit": "a" * 40,
            },
            self.root,
        )
        self.assertEqual(os.path.normpath(self.root), os.path.normpath(rewritten["repoPath"]))
        self.assertEqual(
            os.path.normpath(os.path.join(self.root, ".gitnexus")),
            os.path.normpath(rewritten["storagePath"]),
        )
        self.assertEqual("a" * 40, rewritten["lastCommit"])

    def test_a_windows_checkout_gets_no_mixed_separators(self):
        # The recorded path is a POSIX one; a Windows root glued to it made
        # "C:\\checkout/.gitnexus", which the CLI may refuse. On the Linux
        # runner os.sep is "/" and this is the same string either way; on the
        # Windows runner it is the test that catches the mixed path.
        root = os.path.join(os.sep, "checkout", "repo")
        rewritten = self.module.rewrite(
            {
                "repoPath": "/home/runner/work/advanced_audio_themes/advanced_audio_themes",
                "storagePath": "/home/runner/work/advanced_audio_themes/advanced_audio_themes/.gitnexus",
            },
            root,
        )
        self.assertEqual(root, rewritten["repoPath"])
        self.assertEqual(os.path.join(root, ".gitnexus"), rewritten["storagePath"])
        self.assertNotIn("/", rewritten["storagePath"].replace(os.sep, ""))

    def test_a_path_outside_the_ci_checkout_is_left_alone(self):
        payload = {"runner": "/opt/hostedtoolcache/node/22.24.0/x64/bin/node"}
        self.assertEqual(payload, self.module.rewrite(payload, self.root))

    def test_both_manifests_are_rewritten(self):
        for name in (".gitnexus/meta.json", ".gitnexus/gitnexus.json"):
            self.write_manifest(
                name,
                {"repoPath": "/home/runner/work/advanced_audio_themes/advanced_audio_themes"},
            )
        changed = self.module.rewrite_files(Path(self.root))
        self.assertEqual(2, len(changed))
        for name in (".gitnexus/meta.json", ".gitnexus/gitnexus.json"):
            data = json.loads(Path(self.root, name).read_text(encoding="utf-8"))
            self.assertEqual(self.root, data["repoPath"])

    def test_the_download_step_calls_it(self):
        text = (support.ROOT / "scripts" / "gitnexus.sh").read_text(encoding="utf-8")
        self.assertIn("rewrite_index_paths.py", text)


class TestTheLookupScriptSpeaksThisRepository(unittest.TestCase):
    def lookup(self):
        return LOOKUP.read_text(encoding="utf-8")

    def test_every_example_file_exists_here(self):
        # The examples were copied from another project (fsrs_scheduler.py,
        # book_reader.py) and named files this repository does not have.
        import re

        examples = re.findall(
            r"^#\s+bash scripts/gitnexus-lookup\.sh (?:\w+ )?--file ([^\s#]+)",
            self.lookup(),
            re.MULTILINE,
        )
        self.assertTrue(examples, "the header shows no example")
        for relative in examples:
            self.assertTrue(
                (support.ROOT / relative).is_file(),
                "the example points at %s, which is not in this repository" % relative,
            )

    def test_every_example_symbol_exists_in_the_file_it_names(self):
        import re

        for symbol, relative in re.findall(
            r"^#\s+bash scripts/gitnexus-lookup\.sh (\w+) --file ([^\s#]+)",
            self.lookup(),
            re.MULTILINE,
        ):
            text = (support.ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("def %s(" % symbol, text, "%s is not in %s" % (symbol, relative))

    def test_it_refuses_to_answer_about_a_stale_local_index(self):
        text = self.lookup()
        self.assertIn("local_index_commit", text)
        self.assertIn("refusing to answer about the wrong tree", text)


class TestTheLocalScriptNeverStopsAtAStaleIndex(unittest.TestCase):
    def test_a_query_builds_the_index_when_the_published_one_does_not_match(self):
        text = (support.ROOT / "scripts" / "gitnexus.sh").read_text(encoding="utf-8")
        self.assertIn("building it here", text)
        # The query branch must not exec the CLI before making sure of the index.
        query_branch = text.split("  *)\n", 1)[1]
        self.assertLess(
            query_branch.index("fetch_index"),
            query_branch.index('exec $(resolve_cli) "$@"'),
        )

    def test_the_script_says_which_commit_the_index_is_on(self):
        text = (support.ROOT / "scripts" / "gitnexus.sh").read_text(encoding="utf-8")
        self.assertIn("index on $(local_sha | cut -c1-8), HEAD is", text)


if __name__ == "__main__":
    unittest.main()
