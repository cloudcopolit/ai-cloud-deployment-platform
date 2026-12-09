"""Token-budgeted context slicing and shared-file deduplication for LLM specialists."""

from __future__ import annotations

import hashlib
import posixpath

from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.models.cir import CloudPilotIR

PROMPT_VERSION = "v2.0"


def prompt_fingerprint(system: str, user: str) -> str:
    return f"{PROMPT_VERSION}-{hashlib.sha256((system + user).encode('utf-8')).hexdigest()[:8]}"


def build_sliced_context(
    cir: CloudPilotIR,
    snapshot: Snapshot,
    *,
    target_files: list[str],
    max_total_chars: int = 12_000,
    max_file_chars: int = 2_400,
) -> tuple[str, dict[str, str]]:
    """Build a compact, deduplicated prompt context with shared files emitted once."""
    blocks: list[str] = [
        f"Repository: {cir.repo_name} | Services: {len(cir.services)} | "
        f"IaC Resources: {len(cir.iac_resources)}"
    ]
    shown: dict[str, str] = {}
    used = len(blocks[0])
    seen_hashes: dict[str, str] = {}

    for raw_path in target_files:
        path = posixpath.normpath(raw_path)
        text = snapshot.files.get(path)
        if text is None or path in shown:
            continue
        sha = snapshot.sha(path)
        if sha in seen_hashes:
            blocks.append(f'<shared_file path="{path}" identical_to="{seen_hashes[sha]}" />')
            shown[path] = text[:max_file_chars]
            continue
        excerpt = text[:max_file_chars]
        block = f'<repository_file path="{path}">\n{excerpt}\n</repository_file>'
        if used + len(block) > max_total_chars:
            remaining = max_total_chars - used - 80
            if remaining < 200:
                break
            excerpt = text[:remaining]
            block = f'<repository_file path="{path}">\n{excerpt}\n</repository_file>'
        blocks.append(block)
        shown[path] = excerpt
        seen_hashes[sha] = path
        used += len(block)

    return "\n\n".join(blocks), shown
