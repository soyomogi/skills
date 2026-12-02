#!/usr/bin/env python3
"""Check that an ai-log cleanup preserves Obsidian block anchors and links."""

import argparse
from collections import defaultdict
from pathlib import Path
import re
import sys
from urllib.parse import unquote


BLOCK_ID = re.compile(r"(?:^|[ \t])\^([A-Za-z0-9-]+)[ \t]*$")
BLOCK_LINK = re.compile(r"\[\[([^\]#|\r\n]*)#\^([A-Za-z0-9-]+)(?:\|[^\]\r\n]*)?\]\]")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
BLOCK_START = re.compile(r"^[ \t]*(?:[-+*]|\d+[.)]|#{1,6})[ \t]+")
TIMESTAMP = re.compile(r"^[-+*][ \t]+([0-9]{14})(?=\s|$)")


def scan_note(text):
    anchors = defaultdict(list)
    log_records = {}
    fence = None
    block = []
    previous_block = []
    previous_block_start = None
    for number, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if fence is not None:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence):
                fence = None
            continue
        if marker:
            fence = marker[1]
            block = []
            previous_block = []
            previous_block_start = None
            continue

        match = BLOCK_ID.search(line)
        body = (line[:match.start()] if match else line).strip()
        if body:
            if not block or BLOCK_START.match(line):
                block = []
                previous_block_start = number
            block.append(body)
            if TIMESTAMP.match(body):
                log_records[number] = (body, None)
            previous_block = block
        else:
            block = []
        if match:
            # A standalone ID may be separated from its block by a blank line.
            target = body or "\n".join(previous_block)
            block_id = match[1]
            anchors[block_id].append((number, target))
            if previous_block_start in log_records:
                record_body, _ = log_records[previous_block_start]
                log_records[previous_block_start] = (record_body, block_id)
    return anchors, log_records


def is_shortening(original, candidate):
    if not candidate:
        return False
    original_timestamp = TIMESTAMP.match(original)
    if original_timestamp:
        candidate_timestamp = TIMESTAMP.match(candidate)
        if not candidate_timestamp or candidate_timestamp[1] != original_timestamp[1]:
            return False
    remaining = iter(original)
    return all(character in remaining for character in candidate)


def unmatched_log_record(original, candidate):
    # Consume each source record at most once, including records without an ID.
    source = iter(original.values())
    for line, (body, block_id) in candidate.items():
        found = any(
            (block_id is None or block_id == original_id) and is_shortening(original_body, body)
            for original_body, original_id in source
        )
        if not found:
            return line
    return None


def anchor_problems(path, original, candidate):
    previous_line = 0
    for block_id, occurrences in candidate.items():
        line, body = occurrences[0]
        location = f"{path}:{line}"
        if len(occurrences) > 1:
            lines = ", ".join(str(number) for number, _ in occurrences)
            yield f"{location}: duplicate block ID ^{block_id} (lines {lines})"
        elif block_id not in original:
            yield f"{location}: new block ID ^{block_id} in a deletion-only cleanup"
        else:
            original_line = next(
                (number for number, text in original[block_id]
                 if number > previous_line and is_shortening(text, body)),
                None,
            )
            if original_line is None:
                lines = ", ".join(str(number) for number, _ in original[block_id])
                yield f"{location}: block ID ^{block_id} changed target (original lines {lines})"
            else:
                previous_line = original_line


def targets_note(link, source, note, vault):
    if not link:
        return source.resolve() == note
    for spelling in (link, unquote(link)):
        if spelling.lower().endswith(".md"):
            spelling = spelling[:-3]
        if spelling.startswith(("./", "../")):
            relative = (source.parent / (spelling + ".md")).resolve()
            if relative == note:
                return True
        else:
            target = note.relative_to(vault).with_suffix("").as_posix().casefold()
            spelling = spelling.lstrip("/").casefold()
            if target == spelling or target.endswith("/" + spelling):
                return True
    return False


def affected_links(vault, note, removed_ids, candidate):
    if not removed_ids:
        return
    for source in sorted(vault.rglob("*.md")):
        relative = source.relative_to(vault)
        if any(part.startswith(".") for part in relative.parts):
            continue
        text = candidate if source.resolve() == note else source.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), 1):
            for link, block_id in BLOCK_LINK.findall(line):
                if block_id in removed_ids and targets_note(link, source, note, vault):
                    yield f"{relative}:{number}: [[{link}#^{block_id}]]"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, required=True, help="Vault directory")
    parser.add_argument("--path", type=Path, required=True, help="Original note path relative to the vault")
    parser.add_argument("--candidate", type=Path, required=True, help="Full proposed note, saved outside the vault")
    args = parser.parse_args()
    try:
        vault = args.vault.resolve()
        note = (vault / args.path).resolve()
        if not note.is_relative_to(vault):
            parser.error("The original note must be inside the vault")
        if args.candidate.resolve().is_relative_to(vault):
            parser.error("Save the candidate outside the vault")
        original = note.read_text(encoding="utf-8")
        candidate = args.candidate.read_text(encoding="utf-8")
        original_anchors, original_records = scan_note(original)
        candidate_anchors, candidate_records = scan_note(candidate)
        problems = list(anchor_problems(args.path, original_anchors, candidate_anchors))
        unmatched_line = unmatched_log_record(original_records, candidate_records)
        if unmatched_line is not None:
            problems.append(
                f"{args.path}:{unmatched_line}: log record does not match the original sequence "
                "with its original block ID"
            )
        removed_ids = original_anchors.keys() - candidate_anchors.keys()
        problems.extend(affected_links(vault, note, removed_ids, candidate))
    except (OSError, UnicodeError) as error:
        parser.error(str(error))
    for problem in problems:
        print(problem, file=sys.stderr)
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
