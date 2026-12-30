"""Owner-approved 4B snapshot only. Resumable staging and offline byte verification."""
import argparse
import hashlib
from http.client import HTTPException
import json
from math import prod
import os
from pathlib import Path
import re
import shutil
import sys
from time import sleep
import urllib.error
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
META = json.loads((HERE / "qwen4b.files.json").read_bytes())
PIN = json.loads((HERE / "runtime.json").read_bytes())["models"]["primary"]
BASE = "https://huggingface.co/Qwen/Qwen3.5-4B"
CHUNK = 1024 * 1024
TOKENIZER_FILES = ("config.json", "tokenizer_config.json", "chat_template.jinja",
                   "tokenizer.json", "merges.txt", "vocab.json")
EXPECTED = frozenset({
    ".gitattributes", "LICENSE", "README.md", "config.json", "chat_template.jinja",
    "tokenizer_config.json", "tokenizer.json", "merges.txt", "vocab.json",
    "preprocessor_config.json", "video_preprocessor_config.json", "model.safetensors.index.json",
    "model.safetensors-00001-of-00002.safetensors", "model.safetensors-00002-of-00002.safetensors",
})


def expected_files():
    if (META["repo"] != PIN["repo"] or PIN["repo"] != "Qwen/Qwen3.5-4B"
            or META["revision"] != PIN["revision"] or META["license"] != "apache-2.0"
            or not re.fullmatch("[a-f0-9]{40}", PIN["revision"])):
        raise ValueError("snapshot_identity")
    files = META["files"]
    if files.keys() != EXPECTED:
        raise ValueError("incomplete_snapshot")
    for name, item in files.items():
        if (type(item["bytes"]) is not int or not 0 < item["bytes"] <= 6 * 1024**3
                or (name.endswith(".safetensors") and "sha256" not in item)):
            raise ValueError("snapshot_path_or_size")
        key = "sha256" if "sha256" in item else "git_blob"
        if not re.fullmatch("[a-f0-9]{%d}" % (64 if key == "sha256" else 40), item[key]):
            raise ValueError("snapshot_digest")
    return files


def permitted(url):
    parsed = urllib.parse.urlsplit(url)
    name = parsed.hostname or ""
    return (parsed.scheme == "https" and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443)
            and (name == "huggingface.co" or name.endswith((".huggingface.co", ".hf.co"))))


class HubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not permitted(newurl):
            raise ValueError("unexpected_redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def verify_file(file, spec):
    size = spec["bytes"]
    if (file.is_symlink() or not file.is_file() or file.stat().st_nlink != 1
            or file.stat().st_size != size):
        raise ValueError("missing_or_wrong_size")
    strong = hashlib.sha256()
    # For ordinary upstream Git objects also check the published Git blob identifier.
    git = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False) if "git_blob" in spec else None
    with file.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            strong.update(block)
            if git:
                git.update(block)
    if ((git and git.hexdigest() != spec["git_blob"])
            or ("sha256" in spec and strong.hexdigest() != spec["sha256"])):
        raise ValueError("digest_mismatch")
    return strong.hexdigest()


def fetch_one(output, spec, opener):
    return transfer(output, spec, opener, f"{BASE}/resolve/{PIN['revision']}/{output.name}")


def transfer(output, spec, opener, url):
    """Shared bounded streaming. The caller selects a pinned file from its own snapshot."""
    if not permitted(url) or not url.endswith("/" + output.name):
        raise ValueError("unexpected_origin")
    part = output.with_name(output.name + ".part")
    if (part.is_symlink() or output.is_symlink() or (part.exists() and
            (not part.is_file() or part.stat().st_nlink != 1 or output.exists()))):
        raise ValueError("unsafe_target")
    size = spec["bytes"]
    if output.exists():
        return verify_file(output, spec)
    for attempt in range(5):
        offset = part.stat().st_size if part.exists() else 0
        if offset >= size:
            break
        request = urllib.request.Request(url, headers={"Accept-Encoding": "identity"})
        if offset:
            request.add_header("Range", f"bytes={offset}-")
        try:
            with opener.open(request, timeout=60) as response:
                if not permitted(response.url):
                    raise ValueError("unexpected_origin")
                expected = f"bytes {offset}-{size-1}/{size}"
                if offset and (response.status != 206 or response.headers.get("Content-Range") != expected):
                    raise ValueError("range_refused")
                if not offset and response.status != 200:
                    raise ValueError("unexpected_status")
                if int(response.headers.get("Content-Length", size - offset)) != size - offset:
                    raise ValueError("wrong_content_length")
                with part.open("ab" if offset else "xb") as f:
                    while chunk := response.read(CHUNK):
                        if f.tell() + len(chunk) > size:
                            raise ValueError("oversize")
                        f.write(chunk)
            if part.stat().st_size == size:
                break
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise ValueError(f"hub_http_{error.code}") from None
        except (TimeoutError, ConnectionError, urllib.error.URLError, HTTPException):
            pass
        if attempt < 4:
            sleep(2**attempt)
    digest = verify_file(part, spec)
    if output.exists():
        raise ValueError("target_appeared")
    part.rename(output)
    return digest


def tensor_bytes(path, expected):
    """Check an indexed shard's layout without importing a model or loading any tensor."""
    return tensor_layout(path, expected)[1]


def tensor_layout(path, expected, *, fp8=False):
    widths = {"BF16": 2, "F8_E4M3": 1} if fp8 else {"BF16": 2, "F32": 4}
    with path.open("rb") as stream:
        size = int.from_bytes(stream.read(8), "little")
        if not 1 <= size <= 4 * CHUNK:
            raise ValueError("bad_header_size")
        header = json.loads(stream.read(size))
    header.pop("__metadata__", None)
    if header.keys() != expected:
        raise ValueError("weight_index")
    cursor = 0
    for item in sorted(header.values(), key=lambda value: value["data_offsets"]):
        start, end = item["data_offsets"]
        width = widths.get(item["dtype"])
        dims = item["shape"]
        if (not width or len(dims) > 8 or any(type(n) is not int or not 0 < n < 2**31 for n in dims)
                or type(start) is not int or type(end) is not int or start != cursor
                or end - start != width * prod(dims)):
            raise ValueError("weight_layout")
        cursor = end
    if path.stat().st_size != 8 + size + cursor:
        raise ValueError("shard_length")
    return header, cursor


def validate_snapshot(target):
    config = json.loads((target / "config.json").read_bytes())
    index = json.loads((target / "model.safetensors.index.json").read_bytes())
    tokenizer = json.loads((target / "tokenizer_config.json").read_bytes())
    template = (target / "chat_template.jinja").read_text(encoding="utf8")
    license_text = (target / "LICENSE").read_text(encoding="utf8")
    shards = {name for name in EXPECTED if name.endswith(".safetensors")}
    if (config["architectures"] != ["Qwen3_5ForConditionalGeneration"]
            or config.get("auto_map") or config.get("model_type") != "qwen3_5"
            or config["text_config"]["dtype"] != "bfloat16"
            or config["text_config"]["max_position_embeddings"] < 8192
            or tokenizer.get("auto_map") or tokenizer["tokenizer_class"] != "Qwen2Tokenizer"
            or tokenizer["model_max_length"] < 8192 or tokenizer["eos_token"] != "<|im_end|>"
            or "add_generation_prompt" not in template or "enable_thinking" not in template
            or "Apache License" not in license_text or "Version 2.0, January 2004" not in license_text
            or set(index["weight_map"].values()) != shards):
        raise ValueError("incompatible_metadata")
    count = sum(tensor_bytes(target / shard, {key for key, value in index["weight_map"].items()
                                               if value == shard}) for shard in shards)
    if count != index["metadata"]["total_size"]:
        raise ValueError("index_total")


def stage(store, download=False, *, progress=False):
    """Keep library verification silent. Only the staging CLI opts into per-file progress."""
    files = expected_files()
    store = store.resolve(strict=True)
    target = store / "models" / PIN["revision"]
    if store.is_relative_to(HERE.parents[1]) or target.resolve() != target:
        raise ValueError("external_store_required")
    if download:
        needed = sum(s["bytes"] for n, s in files.items() if not (target / n).exists())
        if shutil.disk_usage(store).free < needed + 40 * 1024**3:
            raise ValueError("disk_reserve")
        target.mkdir(exist_ok=True)
    if not target.is_dir() or any(f.name not in files and
            not (download and f.name.endswith(".part") and f.name[:-5] in files) for f in target.iterdir()):
        raise ValueError("missing_or_extra_artifact")
    opener = urllib.request.build_opener(HubRedirect()) if download else None
    hashes = {}
    for name, spec in sorted(files.items(), key=lambda item: item[1]["bytes"]):
        path = target / name
        hashes[name] = fetch_one(path, spec, opener) if download else verify_file(path, spec)
        if progress:
            print("verified", name, spec["bytes"], flush=True)
    if {file.name for file in target.iterdir()} != files.keys():
        raise ValueError("partial_snapshot")
    validate_snapshot(target)
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Only on the authorized staging workstation")
    args = parser.parse_args()
    try:
        folder = Path(os.environ["LOCALAPPDATA"]) / "Kestrel" / "development"
        result = stage(folder, args.download, progress=True)
        print(json.dumps(result, sort_keys=True))
    except (KeyError, TypeError, AttributeError, OSError, ValueError, HTTPException) as exc:
        reason = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z_0-9]+", str(exc)) else type(exc).__name__
        sys.exit("Model staging stopped: " + reason)
