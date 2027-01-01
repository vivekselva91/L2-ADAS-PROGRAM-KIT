"""Downloads the pinned esmini release and the official scenario package.

Nothing is vendored: the scenarios are MPL-2.0 files owned by BMW AG, so they
are fetched from their own repository and checked against a known hash.
"""

from __future__ import annotations

import hashlib
import io
import platform
import urllib.request
import zipfile
from pathlib import Path

from .esmini import library_name

ESMINI_VERSION = "v3.13.0"
SCENARIO_COMMIT = "b49dc1dd1750692502c3fc98436f19c6a16ee9f1"
_ESMINI_URL = "https://github.com/esmini/esmini/releases/download/{version}/esmini-bin_{os}.zip"
_ESMINI_SHA = {
    "Linux": "6c7688ca939ccdb0cf33f67f246e902834d235b473476180b31a2bc5a954c771",
    "Windows": "c9912e8ba663deb0696da7b26bd354504198e2c1068a1501d1826b994cf94f28",
}
_SCENARIO_URL = f"https://github.com/openMSL/sl-3-1-osc-alks-scenarios/archive/{SCENARIO_COMMIT}.zip"
_SCENARIO_SHA = "7b59053e1bfa76fb38289f2bea909227daa86138ab3125dce670d49053c5fa64"


def ensure(cache: Path) -> tuple[Path, Path]:
    """Return (esmini library, scenario folder), downloading whatever is missing."""
    library = cache / "esmini" / "bin" / library_name()
    package = (cache / f"sl-3-1-osc-alks-scenarios-{SCENARIO_COMMIT}"
               / "logical_scenarios" / "concrete_scenarios")
    if not library.exists():
        system = platform.system()
        if system not in _ESMINI_SHA:
            raise SystemExit(f"No pinned esmini build for {system}; use Linux or Windows.")
        _unpack(_ESMINI_URL.format(version=ESMINI_VERSION, os=system), _ESMINI_SHA[system], cache)
    if not package.exists():
        _unpack(_SCENARIO_URL, _SCENARIO_SHA, cache)
    return library, package


def _unpack(url: str, sha256: str, cache: Path) -> None:
    print(f"downloading {url}")
    with urllib.request.urlopen(url, timeout=120) as response:
        data = response.read()
    found = hashlib.sha256(data).hexdigest()
    if found != sha256:
        raise SystemExit(f"Hash mismatch for {url}\n  expected {sha256}\n  found    {found}")
    cache.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(cache)
