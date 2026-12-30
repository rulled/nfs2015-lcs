#!/usr/bin/env python3
"""Development package 0.1.0: checksummed ZIP builder and additive AC installer.

Standard library only. The map is ``<repo>/src -> <AC root>``; checked-in
filter/script files are normalized into ``system/cfg/ppfilters`` for AC, while
``extension/...`` paths stay at the AC root. This tool never edits game
settings, launcher state, Documents, or AppData. Tests use a separate temp copy.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import uuid
import zipfile
from typing import Callable, Sequence

VERSION = "0.1.0"
PACKAGE_RELEASE = "0.1.0-dev"
PRODUCT = "NFS 2015 LCS Edition"
PROTOCOL = 1
EXIT_REFUSED = 2
RECEIPT_DIR = "install/NFS2015-LCS-Package"
STATE_FILE = "receipt.json"
MANIFEST_FILE = "NFS2015-LCS-manifest.json"
FILTER = f"system/cfg/ppfilters/{PRODUCT}.ini"
SCRIPT = f"system/cfg/ppfilters/purelcs_scripts/{PRODUCT}.lua"
LEGACY = "system/cfg/ppfilters/NFS 2015"
OLD_LUT = "extension/textures/color_grading/NFS2015W.png"
ZIP_TIME = (2000, 1, 1, 0, 0, 0)
CHUNK = 1024 * 1024
MAX_CONTROL = 1024 * 1024
MAX_ENTRIES = 1024
MAX_FILE = 256 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024


class InstallError(Exception):
    """An expected refusal; no traceback is useful to the caller."""


class TransactionError(InstallError):
    """An interrupted operation or a hash mismatch; leave evidence in place."""


@dataclass(frozen=True)
class FileEntry:
    path: str
    sha256: str
    size: int

    @classmethod
    def parse(cls, row: object) -> "FileEntry":
        if not isinstance(row, dict) or set(row) != {"path", "sha256", "size"}:
            raise InstallError("manifest file must have path, sha256, size")
        path, digest, size = row["path"], row["sha256"], row["size"]
        _safe(path, "manifest path")
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest) or type(size) is not int or not 0 <= size <= MAX_FILE:
            raise InstallError(f"invalid digest/size in manifest: {path}")
        return cls(path, digest, size)

    def as_json(self) -> dict:
        return {"path": self.path, "sha256": self.sha256, "size": self.size}


def _safe(value: object, label: str) -> str:
    """Preserve filename case, but reject rooted, escaping, Windows-alias names."""
    if (not isinstance(value, str) or not value or len(value) > 240 or "\\" in value
            or value.startswith("/") or ":" in value
            or any(ord(c) < 32 or 0x7F <= ord(c) <= 0x9F for c in value)):
        raise InstallError(f"unsafe {label}: {value!r}")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise InstallError(f"unsafe {label}: invalid Unicode") from exc
    if any(not p or p in {".", ".."} or p != p.strip() or p.endswith(".") for p in value.split("/")):
        raise InstallError(f"unsafe {label}: {value!r}")
    return value


def _lower(value: str) -> str:
    return value.casefold()


def _within(rel: str, base: str) -> bool:
    r, b = _lower(rel), _lower(base)
    return r == b or r.startswith(b + "/")


KEPT = (LEGACY, "apps/lua/PurePP", "apps/lua/PureConfig")


def _allowed(rel: str) -> bool:
    r = _lower(rel)
    if any(_within(r, kept) for kept in KEPT):
        return False
    if _within(r, "extension/lua/pp-filters/nfs2015") and not _within(r, "extension/lua/pp-filters/nfs2015-lcs"):
        return False
    product = _lower(PRODUCT)
    script_dir = f"system/cfg/ppfilters/{product}"
    pure_scripts = f"system/cfg/ppfilters/purelcs_scripts/{product}"
    return (
        r == _lower(FILTER)
        or _within(r, script_dir)
        or r == pure_scripts + ".lua"
        or _within(r, pure_scripts)
        or _within(r, "extension/lua/pp-filters/nfs2015-lcs")
        # Product-owned W texture; never overwrite an existing different copy.
        or r == "extension/textures/color_grading/nfs2015w.png"
    )


def _entries(rows: list[FileEntry]) -> tuple[FileEntry, ...]:
    result = tuple(sorted(rows, key=lambda e: e.path))
    if not result or len(result) > MAX_ENTRIES or sum(e.size for e in result) > MAX_TOTAL:
        raise InstallError("payload exceeds entry or size limits")
    for i, row in enumerate(result):
        _safe(row.path, "payload path")
        if not re.fullmatch(r"[0-9a-f]{64}", row.sha256) or not 0 <= row.size <= MAX_FILE:
            raise InstallError(f"invalid file row: {row.path}")
        if not _allowed(row.path):
            raise InstallError(f"payload path outside owned product trees or reserved: {row.path}")
        for other in result[:i]:
            if _lower(row.path) == _lower(other.path) or _within(row.path, other.path) or _within(other.path, row.path):
                raise InstallError(f"overlapping payload paths: {other.path}, {row.path}")
    if not {FILTER, SCRIPT} <= {row.path for row in result}:
        raise InstallError(f"payload must include {FILTER} and {SCRIPT}")
    return result


def _is_link(path: Path) -> bool:
    return path.is_symlink() or bool(hasattr(os.path, "isjunction") and os.path.isjunction(path))


def _regular(path: Path) -> None:
    if _is_link(path) or not stat.S_ISREG(path.lstat().st_mode):
        raise InstallError(f"not a regular file: {path}")


def _hash_file(path: Path) -> str:
    _regular(path)
    with path.open("rb") as fh:
        digest = hashlib.sha256()
        while data := fh.read(CHUNK):
            digest.update(data)
    return digest.hexdigest()


def _read_bounded(path: Path, maximum: int = MAX_CONTROL) -> bytes:
    _regular(path)
    with path.open("rb") as fh:
        data = fh.read(maximum + 1)
    if len(data) > maximum:
        raise InstallError(f"file exceeds {maximum} bytes: {path}")
    return data


def _same(path: Path, row: FileEntry) -> bool:
    return path.stat().st_size == row.size and _hash_file(path) == row.sha256


def _pretty(obj: object) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _json(raw: bytes) -> dict:
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise InstallError(f"invalid JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise InstallError("expected a JSON object")
    return obj


def _manifest(purpose: str, rows: tuple[FileEntry, ...]) -> dict:
    if purpose not in {"package", "install"}:
        raise InstallError(f"unknown manifest purpose: {purpose}")
    out = {
        "format": f"nfs2015-lcs-{purpose}/1", "purpose": purpose, "id": PRODUCT,
        "version": VERSION, "release": PACKAGE_RELEASE, "protocol": PROTOCOL,
        "required_paths": [FILTER, SCRIPT], "controls": "off", "profile_hint": "Pure LCS",
        "files": [row.as_json() for row in rows],
    }
    if purpose == "package":
        out["source_map"] = "src root -> AC root; filter/script -> system/cfg/ppfilters"
        out["settings"] = "not included; launcher may overwrite selections"
    return out


def _parse_files(doc: dict) -> tuple[FileEntry, ...]:
    rows = doc.get("files")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise InstallError("manifest files must be a list of objects")
    return _entries([FileEntry.parse(row) for row in rows])


def _verify_manifest(raw: bytes, purpose: str) -> tuple[dict, tuple[FileEntry, ...]]:
    doc = _json(raw)
    entries = _parse_files(doc)
    if doc != _manifest(purpose, entries):
        raise InstallError(f"manifest does not match the v{VERSION} {purpose} schema")
    return doc, entries


def _scan_source(root: Path) -> tuple[FileEntry, ...]:
    if not root.is_dir() or _is_link(root):
        raise InstallError(f"source folder not found (not a file or link): {root}")
    entries: list[FileEntry] = []
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        here = Path(dirpath)
        if any(_is_link(here / d) for d in dirs):
            raise InstallError(f"link in source tree: {here}")
        for name in files:
            path = here / name
            _regular(path)
            rel = _safe(path.relative_to(root).as_posix(), "source path")
            entries.append(FileEntry(rel, _hash_file(path), path.stat().st_size))
    if not entries:
        raise InstallError(f"empty source folder: {root}; expected {FILTER} and {SCRIPT}")
    return _entries(entries)


def _translate(rel: str) -> str:
    """Turn measured src file IDs into actual AC-root layout."""
    if rel == f"{PRODUCT}/NFS 2015 LCS Edition.ini":
        return FILTER
    if rel == f"{PRODUCT}/purelcs_scripts/NFS 2015 LCS Edition.lua":
        return SCRIPT
    prefix = f"{PRODUCT}/purelcs_scripts/{PRODUCT}/"
    if rel.startswith(prefix):
        return f"system/cfg/ppfilters/purelcs_scripts/{PRODUCT}/" + rel[len(prefix):]
    return rel


def _packaging_view(source: Path, tmp: Path) -> Path:
    """Map repo src into a temporary AC-shaped view; source stays untouched."""
    if not source.is_dir() or _is_link(source):
        raise InstallError(f"source folder not found (not a file or link): {source}")
    if source.name != "src":
        return source
    view = tmp / "mapped"
    view.mkdir(parents=True, exist_ok=True)
    for dirpath, dirs, names in os.walk(source, followlinks=False):
        here = Path(dirpath)
        if any(_is_link(here / d) for d in dirs):
            raise InstallError(f"link in source tree: {here}")
        for name in names:
            path = here / name
            _regular(path)
            rel = _safe(path.relative_to(source).as_posix(), "source path")
            if rel.startswith(PRODUCT + "/") and not rel.startswith((f"{PRODUCT}/NFS 2015 LCS Edition.ini", f"{PRODUCT}/purelcs_scripts/")):
                raise InstallError(f"unmapped product source path: {rel}")
            mapped = _translate(rel)
            dest = view.joinpath(*mapped.split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(_read_bounded(path, MAX_FILE))
    return view


def _check_dirs_under(root: Path, rel: str) -> None:
    cur = root
    for part in rel.split("/")[:-1]:
        cur = cur / part
        if not os.path.lexists(cur):
            return
        if _is_link(cur) or not cur.is_dir():
            raise InstallError(f"link or non-directory in payload ancestry: {cur}")


def _validate_dest(root: Path, rows: tuple[FileEntry, ...]) -> None:
    if _is_link(root) or not root.is_dir():
        raise InstallError(f"AC root is not an ordinary directory: {root}")
    for row in rows:
        _check_dirs_under(root, row.path)
        path = root.joinpath(*row.path.split("/"))
        if _is_link(path) or (os.path.lexists(path) and not path.is_file()):
            raise InstallError(f"existing link or non-file at payload path: {path}")
        if os.path.lexists(path) and not _same(path, row):
            raise InstallError(f"existing file differs (refusing overwrite): {path}")


def _receipt_paths(root: Path) -> tuple[Path, Path, Path]:
    folder = root / RECEIPT_DIR
    return folder, folder / "claim.json", folder / "commit.json"


def _installed(root: Path) -> tuple[Path, dict, tuple[FileEntry, ...]] | None:
    folder = root / RECEIPT_DIR
    state = folder / STATE_FILE
    if not os.path.lexists(state):
        return None
    doc = _json(_read_bounded(state))
    rel = _safe(doc.get("relative_path"), "receipt path")
    path = folder.joinpath(Path(rel).name)
    if path.parent != folder or not path.name.startswith("receipt-") or path.suffix != ".json":
        raise InstallError(f"invalid installed receipt location: {rel}")
    receipt = _json(_read_bounded(path))
    rows = _parse_files(receipt)
    required = {"format", "purpose", "id", "version", "release", "protocol", "relative_path", "manifest_sha256", "files"}
    if (not required <= set(receipt) or receipt.get("format") != "nfs2015-lcs-receipt/1"
            or receipt.get("purpose") != "install" or receipt.get("id") != PRODUCT or receipt.get("version") != VERSION
            or receipt.get("release") != PACKAGE_RELEASE or receipt.get("protocol") != PROTOCOL or receipt.get("relative_path") != rel):
        raise InstallError("installed receipt does not match this package protocol")
    return path, receipt, rows


def _unresolved(root: Path) -> None:
    folder = root / RECEIPT_DIR
    if not os.path.lexists(folder):
        return
    if _is_link(folder) or not folder.is_dir():
        raise InstallError(f"receipt directory is not an ordinary directory: {folder}")
    for p in sorted(folder.iterdir(), key=lambda x: x.name):
        if p.name == "receipt.get":
            raise InstallError(f"unresolved transaction file: {p}")
        if p.name in {STATE_FILE} or p.name.startswith("receipt-"):
            continue
        raise InstallError(f"unresolved transaction/control file: {p}")


def _new_file(path: Path, data: bytes) -> None:
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        view = memoryview(data)
        while view:
            sent = os.write(fd, view)
            if not sent:
                raise OSError("short write")
            view = view[sent:]
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_journal(folder: Path, name: str, doc: dict) -> None:
    body = _pretty(doc)
    if len(body) > MAX_CONTROL:
        raise TransactionError("journal exceeds size limit")
    _new_file(folder / name, body)


def _remove_empty_dirs(root: Path, dirs: Sequence[str]) -> None:
    for rel in sorted(set(dirs), key=lambda s: (len(s.split("/")), s), reverse=True):
        _safe(rel, "owned directory")
        if not (rel == RECEIPT_DIR or any(_within(rel, parent) for parent in ("system", "system/cfg", "system/cfg/ppfilters", "extension"))):
            raise TransactionError(f"unowned directory in journal: {rel}")
        path = root.joinpath(*rel.split("/"))
        if os.path.lexists(path):
            if _is_link(path) or not path.is_dir():
                raise TransactionError(f"owned directory became a link/non-directory: {path}")
            try:
                path.rmdir()  # Never recursive: unrelated files keep their parent.
            except OSError:
                pass


def _new_dirs(root: Path, rows: Sequence[FileEntry]) -> list[str]:
    needed = {RECEIPT_DIR}
    for row in rows:
        for n in range(1, len(row.path.split("/"))):
            needed.add("/".join(row.path.split("/")[:n]))
    for rel in needed:
        path = root.joinpath(*rel.split("/"))
        if os.path.lexists(path) and (_is_link(path) or not path.is_dir()):
            raise InstallError(f"existing link or non-directory in payload ancestry: {path}")
    return sorted((rel for rel in needed if not os.path.lexists(root.joinpath(*rel.split("/")))),
                  key=lambda s: (len(s.split("/")), s))


def _commit(root: Path, rows: tuple[FileEntry, ...], payload_source: Path,
            what: str, *, fault: Callable[[str], None] | None = None) -> dict:
    """Stage once, reserve via journal, publish as a single new state receipt.

    ``claim.json`` lists every exclusively created payload and destination
    directory before the first payload is created. Control files and payload
    are created with O_EXCL and never opened for writing afterwards. State is
    published last via an atomic rename; until then it is a unique hidden temp.
    """
    folder, claim_path, commit_path = _receipt_paths(root)
    if os.path.lexists(root / MANIFEST_FILE) or os.path.lexists(folder / STATE_FILE):
        raise InstallError("another install receipt or manifest already exists (uninstall first)")
    _unresolved(root)
    _validate_dest(root, rows)
    dirs = _new_dirs(root, rows)
    receipt_name = f"receipt-{uuid.uuid4().hex}.json"
    receipt_path = folder / receipt_name
    if os.path.lexists(receipt_path):
        raise TransactionError(f"receipt name collision: {receipt_path}")
    manifest_bytes = _pretty(_manifest("install", rows))
    preexisting = [row.path for row in rows if os.path.lexists(root.joinpath(*row.path.split("/")))]
    receipt = {
        "format": "nfs2015-lcs-receipt/1", "purpose": "install", "id": PRODUCT,
        "version": VERSION, "release": PACKAGE_RELEASE, "protocol": PROTOCOL,
        "relative_path": receipt_path.relative_to(root).as_posix(),
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(), "files": [row.as_json() for row in rows],
        "preexisting": preexisting,
    }
    receipt_bytes = _pretty(receipt)
    temp_state = folder / f".{STATE_FILE}.{uuid.uuid4().hex}.tmp"
    created: list[str] = []
    try:
        for rel in dirs:
            root.joinpath(*rel.split("/")).mkdir(parents=True, exist_ok=True)
        claim = {
            "format": "nfs2015-lcs-claim/1", "id": PRODUCT, "version": VERSION,
            "release": PACKAGE_RELEASE, "protocol": PROTOCOL, "receipt": receipt_path.relative_to(root).as_posix(),
            "created_dirs": dirs, "files": [row.as_json() for row in rows],
        }
        _write_journal(folder, "claim.json", claim)
        if fault:
            fault("claim")
        for row in rows:
            dest = root.joinpath(*row.path.split("/"))
            _check_dirs_under(root, row.path)
            src = payload_source / "payload" / Path(*row.path.split("/"))
            if not _same(src, row):
                raise TransactionError(f"staged payload changed before commit: {row.path}")
            if os.path.lexists(dest):
                if not _same(dest, row):
                    raise TransactionError(f"reserved destination changed before commit: {dest}")
                continue  # Preexisting byte-identical file: never write or own it.
            _new_file(dest, _read_bounded(src, MAX_FILE))
            created.append(row.path)
            if fault:
                fault("after:" + row.path)
        _new_file(root / MANIFEST_FILE, manifest_bytes)
        if fault:
            fault("manifest")
        _new_file(receipt_path, receipt_bytes)
        if fault:
            fault("receipt")
        _new_file(temp_state, receipt_bytes)
        if fault:
            fault("before-publish")
        os.rename(temp_state, folder / STATE_FILE)
        if fault:
            fault("after-publish")
        _write_journal(folder, "commit.json", {
            "format": "nfs2015-lcs-commit/1", "id": PRODUCT, "version": VERSION, "protocol": PROTOCOL,
            "receipt": receipt_path.relative_to(root).as_posix(), "created_dirs": dirs,
            "files": [row.as_json() for row in rows], "created": created, "preexisting": preexisting,
        })
        (folder / "claim.json").unlink()
        if fault:
            fault("committed")
        return {"source": what, "installed_count": len(rows), "installed": [row.path for row in rows],
                "receipt": receipt_path.relative_to(root).as_posix(), "manifest": MANIFEST_FILE}
    except BaseException as exc:
        # Commit hard-fails at the first error. Keep the journal in place for
        # explicit uninstall: another process may see partial payload present.
        if not isinstance(exc, InstallError) or isinstance(exc, TransactionError) or (folder / "claim.json").exists():
            raise TransactionError(f"install interrupted ({exc}); inspect then run uninstall") from exc
        raise


def _verify_claimed(root: Path, journal: dict) -> tuple[tuple[FileEntry, ...], Path]:
    if (journal.get("format"), journal.get("id"), journal.get("version"), journal.get("release"), journal.get("protocol")) != (
            "nfs2015-lcs-claim/1", PRODUCT, VERSION, PACKAGE_RELEASE, PROTOCOL):
        raise TransactionError("claim does not match this package protocol")
    receipt = _safe(journal.get("receipt"), "claim receipt")
    if not receipt.startswith(RECEIPT_DIR + "/receipt-") or Path(receipt).parent.as_posix() != RECEIPT_DIR:
        raise TransactionError("claim receipt path outside owned receipt namespace")
    rows = _parse_files(journal)
    dirs = journal.get("created_dirs")
    if not isinstance(dirs, list) or any(not isinstance(d, str) for d in dirs):
        raise TransactionError("claim directory list is invalid")
    for rel in dirs:
        _safe(rel, "claim directory")
    return rows, root.joinpath(*receipt.split("/"))


def _verify_committed(root: Path, journal: dict) -> tuple[tuple[FileEntry, ...], list[str]]:
    if (journal.get("format"), journal.get("id"), journal.get("version"), journal.get("protocol")) != (
            "nfs2015-lcs-commit/1", PRODUCT, VERSION, PROTOCOL):
        raise TransactionError("commit journal does not match this package protocol")
    rows = _parse_files(journal)
    created = journal.get("created")
    created = journal.get("created")
    if not isinstance(created, list) or not set(created) <= {row.path for row in rows}:
        raise TransactionError("commit journal created-file list is invalid")
    preexisting = journal.get("preexisting", [])
    if not isinstance(preexisting, list) or not set(preexisting) <= {row.path for row in rows} or set(created) & set(preexisting):
        raise TransactionError("commit journal preexisting-file list is invalid")
    receipt_name = _safe(journal.get("receipt"), "commit receipt")
    receipt_path = root.joinpath(*receipt_name.split("/"))
    if receipt_path.parent != root / RECEIPT_DIR or not receipt_path.name.startswith("receipt-"):
        raise TransactionError("commit receipt path is invalid")
    return rows, receipt_path.relative_to(root).as_posix()


def _strip_control(root: Path, journal: dict, rows: tuple[FileEntry, ...]) -> None:
    receipt_path = root / journal["receipt"]
    manifest_path = root / MANIFEST_FILE
    if os.path.lexists(manifest_path):
        manifest = _json(_read_bounded(manifest_path))
        if manifest != _manifest("install", rows) or _read_bounded(manifest_path) != _pretty(_manifest("install", rows)):
            raise TransactionError("install manifest changed or does not match journal")
    state = root / RECEIPT_DIR / STATE_FILE
    if os.path.lexists(state):
        expected = _json(_read_bounded(state))
        if (expected.get("format") != "nfs2015-lcs-receipt/1" or expected.get("relative_path") != journal["receipt"]
                or expected.get("version") != VERSION or expected.get("id") != PRODUCT):
            raise TransactionError("installed state receipt does not match journal")
    if os.path.lexists(manifest_path):
        _regular(manifest_path)
        manifest_path.unlink()
    if os.path.lexists(state):
        _regular(state)
        state.unlink()
    if os.path.lexists(receipt_path):
        _regular(receipt_path)
        receipt_path.unlink()
    _remove_empty_dirs(root, journal["created_dirs"])
    (root / RECEIPT_DIR / "commit.json").unlink()
    if os.path.lexists(root / RECEIPT_DIR / "claim.json"):
        _regular(root / RECEIPT_DIR / "claim.json")
        (root / RECEIPT_DIR / "claim.json").unlink()
    try:
        (root / RECEIPT_DIR).rmdir()
    except OSError:
        pass
    try:
        (root / "install").rmdir()
    except OSError:
        pass


def uninstall(ac_root: Path) -> dict:
    root = ac_root.resolve(strict=True)
    if _is_link(root) or not root.is_dir():
        raise InstallError(f"AC root directory not found: {root}")
    folder, claim_path, commit_path = _receipt_paths(root)
    if os.path.lexists(commit_path):
        journal = _json(_read_bounded(commit_path))
        rows, receipt = _verify_committed(root, journal)
        present: list[FileEntry] = []
        for row in rows:
            path = root.joinpath(*row.path.split("/"))
            if os.path.lexists(path):
                _regular(path)
                if not _same(path, row):
                    raise TransactionError(f"installed/partial payload changed; refusing rollback: {path}")
                present.append(row)
            elif row.path in journal["created"] and os.path.lexists(root / RECEIPT_DIR / STATE_FILE):
                raise TransactionError(f"owned file missing; refusing rollback: {row.path}")
        # Validate all owned directory metadata before strip_control removes
        # state. First prune only directories left empty by an earlier partial
        # rollback (validated in-place), then remove our verified files.
        _remove_empty_dirs(root, journal["created_dirs"])
        for row in reversed(present):
            if row.path in journal["created"]:
                root.joinpath(*row.path.split("/")).unlink()
        _remove_empty_dirs(root, journal["created_dirs"])
        _strip_control(root, journal, rows)
        return {"removed": [row.path for row in present if row.path in journal["created"]],
                "kept_preexisting": [row.path for row in present if row.path not in journal["created"]],
                "status": "committed-rollback-or-uninstall"}
    if os.path.lexists(claim_path):
        journal = _json(_read_bounded(claim_path))
        rows, receipt = _verify_claimed(root, journal)
        present = []
        for row in rows:
            path = root.joinpath(*row.path.split("/"))
            if os.path.lexists(path):
                _regular(path)
                if not _same(path, row):
                    raise TransactionError(f"unfinished payload changed; refusing rollback: {path}")
                present.append(row)
        manifest = root / MANIFEST_FILE
        if os.path.lexists(manifest):
            _regular(manifest)
            if _read_bounded(manifest) != _pretty(_manifest("install", rows)):
                raise TransactionError("manifest was edited during unfinished install; refusing rollback")
        state = root / RECEIPT_DIR / STATE_FILE
        if os.path.lexists(state):
            _regular(state)
            if _json(_read_bounded(state)).get("relative_path") != journal["receipt"]:
                raise TransactionError("state receipt does not match unfinished install; refusing rollback")
        if os.path.lexists(receipt):
            _regular(receipt)
            receipt_doc = _json(_read_bounded(receipt))
            expected_receipt = {
                "format": "nfs2015-lcs-receipt/1", "purpose": "install", "id": PRODUCT,
                "version": VERSION, "release": PACKAGE_RELEASE, "protocol": PROTOCOL,
                "relative_path": journal["receipt"],
                "manifest_sha256": hashlib.sha256(_pretty(_manifest("install", rows))).hexdigest(),
                "files": [row.as_json() for row in rows],
                "preexisting": [row.path for row in rows if not os.path.lexists(root.joinpath(*row.path.split("/"))) or row.path not in {r.get("path") for r in []}],
            }
            # Actual preexisting paths are recorded in the installed receipt;
            # verify the shared fields and ignore only that file-ownership list.
            required_receipt = {k: v for k, v in expected_receipt.items() if k != "preexisting"}
            if any(receipt_doc.get(k) != v for k, v in required_receipt.items()):
                raise TransactionError("receipt changed during unfinished install; refusing rollback")
        # Remove files only after all were checked, including partial prefix.
        for row in reversed(present):
            root.joinpath(*row.path.split("/")).unlink()
        for path in (manifest, state, receipt):
            if os.path.lexists(path):
                _regular(path)
                path.unlink()
        _remove_empty_dirs(root, journal["created_dirs"])
        # A fault before atomic state publication can leave our unique hidden
        # state scratch file. Remove only strict receipt.json UUID temp names.
        for scratch in folder.iterdir():
            if scratch == claim_path:
                continue
            _regular(scratch)
            if not re.fullmatch(r"\.receipt\.json\.[0-9a-f]{32}\.tmp", scratch.name):
                raise TransactionError(f"unexpected installer scratch file: {scratch}")
            if _json(_read_bounded(scratch)) != receipt_doc:
                raise TransactionError("state scratch changed; refusing rollback")
            scratch.unlink()
        claim_path.unlink()
        try:
            folder.rmdir()
        except OSError:
            pass
        try:
            (root / "install").rmdir()
        except OSError:
            pass
        return {"removed": [row.path for row in present], "status": "unfinished-rollback"}
    _unresolved(root)
    installed = _installed(root)
    if installed is None:
        raise InstallError("no installed receipt; nothing to uninstall")
    receipt_path, receipt, rows = installed
    manifest_raw = _read_bounded(root / MANIFEST_FILE)
    manifest, parsed = _verify_manifest(manifest_raw, "install")
    if parsed != rows or _hash_file(root / MANIFEST_FILE) != receipt.get("manifest_sha256"):
        raise InstallError("installed manifest differs from receipt; refusing rollback")
    for row in rows:
        path = root.joinpath(*row.path.split("/"))
        _regular(path)
        if not _same(path, row):
            raise TransactionError(f"owned payload changed; refusing rollback: {row.path}")
    for row in reversed(rows):
        root.joinpath(*row.path.split("/")).unlink()
    (root / MANIFEST_FILE).unlink()
    (root / RECEIPT_DIR / STATE_FILE).unlink()
    receipt_path.unlink()
    _remove_empty_dirs(root, [row.path for row in rows] + [RECEIPT_DIR])
    try:
        folder.rmdir()
    except OSError:
        pass
    try:
        (root / "install").rmdir()
    except OSError:
        pass
    return {"removed": [row.path for row in rows], "status": "uninstalled"}


def _scan_verified_archive(path: Path) -> tuple[dict, tuple[FileEntry, ...], bytes]:
    """Read manifest and member bytes, then validate hashes before any write."""
    _regular(path)
    if path.suffix.lower() != ".zip":
        raise InstallError(f"package must be a .zip file: {path}")
    try:
        with zipfile.ZipFile(path) as zf:
            if zf.comment:
                raise InstallError("unexpected package comment")
            names = zf.namelist()
            if names.count(MANIFEST_FILE) != 1:
                raise InstallError("package must have one root manifest")
            raw = zf.read(MANIFEST_FILE)
            if len(raw) > MAX_CONTROL:
                raise InstallError("package manifest exceeds size limit")
            doc, rows = _verify_manifest(raw, "package")
            expected_names = {MANIFEST_FILE, *(f"payload/{row.path}" for row in rows)}
            if len(names) != len(expected_names) or set(names) != expected_names:
                raise InstallError("package members do not exactly match the manifest")
            for info in zf.infolist():
                if info.flag_bits & 1 or info.is_dir() or ((info.external_attr >> 16) & 0o170000) not in {0, stat.S_IFREG}:
                    raise InstallError(f"unsupported package member: {info.filename!r}")
                if info.filename != MANIFEST_FILE:
                    if not info.filename.startswith("payload/"):
                        raise InstallError(f"unsupported package member: {info.filename!r}")
                    rel = info.filename[len("payload/"):]
                    _safe(rel, "archive path")
                    if rel not in {row.path for row in rows}:
                        raise InstallError(f"unlisted archive member: {rel}")
            for row in rows:
                with zf.open("payload/" + row.path) as member:
                    digest = hashlib.sha256()
                    total = 0
                    while data := member.read(CHUNK):
                        total += len(data)
                        if total > row.size:
                            raise InstallError(f"archive member exceeds manifest size: {row.path}")
                        digest.update(data)
                    if total != row.size or digest.hexdigest() != row.sha256:
                        raise InstallError(f"archive member hash/size mismatch: {row.path}")
            return doc, rows, raw
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, OSError, EOFError, ValueError) as exc:
        raise InstallError(f"cannot read/extract package: {exc}") from exc


def _extract_zip_verified(path: Path, scratch: Path) -> tuple[FileEntry, ...]:
    """Extract payload members into ``scratch/payload`` and manifest at root."""
    scratch.mkdir(exist_ok=True)
    (scratch / "payload").mkdir(exist_ok=True)
    doc, rows, raw = _scan_verified_archive(path)
    with zipfile.ZipFile(path) as zf:
        for name, data in [(MANIFEST_FILE, raw), *(("payload/" + row.path, None) for row in rows)]:
            dest = scratch / (MANIFEST_FILE if data is not None else Path(name))
            dest.parent.mkdir(parents=True, exist_ok=True)
            if data is not None:
                dest.write_bytes(data)
            else:
                with zf.open(name) as src, dest.open("xb") as out:
                    digest = hashlib.sha256()
                    total = 0
                    while chunk := src.read(CHUNK):
                        total += len(chunk)
                        if total > MAX_FILE:
                            raise InstallError(f"staging exceeded file limit: {name}")
                        digest.update(chunk)
                        out.write(chunk)
                row = next(row for row in rows if name == "payload/" + row.path)
                if not _same(dest, row):
                    raise InstallError(f"staged archive member changed: {row.path}")
    return rows


def _check_empty_source(source: Path) -> None:
    if source.is_dir() and not _is_link(source) and not any(source.iterdir()):
        raise InstallError(f"empty source folder: {source}; expected {FILTER} and {SCRIPT}")


def install(source: Path, root: Path, *, dry_run: bool = False,
            fault: Callable[[str], None] | None = None) -> dict:
    """Install folder/ZIP to a disposable AC root; reject all non-identical existing files."""
    root = root.resolve(strict=True)
    source = source.resolve()
    if not root.is_dir() or _is_link(root):
        raise InstallError(f"AC root directory not found: {root}")
    if source == root or source.is_relative_to(root) or root.is_relative_to(source):
        raise InstallError("source and AC root must be distinct trees")
    if (root / MANIFEST_FILE).exists() or (root / RECEIPT_DIR / STATE_FILE).exists():
        raise InstallError("package already installed (uninstall first; no in-place overwrite)")
    if source.is_file():
        if source.suffix.lower() != ".zip":
            raise InstallError("source must be a folder; use --package for a ZIP")
        _validate_dest(root, ()) if False else None
        doc, rows, _ = _scan_verified_archive(source)
        _validate_dest(root, rows)
        if not dry_run:
            _unresolved(root)
        with tempfile.TemporaryDirectory(prefix="nfs2015-lcs-stage-") as td:
            staged = Path(td)
            _extract_zip_verified(source, staged)
            if dry_run:
                return {"mode": "dry-run", "source": str(source), "root": str(root),
                        "files": [row.as_json() for row in rows], "would_install": len(rows)}
            return _commit(root, rows, staged, str(source), fault=fault)
    _check_empty_source(source)
    with tempfile.TemporaryDirectory(prefix="nfs2015-lcs-view-") as td:
        view = _packaging_view(source, Path(td) / "view")
        rows = _scan_source(view)
        _validate_dest(root, rows)
        if dry_run:
            return {"mode": "dry-run", "source": str(source), "root": str(root),
                    "files": [row.as_json() for row in rows], "would_install": len(rows)}
        with tempfile.TemporaryDirectory(prefix="nfs2015-lcs-stage-") as staged_td:
            staged = Path(staged_td)
            for row in rows:
                path = view.joinpath(*row.path.split("/"))
                dest = staged / "payload" / Path(*row.path.split("/"))
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(_read_bounded(path, MAX_FILE))
                if not _same(dest, row):
                    raise InstallError(f"source changed during staging: {row.path}")
            return _commit(root, rows, staged, str(source), fault=fault)


def build_zip(src: Path, out: Path) -> dict:
    out = out.resolve()
    if out.suffix.lower() != ".zip":
        raise InstallError("output must be a .zip file path")
    if os.path.lexists(out):
        raise InstallError(f"refusing to replace existing output: {out}")
    with tempfile.TemporaryDirectory(prefix="nfs2015-lcs-view-") as td:
        view = _packaging_view(src.resolve(), Path(td) / "view")
        rows = _scan_source(view)
        _validate_dest(view, rows)
        manifest = _pretty(_manifest("package", rows))
        if len(manifest) > MAX_CONTROL:
            raise InstallError("manifest exceeds size limit")
        out.parent.mkdir(parents=True, exist_ok=True)
        temp = out.with_name(f".{out.name}.{uuid.uuid4().hex}.tmp")
        try:
            with temp.open("xb") as fp:
                with zipfile.ZipFile(fp, "x", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
                    for name, row in [(MANIFEST_FILE, None), *(("payload/" + row.path, row) for row in rows)]:
                        info = zipfile.ZipInfo(name, ZIP_TIME)
                        info.create_system, info.create_version = 3, 20
                        info.extra, info.comment = b"", b""
                        info.flag_bits, info.external_attr = 0x800, (stat.S_IFREG | 0o644) << 16
                        info.compress_type = zipfile.ZIP_STORED
                        if row is None:
                            zf.writestr(info, manifest)
                            continue
                        path = view.joinpath(*row.path.split("/"))
                        if _hash_file(path) != row.sha256:
                            raise InstallError(f"source changed while archiving: {path}")
                        with path.open("rb") as read, zf.open(info, "w") as target:
                            digest = hashlib.sha256()
                            count = 0
                            while chunk := read.read(CHUNK):
                                count += len(chunk)
                                if count > row.size:
                                    raise InstallError(f"source grew while archiving: {path}")
                                digest.update(chunk)
                                target.write(chunk)
                        if count != row.size or digest.hexdigest() != row.sha256:
                            raise InstallError(f"source changed while archiving: {path}")
                    zf.comment = b""
                fp.flush()
                os.fsync(fp.fileno())
            if os.path.lexists(out):
                raise InstallError(f"refusing to replace existing output: {out}")
            os.rename(temp, out)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    return {"version": VERSION, "release": PACKAGE_RELEASE, "files": len(rows), "archive_sha256": _hash_file(out), "manifest_sha256": hashlib.sha256(manifest).hexdigest()}


def profile_diagnostics(profile: Path, old_filter: Path | None, ac_root: Path | None = None) -> dict:
    """Path/presence only. Never opens user settings or AppData; no shell/network."""
    def present(path: Path) -> bool:
        return os.path.lexists(path)

    candidates = [
        {"path": "cfg/video.ini", "present": present(profile / "cfg/video.ini")},
        {"path": "cfg/extension/config.ini", "present": present(profile / "cfg/extension/config.ini")},
        {"path": "cfg/ppfilters/purelcs_scripts", "present": present(profile / "cfg/ppfilters/purelcs_scripts")},
        {"path": f"cfg/ppfilters/{PRODUCT}.ini", "present": present(profile / "cfg/ppfilters" / (PRODUCT + ".ini"))},
    ]
    if old_filter is not None:
        candidates.append({"custom_old_filter": str(old_filter), "present": present(old_filter)})
    ac_presence = None
    if ac_root is not None:
        ac_presence = {rel: present(ac_root.joinpath(*rel.split("/"))) for rel in (FILTER, SCRIPT, LEGACY + ".ini", OLD_LUT)}
    return {
        "profile": str(profile.resolve(strict=False)), "export": str(profile), "exists": profile.is_dir(),
        "controls_read": False, "contents_read": False, "read_only": True, "active_mode_verified": False,
        "candidates": candidates, "ac_presence": ac_presence,
        "instructions": [
            "This path/presence probe does not read settings and cannot prove the active style or controller.",
            "In the launcher choose the Pure LCS style (controller Pure Static as reference), retain Pure PP, and select NFS 2015 LCS Edition; check optional script/HDR settings are off.",
            "The launcher may overwrite saved filter/style/controller selections on launch. Verify after launching and choose the new filter again if necessary.",
            "Use a fresh session after any manual selection. Do not overwrite cfg/video.ini or another user's ppfilter; the installer does not edit or back up Documents/AppData.",
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("build", help="build deterministic release ZIP")
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser("install", help="additive install from CLI source or release ZIP")
    p.add_argument("--home", type=Path, required=True)
    kind = p.add_mutually_exclusive_group(required=True)
    kind.add_argument("--source", type=Path)
    kind.add_argument("--package", type=Path)
    p.add_argument("--dry-run", action="store_true")
    p = commands.add_parser("uninstall", help="remove only verified owned files; can recover an interrupted install")
    p.add_argument("--home", type=Path, required=True)
    p = commands.add_parser("diagnose", help="read-only profile presence/path check (no config contents, no game writes)")
    p.add_argument("--profile", type=Path, required=True)
    p.add_argument("--old-filter", type=Path)
    p.add_argument("--home", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            result = build_zip(args.source, args.output)
        elif args.command == "install":
            result = install(args.package if args.package is not None else args.source, args.home, dry_run=args.dry_run)
        elif args.command == "uninstall":
            result = uninstall(args.home)
        else:
            result = profile_diagnostics(args.profile, args.old_filter, args.home)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (InstallError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED


if __name__ == "__main__":
    raise SystemExit(main())
