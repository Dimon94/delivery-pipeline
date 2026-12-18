#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = ROOT / "scripts" / "pr-conflict-guard.py"

SPEC = importlib.util.spec_from_file_location("delivery_pr_conflict_guard", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
GUARD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GUARD)


def git(repo: Path, *args: str) -> str:
    res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return res.stdout.strip()


def init_repo(repo: Path) -> None:
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test")
    (repo / "shared.txt").write_text("line1\nline2\n", encoding="utf-8")
    (repo / "deletable.txt").write_text("keep or delete\n", encoding="utf-8")
    (repo / "other.txt").write_text("alpha\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "chore: initial commit")


class FakeResponse:
    def __init__(self, status: int, body: Any, headers: dict[str, str] | None = None) -> None:
        self.status = status
        self._body = json.dumps(body).encode("utf-8")
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


class SharedPrConflictGuardTests(unittest.TestCase):
    def test_clean_non_conflicting_pr_and_exit_code_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            git(repo, "checkout", "-b", "feat/pr-a")
            (repo / "a.txt").write_text("from a\n", encoding="utf-8")
            git(repo, "add", "a.txt")
            git(repo, "commit", "-m", "feat: add a")
            sha_a = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "main")
            git(repo, "checkout", "-b", "feat/pr-b")
            (repo / "b.txt").write_text("from b\n", encoding="utf-8")
            git(repo, "add", "b.txt")
            git(repo, "commit", "-m", "feat: add b")
            sha_b = git(repo, "rev-parse", "HEAD")

            peers_file = repo / "peers.json"
            peers_file.write_text(
                json.dumps(
                    [
                        {"number": 10, "title": "PR A", "head": {"ref": "feat/pr-a", "sha": sha_a}},
                        {"number": 11, "title": "PR B", "head": {"ref": "feat/pr-b", "sha": sha_b}},
                    ]
                ),
                encoding="utf-8",
            )
            out_json = repo / "report.json"
            rc = GUARD.main(
                [
                    "check-pr",
                    "--repo-dir",
                    str(repo),
                    "--base-ref",
                    "main",
                    "--head-ref",
                    sha_a,
                    "--pr-number",
                    "10",
                    "--peers-json",
                    str(peers_file),
                    "--json-out",
                    str(out_json),
                    "--fail-on-main-conflict",
                    "--fail-on-peer-conflict",
                    "--fail-on-zero-diff",
                ]
            )
            self.assertEqual(rc, 0)
            report = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertFalse(report["zero_diff"])
            self.assertFalse(report["main_conflict"])
            self.assertEqual(report["peer_conflicts"], [])
            self.assertEqual(report["clusters"], [])
            self.assertEqual(report["checked_peers"], 1)
            self.assertEqual(report["skipped_peers"], 0)

    def test_conflict_types_clustering_and_fail_on_peer_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)

            git(repo, "checkout", "-b", "stitch/hub")
            (repo / "shared.txt").write_text("hub edit\nline2\n", encoding="utf-8")
            (repo / "deletable.txt").write_text("hub edited deletable\n", encoding="utf-8")
            (repo / "newfile.txt").write_text("hub version\n", encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "feat: hub edits")
            sha_hub = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "main")
            git(repo, "checkout", "-b", "stitch/peer-delete")
            (repo / "deletable.txt").unlink()
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "chore: delete file")
            sha_delete = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "main")
            git(repo, "checkout", "-b", "stitch/peer-add")
            (repo / "newfile.txt").write_text("peer version\n", encoding="utf-8")
            git(repo, "add", "newfile.txt")
            git(repo, "commit", "-m", "feat: add newfile")
            sha_add = git(repo, "rev-parse", "HEAD")

            peers_file = repo / "peers.json"
            peers_file.write_text(
                json.dumps(
                    [
                        {"number": 20, "title": "Hub", "head": {"ref": "stitch/hub", "sha": sha_hub}},
                        {"number": 21, "title": "Delete", "head": {"ref": "stitch/peer-delete", "sha": sha_delete}},
                        {"number": 22, "title": "Add", "head": {"ref": "stitch/peer-add", "sha": sha_add}},
                    ]
                ),
                encoding="utf-8",
            )
            out_json = repo / "report.json"
            out_md = repo / "report.md"

            rc_advisory = GUARD.main(
                [
                    "check-pr",
                    "--repo-dir",
                    str(repo),
                    "--base-ref",
                    "main",
                    "--head-ref",
                    sha_hub,
                    "--pr-number",
                    "20",
                    "--peers-json",
                    str(peers_file),
                    "--json-out",
                    str(out_json),
                    "--markdown-out",
                    str(out_md),
                ]
            )
            self.assertEqual(rc_advisory, 0)

            rc_blocking = GUARD.main(
                [
                    "check-pr",
                    "--repo-dir",
                    str(repo),
                    "--base-ref",
                    "main",
                    "--head-ref",
                    sha_hub,
                    "--pr-number",
                    "20",
                    "--peers-json",
                    str(peers_file),
                    "--fail-on-peer-conflict",
                ]
            )
            self.assertEqual(rc_blocking, 1)

            report = json.loads(out_json.read_text(encoding="utf-8"))
            by_num = {p["number"]: p for p in report["peer_conflicts"]}
            self.assertIn("modify/delete", by_num[21]["conflict_types"])
            self.assertIn("add/add", by_num[22]["conflict_types"])
            self.assertEqual(len(report["clusters"]), 2)

            md = out_md.read_text(encoding="utf-8")
            self.assertIn(GUARD.COMMENT_MARKER, md)
            self.assertIn("`modify/delete`", md)
            self.assertIn("`add/add`", md)
            self.assertIn("Suggested Merge Order", md)
            self.assertIn("#21", md)
            self.assertIn("#22", md)

    def test_fail_on_main_conflict_and_zero_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)

            git(repo, "checkout", "-b", "stitch/zero")
            (repo / "other.txt").write_text("beta\n", encoding="utf-8")
            git(repo, "add", "other.txt")
            git(repo, "commit", "-m", "feat: beta")
            sha_zero = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "main")
            git(repo, "checkout", "-b", "stitch/conflict")
            (repo / "shared.txt").write_text("branch\nline2\n", encoding="utf-8")
            git(repo, "add", "shared.txt")
            git(repo, "commit", "-m", "feat: branch")
            sha_conflict = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "main")
            (repo / "other.txt").write_text("beta\n", encoding="utf-8")
            (repo / "shared.txt").write_text("main\nline2\n", encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "feat: main")

            self.assertEqual(
                GUARD.main(
                    [
                        "check-pr",
                        "--repo-dir",
                        str(repo),
                        "--base-ref",
                        "main",
                        "--head-ref",
                        sha_zero,
                        "--fail-on-zero-diff",
                    ]
                ),
                1,
            )
            self.assertEqual(
                GUARD.main(
                    [
                        "check-pr",
                        "--repo-dir",
                        str(repo),
                        "--base-ref",
                        "main",
                        "--head-ref",
                        sha_conflict,
                        "--fail-on-main-conflict",
                    ]
                ),
                1,
            )

    def test_strict_fetch_and_skipped_peer_reporting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_repo(repo)
            git(repo, "checkout", "-b", "feat/pr-1")
            (repo / "a.txt").write_text("a\n", encoding="utf-8")
            git(repo, "add", "a.txt")
            git(repo, "commit", "-m", "feat: a")
            sha_a = git(repo, "rev-parse", "HEAD")

            peers = [
                {"number": 1, "title": "PR 1", "head_ref": "feat/pr-1", "head_sha": sha_a},
                {"number": 99, "title": "Missing", "head_ref": "stitch/missing", "head_sha": "deadbeef" * 5},
            ]
            fetch_errors = [{"number": 99, "head_ref": "stitch/missing", "error": "fatal: couldn't find remote ref refs/pull/99/head"}]
            report = GUARD.evaluate_pr(repo, "main", sha_a, peers, pr_number=1, fetch_errors=fetch_errors)
            self.assertEqual(report["skipped_peers"], 1)
            self.assertEqual(report["skipped_peer_details"][0]["number"], 99)
            self.assertIn("couldn't find remote ref", report["skipped_peer_details"][0]["reason"])
            self.assertEqual(GUARD.evaluate_exit_code(report, fail_on_fetch_error=True), 1)
            md = GUARD.render_pr_markdown(report)
            self.assertIn("Skipped open PRs (1)", md)
            self.assertIn("#99", md)

    def test_sync_github_is_idempotent_and_never_closes_or_deletes(self) -> None:
        calls: list[tuple[str, str, Any]] = []

        def fake_opener(req: Any) -> FakeResponse:
            body = json.loads(req.data.decode("utf-8")) if req.data else None
            calls.append((req.get_method(), req.full_url, body))
            if req.get_method() == "GET" and req.full_url.endswith("/issues/42"):
                return FakeResponse(200, {"labels": [{"name": "superseded-zero-diff"}]})
            if req.get_method() == "GET" and "/comments" in req.full_url:
                return FakeResponse(200, [{"id": 777, "body": f"{GUARD.COMMENT_MARKER}\nold"}])
            return FakeResponse(200, {})

        res = GUARD.sync_pr_labels_and_comment(
            pr_number=42,
            labels_add=[GUARD.LABEL_PEER_CONFLICT],
            labels_remove=[GUARD.LABEL_ZERO_DIFF],
            comment_body=f"{GUARD.COMMENT_MARKER}\nnew body",
            marker=GUARD.COMMENT_MARKER,
            token="test-token",
            repo="Dimon94/example",
            api_url="https://api.github.com",
            opener=fake_opener,
        )
        self.assertIn("add-label:peer-conflict", res["actions"])
        self.assertIn("remove-label:superseded-zero-diff", res["actions"])
        self.assertIn("update-comment:777", res["actions"])
        for method, url, payload in calls:
            self.assertNotIn("git/refs", url)
            if isinstance(payload, dict):
                self.assertNotEqual(payload.get("state"), "closed")


if __name__ == "__main__":
    unittest.main()
