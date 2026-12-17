#!/usr/bin/env python3
"""End-to-end tests for progressive-cascade isolation, charter integrity, vault hindsight, git pivots, and host adapters."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cascade  # noqa: E402


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.stdout.strip()


class ProgressiveCascadeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "sample-repo"
        self.repo.mkdir()
        git(self.repo, "init")
        git(self.repo, "config", "user.name", "Test User")
        git(self.repo, "config", "user.email", "test@example.com")
        (self.repo / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
        git(self.repo, "add", "app.py")
        git(self.repo, "commit", "-m", "initial")

    def tearDown(self) -> None:
        # Prune any git worktrees before Windows temp dir cleanup
        if (self.repo / ".git").exists():
            subprocess.run(["git", "-C", str(self.repo), "worktree", "prune"], capture_output=True)
        self.tmp.cleanup()

    def test_hard_isolation_charter_lock_vault_and_branch_pivot(self) -> None:
        # 1. Refuses run_dir inside target repo
        with self.assertRaises(cascade.CascadeError):
            cascade.init_run(self.repo, "Build feature X", run_dir=self.repo / ".cascade")

        run_dir = cascade.init_run(self.repo, "Build greeting & farewell cleanly; keep zero external deps.")
        oversight = run_dir / "oversight"

        # 2. Direct edit of charter.md fails integrity check
        orig_charter = (oversight / "charter.md").read_text(encoding="utf-8")
        (oversight / "charter.md").write_text(orig_charter + "\nsneaky edit\n", encoding="utf-8")
        with self.assertRaises(cascade.CascadeError):
            cascade.stage_wave(run_dir)
        (oversight / "charter.md").write_text(orig_charter, encoding="utf-8")

        # 3. Create two separate canon topics in Wave 0; stage Wave 1 fan-out
        (oversight / "canon" / "topic-a.md").write_text("# Topic A\n Early hypothesis alpha-secret-token.\n", encoding="utf-8")
        (oversight / "canon" / "topic-b.md").write_text("# Topic B\n Separate storage contract.\n", encoding="utf-8")
        cascade.write_json(
            oversight / "next_wave.json",
            {
                "status": "CONTINUE",
                "leaves": [
                    {
                        "id": "probe-a",
                        "mode": "probe",
                        "canon": ["_synthesis.md", "topic-a.md"],
                        "brief": "Add simple greet(name) in app.py.",
                    },
                    {
                        "id": "probe-b",
                        "mode": "probe",
                        "canon": ["_synthesis.md", "topic-b.md"],
                        "brief": "Try heavy class-based greeter in app.py.",
                    },
                ],
            },
        )

        # Cannot stage without review
        with self.assertRaises(cascade.CascadeError):
            cascade.stage_wave(run_dir)

        cascade.record_review(oversight, "CONTINUE", "Verified charter alignment and disjoint topic projections.")
        state = cascade.stage_wave(run_dir)
        self.assertEqual(state["wave"], 1)
        self.assertEqual(state["phase"], "leaves")

        wt_a = Path(state["active_leaves"]["probe-a"]["worktree"])
        wt_b = Path(state["active_leaves"]["probe-b"]["worktree"])

        # 4. Verify strict projection, rendered prompts, & zero path disclosure to run_dir / oversight
        ov_prompt = cascade.render_workspace_prompt(oversight)
        self.assertIn("Oversight / Compression", ov_prompt)
        ov_rev_prompt = cascade.render_workspace_prompt(oversight, reviewer=True)
        self.assertIn("read-only **Reviewer** auditing Oversight", ov_rev_prompt)
        leaf_prompt = cascade.render_workspace_prompt(wt_a)
        self.assertIn("Empirical Probe (`probe`)", leaf_prompt)
        self.assertNotIn(str(run_dir), leaf_prompt)
        self.assertNotIn("oversight", leaf_prompt.lower())

        self.assertTrue((wt_a / ".context" / "canon" / "topic-a.md").is_file())
        self.assertTrue((wt_a / ".context" / "reviewer-prompt.md").is_file())
        self.assertFalse((wt_a / ".context" / "canon" / "topic-b.md").exists())
        self.assertFalse((wt_a / ".context" / "chronicle.md").exists())
        for ctx_file in wt_a.rglob("*"):
            if ctx_file.is_file():
                body = ctx_file.read_text(encoding="utf-8")
                self.assertNotIn(str(run_dir), body, f"Leaked run_dir path in {ctx_file}")
                self.assertNotIn("oversight", body.lower(), f"Leaked oversight reference in {ctx_file}")

        # Verify git status inside worktree ignores .context/
        self.assertEqual(git(wt_a, "status", "--porcelain"), "")

        # 5. Execute two competing probes; fan-in barrier checks
        (wt_a / "app.py").write_text("def greet(name='world'):\n    return f'hi {name}'\n", encoding="utf-8")
        (wt_a / ".context" / "report.md").write_text("Simple default arg works in 2 lines.\n", encoding="utf-8")
        cascade.record_review(wt_a, "PASS", "Ran greet() and greet('Ada').")
        st1, all_done1 = cascade.complete_leaf(wt_a)
        self.assertFalse(all_done1)
        self.assertEqual(st1["phase"], "leaves")

        (wt_b / "app.py").write_text("class ComplexGreeterFactory:\n    pass\n", encoding="utf-8")
        (wt_b / ".context" / "report.md").write_text("Factory pattern requires 40 lines.\n", encoding="utf-8")
        cascade.record_review(wt_b, "PASS", "Inspected prototype.")
        st2, all_done2 = cascade.complete_leaf(wt_b)
        self.assertTrue(all_done2)
        self.assertEqual(st2["phase"], "oversight")

        # 6. Oversight Wave 1 reworks canon, deletes topic-a.md, pivots to simpler probe-a branch, and finishes
        (oversight / "canon" / "topic-a.md").unlink()
        (oversight / "canon" / "_synthesis.md").write_text("# Final Synthesis\nChose 2-line function over factory.\n", encoding="utf-8")
        (oversight / "chronicle.md").write_text(
            "# Chronicle\nFork: function vs factory -> chose function for simplicity; revisit only if stateful plugins become required.\n",
            encoding="utf-8",
        )
        branch_a = st2["history"][0]["leaves"]["probe-a"]["branch"]
        cascade.write_json(
            oversight / "next_wave.json",
            {
                "status": "DONE",
                "active_ref": branch_a,
                "summary": "Delivered minimal greet(name) implementation.",
            },
        )
        cascade.record_review(oversight, "DONE", "Checked probe-a diff against all Charter constraints.")
        done_state = cascade.stage_wave(run_dir)
        self.assertEqual(done_state["status"], "DONE")

        # Hindsight still recovers deleted Wave 0 topic-a content from vault!
        hind = cascade.search_hindsight(run_dir, "alpha-secret-token")
        self.assertIn("alpha-secret-token", hind)

        # 7. Land winning branch into target repo; ensure .context never landed
        cascade.apply_winning_ref(run_dir, cleanup_worktrees=True)
        self.assertIn("def greet(name='world')", (self.repo / "app.py").read_text(encoding="utf-8"))
        self.assertFalse((self.repo / ".context").exists())

    def test_parallel_branch_integration_and_ask_human_amend(self) -> None:
        run_dir = cascade.init_run(self.repo, "Add math_utils.py and str_utils.py.")
        oversight = run_dir / "oversight"

        # Test ASK_HUMAN -> amend recovery
        cascade.write_json(oversight / "next_wave.json", {"status": "ASK_HUMAN", "question": "Should math use floats or Decimal?"})
        cascade.record_review(oversight, "ASK_HUMAN", "Genuine precision fork for billing.")
        paused = cascade.stage_wave(run_dir)
        self.assertEqual(paused["status"], "ASK_HUMAN")

        cascade.amend_charter(run_dir, "Use standard floats for speed and simplicity.")
        resumed = cascade.read_json(run_dir / "state.json")
        self.assertEqual(resumed["status"], "ACTIVE")
        self.assertEqual(resumed["phase"], "oversight")

        # Fan-out two orthogonal files
        cascade.write_json(
            oversight / "next_wave.json",
            {
                "status": "CONTINUE",
                "leaves": [
                    {"id": "math-mod", "mode": "execute", "canon": ["_synthesis.md"], "brief": "Create math_utils.py"},
                    {"id": "str-mod", "mode": "execute", "canon": ["_synthesis.md"], "brief": "Create str_utils.py"},
                ],
            },
        )
        cascade.record_review(oversight, "CONTINUE", "Orthogonal modules.")
        st = cascade.stage_wave(run_dir)

        for lid, fname in [("math-mod", "math_utils.py"), ("str-mod", "str_utils.py")]:
            wt = Path(st["active_leaves"][lid]["worktree"])
            (wt / fname).write_text(f"# {fname}\nOK = True\n", encoding="utf-8")
            (wt / ".context" / "report.md").write_text(f"Created {fname}.\n", encoding="utf-8")
            cascade.record_review(wt, "PASS", f"Imported {fname}")
            st, _ = cascade.complete_leaf(wt)

        b1 = st["history"][0]["leaves"]["math-mod"]["branch"]
        b2 = st["history"][0]["leaves"]["str-mod"]["branch"]
        merged_info = cascade.integrate_branches(run_dir, [b1, b2], label="combined")
        self.assertIn("combined", merged_info)

        cascade.apply_winning_ref(run_dir, cleanup_worktrees=True)
        self.assertTrue((self.repo / "math_utils.py").is_file())
        self.assertTrue((self.repo / "str_utils.py").is_file())

    def test_antigravity_handoff_adapter_and_nongit_sync(self) -> None:
        plain_dir = self.root / "plain-project"
        plain_dir.mkdir()
        (plain_dir / "notes.txt").write_text("seed\n", encoding="utf-8")

        run_dir = cascade.init_run(plain_dir, "Summarize and extend notes.")
        oversight = run_dir / "oversight"

        # Mock Antigravity ConversationService HTTP server
        requests_seen: list[dict] = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                requests_seen.append({"path": self.path, "headers": dict(self.headers), "body": payload})
                resp = json.dumps({"conversation": {"id": f"conv-{len(requests_seen)}"}}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(resp)

            def log_message(self, *_args):
                return

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = {
                "ANTIGRAVITY_LS_ADDRESS": f"127.0.0.1:{port}",
                "ANTIGRAVITY_CSRF_TOKEN": "test-csrf",
                "ANTIGRAVITY_PROJECT_ID": "proj-123",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                cascade.write_json(
                    oversight / "next_wave.json",
                    {
                        "status": "CONTINUE",
                        "leaves": [
                            {"id": "l1", "mode": "explore", "canon": ["_synthesis.md"], "brief": "Check part 1"},
                            {"id": "l2", "mode": "explore", "canon": ["_synthesis.md"], "brief": "Check part 2"},
                        ],
                    },
                )
                cascade.record_review(oversight, "CONTINUE", "Ready to fan out.")
                res_fanout = cascade.handoff_from_workspace(oversight, host="antigravity")
                self.assertEqual(res_fanout["status"], "SPAWNED_LEAVES")
                self.assertEqual(len(requests_seen), 2)

                state = cascade.read_json(run_dir / "state.json")
                wt1 = Path(state["active_leaves"]["l1"]["worktree"])
                wt2 = Path(state["active_leaves"]["l2"]["worktree"])

                # First leaf finishes: barrier holds, no new Oversight conversation yet
                (wt1 / ".context" / "report.md").write_text("Part 1 clear.\n", encoding="utf-8")
                cascade.record_review(wt1, "PASS", "Checked notes.txt")
                r1 = cascade.handoff_from_workspace(wt1, host="antigravity")
                self.assertEqual(r1["status"], "WAITING_FOR_SIBLINGS")
                self.assertEqual(len(requests_seen), 2)

                # Second leaf finishes: barrier trips and spawns exactly ONE Oversight conversation
                (wt2 / "notes.txt").write_text("seed\nextended\n", encoding="utf-8")
                (wt2 / ".context" / "report.md").write_text("Extended notes.txt.\n", encoding="utf-8")
                cascade.record_review(wt2, "PASS", "Verified extended line.")
                r2 = cascade.handoff_from_workspace(wt2, host="antigravity")
                self.assertEqual(r2["status"], "SPAWNED_OVERSIGHT")
                self.assertEqual(len(requests_seen), 3)

            # Verify non-git workspace sync back
            cascade.apply_winning_ref(run_dir, ref=str(wt2))
            self.assertIn("extended", (plain_dir / "notes.txt").read_text(encoding="utf-8"))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
