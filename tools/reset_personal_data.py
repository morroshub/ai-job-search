#!/usr/bin/env python3
"""Preview and reset local personal data without shell deletion."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator


SCRIPT_ROOT = Path(__file__).resolve().parent
TEMPLATE_ROOT = SCRIPT_ROOT / "reset_templates" / "profile"
PROFILE_TARGETS = (
    "CLAUDE.md",
    ".claude/skills/job-application-assistant/01-candidate-profile.md",
    ".claude/skills/job-application-assistant/02-behavioral-profile.md",
    ".claude/skills/job-application-assistant/03-writing-style.md",
    ".claude/skills/job-application-assistant/04-job-evaluation.md",
    ".claude/skills/job-application-assistant/05-cv-templates.md",
    ".claude/skills/job-application-assistant/06-cover-letter-templates.md",
    ".claude/skills/job-application-assistant/07-interview-prep.md",
    ".claude/skills/job-scraper/search-queries.md",
    "cv/main_example.tex",
)
DOCUMENT_ROOTS = (
    "documents/cv",
    "documents/linkedin",
    "documents/diplomas",
    "documents/references",
    "documents/private",
    "documents/applications",
    "documents/postings",
    "documents/interview",
)
STATE_FILES = (
    "job_search_tracker.csv",
    "salary_data.json",
)
PRESERVED_PATHS = {
    "documents/README.md",
    "documents/applications/.gitkeep",
    "documents/cv/.gitkeep",
    "documents/diplomas/.gitkeep",
    "documents/linkedin/.gitkeep",
    "documents/postings/.gitkeep",
    "documents/references/.gitkeep",
    "upskill/.gitkeep",
}
VALID_SCOPES = {"profile", "documents", "generated", "state", "all"}
GENERATED_COVER_PATTERNS = ("cover_*", "Cover_*")
ENABLED_TRUE_PATTERN = re.compile(
    r"(?m)^enabled:[ \t]*true(?P<suffix>[ \t]+#[^\r\n]*|[ \t]*)(?P<eol>\r?)$"
)
EXTERNAL_OUTPUT_WARNING = (
    "Generated outputs outside the repository are out of scope and must be removed manually."
)


class ResetError(RuntimeError):
    """A reset safety contract was violated."""


@dataclass(frozen=True)
class Operation:
    kind: str
    relative: str
    before: str
    template: Path | None = None

    def public(self) -> dict[str, object]:
        return {
            "operation": self.kind,
            "path": self.relative,
            "before_sha256": self.before,
        }


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _relative_parts(relative: str) -> tuple[str, ...]:
    relative_path = Path(relative)
    if not relative or relative_path.is_absolute() or ".." in relative_path.parts:
        raise ResetError(f"Unsafe relative path: {relative!r}")
    return relative_path.parts


@contextmanager
def _posix_parent(
    repo: Path, relative: str, *, create: bool = False
) -> Iterator[tuple[int, str]]:
    parts = _relative_parts(relative)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(repo, flags)
    try:
        for part in parts[:-1]:
            try:
                child = os.open(part, flags, dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(part, dir_fd=descriptor)
                child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor, parts[-1]
    finally:
        os.close(descriptor)


@contextmanager
def _windows_parent(
    repo: Path, relative: str, *, create: bool = False
) -> Iterator[tuple[Path, str]]:
    """Hold parent handles and fail if any path identity changes."""
    import ctypes
    from ctypes import wintypes

    parts = _relative_parts(relative)
    create_file = ctypes.windll.kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    close_handle = ctypes.windll.kernel32.CloseHandle
    get_type = ctypes.windll.kernel32.GetFileType

    class FileInformation(ctypes.Structure):
        _fields_ = (
            ("attributes", wintypes.DWORD),
            ("creation_time", wintypes.FILETIME),
            ("access_time", wintypes.FILETIME),
            ("write_time", wintypes.FILETIME),
            ("volume_serial", wintypes.DWORD),
            ("size_high", wintypes.DWORD),
            ("size_low", wintypes.DWORD),
            ("links", wintypes.DWORD),
            ("file_index_high", wintypes.DWORD),
            ("file_index_low", wintypes.DWORD),
        )

    get_information = ctypes.windll.kernel32.GetFileInformationByHandle
    get_information.argtypes = (wintypes.HANDLE, ctypes.POINTER(FileInformation))
    get_information.restype = wintypes.BOOL

    def identity(handle: int) -> tuple[int, int, int]:
        information = FileInformation()
        if not get_information(handle, ctypes.byref(information)):
            raise ctypes.WinError()
        return (
            information.volume_serial,
            information.file_index_high,
            information.file_index_low,
        )

    def open_directory(path: Path) -> int:
        handle = create_file(
            str(path),
            read_attributes,
            share_read,
            None,
            open_existing,
            open_reparse_directory,
            None,
        )
        if handle == invalid:
            raise ctypes.WinError()
        return handle

    def verify_chain() -> None:
        for path, expected in identities:
            check = open_directory(path)
            try:
                if identity(check) != expected:
                    raise ResetError(f"Parent changed during reset: {relative}")
            finally:
                close_handle(check)

    invalid = wintypes.HANDLE(-1).value
    read_attributes = 0x0080
    share_read = 0x0001  # Request the strongest practical directory sharing mode.
    open_existing = 3
    open_reparse_directory = 0x02000000 | 0x00200000
    file_type_disk = 0x0001
    reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    directory_attribute = getattr(stat, "FILE_ATTRIBUTE_DIRECTORY", 0x0010)
    handles: list[int] = []
    identities: list[tuple[Path, tuple[int, int, int]]] = []
    cursor = repo
    try:
        for part in (None, *parts[:-1]):
            if part is not None:
                cursor /= part
                if not cursor.exists():
                    if not create:
                        raise FileNotFoundError(cursor)
                    cursor.mkdir()
            handle = open_directory(cursor)
            handles.append(handle)
            attributes = os.lstat(cursor).st_file_attributes
            if get_type(handle) != file_type_disk or not attributes & directory_attribute:
                raise ResetError(f"Expected a directory: {cursor}")
            if attributes & reparse_attribute:
                raise ResetError(f"Refusing symlink or junction: {relative}")
            identities.append((cursor, identity(handle)))
        verify_chain()
        yield cursor, parts[-1]
    finally:
        try:
            if identities:
                verify_chain()
        finally:
            for handle in reversed(handles):
                close_handle(handle)


def _parent(repo: Path, relative: str, *, create: bool = False):
    if os.name == "nt":
        return _windows_parent(repo, relative, create=create)
    return _posix_parent(repo, relative, create=create)


def _windows_read_file(path: Path, relative: str) -> bytes:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    create_file = ctypes.windll.kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    handle = create_file(
        str(path),
        0x80000000,  # GENERIC_READ
        0x0001,  # FILE_SHARE_READ; deny write/delete while fingerprinting.
        None,
        3,  # OPEN_EXISTING
        0x00200000,  # FILE_FLAG_OPEN_REPARSE_POINT
        None,
    )
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError()
    try:
        attributes = os.lstat(path).st_file_attributes
        reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
        if attributes & reparse:
            raise ResetError(f"Refusing symlink or junction: {relative}")
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        handle = None
        with os.fdopen(descriptor, "rb") as stream:
            return stream.read()
    finally:
        if handle is not None:
            ctypes.windll.kernel32.CloseHandle(handle)


def secure_read_bytes(repo: Path, relative: str) -> bytes | None:
    try:
        with _parent(repo, relative) as (parent, name):
            if os.name == "nt":
                path = parent / name
                return _windows_read_file(path, relative)
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(name, flags, dir_fd=parent)
            try:
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    raise ResetError(f"Expected a file: {relative}")
                with os.fdopen(os.dup(descriptor), "rb") as stream:
                    return stream.read()
            finally:
                os.close(descriptor)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise ResetError(f"Refusing symlink or junction: {relative}") from error
        raise


def current_fingerprint(repo: Path, relative: str) -> str:
    content = secure_read_bytes(repo, relative)
    return "missing" if content is None else sha256_bytes(content)


def safe_path(repo: Path, relative: str) -> Path:
    relative_path = Path(relative)
    if not relative or relative_path.is_absolute() or ".." in relative_path.parts:
        raise ResetError(f"Unsafe relative path: {relative!r}")
    candidate = repo / relative_path
    cursor = candidate
    while cursor != repo:
        attributes = getattr(cursor.lstat(), "st_file_attributes", 0) if cursor.exists() else 0
        reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if cursor.is_symlink() or (reparse_point and attributes & reparse_point):
            raise ResetError(f"Refusing symlink or junction: {relative}")
        if cursor.parent == cursor:
            raise ResetError(f"Path escapes repository: {relative}")
        cursor = cursor.parent
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(repo)
    except ValueError as error:
        raise ResetError(f"Path escapes repository: {relative}") from error
    return candidate


def relative_path(repo: Path, path: Path) -> str:
    return path.relative_to(repo).as_posix()


def files_below(repo: Path, relative_root: str) -> Iterable[Path]:
    root = safe_path(repo, relative_root)
    if not root.exists():
        return ()
    if not root.is_dir():
        raise ResetError(f"Expected a directory: {relative_root}")
    files: list[Path] = []
    for path in root.rglob("*"):
        relative = relative_path(repo, path)
        safe_path(repo, relative)
        if path.is_file() and relative not in PRESERVED_PATHS:
            files.append(path)
    return files


def delete_operation(repo: Path, path: Path) -> Operation:
    relative = relative_path(repo, path)
    safe_path(repo, relative)
    return Operation("delete", relative, current_fingerprint(repo, relative))


def profile_operations(repo: Path) -> list[Operation]:
    operations: list[Operation] = []
    for relative in PROFILE_TARGETS:
        target = safe_path(repo, relative)
        template = TEMPLATE_ROOT / f"{relative}.template"
        if not template.is_file():
            raise ResetError(f"Missing reset template: {template}")
        content = secure_read_bytes(repo, relative)
        matches_template = (
            content is not None
            and content.decode("utf-8").replace("\r\n", "\n")
            == template.read_text(encoding="utf-8")
        )
        if not matches_template:
            operations.append(
                Operation("restore", relative, current_fingerprint(repo, relative), template)
            )

    skills_root = safe_path(repo, ".agents/skills")
    if skills_root.exists():
        for skill in sorted(skills_root.glob("*/SKILL.md")):
            relative = relative_path(repo, skill)
            safe_path(repo, relative)
            content = secure_read_bytes(repo, relative)
            if content is None:
                continue
            text = content.decode("utf-8")
            if ENABLED_TRUE_PATTERN.search(text):
                operations.append(
                    Operation("disable", relative, current_fingerprint(repo, relative))
                )
    return operations


def document_operations(repo: Path) -> list[Operation]:
    return [
        delete_operation(repo, path)
        for root in DOCUMENT_ROOTS
        for path in files_below(repo, root)
    ]


def generated_operations(repo: Path) -> list[Operation]:
    paths: set[Path] = set()
    cv = safe_path(repo, "cv")
    if cv.is_dir():
        paths.update(
            path
            for path in cv.glob("main_*")
            if path.is_file() and path.name != "main_example.tex"
        )
    covers = safe_path(repo, "cover_letters")
    if covers.is_dir():
        for pattern in GENERATED_COVER_PATTERNS:
            paths.update(
                path
                for path in covers.glob(pattern)
                if path.is_file() and path.name != "cover_example.tex"
            )
    for root in ("reports", "upskill"):
        paths.update(files_below(repo, root))
    for pattern in ("job-inbox*.html", "job-dashboard*.html"):
        paths.update(path for path in repo.glob(pattern) if path.is_file())
    return [delete_operation(repo, path) for path in sorted(paths)]


def state_operations(repo: Path) -> list[Operation]:
    paths: set[Path] = set()
    for relative in STATE_FILES:
        path = safe_path(repo, relative)
        if path.is_file():
            paths.add(path)
    paths.update(files_below(repo, "gmail_sync"))
    for directory in repo.rglob("job_scraper"):
        relative = relative_path(repo, directory)
        safe_path(repo, relative)
        if not directory.is_dir():
            continue
        for name in ("seen_jobs.json", "notion_sync.json"):
            path = directory / name
            if path.is_file():
                paths.add(path)
    return [delete_operation(repo, path) for path in sorted(paths)]


def collect_operations(repo: Path, scope: str) -> list[Operation]:
    selected = {scope} if scope != "all" else {"profile", "documents", "generated", "state"}
    operations: list[Operation] = []
    if "profile" in selected:
        operations.extend(profile_operations(repo))
    if "documents" in selected:
        operations.extend(document_operations(repo))
    if "generated" in selected:
        operations.extend(generated_operations(repo))
    if "state" in selected:
        operations.extend(state_operations(repo))
    unique = {(operation.kind, operation.relative): operation for operation in operations}
    return sorted(unique.values(), key=lambda operation: (operation.relative, operation.kind))


def plan_id(scope: str, operations: list[Operation]) -> str:
    payload = {
        "scope": scope,
        "operations": [operation.public() for operation in operations],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return sha256_bytes(encoded)


def secure_atomic_write(repo: Path, relative: str, content: bytes) -> None:
    with _parent(repo, relative, create=True) as (parent, name):
        temporary_name = f".{name}.reset.tmp"
        if os.name == "nt":
            target = parent / name
            temporary = parent / temporary_name
            try:
                with temporary.open("xb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary.replace(target)
            finally:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass
            return
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(temporary_name, flags, 0o600, dir_fd=parent)
        try:
            with os.fdopen(descriptor, "wb", closefd=False) as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(
                temporary_name,
                name,
                src_dir_fd=parent,
                dst_dir_fd=parent,
            )
        finally:
            os.close(descriptor)
            try:
                os.unlink(temporary_name, dir_fd=parent)
            except FileNotFoundError:
                pass


def secure_unlink(repo: Path, relative: str) -> None:
    with _parent(repo, relative) as (parent, name):
        if os.name == "nt":
            (parent / name).unlink()
        else:
            os.unlink(name, dir_fd=parent)


def apply_operations(repo: Path, operations: list[Operation]) -> None:
    for operation in operations:
        safe_path(repo, operation.relative)
        if current_fingerprint(repo, operation.relative) != operation.before:
            raise ResetError(f"Target changed after preview: {operation.relative}")
        if operation.kind == "restore":
            if operation.template is None:
                raise ResetError(f"No template for {operation.relative}")
            secure_atomic_write(repo, operation.relative, operation.template.read_bytes())
        elif operation.kind == "disable":
            content = secure_read_bytes(repo, operation.relative)
            if content is None:
                raise ResetError(f"Target changed after preview: {operation.relative}")
            text = content.decode("utf-8")
            updated, count = ENABLED_TRUE_PATTERN.subn(
                lambda match: (
                    f"enabled: false{match.group('suffix')}{match.group('eol')}"
                ),
                text,
            )
            if count != 1:
                raise ResetError(f"Expected one enabled flag: {operation.relative}")
            secure_atomic_write(repo, operation.relative, updated.encode("utf-8"))
        elif operation.kind == "delete":
            secure_unlink(repo, operation.relative)
        else:
            raise ResetError(f"Unknown operation: {operation.kind}")


def render(payload: dict[str, object], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return
    print(f"Scope: {payload['scope']}")
    print(f"Plan: {payload['plan_id']}")
    for warning in payload.get("warnings", []):
        print(f"Warning: {warning}")
    operations = payload.get("operations", [])
    if not operations:
        print("Already clean.")
    for operation in operations:
        print(f"- {operation['operation']}: {operation['path']}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=SCRIPT_ROOT.parent)
    parser.add_argument("--scope", choices=sorted(VALID_SCOPES), required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--confirmation")
    parser.add_argument("--plan")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        repo = args.repo.resolve(strict=True)
        if not repo.is_dir():
            raise ResetError(f"Repository root is not a directory: {repo}")
        operations = collect_operations(repo, args.scope)
        identifier = plan_id(args.scope, operations)
        payload: dict[str, object] = {
            "scope": args.scope,
            "plan_id": identifier,
            "operations": [operation.public() for operation in operations],
            "warnings": (
                [EXTERNAL_OUTPUT_WARNING]
                if args.scope in {"generated", "all"}
                else []
            ),
            "status": "preview",
        }
        if args.preview:
            render(payload, args.json)
            return 0
        if args.confirmation != "RESET":
            raise ResetError("Execution requires exact --confirmation RESET")
        if args.plan != identifier:
            raise ResetError("Plan mismatch; preview again before executing")
        apply_operations(repo, operations)
        residual = collect_operations(repo, args.scope)
        if residual:
            raise ResetError("Reset verification failed; selected targets remain")
        payload["status"] = "reset"
        render(payload, args.json)
        return 0
    except (OSError, ResetError, UnicodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
