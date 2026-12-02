"""Fixed offline QA receipt for owner-trusted committed organization source."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import unittest

REPO = "TandemVector-Labs/.github"
ORIGINS = {"https://github.com/" + REPO, "https://github.com/" + REPO + ".git",
           "git@github.com:" + REPO + ".git"}
ROOT = Path(__file__).resolve().parents[1]
VERIFIERS = ("tools/run_owner_local_ci.py", "tools/verify_brand_profile.py",
             "tools/verify_cooperative_pr.py")
TIMEOUT = 120
LIMIT = 128 * 1024


class Blocked(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def child_env():
    # Deliberately omit service credentials and Git/Python environment overrides.
    names = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "HOME",
             "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP", "TMPDIR",
             "LANG", "LC_ALL", "LOCALAPPDATA", "APPDATA"}
    env = {k: v for k, v in os.environ.items() if k.upper() in names}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    # Ignore machine/user Git config and disable repository fsmonitor commands.
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    return env


def run(argv, root, timeout=TIMEOUT):
    return subprocess.run(argv, cwd=root, env=child_env(), capture_output=True,
                          timeout=timeout, check=False)


def git(root, *args):
    p = run(["git", "-c", "core.fsmonitor=false", *args], root, 30)
    require(p.returncode == 0, "GIT_COMMAND_FAILED")
    return p.stdout


def snapshot(root, head):
    require(Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").strip())).resolve()
            == root.resolve(), "NOT_EXACT_REPOSITORY_ROOT")
    remotes = git(root, "config", "--get-all", "remote.origin.url").decode().splitlines()
    require(len(remotes) == 1 and remotes[0] in ORIGINS, "UNEXPECTED_ORIGIN")
    require(git(root, "rev-parse", "HEAD").decode().strip() == head, "HEAD_MISMATCH")
    flags = git(root, "ls-files", "-v", "-z").split(b"\0")
    require(all(not row or row[:1] == b"H" for row in flags),
            "NONSTANDARD_INDEX_FLAGS")
    require(not git(root, "status", "--porcelain=v1", "--untracked-files=all"),
            "WORKTREE_OR_INDEX_DIRTY")
    blobs = {}
    for rel in VERIFIERS:
        file = root / rel
        require(file.is_file() and not file.is_symlink() and file.resolve() == file,
                "VERIFIER_PATH_NOT_REGULAR")
        content = git(root, "cat-file", "blob", "HEAD:" + rel)
        require(content == file.read_bytes(), "VERIFIER_BYTES_MISMATCH")
        blobs[rel] = git(root, "rev-parse", "HEAD:" + rel).decode().strip()
    return {"head": head, "tree": git(root, "rev-parse", "HEAD^{tree}").decode().strip(),
            "verifier_blobs": blobs}


def brand_test(stdout, expected):
    value = json.loads(stdout)
    require(value.get("selftest") == "PASS" and
            type(value.get("cases")) is int and value["cases"] == expected,
            "BRAND_TEST_INVENTORY_MISMATCH")
    return {"cases": expected}


def brand_audit(stdout, markdown, links):
    value = json.loads(stdout)
    wanted = {"status": "PASS", "markdown_files": markdown,
              "relative_markdown_links": links, "preview_pngs": 8,
              "avatar_pngs": 1, "svg_files": 2, "featured_cards": 4,
              "owner_avatar_links": 2,
              "only_local_artwork_and_public_owner_avatars": True}
    require(all(type(value.get(k)) is type(v) and value.get(k) == v
                for k, v in wanted.items()), "BRAND_AUDIT_INVENTORY_MISMATCH")
    return {k: v for k, v in wanted.items() if k != "status"}


def cooperative_test(stderr, expected):
    value = stderr.decode("utf-8").replace("\r\n", "\n").strip()
    counts = re.findall(r"^Ran ([0-9]+) tests? in [0-9.]+s$", value, re.M)
    require(counts == [str(expected)] and value.splitlines()[-1:] == ["OK"],
            "COOPERATIVE_TEST_INVENTORY_OR_SKIP")
    return {"cases": expected}


def test_step(root, name, args, check, rows):
    p = run([sys.executable, "-I", *args], root)
    row = {"step": name, "command": ["python", "-I", *args],
           "exit_code": p.returncode,
           "stdout_sha256": hashlib.sha256(p.stdout).hexdigest(),
           "stderr_sha256": hashlib.sha256(p.stderr).hexdigest(),
           "stdout_bytes": len(p.stdout), "stderr_bytes": len(p.stderr)}
    rows.append(row)
    require(len(p.stdout) <= LIMIT and len(p.stderr) <= LIMIT,
            "UNEXPECTED_OUTPUT_SIZE")
    require(p.returncode == 0, "TEST_EXIT_NONZERO")
    row["inventory"] = check(p)
    row["result"] = "PASS"


def execute(root, a):
    result = {"schema": 1, "repo": REPO, "requested_head": a.head,
              "scope": "owner_trusted_committed_source_only", "advisory": True,
              "merge_authorized": False, "release_authorized": False,
              "github_status_published": False, "os": platform.system(),
              "python": platform.python_version(), "timeout_seconds_per_test": TIMEOUT,
              "steps": [], "result": "BLOCKED"}
    try:
        require(a.owner_trusted_source, "TRUST_CONFIRMATION_REQUIRED")
        before = snapshot(root, a.head)
        result["source"] = before
        result["git"] = git(root, "--version").decode().strip()
        test_step(root, "brand-self-test", ["tools/verify_brand_profile.py", "--self-test"],
                  lambda p: brand_test(p.stdout, a.brand_cases), result["steps"])
        test_step(root, "brand-audit", ["tools/verify_brand_profile.py"],
                  lambda p: brand_audit(p.stdout, a.markdown_files, a.relative_links),
                  result["steps"])
        test_step(root, "cooperative-self-test", ["tools/verify_cooperative_pr.py", "--self-test"],
                  lambda p: cooperative_test(p.stderr, a.cooperative_cases), result["steps"])
        require(snapshot(root, a.head) == before, "SOURCE_DRIFT")
        result["result"] = "PASS"
    except Blocked as exc:
        result["reason"] = str(exc)
    except subprocess.TimeoutExpired:
        result["reason"] = "COMMAND_TIMEOUT"
    except (OSError, ValueError, UnicodeError, TypeError, AttributeError):
        result["reason"] = "EXECUTION_OR_SCHEMA_ERROR"
    return result


class Contracts(unittest.TestCase):
    def test_brand_valid(self):
        self.assertEqual(brand_test(b'{"selftest":"PASS","cases":24}', 24), {"cases":24})

    def test_brand_reduced(self):
        with self.assertRaises(Blocked):
            brand_test(b'{"selftest":"PASS","cases":23}', 24)

    def test_brand_failed(self):
        with self.assertRaises(Blocked):
            brand_test(b'{"selftest":"FAIL","cases":24}', 24)

    def test_cooperative_valid(self):
        self.assertEqual(cooperative_test(b"...\nRan 23 tests in 0.1s\n\nOK\n", 23),
                         {"cases":23})

    def test_cooperative_skip(self):
        with self.assertRaises(Blocked):
            cooperative_test(b"Ran 23 tests in 0.1s\nOK (skipped=1)", 23)

    def test_cooperative_reduced(self):
        with self.assertRaises(Blocked):
            cooperative_test(b"Ran 22 tests in 0.1s\nOK", 23)

    def test_audit_missing(self):
        with self.assertRaises(Blocked):
            brand_audit(b'{"status":"PASS","markdown_files":15}', 15, 54)

    def test_credentials_not_in_child_env(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {"GH_TOKEN":"synthetic", "GITHUB_TOKEN":"synthetic",
                                     "OPENAI_API_KEY":"synthetic", "GIT_DIR":"synthetic"}):
            self.assertTrue(all(k not in child_env() for k in
                ("GH_TOKEN", "GITHUB_TOKEN", "OPENAI_API_KEY", "GIT_DIR")))

    def test_git_config_isolation(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {
            "GIT_CONFIG_GLOBAL": "/tmp/untrusted.gitconfig",
            "GIT_CONFIG_NOSYSTEM": "0",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.fsmonitor",
            "GIT_CONFIG_VALUE_0": "untrusted",
        }):
            env = child_env()
        self.assertEqual(env["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertNotIn("GIT_CONFIG_COUNT", env)
        self.assertNotIn("GIT_CONFIG_KEY_0", env)
        self.assertNotIn("GIT_CONFIG_VALUE_0", env)

    def test_git_commands_disable_fsmonitor(self):
        from unittest.mock import patch
        completed = subprocess.CompletedProcess(
            args=["git"], returncode=0, stdout=b"git version fixture", stderr=b""
        )
        with patch(__name__ + ".run", return_value=completed) as mocked:
            git(ROOT, "--version")
        self.assertEqual(
            mocked.call_args.args[0][:3],
            ["git", "-c", "core.fsmonitor=false"],
        )

    def test_explicit_trust_required(self):
        a = argparse.Namespace(head="a"*40, owner_trusted_source=False)
        r = execute(ROOT, a)
        self.assertEqual(r["reason"], "TRUST_CONFIRMATION_REQUIRED")
        self.assertFalse(r["merge_authorized"])

    def test_source_drift(self):
        from unittest.mock import patch
        a = argparse.Namespace(head="a"*40, owner_trusted_source=True, brand_cases=24,
                               cooperative_cases=23, markdown_files=15, relative_links=54)
        with patch(__name__+".snapshot", side_effect=[{"head":"a"}, {"head":"b"}]), \
             patch(__name__+".git", return_value=b"git version fixture"), \
             patch(__name__+".test_step"):
            self.assertEqual(execute(ROOT, a)["reason"], "SOURCE_DRIFT")

    def test_timeout_blocks(self):
        from unittest.mock import patch
        a = argparse.Namespace(head="a"*40, owner_trusted_source=True)
        with patch(__name__+".snapshot", side_effect=subprocess.TimeoutExpired("git", 30)):
            self.assertEqual(execute(ROOT, a)["reason"], "COMMAND_TIMEOUT")


def main():
    if sys.argv[1:] == ["--self-test"]:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Contracts)
        return 0 if unittest.TextTestRunner().run(suite).wasSuccessful() else 1
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", required=True)
    parser.add_argument("--owner-trusted-source", action="store_true")
    for option in ("brand-cases", "cooperative-cases", "markdown-files", "relative-links"):
        parser.add_argument("--"+option, type=int, required=True)
    a = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", a.head) or any(v < 1 for v in
            (a.brand_cases, a.cooperative_cases, a.markdown_files, a.relative_links)):
        parser.error("exact 40-hex commit and positive expected counts required")
    r = execute(ROOT, a)
    print(json.dumps(r, sort_keys=True))
    return 0 if r["result"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
