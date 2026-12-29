"""Validate data/knowledge_map.json against published posts in content/posts/."""
from __future__ import annotations

import datetime
import json
import pathlib
import re
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
POSTS_DIR = ROOT / "content" / "posts"
MAP_PATH = ROOT / "data" / "knowledge_map.json"
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FORBIDDEN_PATTERNS = (
    re.compile(r"(?:不是|并非|并不是)[^。！？\n]{0,40}而是"),
    re.compile(r"与其说[^。！？\n]{0,40}不如说"),
)


def parse_frontmatter(path: pathlib.Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if text.startswith("+++"):
        parts = text.split("+++", 2)
        if len(parts) >= 3:
            return tomllib.loads(parts[1])
    return {}


def is_published(meta: dict, now: datetime.datetime) -> bool:
    if meta.get("draft") is True:
        return False
    raw_date = meta.get("date")
    if isinstance(raw_date, datetime.datetime):
        dt = raw_date if raw_date.tzinfo else raw_date.replace(tzinfo=now.tzinfo)
        return dt <= now
    if isinstance(raw_date, datetime.date):
        return raw_date <= now.date()
    if isinstance(raw_date, str) and raw_date.strip():
        try:
            dt = datetime.datetime.fromisoformat(raw_date.strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=now.tzinfo)
            return dt <= now
        except ValueError:
            return True
    return True


def collect_published_posts(posts_dir: pathlib.Path, now: datetime.datetime) -> dict[str, dict]:
    published: dict[str, dict] = {}
    if not posts_dir.exists():
        return published
    for path in sorted(posts_dir.glob("*.md")):
        if path.name == "_index.md":
            continue
        meta = parse_frontmatter(path)
        if is_published(meta, now):
            published[path.stem] = meta
    return published


def check_prose(text: str, field: str, errors: list[str]) -> None:
    for pattern in FORBIDDEN_PATTERNS:
        if pattern.search(text):
            errors.append(f"{field} contains forbidden contrast phrasing: {text!r}")


def validate(posts_dir: pathlib.Path = POSTS_DIR, map_path: pathlib.Path = MAP_PATH) -> list[str]:
    errors: list[str] = []
    now = datetime.datetime.now().astimezone()
    published = collect_published_posts(posts_dir, now)

    if not map_path.exists():
        return [f"Missing knowledge map file: {map_path}"]

    try:
        data = json.loads(map_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON in {map_path}: {exc}"]

    if not isinstance(data, dict):
        return ["Top-level JSON value must be an object"]

    if data.get("version") != 1:
        errors.append("version must be 1")

    generated_at = data.get("generated_at", "")
    if not isinstance(generated_at, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", generated_at):
        errors.append("generated_at must be a YYYY-MM-DD string")

    map_summary = data.get("summary", "")
    if isinstance(map_summary, str) and map_summary.strip():
        check_prose(map_summary, "summary", errors)

    nodes = data.get("nodes")
    edges = data.get("edges", [])
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty list")
        return errors
    if not isinstance(edges, list):
        errors.append("edges must be a list")
        return errors

    node_posts: dict[str, set[str]] = {}
    seen_titles: set[str] = set()
    covered: set[str] = set()

    for idx, node in enumerate(nodes):
        prefix = f"nodes[{idx}]"
        if not isinstance(node, dict):
            errors.append(f"{prefix} must be an object")
            continue
        node_id = node.get("id")
        title = node.get("title")
        summary = node.get("summary")
        posts = node.get("posts")

        if not isinstance(node_id, str) or not ID_RE.match(node_id):
            errors.append(f"{prefix}.id must be lowercase kebab-case: {node_id!r}")
        elif node_id in node_posts:
            errors.append(f"Duplicate node id: {node_id}")

        if not isinstance(title, str) or not title.strip():
            errors.append(f"{prefix}.title must be a non-empty string")
        elif title in seen_titles:
            errors.append(f"Duplicate node title: {title}")
        else:
            seen_titles.add(title)
            check_prose(title, f"{prefix}.title", errors)

        if not isinstance(summary, str) or not summary.strip():
            errors.append(f"{prefix}.summary must be a non-empty string")
        else:
            check_prose(summary, f"{prefix}.summary", errors)

        if not isinstance(posts, list) or not posts:
            errors.append(f"{prefix}.posts must be a non-empty list")
            continue

        resolved: set[str] = set()
        for slug in posts:
            if not isinstance(slug, str) or slug not in published:
                errors.append(f"{prefix}.posts references unknown or unpublished post: {slug!r}")
            elif slug in resolved:
                errors.append(f"{prefix}.posts contains duplicate slug: {slug!r}")
            else:
                resolved.add(slug)
        if isinstance(node_id, str):
            node_posts[node_id] = resolved
            covered.update(resolved)

    missing = sorted(set(published) - covered)
    if missing:
        errors.append(f"Published posts not covered by any node: {', '.join(missing)}")

    seen_edges: set[frozenset[str]] = set()
    for idx, edge in enumerate(edges):
        prefix = f"edges[{idx}]"
        if not isinstance(edge, dict):
            errors.append(f"{prefix} must be an object")
            continue
        src = edge.get("from")
        dst = edge.get("to")
        reason = edge.get("reason")
        evidence = edge.get("evidence_posts")

        if src not in node_posts or dst not in node_posts:
            errors.append(f"{prefix} references unknown node: {src!r} -> {dst!r}")
            continue
        if src == dst:
            errors.append(f"{prefix} cannot connect a node to itself: {src!r}")
            continue
        pair = frozenset((src, dst))
        if pair in seen_edges:
            errors.append(f"Duplicate edge between {src!r} and {dst!r}")
        seen_edges.add(pair)

        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"{prefix}.reason must be a non-empty string")
        else:
            check_prose(reason, f"{prefix}.reason", errors)

        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{prefix}.evidence_posts must be a non-empty list")
            continue
        endpoint_posts = node_posts[src] | node_posts[dst]
        for slug in evidence:
            if not isinstance(slug, str) or slug not in published:
                errors.append(f"{prefix}.evidence_posts references unknown or unpublished post: {slug!r}")
            elif slug not in endpoint_posts:
                errors.append(f"{prefix}.evidence_posts slug {slug!r} does not belong to {src!r} or {dst!r}")

    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("Knowledge map validation FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    published = collect_published_posts(POSTS_DIR, datetime.datetime.now().astimezone())
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    print(
        f"Knowledge map OK: {len(data['nodes'])} nodes, "
        f"{len(data.get('edges', []))} edges, "
        f"{len(published)}/{len(published)} published posts covered."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
