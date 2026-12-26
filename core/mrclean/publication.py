"""Local-filesystem export publication. The manifest is the only commit point.

All directories must be on one filesystem supporting atomic replacement and
the advisory lock used by review.py. Raw root-level files are best-effort legacy
aliases, not an atomic pair. This does not promise power-loss durability or
distributed/network-filesystem locking.
"""
import json
import os
import threading
from contextlib import contextmanager
import re
import shutil
import time
import uuid
from pathlib import Path

MANIFEST = "current_export.json"
PENDING = ".pending_exports"
OWNED = ".publication-owned"
_ID = re.compile(r"[0-9a-f]{32}")


_EXPORT_LOCK = threading.Lock()


class LockReleaseError(OSError):
    """Lock cleanup failed, possibly after the protected operation completed."""
    def __init__(self, errors, operation_error=None):
        self.operation_error = operation_error
        message = "Export lock cleanup failed: " + "; ".join(map(str, errors))
        if operation_error is not None:
            message = f"{operation_error}; {message}"
        super().__init__(message)


class PublicationUncertainError(RuntimeError):
    """The manifest could not confirm whether a publication attempt committed."""
    def __init__(self, export_id, request_id, detail):
        self.export_id, self.request_id = export_id, request_id
        super().__init__(f"Export outcome is uncertain: {detail}. Retry unchanged decisions with the same retry key.")


@contextmanager
def export_lock(directory):
    """Serialize export publication across threads and API processes."""
    with _EXPORT_LOCK:
        handle = open(directory / ".export.lock", "a+b")
        acquired, operation_error = False, None
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            acquired = True
            # Windows byte-range locks may extend past EOF. Initialize only
            # after acquiring the lock, so startup writers cannot race.
            if os.fstat(handle.fileno()).st_size == 0:
                handle.write(b"\0")
                handle.flush()
            yield
        except BaseException as error:
            operation_error = error
            raise
        finally:
            errors = []
            try:
                if acquired:
                    handle.seek(0)
                    if os.name == "nt":
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError as error:
                errors.append(error)
            try:
                handle.close()  # OS close also releases a remaining file lock.
            except OSError as error:
                errors.append(error)
            if errors:
                failure = LockReleaseError(errors, operation_error)
                if operation_error is not None and not isinstance(operation_error, Exception):
                    raise operation_error from failure
                raise failure from operation_error


def write_bytes(path, content):
    import os
    with open(path, "xb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def write_json(path, value):
    write_bytes(path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


def _manifest(directory):
    target = Path(directory) / MANIFEST
    if not target.exists():
        return None
    for attempt in range(20):
        try:
            value = json.loads(target.read_text(encoding="utf-8"))
            break
        except (PermissionError, FileNotFoundError):
            # NTFS can briefly deny an open while replacement is completing.
            # Retry the manifest; never fall back to non-authoritative aliases.
            if attempt == 19:
                raise
            time.sleep(0.005)
    history = value.get("history")
    if not isinstance(history, list) or not history or any(
            not isinstance(entry, dict) or not _ID.fullmatch(str(entry.get("export_id", "")))
            for entry in history):
        raise ValueError("Invalid export manifest; existing exports were not changed.")
    if value.get("current_export_id") not in {entry["export_id"] for entry in history}:
        raise ValueError("The current export is absent from its manifest history.")
    return value


def history(directory):
    directory = Path(directory)
    manifest = _manifest(directory)
    if manifest is not None:
        return manifest["history"]
    audit = directory / "audit_log.json"
    if not audit.exists():
        return []
    previous = json.loads(audit.read_text(encoding="utf-8"))
    entries = previous.get("history") or [previous]
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("Invalid legacy audit history; existing exports were not changed.")
    return entries


def current(directory):
    """Read one manifest snapshot and resolve its complete CSV/audit version."""
    directory = Path(directory)
    manifest = _manifest(directory)
    if manifest is None:
        manifest = _initialize_legacy(directory)
        if manifest is None:
            return {"csv": None, "audit": None, "history": [], "entry": None}
    entry = next(item for item in manifest["history"]
                 if item["export_id"] == manifest["current_export_id"])
    version = directory / "exports" / entry["export_id"]
    if not (version / "cleaned_dataset.csv").is_file() or not (version / "audit_log.json").is_file():
        raise ValueError("The published export is incomplete; restore its immutable files.")
    return {"csv": version / "cleaned_dataset.csv",
            "audit": {**entry, "history": manifest["history"]},
            "history": manifest["history"], "entry": entry}


def version_file(directory, export_id, name):
    if not _ID.fullmatch(export_id) or name not in {
            "cleaned_dataset.csv", "audit_log.json", "decisions.csv"}:
        raise FileNotFoundError("Unknown export")
    if not any(entry.get("export_id") == export_id for entry in history(directory)):
        raise FileNotFoundError("Export has not been published")
    target = Path(directory) / "exports" / export_id / name
    if not target.is_file():
        raise FileNotFoundError("Export file not found")
    return target


def recover_unpublished(directory):
    """Called under the export lock. Never remove a manifest-referenced version.

    Old unmarked directories are left alone: absence from a manifest is not
    sufficient evidence that a user-owned or pre-migration export is disposable.
    """
    directory = Path(directory)
    published = {entry.get("export_id") for entry in history(directory)}
    pending = directory / PENDING
    targets = []
    if pending.is_dir():
        for path in pending.iterdir():
            if path.is_dir() and _ID.fullmatch(path.name):
                if (path / OWNED).is_file() or not any(path.iterdir()):
                    targets.append(path)
            elif path.is_file() and re.fullmatch(r"(?:current-[0-9a-f]{32}\.json|alias-[0-9a-f]{32})", path.name):
                targets.append(path)
    versions = directory / "exports"
    if versions.is_dir():
        targets.extend(path for path in versions.iterdir()
                       if path.name not in published and (path / OWNED).is_file())
    failures = []
    for target in targets:
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        except OSError as error:
            failures.append(f"{target.name}: {error}")
    if failures:
        raise OSError("Unpublished export cleanup failed; retry recovery: " + "; ".join(failures))


def _stage(directory, export_id):
    target = directory / PENDING / export_id
    target.mkdir(parents=True)
    write_bytes(target / OWNED, b"mrclean-publication-v1\n")
    return target


def _promote(directory, stage, export_id):
    target = directory / "exports" / export_id
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        raise FileExistsError("Export version already exists")
    stage.replace(target)


def _migrate_legacy(directory, entries):
    from .ingestion import load_table
    migrated = []
    for entry in entries:
        export_id = entry.get("export_id", "")
        if _ID.fullmatch(str(export_id)):
            csv = version_file(directory, export_id, "cleaned_dataset.csv")
            audit = version_file(directory, export_id, "audit_log.json")
            if not load_table(csv)[0]:
                raise ValueError("Legacy export has no CSV headers.")
            audit_entry = json.loads(audit.read_text(encoding="utf-8"))
            if not isinstance(audit_entry, dict) or audit_entry.get("export_id") != export_id:
                raise ValueError("Legacy export audit does not match its version.")
            migrated.append(entry)
            continue
        csv = directory / "cleaned_dataset.csv"
        if not csv.is_file():
            raise ValueError("Cannot archive legacy audit without its cleaned CSV.")
        if not load_table(csv)[0]:
            raise ValueError("Legacy export has no CSV headers.")
        export_id = uuid.uuid4().hex
        stage = _stage(directory, export_id)
        write_bytes(stage / "cleaned_dataset.csv", csv.read_bytes())
        write_json(stage / "audit_log.json", entry)
        _promote(directory, stage, export_id)
        migrated.append({**entry, "export_id": export_id,
                         "dataset_file": f"exports/{export_id}/cleaned_dataset.csv",
                         "audit_file": f"exports/{export_id}/audit_log.json"})
    return migrated


def _publish_manifest(directory, value):
    (directory / PENDING).mkdir(parents=True, exist_ok=True)
    temporary = directory / PENDING / ("current-" + uuid.uuid4().hex + ".json")
    write_json(temporary, value)
    for attempt in range(20):
        try:
            temporary.replace(directory / MANIFEST)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.01)


def _initialize_legacy(directory):
    """Archive pre-manifest exports before serving them to concurrent readers."""
    with export_lock(directory):
        manifest = _manifest(directory)
        if manifest is not None:
            return manifest
        recover_unpublished(directory)
        entries = history(directory)
        if not entries:
            return None
        try:
            entries = _migrate_legacy(directory, entries)
            _publish_manifest(directory, {"schema_version": 1,
                              "current_export_id": entries[-1]["export_id"], "history": entries})
        except BaseException as error:
            # Never remove an archive if its manifest switch actually committed.
            if _manifest(directory) is None:
                recover_unpublished(directory)
                raise
            if not isinstance(error, Exception):
                raise
        return _manifest(directory)


def _legacy_aliases(directory, entry, entries, protected):
    """Compatibility copies are ancillary; errors must not undo a commit."""
    version = directory / "exports" / entry["export_id"]
    payloads = {"cleaned_dataset.csv": (version / "cleaned_dataset.csv").read_bytes(),
                "audit_log.json": json.dumps({**entry, "history": entries}, ensure_ascii=False,
                                            indent=2).encode("utf-8")}
    receipt = version / "decisions.csv"
    if receipt.is_file():
        payloads["decisions.csv"] = receipt.read_bytes()
    warnings = []
    for name, content in payloads.items():
        target = directory / name
        temporary = directory / PENDING / ("alias-" + uuid.uuid4().hex)
        try:
            if target.resolve() in protected:
                if not target.is_file() or target.read_bytes() != content:
                    warnings.append(f"Skipped legacy alias {name} to preserve an input file.")
                continue
            write_bytes(temporary, content)
            temporary.replace(target)
        except OSError as error:
            warnings.append(f"Export committed; legacy alias {name} was not updated: {error}")
        finally:
            if temporary.exists():
                try:
                    temporary.unlink()
                except OSError as error:
                    warnings.append(f"Export committed; temporary alias cleanup needs recovery: {error}")
    return warnings


def publish(directory, writer, request_id, fingerprint, protected):
    """Publish under review.py's process lock; writer completes and validates a stage."""
    directory = Path(directory)
    recover_unpublished(directory)
    entries = history(directory)
    if request_id is not None:
        for entry in reversed(entries):
            if entry.get("request_id") == request_id:
                if entry.get("request_fingerprint") != fingerprint:
                    raise ValueError("This retry key was already used with different decisions.")
                return {**entry, "replayed": True}
    export_id = uuid.uuid4().hex
    entry = None
    committed = False
    try:
        if _manifest(directory) is None:
            entries = _migrate_legacy(directory, entries)
        stage = _stage(directory, export_id)
        entry = writer(stage, export_id)
        _promote(directory, stage, export_id)
        entries = [*entries, entry]
        _publish_manifest(directory, {"schema_version": 1, "current_export_id": export_id,
                                      "history": entries})
        committed = True
    except BaseException as error:
        # A replacement may have completed before an interruption was observed.
        try:
            manifest = _manifest(directory)
        except Exception as confirmation_error:
            if not isinstance(error, Exception):
                raise error from confirmation_error
            raise PublicationUncertainError(export_id, request_id, str(confirmation_error)) from error
        committed = manifest is not None and manifest["current_export_id"] == export_id
        if not committed:
            try:
                recover_unpublished(directory)
            except OSError as cleanup_error:
                raise OSError(f"Export was not published. {cleanup_error}") from error
        if not committed or not isinstance(error, Exception):
            raise
        entry = next(item for item in manifest["history"] if item["export_id"] == export_id)
        entries = manifest["history"]
    warnings = []
    try:
        warnings = _legacy_aliases(directory, entry, entries, protected)
    except Exception as error:
        warnings = [f"Export committed; legacy compatibility copies could not be updated: {error}"]
    return {**entry, **({"warnings": warnings} if warnings else {})}
