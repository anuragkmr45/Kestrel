"""Windows read-only pairing preflight. No script files, policy changes or network binds."""
import json
import os
from pathlib import Path
import re
from stat import FILE_ATTRIBUTE_REPARSE_POINT

from . import gateway, windows_probe
from .offline_checks import require, store_root

FILES = ("endpoint.json", "identity.json", "root.crt", "server.crt", "server.key")
MODEL_FILES = tuple("model-" + name for name in FILES)
ACL = ("Get-Acl -LiteralPath $env:KESTREL_ACL_TARGET -ErrorAction Stop | "
       "Select-Object -ExpandProperty Sddl")
ADDRESSES = ("Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred -ErrorAction Stop | "
             "Select-Object IPAddress,InterfaceIndex | ConvertTo-Json -Compress")
PROFILES = ("Get-NetConnectionProfile -ErrorAction Stop | Select-Object InterfaceIndex,NetworkCategory | "
            "ConvertTo-Json -Compress")
SID = r"S-1-\d{1,12}(?:-\d{1,12}){1,15}"
TRUSTED = {"SY", "BA", "S-1-5-18", "S-1-5-32-544"}


def check_sddl(descriptor, owner, *, directory):
    """Accept the simple file ACLs provisioned by Test-KestrelIdentityStore. Reject unknown ACE types."""
    require(re.fullmatch(SID, owner) and 0 < len(descriptor) <= 8192, "acl_format")
    trustees = TRUSTED | {owner}
    principal = "(?:" + SID + "|[A-Z]{2})"
    parts = re.fullmatch(r"O:(" + principal + r")G:" + principal + r"D:(P?(?:AR)?(?:AI)?)((?:\([^()]+\))+)",
                         descriptor)
    require(parts and parts[1] in trustees and (not directory or "P" in parts[2]), "acl_owner_or_inheritance")
    granted = False
    for entry in re.findall(r"\(([^()]+)\)", parts[3]):
        fields = entry.split(";")
        require(len(fields) == 6 and fields[0] in {"A", "D"} and not fields[3] and not fields[4]
                and re.fullmatch(r"(?:OI|CI|NP|IO|ID)*", fields[1]) and fields[2], "acl_rule")
        if fields[0] == "A":
            require(fields[5] in trustees, "unexpected_grant")
            granted |= fields[5] == owner and "IO" not in fields[1]
    require(granted, "operator_grant")


def account():
    raw = windows_probe.run("whoami.exe", "/user", "/fo", "csv", "/nh", encoding="latin1")
    match = re.search(r',"(' + SID + r')"$', raw)
    require(match and "\n" not in raw, "operator_account")
    return match[1]


def query(command, path=None):
    require(command in {ACL, ADDRESSES, PROFILES} and (command == ACL) == (path is not None), "invalid_check")
    env = None if path is None else os.environ | {"KESTREL_ACL_TARGET": str(path)}
    return windows_probe.run("WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-NonInteractive",
                             "-Command", command, env=env, timeout=10)


def check_path(path, owner, *, directory):
    info = path.lstat()
    require(path.resolve(strict=True) == path.absolute()
            and not info.st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT, "redirected_store")
    if directory:
        require(path.is_dir(), "store_required")
    else:
        require(path.is_file() and info.st_nlink == 1 and 0 < info.st_size <= 16384, "private_file")
    check_sddl(query(ACL, path), owner, directory=directory)


def records(text):
    doc = json.loads(text)
    rows = doc if type(doc) is list else [doc]
    require(0 < len(rows) <= 256 and all(type(row) is dict and type(row.get("InterfaceIndex")) is int
                                       and row["InterfaceIndex"] > 0 for row in rows), "adapter_status")
    return rows


def check_route(address, addresses, profiles):
    require(gateway.private_address(address), "non_private_address")
    selected = [row["InterfaceIndex"] for row in addresses if row.get("IPAddress") == address]
    require(len(selected) == 1, "ambiguous_bind")
    active = [row.get("NetworkCategory") for row in profiles if row["InterfaceIndex"] == selected[0]]
    require(len(active) == 1 and type(active[0]) is int and active[0] in (1, 2), "private_profile")


# Only these fixed profiles can select a separate application identity.
TRIALS = {"K24": "interruption-service", "K25": "comparison-service", "K32": "browser-service",
          "K36": "load-service", "K36-fault": "withdrawal-service", "HUMAN": "interactive-service",
          "DYNAMIC": "planning-service", "REVIEW": "review-4b", "PERSONAL": "personal-4b",
          "CONTINUOUS": "resident-4b", "RENEWED": "renewed-4b", "GUARDED": "guarded-4b",
          "RELIABILITY": "reliability-4b", "RELIABILITY-ATTENDED": "reliability-attended-4b",
          "RELIABILITY-SECOND": "reliability-second-4b", "RELIABILITY-THIRD": "reliability-third-4b",
          "RELIABILITY-FOURTH": "reliability-fourth-4b", "RELIABILITY-FIFTH": "reliability-fifth-4b",
          "RELIABILITY-SIXTH": "reliability-sixth-4b", "RELIABILITY-SEVENTH": "reliability-seventh-4b"}
PREVIOUS = {"K24": (None,), "K25": (None, "K24"), "K32": (None, "K24", "K25"),
            "K36": (None, "K24", "K25", "K32"), "K36-fault": (None, "K24", "K25", "K32", "K36"),
            "HUMAN": (None, "K24", "K25", "K32"), "DYNAMIC": (None, "K24", "K25", "K32"),
            "REVIEW": (None, "K24", "K25", "K32", "DYNAMIC"),
            "PERSONAL": (None, "K24", "K25", "K32", "DYNAMIC", "REVIEW"),
            "CONTINUOUS": (None, "K24", "K25", "K32", "DYNAMIC", "REVIEW", "PERSONAL"),
            "RENEWED": (None, "K24", "K25", "K32", "DYNAMIC", "REVIEW", "PERSONAL", "CONTINUOUS")}
# A fresh profile for the typed-rejection protocol. Keep both older closures immutable.
PREVIOUS["GUARDED"] = PREVIOUS["RENEWED"] + ("RENEWED",)
# Automated synthetic acceptance must independently retire the personal interval.
PREVIOUS["RELIABILITY"] = PREVIOUS["GUARDED"] + ("GUARDED",)
# One attended preparation after the earlier UAC prompt closed without a grant.
PREVIOUS["RELIABILITY-ATTENDED"] = PREVIOUS["RELIABILITY"] + ("RELIABILITY",)
# One replacement after the first automated assessment has been retired and reconciled.
PREVIOUS["RELIABILITY-SECOND"] = PREVIOUS["RELIABILITY-ATTENDED"] + ("RELIABILITY-ATTENDED",)
# Independent third assessment requires the second service to retire first.
PREVIOUS["RELIABILITY-THIRD"] = PREVIOUS["RELIABILITY-SECOND"] + ("RELIABILITY-SECOND",)
# Fresh owner-authorized preparation after the third commissioning was retired.
PREVIOUS["RELIABILITY-FOURTH"] = PREVIOUS["RELIABILITY-THIRD"] + ("RELIABILITY-THIRD",)
# Corrected replacement has independent authority after fourth pre-issuance retirement.
PREVIOUS["RELIABILITY-FIFTH"] = PREVIOUS["RELIABILITY-FOURTH"] + ("RELIABILITY-FOURTH",)
# Fresh preparation after jointly proven empty fifth retirement; no marker reuse.
PREVIOUS["RELIABILITY-SIXTH"] = PREVIOUS["RELIABILITY-FIFTH"] + ("RELIABILITY-FIFTH",)
# Reviewed v5 commissioning must retire the completed sixth service first.
PREVIOUS["RELIABILITY-SEVENTH"] = PREVIOUS["RELIABILITY-SIXTH"] + ("RELIABILITY-SIXTH",)
# Independent supervised enrollments. A terminated proof is never reopened as a personal session.
CATALOGUE = ("DYNAMIC", "REVIEW", "PERSONAL")
INTERACTIVE = ("HUMAN", *CATALOGUE)
# The renewable service must never be selected by a single-window launcher.
RESIDENT_STORES = ("CONTINUOUS", "RENEWED", "GUARDED", "RELIABILITY", "RELIABILITY-ATTENDED",
                   "RELIABILITY-SECOND", "RELIABILITY-THIRD", "RELIABILITY-FOURTH", "RELIABILITY-FIFTH",
                   "RELIABILITY-SIXTH", "RELIABILITY-SEVENTH")
HUMAN_STORES = (*INTERACTIVE, *RESIDENT_STORES)


def scope(model, trial):
    require(type(model) is bool, "invalid_identity_scope")
    if trial is None:
        return "model-service" if model else "service"
    require(model and type(trial) is str and trial in TRIALS, "invalid_identity_scope")
    return TRIALS[trial]


def directory(*, model=False, trial=None):
    require(os.name == "nt" and type(model) is bool, "windows_only")
    base = Path(os.environ["LOCALAPPDATA"]) / "Kestrel"
    for parent in (base, base / "development"):
        require(not parent.lstat().st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT, "redirected_store")
    # Separate stop markers, credentials and protected execution records. No fallback.
    folder = store_root(base / "development" / scope(model, trial))
    owner = account()
    check_path(folder, owner, directory=True)
    return folder, owner


def verify(*, model=False, trial=None):
    folder, owner = directory(model=model, trial=trial)
    for item in MODEL_FILES if model else FILES:
        check_path(folder / item, owner, directory=False)
    return folder


def network(address):
    check_route(address, records(query(ADDRESSES)), records(query(PROFILES)))


def candidates():
    profiles = records(query(PROFILES))
    eligible = []
    addresses = records(query(ADDRESSES))
    for item in addresses:
        try:
            check_route(item["IPAddress"], addresses, profiles)
        except ValueError:
            continue
        eligible.append(item["IPAddress"])
    return eligible


def inventory(*, model=False):
    folder, _ = directory(model=model)
    names = MODEL_FILES if model else FILES
    present = sum((folder / item).exists() for item in names)
    return dict(directory_checked=True, files_present=present, files_required=len(names),
                private_address_candidates=len(candidates()), stop_marker=(folder / "stop").exists(),
                identity_loaded=False, listener_started=False)
