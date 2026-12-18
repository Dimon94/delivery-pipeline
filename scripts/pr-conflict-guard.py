#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

COMMENT_MARKER = "<!-- pr-conflict-guard -->"
STALE_MARKER = "<!-- pr-stale-hygiene -->"
LABEL_ZERO_DIFF = "superseded-zero-diff"
LABEL_PEER_CONFLICT = "peer-conflict"
CONFLICT_TYPE_RE = re.compile(r"^CONFLICT \(([^)]+)\):")

LABEL_SPECS = {
    LABEL_ZERO_DIFF: {
        "color": "d4c5f9",
        "description": "PR produces zero net diff against main and may be superseded",
    },
    LABEL_PEER_CONFLICT: {
        "color": "fbca04",
        "description": "PR conflicts with one or more open pull requests via git merge-tree",
    },
}


def run_git(repo_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def extract_conflict_types(repo_dir: Path, ref_a: str, ref_b: str) -> list[str]:
    res = run_git(repo_dir, "merge-tree", "--write-tree", "--name-only", ref_a, ref_b)
    found: set[str] = set()
    for line in res.stdout.splitlines():
        match = CONFLICT_TYPE_RE.match(line.strip())
        if match:
            found.add(match.group(1).strip())
    return sorted(found)


def merge_tree_check(repo_dir: Path, ref_a: str, ref_b: str) -> dict[str, Any]:
    res = run_git(repo_dir, "merge-tree", "--write-tree", "--name-only", "--no-messages", ref_a, ref_b)
    lines = res.stdout.splitlines()
    if res.returncode == 0:
        tree_oid = lines[0].strip() if lines else ""
        return {"ok": True, "tree": tree_oid, "files": [], "conflict_types": [], "error": ""}
    if not lines:
        return {"ok": False, "tree": "", "files": [], "conflict_types": [], "error": res.stderr.strip()}
    files: list[str] = []
    for line in lines[1:]:
        if not line.strip():
            break
        files.append(line.strip())
    conflict_types = extract_conflict_types(repo_dir, ref_a, ref_b)
    return {
        "ok": False,
        "tree": lines[0].strip(),
        "files": sorted(set(files)),
        "conflict_types": conflict_types,
        "error": res.stderr.strip(),
    }


def resolve_tree_oid(repo_dir: Path, ref: str) -> str:
    res = run_git(repo_dir, "rev-parse", f"{ref}^{{tree}}")
    if res.returncode != 0:
        raise RuntimeError(f"failed to resolve tree for {ref}: {res.stderr.strip()}")
    return res.stdout.strip()


def ref_exists(repo_dir: Path, ref: str) -> bool:
    if not ref:
        return False
    res = run_git(repo_dir, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return res.returncode == 0


def normalize_peers(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    peers: list[dict[str, Any]] = []
    for item in raw:
        if "head" in item and isinstance(item["head"], dict):
            peers.append(
                {
                    "number": item.get("number"),
                    "title": item.get("title", ""),
                    "head_ref": item["head"].get("ref", ""),
                    "head_sha": item["head"].get("sha", ""),
                }
            )
        else:
            peers.append(item)
    return peers


def fetch_peer_refs(
    repo_dir: Path,
    peers: list[dict[str, Any]],
    pr_number: int | None = None,
    remote: str = "origin",
) -> dict[str, Any]:
    fetched: list[int] = []
    failed: list[dict[str, Any]] = []
    for peer in peers:
        peer_num = peer.get("number")
        if peer_num is None:
            continue
        if pr_number is not None and int(peer_num) == int(pr_number):
            continue
        refspec = f"refs/pull/{peer_num}/head:refs/remotes/{remote}/pr/{peer_num}"
        res = run_git(repo_dir, "fetch", "--no-tags", remote, refspec)
        if res.returncode == 0:
            fetched.append(int(peer_num))
        else:
            failed.append(
                {
                    "number": int(peer_num),
                    "head_ref": peer.get("head_ref", ""),
                    "error": res.stderr.strip() or f"git fetch exited with status {res.returncode}",
                }
            )
    return {
        "fetched_count": len(fetched),
        "failed_count": len(failed),
        "fetched": fetched,
        "failed": failed,
    }


def resolve_peer_ref(repo_dir: Path, peer: dict[str, Any], remote: str = "origin") -> str:
    peer_num = peer.get("number")
    candidates: list[str] = []
    if peer_num is not None:
        candidates.append(f"refs/remotes/{remote}/pr/{peer_num}")
    for key in ("ref", "head_sha", "sha"):
        value = peer.get(key)
        if value:
            candidates.append(str(value))
    for candidate in candidates:
        if ref_exists(repo_dir, candidate):
            return candidate
    return ""


def suggest_merge_order(cluster_peers: list[dict[str, Any]], conflict_types: list[str]) -> str:
    if "add/add" in conflict_types and len(cluster_peers) == 1:
        return "Consolidate or close duplicate PR before merging the other"
    if "modify/delete" in conflict_types:
        return "Merge deletion/cleanup PR first, then rebase remaining edits onto main"
    if len(cluster_peers) >= 3:
        return "Merge smaller leaf PRs first, then rebase this hub PR last"
    return "Merge one PR first, then rebase the remaining PR(s) onto main"


def group_peer_conflicts(peer_conflicts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not peer_conflicts:
        return []
    n = len(peer_conflicts)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    file_owner: dict[str, int] = {}
    for idx, peer in enumerate(peer_conflicts):
        for path in peer.get("files") or []:
            if path in file_owner:
                union(idx, file_owner[path])
            else:
                file_owner[path] = idx

    grouped: dict[int, list[dict[str, Any]]] = {}
    for idx, peer in enumerate(peer_conflicts):
        root = find(idx)
        grouped.setdefault(root, []).append(peer)

    clusters: list[dict[str, Any]] = []
    ordered_groups = sorted(
        grouped.values(),
        key=lambda items: (-len(items), min((p.get("number") or 0) for p in items)),
    )
    for cluster_idx, items in enumerate(ordered_groups, start=1):
        files = sorted({f for p in items for f in (p.get("files") or [])})
        ctypes = sorted({t for p in items for t in (p.get("conflict_types") or [])})
        clusters.append(
            {
                "cluster_id": cluster_idx,
                "peers": items,
                "files": files,
                "conflict_types": ctypes,
                "suggested_order": suggest_merge_order(items, ctypes),
            }
        )
    return clusters


def evaluate_pr(
    repo_dir: Path,
    base_ref: str,
    head_ref: str,
    peers: list[dict[str, Any]],
    pr_number: int | None = None,
    fetch_errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    base_tree = resolve_tree_oid(repo_dir, base_ref)
    main_check = merge_tree_check(repo_dir, base_ref, head_ref)
    main_conflict = not main_check["ok"]
    zero_diff = main_check["ok"] and main_check["tree"] == base_tree

    fetch_error_by_num: dict[int, str] = {}
    for err in fetch_errors or []:
        if err.get("number") is not None:
            fetch_error_by_num[int(err["number"])] = err.get("error", "git fetch failed")

    peer_conflicts: list[dict[str, Any]] = []
    skipped_peer_details: list[dict[str, Any]] = []
    checked_peers = 0

    for peer in peers:
        peer_num = peer.get("number")
        if pr_number is not None and peer_num is not None and int(peer_num) == int(pr_number):
            continue
        peer_head_ref = peer.get("head_ref") or peer.get("ref") or peer.get("head_sha") or ""
        resolved_ref = resolve_peer_ref(repo_dir, peer)
        if not resolved_ref:
            reason = fetch_error_by_num.get(int(peer_num), "commit ref not available locally") if peer_num is not None else "commit ref not available locally"
            skipped_peer_details.append(
                {
                    "number": peer_num,
                    "head_ref": peer_head_ref,
                    "reason": reason,
                }
            )
            continue
        checked_peers += 1
        res = merge_tree_check(repo_dir, head_ref, resolved_ref)
        if not res["ok"]:
            peer_conflicts.append(
                {
                    "number": peer_num,
                    "title": peer.get("title", ""),
                    "head_ref": peer_head_ref,
                    "files": res["files"],
                    "conflict_types": res["conflict_types"],
                    "error": res["error"] if not res["files"] else "",
                }
            )

    peer_conflicts.sort(key=lambda item: (item["number"] is None, item["number"] or 0, item["head_ref"]))
    skipped_peer_details.sort(key=lambda item: (item["number"] is None, item["number"] or 0, item["head_ref"]))
    clusters = group_peer_conflicts(peer_conflicts)

    labels_add: list[str] = []
    labels_remove: list[str] = []
    if zero_diff:
        labels_add.append(LABEL_ZERO_DIFF)
    else:
        labels_remove.append(LABEL_ZERO_DIFF)
    if peer_conflicts:
        labels_add.append(LABEL_PEER_CONFLICT)
    else:
        labels_remove.append(LABEL_PEER_CONFLICT)

    return {
        "pr_number": pr_number,
        "base_ref": base_ref,
        "head_ref": head_ref,
        "zero_diff": zero_diff,
        "main_conflict": main_conflict,
        "main_conflict_files": main_check["files"],
        "main_conflict_types": main_check["conflict_types"],
        "peer_conflicts": peer_conflicts,
        "clusters": clusters,
        "checked_peers": checked_peers,
        "skipped_peers": len(skipped_peer_details),
        "skipped_peer_details": skipped_peer_details,
        "labels_add": labels_add,
        "labels_remove": labels_remove,
    }


def evaluate_exit_code(
    report: dict[str, Any],
    *,
    fail_on_main_conflict: bool = False,
    fail_on_peer_conflict: bool = False,
    fail_on_zero_diff: bool = False,
    fail_on_fetch_error: bool = False,
) -> int:
    if fail_on_main_conflict and report.get("main_conflict"):
        return 1
    if fail_on_peer_conflict and report.get("peer_conflicts"):
        return 1
    if fail_on_zero_diff and report.get("zero_diff"):
        return 1
    if fail_on_fetch_error and report.get("skipped_peers", 0) > 0:
        return 1
    return 0


def render_pr_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = [COMMENT_MARKER, "### PR Conflict & Zero-Diff Guard", ""]
    if report["zero_diff"]:
        lines.append(
            f"- **Zero net diff against `{report['base_ref']}`**: "
            "Merging this branch produces the exact same tree as base. "
            "Verify whether it is superseded before merging (will NOT be auto-closed)."
        )
    elif report["main_conflict"]:
        files = ", ".join(f"`{f}`" for f in report["main_conflict_files"]) or "(unknown files)"
        ctypes = ", ".join(f"`{t}`" for t in report.get("main_conflict_types") or [])
        suffix = f" ({ctypes})" if ctypes else ""
        lines.append(f"- **Direct conflict with `{report['base_ref']}`**{suffix}: {files}")
    else:
        lines.append(f"- **Mergeability vs `{report['base_ref']}`**: Clean non-empty merge.")

    peer_conflicts = report["peer_conflicts"]
    clusters = report.get("clusters") or group_peer_conflicts(peer_conflicts)
    if peer_conflicts:
        lines.append(
            f"- **Peer conflicts**: Conflicts with **{len(peer_conflicts)}** of "
            f"{report['checked_peers']} checked open PR(s) across **{len(clusters)}** cluster(s)."
        )
        lines.append("")
        lines.append("| Cluster | Open PR | Branch | Conflict Types | Conflicting Files | Suggested Merge Order |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for cluster in clusters:
            cid = f"C{cluster['cluster_id']}"
            advice = cluster["suggested_order"]
            for peer in cluster["peers"]:
                pr_label = f"#{peer['number']}" if peer.get("number") is not None else "-"
                branch_label = f"`{peer['head_ref']}`"
                ctypes_list = peer.get("conflict_types") or []
                ctypes_label = ", ".join(f"`{t}`" for t in ctypes_list) if ctypes_list else "`content`"
                files_list = peer.get("files") or []
                if len(files_list) > 5:
                    shown = ", ".join(f"`{f}`" for f in files_list[:5]) + f" (+{len(files_list) - 5} more)"
                elif files_list:
                    shown = ", ".join(f"`{f}`" for f in files_list)
                else:
                    shown = peer.get("error") or "(merge-tree error)"
                lines.append(f"| {cid} | {pr_label} | {branch_label} | {ctypes_label} | {shown} | {advice} |")
    else:
        lines.append(f"- **Peer conflicts**: None across {report['checked_peers']} checked open PR(s).")

    skipped_details = report.get("skipped_peer_details") or []
    if skipped_details:
        lines.append("")
        lines.append(f"- **Skipped open PRs ({len(skipped_details)})**: Fetch or ref resolution failed for the following PR(s):")
        for item in skipped_details:
            pr_label = f"#{item['number']}" if item.get("number") is not None else "-"
            branch_label = f"`{item['head_ref']}`" if item.get("head_ref") else "(unknown)"
            lines.append(f"  - {pr_label} ({branch_label}): {item['reason']}")

    labels_add = report.get("labels_add") or []
    if labels_add:
        formatted = ", ".join(f"`{lbl}`" for lbl in labels_add)
        lines.append("")
        lines.append(f"Applied labels: {formatted}. Maintainer confirmation is required before closing any PR or deleting any branch.")
    return "\n".join(lines) + "\n"


def render_stale_markdown(item: dict[str, Any], base_ref: str) -> str:
    lines: list[str] = [STALE_MARKER, "### Weekly Stale-PR Hygiene Check", ""]
    if item["zero_diff"]:
        lines.append(
            f"- This pull request now produces **zero net diff** against `{base_ref}` "
            f"and has been flagged with `{LABEL_ZERO_DIFF}`."
        )
    if item["main_conflict"]:
        files = ", ".join(f"`{f}`" for f in item["main_conflict_files"]) or "(unknown files)"
        lines.append(f"- This pull request now **directly conflicts** with `{base_ref}` on: {files}.")
    lines.append("")
    lines.append("Maintainer review is required before closing or rebasing; this workflow never auto-closes PRs.")
    return "\n".join(lines) + "\n"


def github_api_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    token: str | None = None,
    repo: str | None = None,
    api_url: str | None = None,
    opener: Callable[[urllib.request.Request], Any] | None = None,
) -> tuple[int, Any, dict[str, str]]:
    resolved_token = token if token is not None else (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "")
    resolved_repo = repo if repo is not None else os.environ.get("GITHUB_REPOSITORY", "")
    resolved_api = (api_url or os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    if path.startswith("http://") or path.startswith("https://"):
        url = path
    else:
        if not resolved_repo:
            raise RuntimeError("GITHUB_REPOSITORY environment variable is required for GitHub API calls")
        clean_path = path.lstrip("/")
        url = f"{resolved_api}/repos/{resolved_repo}/{clean_path}"

    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "delivery-pipeline-pr-conflict-guard",
    }
    if resolved_token:
        headers["Authorization"] = f"Bearer {resolved_token}"

    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    do_open = opener or urllib.request.urlopen
    try:
        with do_open(req) as resp:
            status = getattr(resp, "status", 200)
            raw_body = resp.read().decode("utf-8")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()} if getattr(resp, "headers", None) else {}
            parsed = json.loads(raw_body) if raw_body.strip() else {}
            return status, parsed, resp_headers
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="replace") if err.fp else ""
        return err.code, {"message": body or str(err)}, {}


def parse_next_link(link_header: str) -> str | None:
    for part in link_header.split(","):
        if 'rel="next"' in part:
            match = re.search(r"<([^>]+)>", part)
            if match:
                return match.group(1)
    return None


def list_open_prs(
    *,
    token: str | None = None,
    repo: str | None = None,
    api_url: str | None = None,
    opener: Callable[[urllib.request.Request], Any] | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    next_url: str | None = "pulls?state=open&per_page=100"
    while next_url:
        status, body, headers = github_api_request(
            "GET",
            next_url,
            token=token,
            repo=repo,
            api_url=api_url,
            opener=opener,
        )
        if status >= 400:
            raise RuntimeError(f"failed listing open pull requests (HTTP {status}): {body}")
        if isinstance(body, list):
            results.extend(body)
        next_url = parse_next_link(headers.get("link", ""))
    return results


def ensure_label(
    name: str,
    *,
    token: str | None = None,
    repo: str | None = None,
    api_url: str | None = None,
    opener: Callable[[urllib.request.Request], Any] | None = None,
) -> None:
    spec = LABEL_SPECS.get(name, {"color": "ededed", "description": name})
    github_api_request(
        "POST",
        "labels",
        {"name": name, "color": spec["color"], "description": spec["description"]},
        token=token,
        repo=repo,
        api_url=api_url,
        opener=opener,
    )


def sync_pr_labels_and_comment(
    pr_number: int,
    labels_add: list[str],
    labels_remove: list[str],
    comment_body: str,
    marker: str,
    post_when_clean: bool = False,
    *,
    token: str | None = None,
    repo: str | None = None,
    api_url: str | None = None,
    opener: Callable[[urllib.request.Request], Any] | None = None,
) -> dict[str, Any]:
    actions: list[str] = []
    status, issue_data, _ = github_api_request(
        "GET",
        f"issues/{pr_number}",
        token=token,
        repo=repo,
        api_url=api_url,
        opener=opener,
    )
    existing_labels: set[str] = set()
    if status < 400 and isinstance(issue_data, dict):
        existing_labels = {lbl["name"] for lbl in issue_data.get("labels", []) if isinstance(lbl, dict) and "name" in lbl}

    for label in labels_add:
        if label not in existing_labels:
            ensure_label(label, token=token, repo=repo, api_url=api_url, opener=opener)
            st, body, _ = github_api_request(
                "POST",
                f"issues/{pr_number}/labels",
                {"labels": [label]},
                token=token,
                repo=repo,
                api_url=api_url,
                opener=opener,
            )
            if st >= 400:
                raise RuntimeError(f"failed adding label {label} to PR #{pr_number} (HTTP {st}): {body}")
            actions.append(f"add-label:{label}")

    for label in labels_remove:
        if label in existing_labels:
            encoded = urllib.parse.quote(label, safe="")
            github_api_request(
                "DELETE",
                f"issues/{pr_number}/labels/{encoded}",
                token=token,
                repo=repo,
                api_url=api_url,
                opener=opener,
            )
            actions.append(f"remove-label:{label}")

    st_comments, comments_data, _ = github_api_request(
        "GET",
        f"issues/{pr_number}/comments?per_page=100",
        token=token,
        repo=repo,
        api_url=api_url,
        opener=opener,
    )
    existing_comment_id: int | None = None
    if st_comments < 400 and isinstance(comments_data, list):
        for comment in comments_data:
            if marker in (comment.get("body") or ""):
                existing_comment_id = comment.get("id")
                break

    has_findings = bool(labels_add) or post_when_clean
    if existing_comment_id is not None:
        st, body, _ = github_api_request(
            "PATCH",
            f"issues/comments/{existing_comment_id}",
            {"body": comment_body},
            token=token,
            repo=repo,
            api_url=api_url,
            opener=opener,
        )
        if st >= 400:
            raise RuntimeError(f"failed updating comment {existing_comment_id} (HTTP {st}): {body}")
        actions.append(f"update-comment:{existing_comment_id}")
    elif has_findings:
        st, body, _ = github_api_request(
            "POST",
            f"issues/{pr_number}/comments",
            {"body": comment_body},
            token=token,
            repo=repo,
            api_url=api_url,
            opener=opener,
        )
        if st >= 400:
            raise RuntimeError(f"failed creating comment on PR #{pr_number} (HTTP {st}): {body}")
        actions.append("create-comment")

    return {"pr_number": pr_number, "actions": actions}


def cmd_list_open_prs(args: argparse.Namespace) -> int:
    prs = list_open_prs()
    payload = json.dumps(prs, indent=2) + "\n"
    if args.json_out:
        Path(args.json_out).write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return 0


def cmd_fetch_peers(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    raw = json.loads(Path(args.peers_json).read_text(encoding="utf-8"))
    peers = normalize_peers(raw)
    result = fetch_peer_refs(repo_dir, peers, pr_number=args.pr_number, remote=args.remote)
    payload = json.dumps(result, indent=2) + "\n"
    if args.json_out:
        Path(args.json_out).write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    if args.strict and result["failed_count"] > 0:
        return 1
    return 0


def cmd_check_pr(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    peers: list[dict[str, Any]] = []
    if args.peers_json:
        peers_path = Path(args.peers_json)
        if peers_path.is_file():
            peers = normalize_peers(json.loads(peers_path.read_text(encoding="utf-8")))
    fetch_errors: list[dict[str, Any]] = []
    if args.fetch_errors_json:
        err_path = Path(args.fetch_errors_json)
        if err_path.is_file():
            raw_err = json.loads(err_path.read_text(encoding="utf-8"))
            if isinstance(raw_err, dict):
                fetch_errors = raw_err.get("failed", [])
            elif isinstance(raw_err, list):
                fetch_errors = raw_err

    report = evaluate_pr(
        repo_dir,
        args.base_ref,
        args.head_ref,
        peers,
        pr_number=args.pr_number,
        fetch_errors=fetch_errors,
    )
    markdown = render_pr_markdown(report)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.markdown_out:
        Path(args.markdown_out).write_text(markdown, encoding="utf-8")
    if not args.json_out and not args.markdown_out:
        print(json.dumps(report, indent=2))
    return evaluate_exit_code(
        report,
        fail_on_main_conflict=args.fail_on_main_conflict,
        fail_on_peer_conflict=args.fail_on_peer_conflict,
        fail_on_zero_diff=args.fail_on_zero_diff,
        fail_on_fetch_error=args.fail_on_fetch_error,
    )


def cmd_sync_github(args: argparse.Namespace) -> int:
    report = json.loads(Path(args.report_json).read_text(encoding="utf-8"))
    markdown = Path(args.markdown_in).read_text(encoding="utf-8") if args.markdown_in else render_pr_markdown(report)
    pr_number = args.pr_number if args.pr_number is not None else report.get("pr_number")
    if pr_number is None:
        raise RuntimeError("--pr-number is required when not present in report JSON")
    has_findings = bool(report.get("main_conflict")) or bool(report.get("skipped_peer_details"))
    result = sync_pr_labels_and_comment(
        pr_number=int(pr_number),
        labels_add=report.get("labels_add", []),
        labels_remove=report.get("labels_remove", []),
        comment_body=markdown,
        marker=COMMENT_MARKER,
        post_when_clean=has_findings,
    )
    print(json.dumps(result))
    return 0


def cmd_scan_stale(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo_dir).resolve()
    base_tree = resolve_tree_oid(repo_dir, args.base_ref)
    raw = json.loads(Path(args.prs_json).read_text(encoding="utf-8"))
    peers = normalize_peers(raw)
    fetch_error_by_num: dict[int, str] = {}
    if args.fetch_errors_json:
        err_path = Path(args.fetch_errors_json)
        if err_path.is_file():
            raw_err = json.loads(err_path.read_text(encoding="utf-8"))
            err_list = raw_err.get("failed", []) if isinstance(raw_err, dict) else raw_err
            for err in err_list:
                if err.get("number") is not None:
                    fetch_error_by_num[int(err["number"])] = err.get("error", "git fetch failed")

    flagged: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for peer in peers:
        pr_num = peer.get("number")
        head_ref = peer.get("head_ref", "")
        ref_to_check = resolve_peer_ref(repo_dir, peer)
        if not ref_to_check:
            reason = fetch_error_by_num.get(int(pr_num), "commit ref not available locally") if pr_num is not None else "commit ref not available locally"
            skipped.append({"number": pr_num, "head_ref": head_ref, "reason": reason})
            continue
        res = merge_tree_check(repo_dir, args.base_ref, ref_to_check)
        main_conflict = not res["ok"]
        zero_diff = res["ok"] and res["tree"] == base_tree
        if not zero_diff and not main_conflict:
            continue
        entry = {
            "number": pr_num,
            "head_ref": head_ref,
            "zero_diff": zero_diff,
            "main_conflict": main_conflict,
            "main_conflict_files": res["files"],
            "main_conflict_types": res["conflict_types"],
        }
        flagged.append(entry)
        if args.sync and pr_num is not None:
            labels_add = [LABEL_ZERO_DIFF] if zero_diff else []
            labels_remove = [] if zero_diff else [LABEL_ZERO_DIFF]
            sync_pr_labels_and_comment(
                pr_number=int(pr_num),
                labels_add=labels_add,
                labels_remove=labels_remove,
                comment_body=render_stale_markdown(entry, args.base_ref),
                marker=STALE_MARKER,
                post_when_clean=main_conflict,
            )

    summary = {
        "base_ref": args.base_ref,
        "flagged_count": len(flagged),
        "skipped_count": len(skipped),
        "flagged": flagged,
        "skipped": skipped,
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    else:
        print(json.dumps(summary, indent=2))
    if args.fail_on_fetch_error and skipped:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Git merge-tree PR conflict and zero-diff guard.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list-open-prs")
    p_list.add_argument("--json-out", default="")
    p_list.set_defaults(func=cmd_list_open_prs)

    p_fetch = sub.add_parser("fetch-peers")
    p_fetch.add_argument("--repo-dir", default=".")
    p_fetch.add_argument("--peers-json", required=True)
    p_fetch.add_argument("--pr-number", type=int, default=None)
    p_fetch.add_argument("--remote", default="origin")
    p_fetch.add_argument("--json-out", default="")
    p_fetch.add_argument("--strict", action="store_true")
    p_fetch.set_defaults(func=cmd_fetch_peers)

    p_check = sub.add_parser("check-pr")
    p_check.add_argument("--repo-dir", default=".")
    p_check.add_argument("--base-ref", default="origin/main")
    p_check.add_argument("--head-ref", default="HEAD")
    p_check.add_argument("--pr-number", type=int, default=None)
    p_check.add_argument("--peers-json", default="")
    p_check.add_argument("--fetch-errors-json", default="")
    p_check.add_argument("--json-out", default="")
    p_check.add_argument("--markdown-out", default="")
    p_check.add_argument("--fail-on-main-conflict", action="store_true")
    p_check.add_argument("--fail-on-peer-conflict", action="store_true")
    p_check.add_argument("--fail-on-zero-diff", action="store_true")
    p_check.add_argument("--fail-on-fetch-error", action="store_true")
    p_check.set_defaults(func=cmd_check_pr)

    p_sync = sub.add_parser("sync-github")
    p_sync.add_argument("--pr-number", type=int, default=None)
    p_sync.add_argument("--report-json", required=True)
    p_sync.add_argument("--markdown-in", default="")
    p_sync.set_defaults(func=cmd_sync_github)

    p_stale = sub.add_parser("scan-stale")
    p_stale.add_argument("--repo-dir", default=".")
    p_stale.add_argument("--base-ref", default="origin/main")
    p_stale.add_argument("--prs-json", required=True)
    p_stale.add_argument("--fetch-errors-json", default="")
    p_stale.add_argument("--sync", action="store_true")
    p_stale.add_argument("--json-out", default="")
    p_stale.add_argument("--fail-on-fetch-error", action="store_true")
    p_stale.set_defaults(func=cmd_scan_stale)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
