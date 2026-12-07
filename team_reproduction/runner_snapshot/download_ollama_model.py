"""Fetch public Ollama registry blobs into this D: project's portable store.

No Ollama inference is performed. A manifest is published only after every
referenced layer and config blob passes its declared size and SHA256 check.
Official on-disk format: ollama/ollama v0.40.19 manifest/paths.go and manifest.go.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
from urllib.parse import urlsplit, urlunsplit
import uuid

import requests

REGISTRY = "https://registry.ollama.ai"
ACCEPT = "application/vnd.docker.distribution.manifest.v2+json"
NAME_PATTERN = re.compile(r"([a-z0-9][a-z0-9._-]*):([A-Za-z0-9][A-Za-z0-9._-]*)\Z")
DIGEST_PATTERN = re.compile(r"sha256:([0-9a-f]{64})\Z")
CHUNK_SIZE = 1024 * 1024


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clean_url(url):
    value = urlsplit(url)
    return urlunsplit((value.scheme, value.netloc, value.path, "", ""))


def safe_error(error):
    # Strip every URL query from diagnostics, including presigned CDN URLs.
    return re.sub(r'\?[^\s]+', '?<redacted>', str(error))


def verify_blob(path, descriptor):
    expected = DIGEST_PATTERN.fullmatch(descriptor["digest"])
    if not expected:
        raise ValueError("Invalid registry SHA256 descriptor")
    if not path.is_file() or path.stat().st_size != descriptor["size"]:
        raise ValueError(f"Blob size mismatch: {path.name}")
    actual = sha256_file(path)
    if actual != expected.group(1):
        raise ValueError(f"Blob SHA256 mismatch: {path.name}")
    return actual


def publish_new_verified_file(temp, target, verify_existing):
    # NTFS same-volume hard-link publication is atomic and never replaces a
    # concurrent downloader's blob. All paths are inside this D: store.
    try:
        os.link(temp, target)
    except FileExistsError:
        verify_existing(target)
    temp.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", nargs="?", default=None,
                        help="Public library model:tag only; no paths or registry override")
    parser.add_argument("--verify-only", action="store_true",
                        help="Verify an already published manifest and blobs without downloading")
    parser.add_argument('--model', dest='model_option', help='Named alias for the model:tag argument')
    args = parser.parse_args()
    if args.model and args.model_option:
        parser.error('Supply the model once, positionally or with --model')
    args.model = args.model_option or args.model or 'qwen2.5:1.5b'
    name_match = NAME_PATTERN.fullmatch(args.model)
    if not name_match or ".." in args.model:
        parser.error("Use a library model:tag, for example qwen2.5:1.5b; paths are forbidden")
    model, tag = name_match.groups()
    root = Path(__file__).resolve().parent
    if root.drive.upper() != "D:":
        raise RuntimeError("This helper must run from the D: reproduction directory")
    models = (root / "models").resolve()
    logs = (root / "logs").resolve()
    for path in (models, logs):
        if path.drive.upper() != "D:" or not path.is_relative_to(root):
            raise RuntimeError(f"Write path escapes the D: reproduction directory: {path}")
    blobs = models / "blobs"
    manifest_path = models / "manifests" / "registry.ollama.ai" / "library" / model / tag
    for path in (blobs, logs, manifest_path.parent):
        path.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    stem = f"model-download-{model}-{tag}-{run_id}"
    log_path = logs / f"{stem}.jsonl"
    provenance_path = logs / f"{stem}.provenance.json"
    provenance = {
        "started_at": utc_now(), "model": args.model,
        "registry": REGISTRY, "models_directory": str(models),
        "helper_sha256": sha256_file(Path(__file__)),
        "mode": "verify-only" if args.verify_only else "download",
        "format_sources": [
            "https://github.com/ollama/ollama/blob/v0.40.19/manifest/paths.go",
            "https://github.com/ollama/ollama/blob/v0.40.19/manifest/manifest.go",
        ],
        "blobs": [], "status": "running",
    }
    log_stream = log_path.open("x", encoding="utf-8")

    def log(event, **fields):
        entry = {"at": utc_now(), "event": event, **fields}
        text = json.dumps(entry, ensure_ascii=False)
        print(text, flush=True)
        log_stream.write(text + "\n")
        log_stream.flush()

    session = requests.Session()
    session.headers.update({"User-Agent": "WQ-RAG-local-reproduction/1.0",
                            "Accept-Encoding": "identity"})
    manifest_url = f"{REGISTRY}/v2/library/{model}/manifests/{tag}"

    def fetch_blob(descriptor):
        digest = descriptor["digest"]
        target = blobs / digest.replace(":", "-", 1)
        if target.exists():
            actual = verify_blob(target, descriptor)  # Never overwrite corrupt existing files.
            log("blob_existing_verified", digest=digest, bytes=descriptor["size"])
            return {**descriptor, "path": str(target), "sha256": actual, "existing": True}
        temp = blobs / f".wqrag-{digest[7:]}-{run_id}.download"
        blob_url = f"{REGISTRY}/v2/library/{model}/blobs/{digest}"
        started = time.monotonic()
        for attempt in range(1, 5):
            offset = temp.stat().st_size if temp.exists() else 0
            if offset == descriptor["size"]:
                break
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            log("blob_request", digest=digest, attempt=attempt, offset=offset,
                expected_bytes=descriptor["size"])
            try:
                with session.get(blob_url, headers=headers, stream=True,
                                 timeout=(20, 120)) as response:
                    response.raise_for_status()
                    if response.status_code not in (200, 206):
                        raise ValueError(f"Unexpected blob HTTP status {response.status_code}")
                    if response.status_code == 206:
                        content_range = response.headers.get("Content-Range", "")
                        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range)
                        if (not match or int(match.group(1)) != offset
                                or int(match.group(3)) != descriptor["size"]):
                            raise ValueError(f"Unexpected Content-Range: {content_range}")
                    elif offset:
                        log("resume_not_supported_restart", digest=digest, previous_bytes=offset)
                        offset = 0
                    log("blob_response", digest=digest, status=response.status_code,
                        final_url=clean_url(response.url),
                        content_length=response.headers.get("Content-Length"),
                        content_range=response.headers.get("Content-Range"))
                    written = offset
                    next_progress = time.monotonic() + 10
                    with temp.open("ab" if offset else "wb") as stream:
                        for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                            if not chunk:
                                continue
                            if written + len(chunk) > descriptor["size"]:
                                raise ValueError("Response exceeds registry descriptor size")
                            stream.write(chunk)
                            written += len(chunk)
                            now = time.monotonic()
                            if now >= next_progress:
                                log("blob_progress", digest=digest, bytes=written,
                                    percent=round(100 * written / max(1, descriptor["size"]), 2),
                                    elapsed_seconds=round(now - started, 1))
                                next_progress = now + 10
                        stream.flush()
                        os.fsync(stream.fileno())
                if written == descriptor["size"]:
                    break
                log("blob_partial_response", digest=digest, bytes=written)
            except (requests.RequestException, OSError, ValueError) as error:
                log("blob_retry", digest=digest, attempt=attempt, error=safe_error(error))
                if attempt == 4:
                    raise
                time.sleep(min(attempt, 3))
        actual = verify_blob(temp, descriptor)
        publish_new_verified_file(temp, target, lambda p: verify_blob(p, descriptor))
        log("blob_download_verified", digest=digest, bytes=descriptor["size"],
            elapsed_seconds=round(time.monotonic() - started, 2))
        return {**descriptor, "path": str(target), "sha256": actual, "existing": False}

    try:
        log("start", model=args.model, models_directory=str(models), provenance=str(provenance_path))
        if args.verify_only:
            raw_manifest = manifest_path.read_bytes()
            expected_manifest_digest = None
        else:
            with session.get(manifest_url, headers={"Accept": ACCEPT},
                             timeout=(20, 120)) as response:
                response.raise_for_status()
                raw_manifest = response.content
                expected_manifest_digest = response.headers.get("Docker-Content-Digest")
                provenance["manifest_response"] = {
                    "status": response.status_code, "url": clean_url(response.url),
                    "content_type": response.headers.get("Content-Type"),
                    "docker_content_digest": expected_manifest_digest,
                }
        if len(raw_manifest) > 2 * CHUNK_SIZE:
            raise ValueError("Manifest exceeds the expected small JSON size")
        manifest_sha = hashlib.sha256(raw_manifest).hexdigest()
        if expected_manifest_digest and expected_manifest_digest != "sha256:" + manifest_sha:
            raise ValueError("Manifest Docker-Content-Digest mismatch")
        manifest = json.loads(raw_manifest)
        if manifest.get("schemaVersion") != 2 or manifest.get("mediaType") != ACCEPT:
            raise ValueError("Only a regular schema-v2 Ollama manifest is supported")
        descriptors = [manifest["config"], *manifest["layers"]]
        unique = {}
        for descriptor in descriptors:
            if (not DIGEST_PATTERN.fullmatch(descriptor.get("digest", ""))
                    or type(descriptor.get("size")) is not int or descriptor["size"] < 0):
                raise ValueError("Malformed blob descriptor")
            previous = unique.setdefault(descriptor["digest"], descriptor)
            if previous["size"] != descriptor["size"]:
                raise ValueError("Conflicting sizes for one blob digest")
        provenance["manifest_sha256"] = manifest_sha
        provenance["manifest_url"] = manifest_url
        provenance["manifest_path"] = str(manifest_path)
        provenance["total_blob_bytes"] = sum(item["size"] for item in unique.values())
        if not args.verify_only:
            needed = sum(item["size"] for item in unique.values()
                         if not (blobs / item["digest"].replace(":", "-", 1)).exists())
            if shutil.disk_usage(models).free < needed + 20 * CHUNK_SIZE:
                raise RuntimeError("Insufficient free D: space for the model")
            for descriptor in unique.values():
                provenance["blobs"].append(fetch_blob(descriptor))
            manifest_temp = manifest_path.parent / f".{tag}.{run_id}.download"
            with manifest_temp.open("xb") as stream:
                stream.write(raw_manifest)
                stream.flush()
                os.fsync(stream.fileno())
            def verify_existing_manifest(path):
                if path.read_bytes() != raw_manifest:
                    raise ValueError("A different existing manifest was preserved; refusing overwrite")
            publish_new_verified_file(manifest_temp, manifest_path, verify_existing_manifest)
            log("manifest_published", path=str(manifest_path), sha256=manifest_sha)
        else:
            for descriptor in unique.values():
                target = blobs / descriptor["digest"].replace(":", "-", 1)
                provenance["blobs"].append({**descriptor, "path": str(target),
                                             "sha256": verify_blob(target, descriptor)})
                log("blob_existing_verified", digest=descriptor["digest"], bytes=descriptor["size"])
        # A local inventory request only: this does not load or run a model.
        with requests.Session() as local:
            local.trust_env = False
            response = local.get("http://127.0.0.1:11434/api/tags", timeout=(2, 20))
            response.raise_for_status()
            tags_response = response.json()
        listed = [item.get("name") for item in tags_response.get("models", [])]
        provenance["ollama_tags"] = tags_response
        provenance["listed_by_ollama"] = args.model in listed
        if not provenance["listed_by_ollama"]:
            raise RuntimeError(f"Verified model not yet listed by local Ollama; inventory: {listed}")
        provenance["status"] = "complete"
        log("complete", model=args.model, total_blob_bytes=provenance["total_blob_bytes"],
            manifest_sha256=manifest_sha, listed_by_ollama=True)
        return 0
    except Exception as error:
        provenance["status"] = "failed"
        provenance["error"] = f"{type(error).__name__}: {safe_error(error)}"
        log("failed", error=provenance["error"])
        return 1
    finally:
        provenance["finished_at"] = utc_now()
        with provenance_path.open("x", encoding="utf-8") as stream:
            json.dump(provenance, stream, ensure_ascii=False, indent=2)
        log_stream.close()
        session.close()


if __name__ == "__main__":
    sys.exit(main())


