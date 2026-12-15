#!/usr/bin/env python3
"""Apply single-page and multi-page transcription Issues."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import difflib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import unicodedata
from urllib.request import urlopen

try:
    from .build_public_review import alternate_tilde_carrier, transcription_version
    from .compile_level1_markdown import export_markdown, parse_markdown
except ImportError:  # Direct execution places scripts/ rather than the repo on sys.path.
    from build_public_review import alternate_tilde_carrier, transcription_version
    from compile_level1_markdown import export_markdown, parse_markdown


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "build" / "correction-issues"
REPOSITORY = "hiroshi-manabe/nippo-jisho"
PAGES_URL = "https://hiroshi-manabe.github.io/nippo-jisho/corpus.json"
WORD = r"[^\W\d_]+(?:[\u0300-\u036f]*)"
TILDE_MARKER_RE = re.compile(rf"\*(?P<before>{WORD})|(?P<after>{WORD})\*", re.UNICODE)


class IssueProcessingError(Exception):
    pass


def run(
    command: list[str],
    *,
    root: Path = ROOT,
    capture: bool = False,
) -> str:
    result = subprocess.run(
        command,
        cwd=root,
        check=False,
        text=True,
        capture_output=capture,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        raise IssueProcessingError(
            f"command failed ({' '.join(command)}): {detail or result.returncode}"
        )
    return result.stdout if capture else ""


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def report_path(issue_number: int, root: Path = ROOT) -> Path:
    return root / "build" / "correction-issues" / f"issue-{issue_number}.json"


def extract_payload(body: str, root: Path = ROOT) -> dict:
    blocks = re.findall(r"```json\s*\n(.*?)\n```", body, re.DOTALL)
    if len(blocks) > 1:
        raise IssueProcessingError(
            f"expected exactly one fenced JSON payload, found {len(blocks)}"
        )
    try:
        payload = json.loads(blocks[0] if blocks else body.strip())
    except json.JSONDecodeError as error:
        raise IssueProcessingError(f"invalid correction JSON: {error}") from error
    if not isinstance(payload, dict):
        raise IssueProcessingError("correction JSON must be an object")
    if payload.get('format') == 'nippo-italic-ss-review':
        try:
            try:
                from .expand_ss_review import expand
            except ImportError:
                from expand_ss_review import expand
            payload = expand(payload, load_json(root / 'site/assets/ss-review/candidates.json'))
        except (ValueError, KeyError, OSError) as error:
            raise IssueProcessingError(str(error)) from error
    validate_payload(payload)
    return payload


def validate_payload(payload: dict) -> None:
    if payload.get("schema") == 4:
        pages = payload.get("pages")
        if not isinstance(pages, list) or not pages:
            raise IssueProcessingError("pages must be a non-empty list")
        seen = set()
        for page in pages:
            if not isinstance(page, dict) or page.get("schema") != 3:
                raise IssueProcessingError("batch pages must be schema-3 objects")
            validate_payload(page)
            if page["page"] in seen:
                raise IssueProcessingError(f"duplicate page {page['page']!r}")
            seen.add(page["page"])
        return
    if payload.get("schema") not in {2, 3}:
        raise IssueProcessingError(
            f"unsupported correction schema {payload.get('schema')!r}; schemas 2, 3 and 4 are accepted"
        )
    for field in ("page", "base_commit", "base_transcription_version"):
        if not isinstance(payload.get(field), str) or not payload[field]:
            raise IssueProcessingError(f"missing or invalid {field!r}")
    if not re.fullmatch(r"(?:f[1-9][0-9]*|(?:bodleian|supp)-f[0-9]{4}[rv])", payload["page"]):
        raise IssueProcessingError(f"invalid page identifier {payload['page']!r}")
    changes = payload.get("changes")
    if not isinstance(changes, list):
        raise IssueProcessingError("changes must be a list")
    no_changes = payload.get('reviewed_no_changes', False)
    if type(no_changes) is not bool or (no_changes and (changes or payload['schema'] != 3)):
        raise IssueProcessingError('reviewed_no_changes requires schema 3 and empty changes')
    if not changes and not no_changes:
        raise IssueProcessingError('Empty changes require explicit reviewed_no_changes: true')
    seen: set[str] = set()
    for index, change in enumerate(changes, start=1):
        if not isinstance(change, dict):
            raise IssueProcessingError(f"change {index} is not an object")
        for field in ("line", "before", "after"):
            if not isinstance(change.get(field), str):
                raise IssueProcessingError(f"change {index} has invalid {field!r}")
        if change["line"] in seen:
            raise IssueProcessingError(f"duplicate line {change['line']!r}")
        seen.add(change["line"])
        if "comment" in change and not isinstance(change["comment"], str):
            raise IssueProcessingError(f"change {index} has a non-string comment")
        if "second_opinion" in change and not isinstance(
            change["second_opinion"], bool
        ):
            raise IssueProcessingError(
                f"change {index} has a non-boolean second_opinion"
            )
        for field in ("note_before", "note_after", "message"):
            if field in change and not isinstance(change[field], str):
                raise IssueProcessingError(f"change {index} has a non-string {field}")
        if payload["schema"] == 3 and "note_after" in change and "note_before" not in change:
            raise IssueProcessingError(f"change {index} changes a note without note_before")


def resolve_tilde_markers(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        token = match.group("before") or match.group("after")
        carriers = [
            index
            for index, character in enumerate(token)
            if "\N{COMBINING TILDE}" in unicodedata.normalize("NFD", character)
        ]
        if len(carriers) != 1:
            raise IssueProcessingError(
                f"tilde marker {match.group(0)!r} must identify one existing tilde"
            )
        alternate = alternate_tilde_carrier(token, carriers[0])
        if alternate is None:
            raise IssueProcessingError(
                f"tilde marker {match.group(0)!r} has no unique adjacent-vowel alternative"
            )
        return alternate

    resolved = TILDE_MARKER_RE.sub(replace, value)
    if "*" in resolved:
        raise IssueProcessingError(
            "unresolved '*' annotation; use it only immediately before or after an eligible word"
        )
    return resolved


def parse_correction_notation(
    value: str,
) -> tuple[str, list[tuple[int, int]], list[tuple[int, int]]]:
    value = resolve_tilde_markers(value)
    text: list[str] = []
    roman_ranges: list[tuple[int, int]] = []
    italic_ranges: list[tuple[int, int]] = []
    opened: tuple[str, int] | None = None
    for character in value:
        if character in "[{":
            if opened is not None:
                raise IssueProcessingError("typeface spans cannot be nested or overlap")
            opened = (character, len(text))
        elif character in "]}":
            if opened is None:
                raise IssueProcessingError("typeface span has an unmatched closing delimiter")
            opener, start = opened
            if (opener, character) not in {("[", "]"), ("{", "}")}:
                raise IssueProcessingError("typeface span has mismatched delimiters")
            if start == len(text):
                raise IssueProcessingError("typeface span cannot be empty")
            ranges = roman_ranges if opener == "[" else italic_ranges
            ranges.append((start, len(text)))
            opened = None
        else:
            text.append(character)
    if opened is not None:
        raise IssueProcessingError("typeface span has no closing delimiter")
    return (
        unicodedata.normalize("NFC", "".join(text)),
        roman_ranges,
        italic_ranges,
    )


def line_text(line: dict) -> str:
    return "".join(run["text"] for run in line["runs"])


def line_map(page: dict) -> dict[str, dict]:
    return {
        line["id"]: line
        for zone in page["zones"]
        for line in zone.get("lines", [])
    }


def style_key(style: dict) -> str:
    return json.dumps(style, ensure_ascii=False, sort_keys=True)


def choose_style(source: list[dict], left: int, right: int) -> dict:
    segment = source[left:right]
    if segment:
        key = Counter(style_key(style) for style in segment).most_common(1)[0][0]
        return json.loads(key)
    before = source[left - 1] if left else None
    after = source[left] if left < len(source) else None
    if before == after and before:
        return dict(before)
    return dict(before or after or {"typeface": "roman"})


def corrected_runs(
    line: dict,
    target: str,
    roman_ranges: list[tuple[int, int]],
    italic_ranges: list[tuple[int, int]] | None = None,
) -> list[dict]:
    italic_ranges = italic_ranges or []
    before = line_text(line)
    source_styles = [
        {key: value for key, value in run.items() if key != "text"}
        for run in line["runs"]
        for _ in run["text"]
    ]
    target_styles: list[dict | None] = [None] * len(target)
    matcher = difflib.SequenceMatcher(a=before, b=target, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            target_styles[new_start:new_end] = source_styles[old_start:old_end]
        elif tag == "replace" and old_end - old_start == new_end - new_start:
            target_styles[new_start:new_end] = source_styles[old_start:old_end]
        elif tag in {"replace", "insert"}:
            style = choose_style(source_styles, old_start, old_end)
            target_styles[new_start:new_end] = [
                dict(style) for _ in range(new_end - new_start)
            ]
    for start, end in roman_ranges:
        if not (0 <= start < end <= len(target)):
            raise IssueProcessingError("roman span falls outside resolved correction text")
        for index in range(start, end):
            target_styles[index] = {**target_styles[index], "typeface": "roman"}
    for start, end in italic_ranges:
        if not (0 <= start < end <= len(target)):
            raise IssueProcessingError("italic span falls outside resolved correction text")
        for index in range(start, end):
            target_styles[index] = {**target_styles[index], "typeface": "italic"}
    if any(style is None for style in target_styles):
        raise IssueProcessingError(f"could not preserve typeface for {line['id']}")
    runs: list[dict] = []
    for character, style in zip(target, target_styles):
        assert style is not None
        if runs and {
            key: value for key, value in runs[-1].items() if key != "text"
        } == style:
            runs[-1]["text"] += character
        else:
            runs.append({**style, "text": character})
    # Markdown cannot reliably preserve a plain whitespace-only run between
    # otherwise identical italic (or display) runs: parsing adjacent emphasis
    # spans absorbs that whitespace into the surrounding typeface. Typeface is
    # not visible on whitespace, so canonicalize the three runs to one while
    # retaining all non-typeface layout metadata.
    index = 1
    while index < len(runs) - 1:
        middle = runs[index]
        left = runs[index - 1]
        right = runs[index + 1]
        layout = lambda run: {
            key: value
            for key, value in run.items()
            if key not in {"text", "typeface"}
        }
        if (
            middle["text"].isspace()
            and left["typeface"] == right["typeface"]
            and left["typeface"] != "roman"
            and layout(left) == layout(middle) == layout(right)
        ):
            left["text"] += middle["text"] + right["text"]
            del runs[index : index + 2]
            continue
        index += 1
    # A named far-right cell has one stable span ID and the compact Markdown
    # format represents it as one typeface run. If a typeface-only correction
    # excludes an invisible leading or trailing space, absorb that space into
    # the visible neighbor rather than serializing the same span ID twice.
    index = 0
    while index < len(runs) - 1:
        left = runs[index]
        right = runs[index + 1]
        left_style = {
            key: value for key, value in left.items() if key not in {"text", "typeface"}
        }
        right_style = {
            key: value for key, value in right.items() if key not in {"text", "typeface"}
        }
        if (
            left.get("span_id")
            and left.get("span_id") == right.get("span_id")
            and left_style == right_style
        ):
            if left["text"].isspace():
                right["text"] = left["text"] + right["text"]
                del runs[index]
                continue
            if right["text"].isspace():
                left["text"] += right["text"]
                del runs[index + 1]
                continue
        index += 1
    return runs


def page_id(view: str) -> str:
    if re.fullmatch(r"(?:bodleian|supp)-f[0-9]{4}[rv]", view):
        return view
    return f"bnf-f{int(view[1:]):04d}"


def source_path(root: Path, view: str) -> Path:
    return root / "pilot" / "format-v1-trial" / "level1-source" / f"{page_id(view)}.md"


def compiled_path(root: Path, view: str) -> Path:
    return root / "pilot" / "format-v1-trial" / "level1" / f"{page_id(view)}.json"


def candidate_path(root: Path, view: str) -> Path | None:
    stem = page_id(view)
    for path in (
        root / "pilot" / "ocr-bootstrap" / "f0238-f0247" / f"{stem}.json",
        root
        / "pilot"
        / "ocr-bootstrap"
        / "f0251-f0642"
        / "pages"
        / f"{stem}.json",
    ):
        if path.exists():
            return path
    return None


def load_editable_page(root: Path, view: str) -> tuple[dict, dict]:
    """Load canonical Markdown or, when absent, a provisional OCR package."""
    markdown = source_path(root, view)
    compiled = compiled_path(root, view)
    if markdown.exists() and compiled.exists():
        return parse_markdown(markdown), {
            "source_kind": "canonical_markdown",
            "source_path": markdown.relative_to(root).as_posix(),
        }
    candidate = candidate_path(root, view)
    if candidate is None:
        raise IssueProcessingError(f"page {view} has no reviewable transcription")
    package = load_json(candidate)
    if package.get("format") != "nippo-ocr-level1-bootstrap-candidate":
        raise IssueProcessingError(f"invalid OCR candidate package {candidate}")
    if package.get("id") != page_id(view) or package.get("page", {}).get("id") != page_id(view):
        raise IssueProcessingError(f"OCR candidate identity mismatch in {candidate}")
    return package["page"], {
        "source_kind": "ocr_candidate",
        "source_path": candidate.relative_to(root).as_posix(),
    }


def save_editable_page(root: Path, storage: dict, page: dict) -> None:
    path = root / storage["source_path"]
    if storage["source_kind"] == "canonical_markdown":
        path.write_text(export_markdown(page), encoding="utf-8")
        return
    if storage["source_kind"] != "ocr_candidate":
        raise IssueProcessingError(
            f"unknown editable source kind {storage['source_kind']!r}"
        )
    package = load_json(path)
    package["page"] = page
    write_json(path, package)


def storage_from_report(report: dict) -> dict:
    return {
        "source_kind": report.get("source_kind", "canonical_markdown"),
        "source_path": report.get(
            "source_path",
            f"pilot/format-v1-trial/level1-source/{report['page_id']}.md",
        ),
    }


def current_transcription_version(page: dict) -> str:
    zones = []
    for zone in page["zones"]:
        lines = []
        for line in zone.get("lines", []):
            text = line_text(line)
            lines.append({**line, "text": text})
        zones.append({**zone, "lines": lines})
    return transcription_version(zones)


def oldest_open_issue(repository: str) -> int | None:
    issues = json.loads(run(
        ["gh", "issue", "list", "--repo", repository, "--state", "open",
         "--search", "sort:created-asc", "--limit", "1", "--json", "number"],
        capture=True,
    ))
    return issues[0]["number"] if issues else None


def fetch_issue(issue_number: int, repository: str) -> dict:
    raw = run(
        [
            "gh",
            "issue",
            "view",
            str(issue_number),
            "--repo",
            repository,
            "--json",
            "number,title,body,state,url",
        ],
        capture=True,
    )
    issue = json.loads(raw)
    if issue["state"] != "OPEN":
        raise IssueProcessingError(f"Issue #{issue_number} is not open")
    return issue


def validate_base_commit(root: Path, commit: str) -> None:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise IssueProcessingError(f"base commit {commit} is unavailable locally")


def apply_change(line: dict, change: dict) -> tuple[dict, bool]:
    current = line_text(line)
    current_note = line.get("note", "")
    target, roman_ranges, italic_ranges = parse_correction_notation(change["after"])
    if current not in {change["before"], target}:
        raise IssueProcessingError(
            f"{change['line']} before mismatch: expected {change['before']!r} "
            f"or prepared target {target!r}, found {current!r}"
        )
    note_before = change.get("note_before", current_note)
    note_after = change.get("note_after", note_before)
    if current_note not in {note_before, note_after}:
        raise IssueProcessingError(
            f"{change['line']} note_before mismatch: expected {note_before!r} "
            f"or prepared target {note_after!r}, found {current_note!r}"
        )
    return (
        {
            "line": change["line"],
            "before": change["before"],
            "submitted_after": change["after"],
            "resolved_after": target,
            "roman_ranges": roman_ranges,
            "italic_ranges": italic_ranges,
            "note_before": note_before,
            "note_after": note_after,
            **({"message": change["message"]} if change.get("message") else {}),
            **({"second_opinion": True} if change.get("second_opinion") else {}),
            **({"comment": change["comment"]} if change.get("comment") else {}),
        },
        current == target and current_note == note_after,
    )


def apply_resolved(line: dict, item: dict) -> None:
    line["runs"] = corrected_runs(
        line,
        item["resolved_after"],
        item["roman_ranges"],
        item.get("italic_ranges", []),
    )
    if item.get("note_after"):
        line["note"] = item["note_after"]
    else:
        line.pop("note", None)


def validation_commands(root: Path, report: dict) -> list[list[str]]:
    canonical_pages = sorted({
        child['page_id'] for child in report.get('pages', [report])
        if child.get('source_kind', 'canonical_markdown') != 'ocr_candidate'
    })
    return [
        [
            "python3",
            "scripts/compile_level1_markdown.py",
            "compile",
            "pilot/format-v1-trial/level1-source",
            "pilot/format-v1-trial/level1",
        ],
        ["python3", "scripts/render_format_trial.py", "pilot/format-v1-trial",
         *(["--pages", *canonical_pages] if canonical_pages else ["--check"])],
        ["python3", "scripts/build_public_review.py"],
        ["python3", "-m", "unittest", "discover", "-s", "tests"],
    ]


def regenerate_and_test(root: Path, report: dict) -> None:
    for command in validation_commands(root, report):
        run(command, root=root)


def prepare(
    issue_number: int,
    *,
    root: Path = ROOT,
    repository: str = REPOSITORY,
) -> dict:
    issue = fetch_issue(issue_number, repository)
    payload = extract_payload(issue["body"], root)
    if payload["schema"] == 4:
        return prepare_batch(issue_number, issue, payload, root, repository)
    return prepare_page(issue_number, issue, payload, root, repository)


def prepare_page(issue_number, issue, payload, root, repository, *, defer=False, allowed_paths=None):
    question_path = root / 'pilot/human-review/pending-questions.json'
    if question_path.exists():
        questions = load_json(question_path)['pages'].get(page_id(payload['page']), [])
        if any(q.get('status') == 'pending' and q.get('blocks_editing') for q in questions):
            raise IssueProcessingError('Page is read-only pending resolution of external-review problems')
    validate_base_commit(root, payload["base_commit"])
    page, storage = load_editable_page(root, payload["page"])
    preliminary = {
        "page_id": page_id(payload["page"]),
        **storage,
    }
    existing_changes = changed_paths(root)
    allowed_recovery = expected_paths(preliminary, root) - {
        "pilot/human-review/correction-history.json"
    }
    unexpected_existing = existing_changes - (allowed_paths or allowed_recovery)
    if unexpected_existing:
        raise IssueProcessingError(
            "tracked worktree changes exist outside this Issue's recoverable files: "
            + ", ".join(sorted(unexpected_existing))
        )
    current_version = current_transcription_version(page)
    if payload.get('reviewed_no_changes') and current_version != payload['base_transcription_version']:
        raise IssueProcessingError('No-change review refers to an older transcription; reload and review the current page')
    lines = line_map(page)
    applied: list[dict] = []
    pending: list[dict] = []
    for change in payload["changes"]:
        line = lines.get(change["line"])
        if line is None:
            raise IssueProcessingError(f"unknown line {change['line']!r}")
        item, already_prepared = apply_change(line, change)
        needs_review = bool(change.get("message") or change.get("comment") or change.get("second_opinion", False))
        if needs_review:
            if already_prepared and item["resolved_after"] != item["before"]:
                raise IssueProcessingError(
                    f"flagged {change['line']} was modified before second-opinion review"
                )
            pending.append({**item, "decision": "pending"})
        else:
            apply_resolved(line, item)
            applied.append({**item, "recovered": already_prepared})
    report = {
        "format": "nippo-correction-issue-report",
        "format_version": 1,
        "issue": issue_number,
        "issue_url": issue["url"],
        "repository": repository,
        "page": payload["page"],
        "page_id": page_id(payload["page"]),
        **storage,
        "base_commit": payload["base_commit"],
        "submitted_transcription_version": payload["base_transcription_version"],
        "current_transcription_version_at_prepare": current_version,
        "page_version_changed": current_version
        != payload["base_transcription_version"],
        "applied_unflagged": applied,
        "second_opinions": pending,
        "reviewed_no_changes": payload.get('reviewed_no_changes', False),
        "status": "validating",
    }
    if defer:
        return report, storage, page
    save_editable_page(root, storage, page)
    write_json(report_path(issue_number, root), report)
    try:
        regenerate_and_test(root, report)
    except IssueProcessingError as error:
        report["status"] = "validation_failed"
        report["validation_error"] = str(error)
        write_json(report_path(issue_number, root), report)
        raise
    report["status"] = "awaiting_second_opinion" if pending else "ready_to_finalize"
    report.pop("validation_error", None)
    write_json(report_path(issue_number, root), report)
    return report


def prepare_batch(issue_number, issue, payload, root, repository):
    allowed = set()
    for entry in payload["pages"]:
        _, storage = load_editable_page(root, entry["page"])
        allowed |= expected_paths({"page_id": page_id(entry["page"]), **storage}, root)
    allowed.discard("pilot/human-review/correction-history.json")
    # Validate and resolve every page in memory before writing any page.
    plans = [prepare_page(issue_number, issue, entry, root, repository,
                          defer=True, allowed_paths=allowed) for entry in payload["pages"]]
    report = {"format": "nippo-correction-issue-report", "format_version": 2,
              "issue": issue_number, "issue_url": issue["url"], "repository": repository,
              "page": ", ".join(entry["page"] for entry in payload["pages"]),
              "pages": [plan[0] for plan in plans], "status": "validating"}
    for child, storage, page in plans:
        save_editable_page(root, storage, page)
        child["status"] = "awaiting_second_opinion" if child["second_opinions"] else "ready_to_finalize"
    write_json(report_path(issue_number, root), report)
    try:
        regenerate_and_test(root, report)
    except IssueProcessingError as error:
        report.update(status="validation_failed", validation_error=str(error))
        write_json(report_path(issue_number, root), report)
        raise
    report["status"] = "awaiting_second_opinion" if any(p["second_opinions"] for p in report["pages"]) else "ready_to_finalize"
    write_json(report_path(issue_number, root), report)
    return report


def apply_second_opinion_decisions(report: dict, root: Path) -> list[str]:
    storage = storage_from_report(report)
    page, resolved_storage = load_editable_page(root, report["page"])
    if resolved_storage != storage:
        raise IssueProcessingError(
            "the page's editable source changed while second-opinion review was pending"
        )
    lines = line_map(page)
    accepted: list[str] = []
    pending: list[str] = []
    for item in report["second_opinions"]:
        decision = item.get("decision", "pending")
        if decision == "pending":
            pending.append(item["line"])
            continue
        if decision == "reject":
            if line_text(lines[item["line"]]) != item["before"]:
                raise IssueProcessingError(
                    f"rejected {item['line']} no longer matches its original text"
                )
            continue
        if decision == "qualify":
            qualified = item.get("qualified_after")
            if not isinstance(qualified, str) or not qualified:
                raise IssueProcessingError(
                    f"qualified {item['line']} needs a qualified_after value"
                )
            resolved, roman_ranges, italic_ranges = parse_correction_notation(qualified)
            item["resolved_after"] = resolved
            item["roman_ranges"] = roman_ranges
            item["italic_ranges"] = italic_ranges
        elif decision != "accept":
            raise IssueProcessingError(
                f"invalid decision {decision!r} for {item['line']}"
            )
        line = lines[item["line"]]
        current = line_text(line)
        if current == item["resolved_after"] and current != item["before"]:
            accepted.append(item["line"])
            continue
        if current != item["before"]:
            raise IssueProcessingError(
                f"pending {item['line']} changed before its decision was applied"
            )
        apply_resolved(line, item)
        accepted.append(item["line"])
    if pending:
        raise IssueProcessingError(
            "second-opinion decisions still pending: " + ", ".join(pending)
        )
    save_editable_page(root, storage, page)
    return accepted


def update_history(report: dict, accepted_lines: list[str], root: Path) -> None:
    history_path = root / "pilot" / "human-review" / "correction-history.json"
    history = load_json(history_path)
    page = next(
        (item for item in history["pages"] if item["id"] == report["page_id"]), None
    )
    if page is None:
        page = {
            "id": report["page_id"],
            "issues_applied": 0,
            "distinct_lines": 0,
            "accepted_edits": 0,
            "issues": [],
        }
        history["pages"].append(page)
        history["pages"].sort(key=lambda item: item["id"])
    existing_issue = next(
        (item for item in page["issues"] if item["number"] == report["issue"]),
        None,
    )
    if existing_issue is not None:
        if existing_issue["lines"] == accepted_lines:
            return
        raise IssueProcessingError(
            f"Issue #{report['issue']} is already present in correction history "
            "with different accepted lines"
        )
    issue_record = {
        "number": report["issue"],
        "url": report["issue_url"],
        "applied_at": date.today().isoformat(),
        "lines": accepted_lines,
    }
    if report.get('reviewed_no_changes'):
        issue_record['reviewed_no_changes'] = True
        issue_record['base_commit'] = report['base_commit']
        issue_record['base_transcription_version'] = report['submitted_transcription_version']
    page["issues"].append(issue_record)
    page["issues_applied"] = len(page["issues"])
    page["accepted_edits"] = sum(len(item["lines"]) for item in page["issues"])
    page["distinct_lines"] = len(
        {line for item in page["issues"] for line in item["lines"]}
    )
    page["last_applied"] = issue_record["applied_at"]
    write_json(history_path, history)


def expected_paths(report: dict, root: Path = ROOT) -> set[str]:
    if "pages" in report:
        return set().union(*(expected_paths(page, root) for page in report["pages"])) | set(report.get("additional_paths", []))
    stem = report["page_id"]
    if report.get("source_kind", "canonical_markdown") == "ocr_candidate":
        paths = {
            report["source_path"],
            "pilot/human-review/correction-history.json",
        }
    else:
        paths = {
            f"pilot/format-v1-trial/level1-source/{stem}.md",
            f"pilot/format-v1-trial/level1/{stem}.json",
            f"pilot/format-v1-trial/generated/{stem}-page.md",
            "pilot/format-v1-trial/generated/selected-reading-views.md",
            "pilot/human-review/correction-history.json",
        }
    paths |= set(report.get("additional_paths", []))
    return paths


def changed_paths(root: Path) -> set[str]:
    output = run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        root=root,
        capture=True,
    )
    return {line[3:] for line in output.splitlines() if line.strip()}


def wait_for_deployment(commit: str, repository: str, root: Path) -> str:
    run_id = None
    for _ in range(60):
        raw = run(
            [
                "gh",
                "run",
                "list",
                "--repo",
                repository,
                "--workflow",
                "Deploy public review site",
                "--commit",
                commit,
                "--limit",
                "1",
                "--json",
                "databaseId,status,conclusion,url",
            ],
            root=root,
            capture=True,
        )
        runs = json.loads(raw)
        if runs:
            run_id = str(runs[0]["databaseId"])
            break
        time.sleep(2)
    if run_id is None:
        raise IssueProcessingError("Pages workflow did not appear for the pushed commit")
    run(
        ["gh", "run", "watch", run_id, "--repo", repository, "--exit-status"],
        root=root,
    )
    return run_id


def verify_deployment(report: dict, commit: str, pages_url: str, root: Path = ROOT) -> None:
    if "pages" in report:
        for page in report["pages"]:
            verify_deployment(page, commit, pages_url, root)
        return
    with urlopen(pages_url, timeout=30) as response:
        corpus = json.load(response)
    deployed = corpus.get("commit")
    if not isinstance(deployed, str) or not re.fullmatch(r"[0-9a-f]{40}", deployed):
        raise IssueProcessingError(f"invalid deployed corpus commit {deployed!r}")
    # A later deployment may supersede the Issue's own run. Its correction
    # history is still valid evidence if it descends from the applied commit.
    if deployed != commit:
        run(["git", "merge-base", "--is-ancestor", commit, deployed], root=root)
    if not any(
        item["number"] == report["issue"]
        for page in corpus["pages"] if page["page_id"] == report["page_id"]
        for item in page["corrections"].get("issues", [])
    ):
        raise IssueProcessingError(
            "deployed correction history does not contain the Issue"
        )


def resume_publication(
    issue_number: int,
    *,
    root: Path = ROOT,
    pages_url: str = PAGES_URL,
) -> dict:
    """Finish only verification/closure; never reapply an already committed Issue."""
    path = report_path(issue_number, root)
    report = load_json(path)
    if report.get("status") != "publication_pending" or not report.get("commit"):
        raise IssueProcessingError(f"Issue #{issue_number} has no pending publication")
    if not report.get("pushed"):
        raise IssueProcessingError("commit was not confirmed pushed; manual publication check required")
    commit = report["commit"]
    verify_deployment(report, commit, pages_url, root)
    accepted_count = len(report["accepted_lines"]) if "accepted_lines" in report else sum(
        len(child.get("applied_unflagged", []))
        for child in report.get("pages", [report])
    )
    note = (
        f"Applied {accepted_count} submitted correction(s) in commit "
        f"{commit[:7]}. Correction notation was resolved before writing Level 1 text. "
        "Tests and the deployed corpus verification passed. Any deferred second-opinion requests remain in the page's pending-question records; closure means applied, not AI-endorsed."
    )
    run(
        ["gh", "issue", "close", str(issue_number), "--repo", report["repository"],
         "--comment", note], root=root,
    )
    report["status"] = "closed"
    write_json(path, report)
    return report


def finalize(
    issue_number: int,
    *,
    root: Path = ROOT,
    local_only: bool = False,
    pages_url: str = PAGES_URL,
) -> dict:
    path = report_path(issue_number, root)
    if not path.exists():
        raise IssueProcessingError(f"missing preparation report {path}")
    report = load_json(path)
    if report.get("status") not in {"ready_to_finalize", "awaiting_second_opinion"}:
        raise IssueProcessingError(f"report status is {report.get('status')!r}")
    children = report.get("pages", [report])
    pending = [f"{child['page']}/{item['line']}" for child in children
               for item in child["second_opinions"] if item.get("decision", "pending") == "pending"]
    if pending:
        raise IssueProcessingError("second-opinion decisions still pending: " + ", ".join(pending))
    accepted = []
    for child in children:
        lines = [item["line"] for item in child["applied_unflagged"]]
        lines.extend(apply_second_opinion_decisions(child, root))
        update_history(child, lines, root)
        child["accepted_lines"] = lines
        accepted.extend([f"{child['page']}/{line}" for line in lines] if "pages" in report else lines)
    regenerate_and_test(root, report)
    changed = changed_paths(root)
    unexpected = changed - expected_paths(report, root)
    if unexpected:
        raise IssueProcessingError(
            "unexpected tracked changes prevent finalization: "
            + ", ".join(sorted(unexpected))
        )
    report["accepted_lines"] = accepted
    if local_only:
        report["status"] = "locally_finalized"
        write_json(path, report)
        return report
    branch = run(["git", "branch", "--show-current"], root=root, capture=True).strip()
    if branch != "main":
        raise IssueProcessingError(f"automatic publication requires main, found {branch!r}")
    paths = sorted(changed)
    if not paths:
        raise IssueProcessingError("no tracked changes are available to finalize")
    run(["git", "add", "--", *paths], root=root)
    run(["git", "diff", "--cached", "--check"], root=root)
    run(
        [
            "git",
            "commit",
            "-m",
            f"Apply {report['page']} corrections from issue {issue_number}",
        ],
        root=root,
    )
    commit = run(["git", "rev-parse", "HEAD"], root=root, capture=True).strip()
    report.update(status="publication_pending", commit=commit, pushed=False)
    write_json(path, report)
    run(["git", "push", "origin", branch], root=root)
    report["pushed"] = True
    write_json(path, report)
    workflow_run = wait_for_deployment(commit, report["repository"], root)
    report["workflow_run"] = int(workflow_run)
    write_json(path, report)
    return resume_publication(issue_number, root=root, pages_url=pages_url)


def process_issue(args: argparse.Namespace) -> int:
    if args.issue is None:
        args.issue = oldest_open_issue(args.repository)
        if args.issue is None:
            print("No open issues to process.")
            return 0
        print(f"Selected oldest open Issue #{args.issue}.")
    report = prepare(args.issue, repository=args.repository)
    path = report_path(args.issue)
    children = report.get("pages", [report])
    pending_count = sum(len(p["second_opinions"]) for p in children)
    applied_count = sum(len(p["applied_unflagged"]) for p in children)
    if pending_count:
        relative = "pilot/human-review/pending-questions.json"
        questions_path = ROOT / relative
        questions = load_json(questions_path) if questions_path.exists() else {"pages": {}}
        for child in children:
            records = questions['pages'].setdefault(child['page_id'], [])
            for item in child['second_opinions']:
                key = f"issue-{args.issue}/{item['line']}"
                if not any(record['id'] == key for record in records):
                    records.append({'id': key, 'status': 'pending', 'kind': 'second_opinion',
                                    'issue': args.issue, 'base_commit': child['base_commit'],
                                    'request': dict(item)})
                item['decision'] = 'accept'
        report.setdefault('additional_paths', []).append(relative)
        write_json(questions_path, questions)
        write_json(path, report)
        print(f"Preserved {pending_count} second-opinion request(s) for later review; applying submitted text.")
        pending_count = 0
    if pending_count:
        print(
            f"Applied {applied_count} unflagged change(s); "
            f"{pending_count} second opinion(s) await review."
        )
        print(path)
        return 3
    finalized = finalize(args.issue, local_only=args.local_only, pages_url=args.pages_url)
    print(
        f"Finalized Issue #{args.issue}: {len(finalized['accepted_lines'])} correction(s); "
        f"status={finalized['status']}"
    )
    return 0


def finalize_issue(args: argparse.Namespace) -> int:
    report = finalize(args.issue, local_only=args.local_only, pages_url=args.pages_url)
    print(
        f"Finalized Issue #{args.issue}: {len(report['accepted_lines'])} correction(s); "
        f"status={report['status']}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, handler in (("process", process_issue), ("finalize", finalize_issue)):
        command = subparsers.add_parser(name)
        if name == "process":
            command.add_argument("issue", type=int, nargs="?",
                                 help="issue number (default: oldest open issue)")
        else:
            command.add_argument("issue", type=int)
        command.add_argument("--repository", default=REPOSITORY)
        command.add_argument("--pages-url", default=PAGES_URL)
        command.add_argument(
            "--local-only",
            action="store_true",
            help="stop after local generation and tests without Git or GitHub writes",
        )
        command.set_defaults(handler=handler)
    args = parser.parse_args()
    try:
        return args.handler(args)
    except (IssueProcessingError, OSError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
