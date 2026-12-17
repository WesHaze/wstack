#!/usr/bin/env python3
"""Coordinate hard-isolated progressive cascade runs across Codex, Claude, and Antigravity."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

IGNORE_COPY_NAMES = {".git", ".cascades", ".cascade", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv"}
VALID_OVERSIGHT_VERDICTS = {"CONTINUE", "DONE", "ASK_HUMAN"}
VALID_LEAF_VERDICTS = {"PASS"}
VALID_LEAF_MODES = {"explore", "probe", "execute"}


class CascadeError(RuntimeError):
    """Actionable error raised when a cascade invariant or gate fails."""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_hash(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip("-").lower()
    if not cleaned:
        raise CascadeError(f"Invalid identifier: {value!r}")
    return cleaned[:48]


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


@contextmanager
def state_lock(run_dir: Path, timeout_s: float = 15.0):
    lock_path = run_dir / ".state.lock"
    deadline = time.monotonic() + timeout_s
    fd = None
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            os.write(fd, f"{os.getpid()} {utc_now()}\n".encode("utf-8"))
            break
        except FileExistsError:
            try:
                age = time.time() - lock_path.stat().st_mtime
                if age > 60.0:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise CascadeError(f"Timed out waiting for lock {lock_path}")
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def run_git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        raise CascadeError(f"git {' '.join(args)} failed in {cwd}: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc


def detect_git_repo(target_dir: Path) -> tuple[bool, Path, str | None]:
    top = run_git(target_dir, "rev-parse", "--show-toplevel", check=False)
    if top.returncode != 0:
        return False, target_dir.resolve(), None
    repo_root = Path(top.stdout.strip()).resolve()
    head = run_git(repo_root, "rev-parse", "--verify", "HEAD", check=False)
    if head.returncode != 0:
        return False, target_dir.resolve(), None
    return True, repo_root, head.stdout.strip()


def registry_path_for_store(store_base: Path) -> Path:
    return store_base / ".registry.json"


def register_leaf_token(store_base: Path, token: str, run_dir: Path) -> None:
    reg_file = registry_path_for_store(store_base)
    data = read_json(reg_file) if reg_file.is_file() else {"leaves": {}}
    data.setdefault("leaves", {})[token] = str(run_dir.resolve())
    write_json(reg_file, data)


def lookup_leaf_token(store_base: Path, token: str) -> Path:
    reg_file = registry_path_for_store(store_base)
    if not reg_file.is_file():
        raise CascadeError(f"Missing cascade registry at {reg_file}")
    data = read_json(reg_file)
    target = data.get("leaves", {}).get(token)
    if not target:
        raise CascadeError(f"Unknown leaf token: {token}")
    return Path(target).resolve()


def resolve_run_dir(path_arg: str) -> tuple[Path, dict]:
    """Resolve <run-dir> from run root, oversight dir, or decoupled leaf worktree."""
    candidate = Path(path_arg).resolve()
    if (candidate / "state.json").is_file():
        return candidate, read_json(candidate / "state.json")
    if candidate.name == "oversight" and (candidate.parent / "state.json").is_file():
        return candidate.parent, read_json(candidate.parent / "state.json")
    marker = candidate / ".context" / "leaf.json"
    if marker.is_file():
        meta = read_json(marker)
        store_base = candidate.parent.parent
        run_dir = lookup_leaf_token(store_base, meta["leaf_token"])
        return run_dir, read_json(run_dir / "state.json")
    raise CascadeError(f"Could not locate cascade run state from {candidate}")


def verify_charter_unlocked(run_dir: Path, state: dict) -> str:
    charter_path = run_dir / "oversight" / "charter.md"
    if not charter_path.is_file():
        raise CascadeError(f"Missing charter file: {charter_path}")
    text = charter_path.read_text(encoding="utf-8")
    actual = canonical_hash(text)
    expected = state.get("charter_sha256")
    if actual != expected:
        raise CascadeError(
            "Charter integrity check failed: oversight/charter.md was modified directly. "
            "Restore charter.md and use `cascade.py amend` only for authentic human amendments."
        )
    return text


def detect_host(requested: str) -> str:
    if requested and requested != "auto":
        return requested
    if os.environ.get("ANTIGRAVITY_LS_ADDRESS") and os.environ.get("ANTIGRAVITY_CSRF_TOKEN"):
        return "antigravity"
    if shutil.which("codex"):
        return "codex"
    if shutil.which("claude"):
        return "claude"
    raise CascadeError("Could not auto-detect Codex, Claude, or Antigravity; pass --host explicitly.")


def skill_root() -> Path:
    return Path(__file__).resolve().parent.parent


def cascade_cli_cmd() -> str:
    py_exe = sys.executable or "python"
    return f'"{py_exe}" "{Path(__file__).resolve()}"'


def load_prompt_template(name: str, **values: object) -> str:
    template_path = skill_root() / "prompts" / name
    if not template_path.is_file():
        raise CascadeError(f"Missing prompt template: {template_path}")
    raw = template_path.read_text(encoding="utf-8")
    for key, val in values.items():
        raw = raw.replace("{" + key + "}", str(val))
    return raw


def write_oversight_reviewer_prompt(oversight_dir: Path, wave_num: int) -> Path:
    rendered = load_prompt_template("review-oversight.md", wave=wave_num, workspace=oversight_dir)
    out = oversight_dir / "reviewer-prompt.md"
    out.write_text(rendered, encoding="utf-8")
    return out


def init_run(
    target_dir: Path,
    charter_text: str,
    run_dir: Path | None = None,
    max_waves: int = 10,
) -> Path:
    target_dir = target_dir.resolve()
    if not target_dir.is_dir():
        raise CascadeError(f"Target directory does not exist: {target_dir}")
    charter_clean = charter_text.strip()
    if not charter_clean:
        raise CascadeError("Charter text cannot be empty.")

    is_git, repo_root, head_sha = detect_git_repo(target_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    short_hash = canonical_hash(f"{target_dir}:{stamp}:{os.getpid()}")[:8]
    run_id = f"{slugify(target_dir.name)}-{stamp}-{short_hash}"

    if run_dir is None:
        store_base = (target_dir.parent / ".cascades").resolve()
        run_dir = (store_base / ".runs" / run_id).resolve()
    else:
        run_dir = run_dir.resolve()
        store_base = run_dir.parent

    try:
        run_dir.relative_to(repo_root if is_git else target_dir)
        raise CascadeError(
            f"Hard isolation requires --run-dir outside the target workspace ({repo_root if is_git else target_dir}); got {run_dir}"
        )
    except ValueError:
        pass

    oversight = run_dir / "oversight"
    (oversight / "canon").mkdir(parents=True, exist_ok=True)
    (oversight / "inbox").mkdir(parents=True, exist_ok=True)
    (oversight / "vault").mkdir(parents=True, exist_ok=True)
    (store_base / "workspaces").mkdir(parents=True, exist_ok=True)

    formatted_charter = (
        f"# Charter\n\n"
        f"Created: {utc_now()}\n"
        f"Target Workspace: {target_dir}\n\n"
        f"## Original Request & Constraints\n\n"
        f"{charter_clean}\n"
    )
    (oversight / "charter.md").write_text(formatted_charter, encoding="utf-8")

    (oversight / "chronicle.md").write_text(
        "# Decision & Hindsight Chronicle\n\n"
        "Record consequential forks (options, simplicity/economics tie-breaker, and revisit trigger), "
        "active assumptions, and falsified dead ends in clear natural language.\n",
        encoding="utf-8",
    )
    (oversight / "canon" / "_synthesis.md").write_text(
        "# Project Synthesis\n\n"
        "No discovery wave has run yet. Establish direct observations, binding constraints, "
        "competing explanations, and the highest-leverage first wave.\n",
        encoding="utf-8",
    )

    state = {
        "run_id": run_id,
        "store_base": str(store_base),
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "target_dir": str(target_dir),
        "repo_root": str(repo_root),
        "is_git": is_git,
        "initial_ref": head_sha,
        "active_ref": head_sha,
        "charter_sha256": canonical_hash(formatted_charter),
        "wave": 0,
        "max_waves": max_waves,
        "phase": "oversight",
        "status": "ACTIVE",
        "question_for_human": None,
        "active_leaves": {},
        "history": [],
    }
    write_json(run_dir / "state.json", state)
    write_oversight_reviewer_prompt(oversight, 0)
    return run_dir


def amend_charter(run_dir: Path, note: str, author: str = "Human") -> None:
    clean_note = note.strip()
    if not clean_note:
        raise CascadeError("Amendment note cannot be empty.")
    with state_lock(run_dir):
        state = read_json(run_dir / "state.json")
        current = verify_charter_unlocked(run_dir, state)
        updated = (
            current.rstrip()
            + f"\n\n## {author} Amendment ({utc_now()})\n\n"
            + clean_note
            + "\n"
        )
        (run_dir / "oversight" / "charter.md").write_text(updated, encoding="utf-8")
        state["charter_sha256"] = canonical_hash(updated)
        if state.get("status") == "ASK_HUMAN":
            state["status"] = "ACTIVE"
            state["phase"] = "oversight"
            state["question_for_human"] = None
        state["updated_at"] = utc_now()
        write_json(run_dir / "state.json", state)


def record_review(workspace: Path, verdict: str, checked: str, notes: str = "") -> Path:
    workspace = workspace.resolve()
    verdict = verdict.strip().upper()
    checked = checked.strip()
    if not checked:
        raise CascadeError("--checked must describe the primary evidence or check reproduced by the reviewer.")

    if (workspace / "charter.md").is_file() and (workspace / "canon").is_dir():
        run_dir, state = resolve_run_dir(str(workspace))
        verify_charter_unlocked(run_dir, state)
        if verdict not in VALID_OVERSIGHT_VERDICTS:
            raise CascadeError(f"Oversight review verdict must be one of {sorted(VALID_OVERSIGHT_VERDICTS)}; got {verdict}")
        payload = {
            "role": "oversight",
            "wave": state["wave"],
            "verdict": verdict,
            "evidence_checked": checked,
            "notes": notes.strip(),
            "reviewed_at": utc_now(),
        }
        out = workspace / "review.json"
        write_json(out, payload)
        return out

    leaf_marker = workspace / ".context" / "leaf.json"
    if leaf_marker.is_file():
        meta = read_json(leaf_marker)
        run_dir, state = resolve_run_dir(str(workspace))
        verify_charter_unlocked(run_dir, state)
        if verdict not in VALID_LEAF_VERDICTS:
            raise CascadeError(f"Leaf review verdict must be one of {sorted(VALID_LEAF_VERDICTS)}; got {verdict}")
        payload = {
            "role": "leaf",
            "wave": meta["wave"],
            "leaf_id": meta["leaf_id"],
            "verdict": verdict,
            "evidence_checked": checked,
            "notes": notes.strip(),
            "reviewed_at": utc_now(),
        }
        out = workspace / ".context" / "review.json"
        write_json(out, payload)
        return out

    raise CascadeError(f"Workspace {workspace} is neither an oversight folder nor a staged leaf worktree.")


def snapshot_oversight_to_vault(run_dir: Path, wave_num: int) -> Path:
    oversight = run_dir / "oversight"
    dest = oversight / "vault" / f"wave-{wave_num:02d}"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for sub in ("canon", "inbox"):
        src_dir = oversight / sub
        if src_dir.is_dir():
            shutil.copytree(src_dir, dest / sub)
    for fname in ("chronicle.md", "review.json", "next_wave.json"):
        src_file = oversight / fname
        if src_file.is_file():
            shutil.copy2(src_file, dest / fname)
    return dest


def copy_isolated_workspace(src: Path, dst: Path) -> None:
    def _ignore(_dir: str, names: list[str]) -> set[str]:
        return {n for n in names if n in IGNORE_COPY_NAMES}

    shutil.copytree(src, dst, ignore=_ignore, dirs_exist_ok=True)


def add_worktree_git_exclude(worktree_dir: Path, pattern: str) -> None:
    res = run_git(worktree_dir, "rev-parse", "--git-path", "info/exclude", check=False)
    if res.returncode != 0:
        return
    exclude_path = Path(res.stdout.strip())
    if not exclude_path.is_absolute():
        exclude_path = (worktree_dir / exclude_path).resolve()
    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude_path.read_text(encoding="utf-8") if exclude_path.is_file() else ""
    lines = {line.strip() for line in existing.splitlines()}
    if pattern not in lines:
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        exclude_path.write_text(existing + f"{prefix}{pattern}\n", encoding="utf-8")


def stage_leaf_worktree(run_dir: Path, state: dict, wave_num: int, leaf_spec: dict) -> dict:
    leaf_id = slugify(leaf_spec["id"])
    mode = leaf_spec.get("mode", "explore").strip().lower()
    if mode not in VALID_LEAF_MODES:
        raise CascadeError(f"Leaf {leaf_id}: mode must be one of {sorted(VALID_LEAF_MODES)}; got {mode!r}")

    brief_text = leaf_spec.get("brief", "").strip()
    if not brief_text:
        raise CascadeError(f"Leaf {leaf_id}: brief cannot be empty.")

    canon_files = leaf_spec.get("canon", ["_synthesis.md"])
    if not isinstance(canon_files, list) or not canon_files:
        raise CascadeError(f"Leaf {leaf_id}: canon must be a non-empty list of filenames in oversight/canon/.")

    canon_root = (run_dir / "oversight" / "canon").resolve()
    resolved_canon: list[Path] = []
    for rel_name in canon_files:
        if "/" in rel_name or "\\" in rel_name or ".." in rel_name:
            raise CascadeError(f"Leaf {leaf_id}: canon filename must be a plain file in oversight/canon/: {rel_name!r}")
        candidate = (canon_root / rel_name).resolve()
        if candidate.parent != canon_root or not candidate.is_file():
            raise CascadeError(f"Leaf {leaf_id}: canon file does not exist in oversight/canon/: {rel_name!r}")
        resolved_canon.append(candidate)

    store_base = Path(state["store_base"]).resolve()
    leaf_token = canonical_hash(f"{state['run_id']}:{wave_num}:{leaf_id}:{utc_now()}:{os.urandom(8).hex()}")[:16]
    wt_dir = (store_base / "workspaces" / f"w{wave_num:02d}-{leaf_id}-{leaf_token[:6]}").resolve()
    if wt_dir.exists():
        raise CascadeError(f"Worktree directory already exists: {wt_dir}")

    branch_name = None
    base_ref = leaf_spec.get("base_ref") or state.get("active_ref")
    if state["is_git"]:
        repo_root = Path(state["repo_root"])
        branch_name = f"cascade/{state['run_id']}/w{wave_num:02d}-{leaf_id}"
        run_git(repo_root, "worktree", "add", "-b", branch_name, str(wt_dir), str(base_ref))
        add_worktree_git_exclude(wt_dir, "/.context/")
        add_worktree_git_exclude(wt_dir, ".context/")
    else:
        wt_dir.mkdir(parents=True, exist_ok=True)
        copy_isolated_workspace(Path(state["target_dir"]), wt_dir)

    register_leaf_token(store_base, leaf_token, run_dir)

    ctx_dir = wt_dir / ".context"
    (ctx_dir / "canon").mkdir(parents=True, exist_ok=True)
    shutil.copy2(run_dir / "oversight" / "charter.md", ctx_dir / "charter.md")
    for cfile in resolved_canon:
        shutil.copy2(cfile, ctx_dir / "canon" / cfile.name)

    formatted_brief = (
        f"# Leaf Mission — Wave {wave_num} (`{leaf_id}`)\n\n"
        f"Mode: `{mode}`\n"
        f"Projected Canon: {', '.join(f'`.context/canon/{c.name}`' for c in resolved_canon)}\n\n"
        f"## Assignment\n\n"
        f"{brief_text}\n"
    )
    (ctx_dir / "brief.md").write_text(formatted_brief, encoding="utf-8")
    leaf_rev = load_prompt_template("review-leaf.md", leaf_id=leaf_id, wave=wave_num, workspace=wt_dir)
    (ctx_dir / "reviewer-prompt.md").write_text(leaf_rev, encoding="utf-8")

    public_leaf_meta = {
        "leaf_token": leaf_token,
        "wave": wave_num,
        "leaf_id": leaf_id,
        "mode": mode,
        "canon": [c.name for c in resolved_canon],
        "staged_at": utc_now(),
    }
    write_json(ctx_dir / "leaf.json", public_leaf_meta)

    internal_meta = {
        **public_leaf_meta,
        "run_id": state["run_id"],
        "worktree": str(wt_dir),
        "branch": branch_name,
        "base_ref": base_ref,
        "status": "RUNNING",
    }
    return internal_meta


def stage_wave(run_dir: Path, spec_path: Path | None = None) -> dict:
    with state_lock(run_dir):
        state = read_json(run_dir / "state.json")
        verify_charter_unlocked(run_dir, state)
        if state["phase"] != "oversight":
            raise CascadeError(f"Cannot stage wave while phase is {state['phase']!r} (finish active leaves first).")

        oversight = run_dir / "oversight"
        review_path = oversight / "review.json"
        if not review_path.is_file():
            raise CascadeError("Missing oversight/review.json. Run independent review and `record-review` before staging.")
        review = read_json(review_path)
        if review.get("wave") != state["wave"]:
            raise CascadeError(f"Stale oversight review (expected wave {state['wave']}, got {review.get('wave')}).")

        spec_file = spec_path.resolve() if spec_path else (oversight / "next_wave.json")
        if not spec_file.is_file():
            raise CascadeError(f"Missing wave specification: {spec_file}")
        spec = read_json(spec_file)

        action = spec.get("status", "CONTINUE").strip().upper()
        if action not in VALID_OVERSIGHT_VERDICTS:
            raise CascadeError(f"next_wave.json status must be one of {sorted(VALID_OVERSIGHT_VERDICTS)}; got {action!r}")
        if review.get("verdict") != action:
            raise CascadeError(
                f"Oversight review verdict ({review.get('verdict')}) does not match next_wave.json status ({action})."
            )

        if spec.get("active_ref"):
            if state["is_git"]:
                run_git(Path(state["repo_root"]), "rev-parse", "--verify", str(spec["active_ref"]))
            state["active_ref"] = str(spec["active_ref"])

        snapshot_oversight_to_vault(run_dir, state["wave"])

        if action == "DONE":
            state["status"] = "DONE"
            state["phase"] = "done"
            state["summary"] = spec.get("summary", "").strip()
            state["updated_at"] = utc_now()
            write_json(run_dir / "state.json", state)
            return state

        if action == "ASK_HUMAN":
            question = spec.get("question", "").strip()
            if not question:
                raise CascadeError("next_wave.json with status ASK_HUMAN must include a non-empty `question`.")
            state["status"] = "ASK_HUMAN"
            state["phase"] = "blocked_human"
            state["question_for_human"] = question
            state["updated_at"] = utc_now()
            write_json(run_dir / "state.json", state)
            return state

        next_wave_num = state["wave"] + 1
        if next_wave_num > state["max_waves"]:
            raise CascadeError(
                f"Wave budget ({state['max_waves']}) reached. Pause for human confirmation or raise max_waves."
            )

        leaves_spec = spec.get("leaves", [])
        if not isinstance(leaves_spec, list) or not leaves_spec:
            raise CascadeError("next_wave.json with status CONTINUE must provide a non-empty `leaves` list.")

        seen_ids: set[str] = set()
        for item in leaves_spec:
            lid = slugify(item["id"])
            if lid in seen_ids:
                raise CascadeError(f"Duplicate leaf id in wave {next_wave_num}: {lid}")
            seen_ids.add(lid)

        # Clear inbox and stale control files for the upcoming wave
        for old_report in (oversight / "inbox").glob("*"):
            if old_report.is_file():
                old_report.unlink()
        review_path.unlink(missing_ok=True)
        if spec_file == (oversight / "next_wave.json"):
            spec_file.unlink(missing_ok=True)

        staged_leaves: dict[str, dict] = {}
        for item in leaves_spec:
            meta = stage_leaf_worktree(run_dir, state, next_wave_num, item)
            staged_leaves[meta["leaf_id"]] = meta

        state["wave"] = next_wave_num
        state["phase"] = "leaves"
        state["status"] = "ACTIVE"
        state["active_leaves"] = staged_leaves
        state["updated_at"] = utc_now()
        write_json(run_dir / "state.json", state)
        return state


def complete_leaf(worktree_dir: Path) -> tuple[dict, bool]:
    """Validate leaf artifacts, commit git worktree changes if any, copy report to oversight inbox.

    Returns (updated_state, all_leaves_finished).
    """
    worktree_dir = worktree_dir.resolve()
    marker_path = worktree_dir / ".context" / "leaf.json"
    if not marker_path.is_file():
        raise CascadeError(f"Not a staged leaf worktree: {worktree_dir}")
    public_meta = read_json(marker_path)
    run_dir, _ = resolve_run_dir(str(worktree_dir))

    report_path = worktree_dir / ".context" / "report.md"
    if not report_path.is_file() or not report_path.read_text(encoding="utf-8").strip():
        raise CascadeError(f"Leaf {public_meta['leaf_id']} is missing non-empty .context/report.md")

    review_path = worktree_dir / ".context" / "review.json"
    if not review_path.is_file():
        raise CascadeError(f"Leaf {public_meta['leaf_id']} is missing .context/review.json (run independent review first).")
    review = read_json(review_path)
    if review.get("verdict") != "PASS":
        raise CascadeError(f"Leaf {public_meta['leaf_id']} review verdict is not PASS: {review.get('verdict')}")

    commit_sha = None
    diff_stat = ""
    with state_lock(run_dir):
        state = read_json(run_dir / "state.json")
        verify_charter_unlocked(run_dir, state)
        leaf_id = public_meta["leaf_id"]
        if state["phase"] != "leaves" or leaf_id not in state["active_leaves"]:
            raise CascadeError(f"Leaf {leaf_id} is not active in wave {state['wave']}.")
        meta = state["active_leaves"][leaf_id]

        if state["is_git"]:
            add_worktree_git_exclude(worktree_dir, "/.context/")
            add_worktree_git_exclude(worktree_dir, ".context/")
            status_out = run_git(worktree_dir, "status", "--porcelain").stdout.strip()
            if status_out:
                run_git(worktree_dir, "add", "-A")
                # Ensure .context is never staged even if force-added
                run_git(worktree_dir, "reset", "-q", "HEAD", "--", ".context", check=False)
                staged_check = run_git(worktree_dir, "status", "--porcelain").stdout.strip()
                if staged_check:
                    run_git(
                        worktree_dir,
                        "-c",
                        "user.name=Progressive Cascade",
                        "-c",
                        "user.email=cascade@local",
                        "commit",
                        "-m",
                        f"cascade({meta['leaf_id']}): wave {meta['wave']} {meta['mode']}",
                    )
            commit_sha = run_git(worktree_dir, "rev-parse", "HEAD").stdout.strip()
            if meta.get("base_ref"):
                diff_stat = run_git(worktree_dir, "diff", "--stat", f"{meta['base_ref']}..{commit_sha}", check=False).stdout.strip()

        report_body = report_path.read_text(encoding="utf-8").strip()
        git_header = ""
        if state["is_git"]:
            git_header = (
                f"- Git Branch: `{meta['branch']}`\n"
                f"- Base Ref: `{meta['base_ref']}`\n"
                f"- Head Commit: `{commit_sha}`\n"
                f"- Diff Summary:\n\n```text\n{diff_stat or '(no tracked file edits)'}\n```\n"
            )

        inbox_doc = (
            f"# Wave {meta['wave']} Leaf Report — `{leaf_id}`\n\n"
            f"- Mode: `{meta['mode']}`\n"
            f"- Completed: {utc_now()}\n"
            f"- Projected Canon: {', '.join(f'`{c}`' for c in meta['canon'])}\n"
            f"- Reviewer Check: {review['evidence_checked']}\n"
            f"{git_header}\n"
            f"---\n\n"
            f"{report_body}\n"
        )
        inbox_file = run_dir / "oversight" / "inbox" / f"w{meta['wave']:02d}-{leaf_id}.md"
        inbox_file.write_text(inbox_doc, encoding="utf-8")

        leaf_record = state["active_leaves"][leaf_id]
        leaf_record["status"] = "COMPLETED"
        leaf_record["completed_at"] = utc_now()
        leaf_record["commit"] = commit_sha
        leaf_record["inbox_report"] = str(inbox_file)

        all_done = all(item["status"] == "COMPLETED" for item in state["active_leaves"].values())
        if all_done:
            state["history"].append(
                {
                    "wave": state["wave"],
                    "leaves": state["active_leaves"],
                    "completed_at": utc_now(),
                }
            )
            state["active_leaves"] = {}
            state["phase"] = "oversight"
            write_oversight_reviewer_prompt(run_dir / "oversight", state["wave"])

        state["updated_at"] = utc_now()
        write_json(run_dir / "state.json", state)
        return state, all_done


def integrate_branches(run_dir: Path, refs: list[str], label: str = "integrated") -> str:
    """Merge multiple compatible leaf branches onto a clean integration branch inside a temporary worktree."""
    with state_lock(run_dir):
        state = read_json(run_dir / "state.json")
        verify_charter_unlocked(run_dir, state)
        if not state["is_git"]:
            raise CascadeError("integrate-branches requires a git repository target.")
        if len(refs) < 2:
            raise CascadeError("Provide at least two git refs/branches to integrate.")

        repo_root = Path(state["repo_root"])
        store_base = Path(state["store_base"]).resolve()
        branch_name = f"cascade/{state['run_id']}/w{state['wave']:02d}-{slugify(label)}"
        tmp_wt = store_base / "workspaces" / f"_integrate_w{state['wave']:02d}_{slugify(label)}"
        if tmp_wt.exists():
            run_git(repo_root, "worktree", "remove", "--force", str(tmp_wt), check=False)
            shutil.rmtree(tmp_wt, ignore_errors=True)

        run_git(repo_root, "worktree", "add", "-b", branch_name, str(tmp_wt), refs[0])
        try:
            for extra_ref in refs[1:]:
                proc = run_git(
                    tmp_wt,
                    "-c",
                    "user.name=Progressive Cascade",
                    "-c",
                    "user.email=cascade@local",
                    "merge",
                    "--no-edit",
                    extra_ref,
                    check=False,
                )
                if proc.returncode != 0:
                    run_git(tmp_wt, "merge", "--abort", check=False)
                    raise CascadeError(
                        f"Merge conflict integrating {extra_ref} onto {branch_name}. "
                        "Dispatch a dedicated execute/combine leaf to reconcile conflicting edits."
                    )
            merged_sha = run_git(tmp_wt, "rev-parse", "HEAD").stdout.strip()
        finally:
            run_git(repo_root, "worktree", "remove", "--force", str(tmp_wt), check=False)
            shutil.rmtree(tmp_wt, ignore_errors=True)

        state["active_ref"] = branch_name
        state["updated_at"] = utc_now()
        write_json(run_dir / "state.json", state)
        return f"{branch_name} ({merged_sha})"


def search_hindsight(run_dir: Path, query: str = "") -> str:
    oversight = run_dir / "oversight"
    needle = query.strip().lower()
    matches: list[str] = []
    search_roots = [oversight / "chronicle.md", oversight / "vault"]
    files: list[Path] = []
    for root in search_roots:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            files.extend(sorted(p for p in root.rglob("*") if p.is_file()))

    for fpath in files:
        rel = fpath.relative_to(oversight)
        text = fpath.read_text(encoding="utf-8", errors="replace")
        if not needle:
            first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            matches.append(f"{rel}: {first_line[:100]}")
            continue
        for idx, line in enumerate(text.splitlines(), start=1):
            if needle in line.lower():
                matches.append(f"{rel}:{idx}: {line.strip()}")
    return "\n".join(matches) if matches else "No hindsight matches."


def apply_winning_ref(run_dir: Path, ref: str | None = None, cleanup_worktrees: bool = False) -> str:
    """Merge the winning cascade git ref (or sync winning non-git workspace) back into the target directory."""
    with state_lock(run_dir):
        state = read_json(run_dir / "state.json")
        verify_charter_unlocked(run_dir, state)
        if not state["is_git"]:
            if not ref:
                raise CascadeError("For non-git targets, pass --ref <winning-worktree-path> to sync changes back.")
            src_wt = Path(ref).resolve()
            if not src_wt.is_dir():
                raise CascadeError(f"Winning workspace directory not found: {src_wt}")
            dst_dir = Path(state["target_dir"]).resolve()

            def _ignore(_dir: str, names: list[str]) -> set[str]:
                return {n for n in names if n in IGNORE_COPY_NAMES or n == ".context"}

            shutil.copytree(src_wt, dst_dir, ignore=_ignore, dirs_exist_ok=True)
            return f"Synced winning workspace {src_wt} into {dst_dir}"

        repo_root = Path(state["repo_root"])
        chosen_ref = ref or state.get("active_ref")
        if not chosen_ref:
            raise CascadeError("No winning git ref specified or recorded in active_ref.")

        dirty = run_git(repo_root, "status", "--porcelain").stdout.strip()
        if dirty:
            raise CascadeError(f"Target repository {repo_root} has uncommitted changes; clean or stash before applying.")

        if cleanup_worktrees:
            for wave_entry in state.get("history", []):
                for leaf_info in wave_entry.get("leaves", {}).values():
                    wt_path = Path(leaf_info["worktree"])
                    if wt_path.exists():
                        run_git(repo_root, "worktree", "remove", "--force", str(wt_path), check=False)
                        shutil.rmtree(wt_path, ignore_errors=True)
            run_git(repo_root, "worktree", "prune", check=False)

        run_git(
            repo_root,
            "-c",
            "user.name=Progressive Cascade",
            "-c",
            "user.email=cascade@local",
            "merge",
            "--no-edit",
            chosen_ref,
        )
        head_sha = run_git(repo_root, "rev-parse", "HEAD").stdout.strip()
        return f"Merged {chosen_ref} into {repo_root} at {head_sha}"


def build_oversight_prompt(run_dir: Path, state: dict) -> str:
    oversight = (run_dir / "oversight").resolve()
    write_oversight_reviewer_prompt(oversight, state["wave"])
    return load_prompt_template(
        "oversight.md",
        wave=state["wave"],
        workspace=oversight,
        cascade_cmd=cascade_cli_cmd(),
    )


def build_leaf_prompt(leaf_meta: dict) -> str:
    wt = Path(leaf_meta["worktree"]).resolve()
    mode = leaf_meta["mode"]
    return load_prompt_template(
        f"{mode}.md",
        leaf_id=leaf_meta["leaf_id"],
        wave=leaf_meta["wave"],
        workspace=wt,
        cascade_cmd=cascade_cli_cmd(),
    )


def render_workspace_prompt(workspace: Path, reviewer: bool = False) -> str:
    workspace = workspace.resolve()
    if (workspace / "state.json").is_file():
        workspace = workspace / "oversight"

    if (workspace / "charter.md").is_file() and (workspace / "canon").is_dir():
        run_dir, state = resolve_run_dir(str(workspace))
        verify_charter_unlocked(run_dir, state)
        if reviewer:
            return load_prompt_template("review-oversight.md", wave=state["wave"], workspace=workspace)
        return build_oversight_prompt(run_dir, state)

    marker = workspace / ".context" / "leaf.json"
    if marker.is_file():
        meta = read_json(marker)
        run_dir, state = resolve_run_dir(str(workspace))
        verify_charter_unlocked(run_dir, state)
        if reviewer:
            return load_prompt_template(
                "review-leaf.md",
                leaf_id=meta["leaf_id"],
                wave=meta["wave"],
                workspace=workspace,
            )
        return load_prompt_template(
            f"{meta['mode']}.md",
            leaf_id=meta["leaf_id"],
            wave=meta["wave"],
            workspace=workspace,
            cascade_cmd=cascade_cli_cmd(),
        )

    raise CascadeError(f"Workspace {workspace} is neither an oversight folder nor a staged leaf workspace.")


def spawn_session(
    host: str,
    workspace: Path,
    prompt: str,
    title: str,
    run_dir: Path,
    extra_args: list[str] | None = None,
) -> dict:
    host = detect_host(host)
    extra = list(extra_args or [])

    if host == "codex":
        env_args = shlex.split(os.environ.get("CASCADE_CODEX_ARGS", ""))
        cmd = [
            "codex",
            "exec",
            "--cd",
            str(workspace),
            "--sandbox",
            "workspace-write",
            "--skip-git-repo-check",
            *env_args,
            *extra,
            prompt,
        ]
        proc = subprocess.run(cmd, cwd=str(workspace))
        if proc.returncode != 0:
            raise CascadeError(f"codex exec failed with exit code {proc.returncode} in {workspace}")
        return {"host": "codex", "mode": "sync", "workspace": str(workspace)}

    if host == "claude":
        env_args = shlex.split(os.environ.get("CASCADE_CLAUDE_ARGS", ""))
        cmd = [
            "claude",
            "-p",
            prompt,
            "--permission-mode",
            "acceptEdits",
            *env_args,
            *extra,
        ]
        proc = subprocess.run(cmd, cwd=str(workspace))
        if proc.returncode != 0:
            raise CascadeError(f"claude -p failed with exit code {proc.returncode} in {workspace}")
        return {"host": "claude", "mode": "sync", "workspace": str(workspace)}

    if host == "antigravity":
        addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS")
        token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
        if not addr or not token:
            raise CascadeError("ANTIGRAVITY_LS_ADDRESS and ANTIGRAVITY_CSRF_TOKEN are required for host=antigravity.")
        state = read_json(run_dir / "state.json")
        py_exe = sys.executable or "python"
        script_path = Path(__file__).resolve()
        handoff_tail = (
            f"\n\n6. Once `record-review` succeeds, trigger automatic session handoff as your final step:\n"
            f"   `\"{py_exe}\" \"{script_path}\" handoff \"{workspace}\" --host antigravity`\n"
        )
        body: dict = {
            "title": title,
            "tags": ["progressive-cascade", state["run_id"]],
            "prompt": [{"text": prompt + handoff_tail}],
        }
        project_id = os.environ.get("ANTIGRAVITY_PROJECT_ID")
        if project_id:
            body["projectId"] = project_id
        model = os.environ.get("CASCADE_ANTIGRAVITY_MODEL")
        if model:
            body["model"] = model

        req = urllib.request.Request(
            f"http://{addr}/product.v1.ConversationService/CreateConversation",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Connect-Protocol-Version": "1",
                "x-antigravity-csrf-token": token,
            },
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=15) as resp:
                resp_data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise CascadeError(f"Antigravity CreateConversation request failed: {exc}") from exc
        conv_id = resp_data.get("conversation", {}).get("id")
        return {"host": "antigravity", "mode": "async", "conversation_id": conv_id, "workspace": str(workspace)}

    raise CascadeError(f"Unsupported host adapter: {host!r} (expected codex, claude, or antigravity)")


def handoff_from_workspace(workspace: Path, host: str = "auto") -> dict:
    """Async/relay session handoff entrypoint used at the end of a reviewed session."""
    workspace = workspace.resolve()
    resolved_host = detect_host(host)

    if (workspace / "charter.md").is_file() and (workspace / "canon").is_dir():
        run_dir, _ = resolve_run_dir(str(workspace))
        state = stage_wave(run_dir)
        if state["status"] in {"DONE", "ASK_HUMAN"}:
            return {"status": state["status"], "wave": state["wave"], "question": state.get("question_for_human")}
        spawned = []
        for leaf_id, meta in state["active_leaves"].items():
            res = spawn_session(
                resolved_host,
                Path(meta["worktree"]),
                build_leaf_prompt(meta),
                f"[Cascade W{state['wave']} Leaf] {leaf_id}",
                run_dir,
            )
            spawned.append(res)
        return {"status": "SPAWNED_LEAVES", "wave": state["wave"], "spawned": spawned}

    if (workspace / ".context" / "leaf.json").is_file():
        run_dir, _ = resolve_run_dir(str(workspace))
        state, all_done = complete_leaf(workspace)
        if not all_done:
            remaining = [k for k, v in state["active_leaves"].items() if v["status"] != "COMPLETED"]
            return {"status": "WAITING_FOR_SIBLINGS", "wave": state["wave"], "remaining": remaining}
        res = spawn_session(
            resolved_host,
            run_dir / "oversight",
            build_oversight_prompt(run_dir, state),
            f"[Cascade W{state['wave']} Compress] Oversight",
            run_dir,
        )
        return {"status": "SPAWNED_OVERSIGHT", "wave": state["wave"], "spawned": res}

    raise CascadeError(f"Cannot handoff from unrecognized workspace: {workspace}")


def run_loop(run_dir: Path, host: str = "auto", max_parallel: int = 4) -> dict:
    """Drive Codex, Claude, or Antigravity through Compress <-> Leaf waves until DONE or ASK_HUMAN."""
    resolved_host = detect_host(host)
    if resolved_host == "antigravity":
        run_dir, state = resolve_run_dir(str(run_dir))
        if state["phase"] == "oversight":
            return spawn_session(
                resolved_host,
                run_dir / "oversight",
                build_oversight_prompt(run_dir, state),
                f"[Cascade W{state['wave']} Compress] Oversight",
                run_dir,
            )
        spawned = []
        for leaf_id, meta in state["active_leaves"].items():
            if meta["status"] != "COMPLETED":
                spawned.append(
                    spawn_session(
                        resolved_host,
                        Path(meta["worktree"]),
                        build_leaf_prompt(meta),
                        f"[Cascade W{state['wave']} Leaf] {leaf_id}",
                        run_dir,
                    )
                )
        return {"status": "DISPATCHED", "host": resolved_host, "spawned": spawned}

    while True:
        run_dir, state = resolve_run_dir(str(run_dir))
        verify_charter_unlocked(run_dir, state)
        if state["status"] in {"DONE", "ASK_HUMAN"}:
            return state

        if state["phase"] == "oversight":
            print(f"[Wave {state['wave']} | Oversight] Re-evaluating canon and planning next move...", file=sys.stderr, flush=True)
            spawn_session(
                resolved_host,
                run_dir / "oversight",
                build_oversight_prompt(run_dir, state),
                f"[Cascade W{state['wave']} Compress] Oversight",
                run_dir,
            )
            state = stage_wave(run_dir)
            if state["status"] == "DONE":
                print(f"[Wave {state['wave']} | Done] {state.get('summary') or 'All Charter obligations verified.'}", file=sys.stderr, flush=True)
                return state
            if state["status"] == "ASK_HUMAN":
                print(f"[Wave {state['wave']} | Human Decision Needed] {state.get('question_for_human')}", file=sys.stderr, flush=True)
                return state
            staged_desc = ", ".join(f"{k} ({v['mode']})" for k, v in state["active_leaves"].items())
            print(f"[Wave {state['wave']} | Staged] {staged_desc}", file=sys.stderr, flush=True)

        elif state["phase"] == "leaves":
            pending = [meta for meta in state["active_leaves"].values() if meta["status"] != "COMPLETED"]
            workers = max(1, min(max_parallel, len(pending)))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {
                    pool.submit(
                        spawn_session,
                        resolved_host,
                        Path(meta["worktree"]),
                        build_leaf_prompt(meta),
                        f"[Cascade W{state['wave']} Leaf] {meta['leaf_id']}",
                        run_dir,
                    ): meta
                    for meta in pending
                }
                for fut in as_completed(futures):
                    meta = futures[fut]
                    fut.result()
                    complete_leaf(Path(meta["worktree"]))
                    print(f"[Wave {meta['wave']} | Leaf Verified] {meta['leaf_id']} ({meta['mode']})", file=sys.stderr, flush=True)
        else:
            return state


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize an external hard-isolated cascade store.")
    p_init.add_argument("target_dir", help="Target repository or project directory.")
    grp = p_init.add_mutually_exclusive_group(required=True)
    grp.add_argument("--charter", help="Verbatim user request and constraints.")
    grp.add_argument("--charter-file", help="Path to file containing the verbatim user request.")
    p_init.add_argument("--run-dir", help="Explicit external run directory (must sit outside target_dir).")
    p_init.add_argument("--max-waves", type=int, default=10, help="Maximum waves before requiring human check-in.")

    p_verify = sub.add_parser("verify-charter", help="Verify SHA-256 integrity of oversight/charter.md.")
    p_verify.add_argument("path", help="Run root, oversight folder, or leaf worktree.")

    p_amend = sub.add_parser("amend", help="Append an authentic human decision/amendment to charter.md.")
    p_amend.add_argument("run_dir", help="Run root or oversight folder.")
    p_amend.add_argument("--note", required=True, help="Human clarification or decision to record.")

    p_rev = sub.add_parser("record-review", help="Record an independent Reviewer subagent verdict.")
    p_rev.add_argument("workspace", help="Oversight folder or leaf worktree.")
    p_rev.add_argument("--verdict", required=True, help="PASS (for leaf) or CONTINUE|DONE|ASK_HUMAN (for oversight).")
    p_rev.add_argument("--checked", required=True, help="Reproduced check or primary evidence inspected.")
    p_rev.add_argument("--notes", default="", help="Optional review notes.")

    p_stage = sub.add_parser("stage-wave", help="Archive current canon to vault and stage hard-isolated leaf worktrees.")
    p_stage.add_argument("run_dir", help="Run root or oversight folder.")
    p_stage.add_argument("--spec", help="Optional path to next_wave.json (defaults to oversight/next_wave.json).")

    p_comp = sub.add_parser("complete-leaf", help="Validate leaf report+review, commit branch changes, and deliver report to inbox.")
    p_comp.add_argument("worktree", help="Path to staged leaf worktree.")

    p_int = sub.add_parser("integrate-branches", help="Merge compatible leaf git branches onto one integration branch.")
    p_int.add_argument("run_dir", help="Run root or oversight folder.")
    p_int.add_argument("refs", nargs="+", help="Two or more git branches/commits to merge.")
    p_int.add_argument("--label", default="integrated", help="Label for the integration branch.")

    p_apply = sub.add_parser("apply-ref", help="Merge the winning cascade git ref back into the target repository.")
    p_apply.add_argument("run_dir", help="Run root or oversight folder.")
    p_apply.add_argument("--ref", help="Explicit git ref (defaults to state.json active_ref).")
    p_apply.add_argument("--cleanup-worktrees", action="store_true", help="Remove temporary leaf worktrees first.")

    p_hind = sub.add_parser("hindsight", help="Search across chronicle.md and archived vault/ snapshots.")
    p_hind.add_argument("run_dir", help="Run root or oversight folder.")
    p_hind.add_argument("query", nargs="?", default="", help="Case-insensitive search substring (omit to list index).")

    p_hand = sub.add_parser("handoff", help="Complete current session and spawn next wave/oversight session(s).")
    p_hand.add_argument("workspace", help="Current oversight folder or leaf worktree.")
    p_hand.add_argument("--host", default="auto", choices=["auto", "codex", "claude", "antigravity"])

    p_run = sub.add_parser("run", help="Drive Compress <-> Leaf sessions until DONE or ASK_HUMAN.")
    p_run.add_argument("run_dir", help="Run root or oversight folder.")
    p_run.add_argument("--host", default="auto", choices=["auto", "codex", "claude", "antigravity"])
    p_run.add_argument("--max-parallel", type=int, default=4, help="Max concurrent leaf sessions.")

    p_prompt = sub.add_parser("prompt", help="Print the standalone agent or reviewer prompt for a workspace.")
    p_prompt.add_argument("workspace", help="Run root, oversight folder, or staged leaf worktree.")
    p_prompt.add_argument("--reviewer", action="store_true", help="Print the read-only Reviewer subagent prompt instead.")

    p_stat = sub.add_parser("status", help="Print current run state as JSON.")
    p_stat.add_argument("path", help="Run root, oversight folder, or leaf worktree.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.cmd == "init":
            text = (
                Path(args.charter_file).read_text(encoding="utf-8")
                if args.charter_file
                else args.charter
            )
            out_dir = init_run(
                Path(args.target_dir),
                text,
                Path(args.run_dir) if args.run_dir else None,
                max_waves=args.max_waves,
            )
            print(json.dumps({"run_dir": str(out_dir), "oversight": str(out_dir / "oversight")}, indent=2))
            return 0

        if args.cmd == "verify-charter":
            run_dir, state = resolve_run_dir(args.path)
            verify_charter_unlocked(run_dir, state)
            print(json.dumps({"ok": True, "charter_sha256": state["charter_sha256"]}))
            return 0

        if args.cmd == "amend":
            run_dir, _ = resolve_run_dir(args.run_dir)
            amend_charter(run_dir, args.note)
            print(json.dumps(read_json(run_dir / "state.json"), indent=2))
            return 0

        if args.cmd == "record-review":
            out = record_review(Path(args.workspace), args.verdict, args.checked, args.notes)
            print(json.dumps(read_json(out), indent=2))
            return 0

        if args.cmd == "stage-wave":
            run_dir, _ = resolve_run_dir(args.run_dir)
            state = stage_wave(run_dir, Path(args.spec) if args.spec else None)
            print(json.dumps(state, indent=2))
            return 0

        if args.cmd == "complete-leaf":
            state, all_done = complete_leaf(Path(args.worktree))
            print(json.dumps({"all_leaves_completed": all_done, "phase": state["phase"], "wave": state["wave"]}, indent=2))
            return 0

        if args.cmd == "integrate-branches":
            run_dir, _ = resolve_run_dir(args.run_dir)
            res = integrate_branches(run_dir, args.refs, args.label)
            print(res)
            return 0

        if args.cmd == "apply-ref":
            run_dir, _ = resolve_run_dir(args.run_dir)
            print(apply_winning_ref(run_dir, args.ref, args.cleanup_worktrees))
            return 0

        if args.cmd == "hindsight":
            run_dir, _ = resolve_run_dir(args.run_dir)
            print(search_hindsight(run_dir, args.query))
            return 0

        if args.cmd == "handoff":
            res = handoff_from_workspace(Path(args.workspace), args.host)
            print(json.dumps(res, indent=2))
            return 0

        if args.cmd == "run":
            run_dir, _ = resolve_run_dir(args.run_dir)
            res = run_loop(run_dir, args.host, args.max_parallel)
            print(json.dumps(res, indent=2))
            return 0

        if args.cmd == "prompt":
            print(render_workspace_prompt(Path(args.workspace), reviewer=args.reviewer), end="")
            return 0

        if args.cmd == "status":
            run_dir, state = resolve_run_dir(args.path)
            verify_charter_unlocked(run_dir, state)
            print(json.dumps({"run_dir": str(run_dir), **state}, indent=2))
            return 0

    except CascadeError as exc:
        print(f"cascade error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
