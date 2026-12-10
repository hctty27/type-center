#!/usr/bin/env python3
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = SKILL_DIR / "config.json"
MANIFEST_PATH = SKILL_DIR / "manifest.json"
WRITE_COMMANDS = {"allocate", "revoke", "ensure", "recover"}
PENDING_PATH = SKILL_DIR / ".allocation-pending.json"
LOCK_PATH = SKILL_DIR.with_name("." + SKILL_DIR.name + ".lock")
MAX_RESPONSE = 32 * 1024 * 1024


class RegistryHTTPError(RuntimeError):
    def __init__(self, status, detail, series_verified=False):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.series_verified = series_verified


@contextlib.contextmanager
def mutation_lock():
    # OS-backed lock is automatically released if the process terminates.
    # Keep the lock outside the install directory so update cannot move it.
    with LOCK_PATH.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0, os.SEEK_END)
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError("another Skill write or update is in progress") from error
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError("another Skill write or update is in progress") from error
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def config_values():
    with CONFIG_PATH.open("r", encoding="utf-8") as file:
        return json.load(file)


def context_defaults(args):
    config = config_values()
    for field in ("project", "requester"):
        if hasattr(args, field) and getattr(args, field) is None:
            setattr(args, field, str(config.get(field, "")).strip())


def load_config():
    config = config_values()
    base_url = str(config.get("baseUrl", "")).strip().rstrip("/")
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError(f"invalid baseUrl in {CONFIG_PATH}")

    timeout = int(config.get("timeoutSeconds", 10))
    if not 1 <= timeout <= 120:
        raise RuntimeError("timeoutSeconds must be between 1 and 120")
    series = str(config.get("series", "x")).strip()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", series):
        raise RuntimeError(f"invalid series in {CONFIG_PATH}")
    return base_url, timeout, series


def load_manifest():
    with MANIFEST_PATH.open("r", encoding="utf-8") as file:
        manifest = json.load(file)

    version = str(manifest.get("version", "")).strip()
    if not version:
        raise RuntimeError(f"version is required in {MANIFEST_PATH}")
    return manifest


def local_version():
    return str(load_manifest()["version"]).strip()


def version_tuple(value):
    core = str(value).strip().lstrip("v").split("+", 1)[0].split("-", 1)[0]
    parts = core.split(".")
    if len(parts) != 3:
        raise RuntimeError(f"invalid semantic version: {value}")
    try:
        return tuple(int(part) for part in parts)
    except ValueError as error:
        raise RuntimeError(f"invalid semantic version: {value}") from error


def request_headers(accept="application/json"):
    version = local_version()
    return {
        "Accept": accept,
        "User-Agent": f"x-type-center-skill/{version}",
        "X-Type-Registry-Skill-Version": version,
    }


def request_bytes(method, path, payload=None, accept="application/json"):
    base_url, timeout, series = load_config()
    scoped = path not in {"/api/v1/version", "/api/v1/skill-version"}
    if scoped:
        path = "/api/v1/series/" + quote(series, safe="") + path[len("/api/v1"):]
    body = None
    headers = request_headers(accept)

    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(base_url + path, data=body, headers=headers, method=method)

    try:
        with urlopen(request, timeout=timeout) as response:
            if scoped and response.headers.get("X-Type-Registry-Series") != series:
                raise RuntimeError("registry response series mismatch")
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise RuntimeError("registry response exceeds size limit")
            return raw
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        raise RegistryHTTPError(error.code, raw, scoped and error.headers.get("X-Type-Registry-Series") == series) from error
    except URLError as error:
        raise RuntimeError(f"cannot connect to registry: {error.reason}") from error


def request_json(method, path, payload=None):
    raw = request_bytes(method, path, payload)
    data = json.loads(raw.decode("utf-8")) if raw else {}
    notice = data.get("skillUpdate") if isinstance(data, dict) else None
    if notice:
        print("WARNING: " + str(notice.get("message", "Skill update available")), file=sys.stderr)
    return data


def print_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def fetch_skill_version():
    return request_json("GET", "/api/v1/skill-version")


def check_skill_version(command):
    info = fetch_skill_version()
    current = local_version()
    latest = str(info.get("latestVersion", "")).strip()
    minimum = str(info.get("minSupportedVersion", "")).strip()

    if latest and version_tuple(current) < version_tuple(latest):
        package_state = "可更新" if info.get("packageReady") else "服务器下载包尚未更新"
        print(
            f"WARNING: Type Registry Skill {current} -> {latest}，{package_state}。"
            "执行: python3 <skill-dir>/scripts/type_registry.py update",
            file=sys.stderr,
        )

    if minimum and version_tuple(current) < version_tuple(minimum) and command in WRITE_COMMANDS:
        raise RuntimeError(
            f"当前 Skill {current} 低于最低支持版本 {minimum}，禁止执行写操作，请先运行 update"
        )
    return info


def command_namespaces(_):
    print_json(request_json("GET", "/api/v1/namespaces"))


def command_status(args):
    print_json(request_json("GET", "/api/v1/namespaces/" + quote(args.namespace, safe="")))


def command_resolve(args):
    query = {"q": args.keyword}
    print_json(request_json("GET", "/api/v1/namespaces/resolve?" + urlencode(query)))


def command_search(args):
    query = {
        "q": args.keyword,
        "page": 1,
        "pageSize": args.limit,
    }
    if args.namespace:
        query["namespace"] = args.namespace
    if args.project:
        query["project"] = args.project
    print_json(request_json("GET", "/api/v1/types/search?" + urlencode(query)))


def allocation_payload(args):
    if args.count < 1 or args.count > 100:
        raise RuntimeError("count must be between 1 and 100")
    if args.count > 1 and args.symbol:
        raise RuntimeError("symbol must be empty when count is greater than 1")
    return {
        "namespace": args.namespace.strip(),
        "count": args.count,
        "project": args.project,
        "symbol": args.symbol,
        "description": args.description,
        "requirement": args.requirement,
        "requester": args.requester,
    }


def require_idempotency(info):
    if info.get("allocationRequestId") is not True:
        raise RuntimeError("server does not support safe requestId allocation; upgrade server first")


def write_pending(payload):
    base, _, series = load_config()
    record = {"baseUrl": base, "series": series, "payload": payload}
    try:
        fd = os.open(PENDING_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as error:
        raise RuntimeError("unresolved allocation exists; run recover before allocating again") from error
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(record, file, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())


def submit_pending(payload):
    try:
        result = request_json("POST", "/api/v1/types/allocate-batch", payload)
        items, values = result.get("items", []), result.get("values", [])
        if (not result.get("allocationId") or len(values) != payload["count"] or len(items) != len(values)
                or len(set(values)) != len(values) or [item.get("value") for item in items] != values
                or any(item.get("status") != "ACTIVE" or item.get("allocationId") != result["allocationId"] for item in items)):
            raise RuntimeError("incomplete or inactive allocation response")
    except RegistryHTTPError as error:
        # Definitive client rejection: no allocation committed for this request.
        # A conflict during recovery may indicate a revoked prior allocation.
        if error.series_verified and error.status in {400, 404, 409}:
            PENDING_PATH.unlink(missing_ok=True)
            print_json({"success": False, "action": "CONFLICT" if error.status == 409 else "BLOCKED",
                        "requestId": payload["requestId"], "message": str(error)})
            return None
        raise RuntimeError(f"UNKNOWN requestId={payload['requestId']}; run recover: {error}") from error
    except (OSError, ValueError, RuntimeError) as error:
        raise RuntimeError(f"UNKNOWN requestId={payload['requestId']}; run recover: {error}") from error
    # Print before clearing the journal so an interrupted process can recover.
    result["requestId"] = payload["requestId"]
    result["series"] = load_config()[2]
    result["action"] = "ALLOCATED"
    result["success"] = True
    if payload["count"] == 1:
        result["value"] = values[0]
    print_json(result)
    sys.stdout.flush()
    PENDING_PATH.unlink(missing_ok=True)
    return result


def allocate_safely(payload, request_id=""):
    if PENDING_PATH.exists():
        raise RuntimeError("unresolved allocation exists; run recover first")
    payload["requestId"] = request_id or uuid.uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", payload["requestId"]):
        raise RuntimeError("invalid requestId")
    write_pending(payload)
    return 0 if submit_pending(payload) is not None else 2


def command_recover(_):
    if not PENDING_PATH.is_file():
        raise RuntimeError("no pending allocation to recover")
    record = json.loads(PENDING_PATH.read_text(encoding="utf-8"))
    base, _, series = load_config()
    if record.get("baseUrl") != base or record.get("series") != series:
        raise RuntimeError("pending allocation belongs to a different server or series")
    return 0 if submit_pending(record["payload"]) is not None else 2


def command_allocate(args):
    return allocate_safely(allocation_payload(args), args.request_id)


def command_revoke(args):
    if bool(args.id) == bool(args.allocation):
        raise RuntimeError("exactly one of --id or --allocation is required")
    payload = {
        "requester": args.requester,
        "reason": args.reason,
    }
    if args.id:
        path = "/api/v1/types/" + quote(str(args.id), safe="") + "/revoke"
    else:
        path = "/api/v1/allocations/" + quote(args.allocation, safe="") + "/revoke"
    print_json(request_json("POST", path, payload))


def validate_value(namespace, value, symbol="", project=""):
    return request_json("POST", "/api/v1/types/validate", {
        "namespace": namespace,
        "value": value,
        "symbol": symbol,
        "project": project,
    })


def command_validate(args):
    result = validate_value(args.namespace, args.value, args.symbol, args.project)
    print_json(result)
    return 0 if result.get("valid") is True else 2


def resolve_active(namespace):
    result = request_json("GET", "/api/v1/namespaces/resolve?" + urlencode({"q": namespace}))
    ns = result.get("namespace") or {}
    if not result.get("matched") or ns.get("status") != "ACTIVE" or not ns.get("code"):
        raise RuntimeError("namespace is unresolved or inactive; do not guess")
    return ns["code"]


def search_all(namespace, keyword):
    items = []
    page = 1
    while page <= 100:
        result = request_json("GET", "/api/v1/types/search?" + urlencode({
            "namespace": namespace, "q": keyword, "page": page, "pageSize": 100,
        }))
        batch = result.get("items") or []
        items.extend(batch)
        if len(items) >= int(result.get("total", len(items))):
            return items
        if not batch:
            break
        page += 1
    raise RuntimeError("search incomplete; manual review required")


def command_ensure(args):
    if PENDING_PATH.exists():
        raise RuntimeError("unresolved allocation exists; run recover first")
    args.namespace = resolve_active(args.namespace)
    if not args.symbol or not args.description:
        raise RuntimeError("ensure requires a symbol and business description")
    candidates = {}
    for query in (args.symbol, args.description):
        for item in search_all(args.namespace, query):
            if item.get("status") != "REVOKED":
                candidates[item["id"]] = item
    exact = [item for item in candidates.values()
             if item.get("symbol") == args.symbol
             and item.get("status") == "ACTIVE"
             and item.get("description", "").strip() == args.description.strip()
             and (not args.project or item.get("project", "").casefold() == args.project.casefold())]
    if len(exact) == 1 and len(candidates) == 1:
        item = exact[0]
        verified = validate_value(args.namespace, item["value"], args.symbol, args.project)
        if verified.get("valid") is True and verified.get("entry", {}).get("id") == item["id"]:
            print_json({"success": True, "action": "REUSED", "series": load_config()[2],
                        "namespace": args.namespace, "symbol": args.symbol, "value": item["value"],
                        "values": [item["value"]], "entry": item})
            return 0
    if candidates:
        print_json({"success": False, "action": "CONFLICT", "series": load_config()[2],
                    "namespace": args.namespace, "candidates": list(candidates.values()),
                    "message": "manual review required; do not allocate or revoke candidates"})
        return 2
    args.count = 1
    return allocate_safely(allocation_payload(args), args.request_id)


def command_validate_batch(args):
    namespace = resolve_active(args.namespace)
    values = [int(value.strip()) for value in args.values.split(",")]
    if not 1 <= len(values) <= 100 or len(values) != len(set(values)):
        raise RuntimeError("provide 1-100 distinct values")
    results = [{"value": value, **validate_value(namespace, value, project=args.project)} for value in values]
    valid = all(item.get("valid") is True for item in results)
    print_json({"valid": valid, "series": load_config()[2], "namespace": namespace, "items": results})
    return 0 if valid else 2


def command_doctor(_):
    base, timeout, series = load_config()
    info = fetch_skill_version()
    namespaces = request_json("GET", "/api/v1/namespaces")
    config = config_values()
    print_json({"ok": True, "baseUrl": base, "series": series, "project": config.get("project", ""),
                "requester": config.get("requester", ""), "timeoutSeconds": timeout,
                "localVersion": local_version(), "server": info,
                "namespaceCount": len(namespaces.get("items", [])), "pendingAllocation": PENDING_PATH.exists()})


def command_audit(args):
    from java_audit import scan_constants
    namespace = resolve_active(args.namespace)
    entries, skipped = scan_constants(Path(args.file).read_text(encoding="utf-8"))
    results = []
    for symbol, value in entries:
        result = validate_value(namespace, value, symbol, args.project)
        results.append({"symbol": symbol, "value": value, **result})
    valid = bool(results) and not skipped and all(item.get("valid") is True for item in results)
    print_json({"valid": valid, "series": load_config()[2], "namespace": namespace,
                "items": results, "skipped": skipped, "readOnly": True})
    return 0 if valid else 2


def command_version(_):
    print_json({
        "localVersion": local_version(),
        "server": fetch_skill_version(),
    })


def safe_skill_members(archive):
    prefix = "type-registry/"
    members = []
    seen = set()
    size = 0
    for info in archive.infolist():
        if info.is_dir() or not info.filename.startswith(prefix):
            continue
        relative = Path(info.filename[len(prefix):])
        if not relative.parts or relative.is_absolute() or relative.drive or ".." in relative.parts or "\\" in info.filename or relative in seen:
            raise RuntimeError(f"unsafe skill package entry: {info.filename}")
        seen.add(relative)
        size += info.file_size
        if size > MAX_RESPONSE or len(members) >= 200:
            raise RuntimeError("skill package exceeds size or member limit")
        members.append((info, relative))
    return members


def command_update(_):
    info = fetch_skill_version()
    latest = str(info.get("latestVersion", "")).strip()
    if not latest:
        raise RuntimeError("server did not return latestVersion")
    if not info.get("packageReady"):
        package_version = info.get("packageVersion") or "unknown"
        raise RuntimeError(
            f"server skill package is not ready: package={package_version}, latest={latest}"
        )

    before = local_version()
    data = request_bytes("GET", "/api/v1/skill-package", accept="application/zip")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = safe_skill_members(archive)
        if not members:
            raise RuntimeError("skill package is empty")

        with tempfile.TemporaryDirectory(prefix="type-registry-update-") as temp_dir:
            temp_skill = Path(temp_dir) / "type-registry"
            for info_item, relative in members:
                target = temp_skill / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info_item) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)

            required = [
                temp_skill / "SKILL.md",
                temp_skill / "config.json",
                temp_skill / "manifest.json",
                temp_skill / "scripts" / "type_registry.py",
            ]
            missing = [str(path.relative_to(temp_skill)) for path in required if not path.is_file()]
            if missing:
                raise RuntimeError("skill package missing: " + ", ".join(missing))

            with (temp_skill / "manifest.json").open("r", encoding="utf-8") as file:
                package_manifest = json.load(file)
            package_version = str(package_manifest.get("version", "")).strip()
            if package_version != latest:
                raise RuntimeError(
                    f"skill package version mismatch: package={package_version}, latest={latest}"
                )

            _, _, bound_series = load_config()
            with (temp_skill / "config.json").open("r", encoding="utf-8") as file:
                package_config = json.load(file)
            if package_config.get("series") != bound_series:
                raise RuntimeError("skill update package is bound to a different series")

            if PENDING_PATH.exists():
                raise RuntimeError("recover pending allocation before updating")
            # Preserve the installed server, series and project context, not package defaults.
            package_config.update(config_values())
            (temp_skill / "config.json").write_text(json.dumps(package_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            # Stage on the same filesystem. Keep a complete backup until activation succeeds.
            with tempfile.TemporaryDirectory(prefix=".type-registry-stage-", dir=SKILL_DIR.parent) as staging:
                replacement = Path(staging) / "replacement"
                shutil.copytree(SKILL_DIR, replacement)
                shutil.copytree(temp_skill, replacement, dirs_exist_ok=True)
                backup = SKILL_DIR.with_name(SKILL_DIR.name + ".backup-" + uuid.uuid4().hex)
                SKILL_DIR.rename(backup)
                try:
                    replacement.rename(SKILL_DIR)
                except BaseException:
                    backup.rename(SKILL_DIR)
                    raise
                try:
                    shutil.rmtree(backup)
                except OSError as error:
                    print(f"WARNING: updated successfully; backup remains at {backup}: {error}", file=sys.stderr)

    print_json({
        "updated": True,
        "fromVersion": before,
        "toVersion": local_version(),
    })


def build_parser():
    parser = argparse.ArgumentParser(description="X Type Center Skill client")
    commands = parser.add_subparsers(dest="command", required=True)

    namespaces = commands.add_parser("namespaces")
    namespaces.set_defaults(handler=command_namespaces)

    status = commands.add_parser("status")
    status.add_argument("namespace")
    status.set_defaults(handler=command_status)

    resolve = commands.add_parser("resolve")
    resolve.add_argument("keyword")
    resolve.set_defaults(handler=command_resolve)

    search = commands.add_parser("search")
    search.add_argument("keyword", nargs="?", default="")
    search.add_argument("--namespace", default="")
    search.add_argument("--project", default=None)
    search.add_argument("--limit", type=int, default=50)
    search.set_defaults(handler=command_search)

    allocate = commands.add_parser("allocate")
    allocate.add_argument("--namespace", required=True)
    allocate.add_argument("--count", type=int, default=1)
    allocate.add_argument("--project", default=None)
    allocate.add_argument("--symbol", default="")
    allocate.add_argument("--description", default="")
    allocate.add_argument("--requirement", default="")
    allocate.add_argument("--requester", default=None)
    allocate.add_argument("--request-id", default="")
    allocate.set_defaults(handler=command_allocate)

    revoke = commands.add_parser("revoke")
    revoke.add_argument("--id", type=int, default=0)
    revoke.add_argument("--allocation", default="")
    revoke.add_argument("--reason", default="")
    revoke.add_argument("--requester", default=None)
    revoke.set_defaults(handler=command_revoke)

    validate = commands.add_parser("validate")
    validate.add_argument("--namespace", required=True)
    validate.add_argument("--value", type=int, required=True)
    validate.add_argument("--symbol", default="")
    validate.add_argument("--project", default=None)
    validate.set_defaults(handler=command_validate)

    ensure = commands.add_parser("ensure")
    ensure.add_argument("--namespace", required=True)
    ensure.add_argument("--symbol", required=True)
    ensure.add_argument("--description", required=True)
    ensure.add_argument("--project", default=None)
    ensure.add_argument("--requester", default=None)
    ensure.add_argument("--requirement", default="")
    ensure.add_argument("--request-id", default="")
    ensure.set_defaults(handler=command_ensure)

    recover = commands.add_parser("recover")
    recover.set_defaults(handler=command_recover)

    batch = commands.add_parser("validate-batch")
    batch.add_argument("--namespace", required=True)
    batch.add_argument("--values", required=True)
    batch.add_argument("--project", default=None)
    batch.set_defaults(handler=command_validate_batch)

    doctor = commands.add_parser("doctor")
    doctor.set_defaults(handler=command_doctor)

    audit = commands.add_parser("audit")
    audit.add_argument("--namespace", required=True)
    audit.add_argument("--file", required=True)
    audit.add_argument("--project", default=None)
    audit.set_defaults(handler=command_audit)

    version = commands.add_parser("version")
    version.set_defaults(handler=command_version)

    update = commands.add_parser("update")
    update.set_defaults(handler=command_update)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command in WRITE_COMMANDS or args.command == "update":
            with mutation_lock():
                context_defaults(args)
                if args.command in WRITE_COMMANDS:
                    info = check_skill_version(args.command)
                    if args.command in {"allocate", "ensure", "recover"}:
                        require_idempotency(info)
                return args.handler(args) or 0
        context_defaults(args)
        return args.handler(args) or 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
