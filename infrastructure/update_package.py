"""Download only versioned assets authenticated by the project's release workflow."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any

import httpx
import orjson

from application.releases import is_newer
from infrastructure.github_releases import RELEASES_URL, SOURCE_URL, version_from_tag

MAX_PACKAGE = 256 * 1024**2
_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
Progress = Callable[[str, int], None]


class InvalidPackage(ValueError):
    """The release cannot be authenticated or installed safely."""


@dataclass(frozen=True)
class Package:
    name: str
    size: int
    sha256: str


def manifest_name(tag: str) -> str:
    version_from_tag(tag)
    return f"EarthLive-{tag[1:]}-update.json"


def package_name(tag: str, installed: bool) -> str:
    version_from_tag(tag)
    if installed:
        return f"EarthLive-{tag[1:]}-Setup.exe"
    return f"EarthLive-{tag[1:]}-Portable.zip"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verifier() -> Any:
    # Load the production trust root shipped with this build, never from a release.
    import sigstore
    from sigstore.models import TrustedRoot
    from sigstore.verify import Verifier

    root = Path(sigstore.__file__).parent / "_store" / "https%3A%2F%2Ftuf-repo-cdn.sigstore.dev"
    return Verifier(trusted_root=TrustedRoot.from_file(str(root / "trusted_root.json")))


def verify_signature(tag: str, manifest: bytes, signature: bytes) -> None:
    from sigstore.models import Bundle
    from sigstore.verify.policy import Identity

    signer = Identity(
        identity=f"{SOURCE_URL}/.github/workflows/release.yml@refs/tags/{tag}",
        issuer="https://token.actions.githubusercontent.com",
    )
    verifier().verify_artifact(manifest, Bundle.from_json(signature), signer)


def authenticate(tag: str, installed: bool, manifest: bytes, signature: bytes) -> Package:
    try:
        version = version_from_tag(tag)
        if not is_newer(version):
            raise ValueError("Refusing downgrade or reinstall")
        verify_signature(tag, manifest, signature)
        data = orjson.loads(manifest)
        name = package_name(tag, installed)
        asset = data["files"][name]
        size, digest = asset["size"], asset["sha256"]
        if (
            data["tag"] != tag
            or type(size) is not int
            or not 0 < size <= MAX_PACKAGE
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError("Unexpected update metadata")
        return Package(name, size, digest)
    except Exception as exc:
        raise InvalidPackage("Invalid signed release manifest") from exc


def _blocks(client: httpx.Client, tag: str, name: str, limit: int) -> Iterator[bytes]:
    url = httpx.URL(f"{RELEASES_URL}/download/{tag}/{name}")
    deadline = monotonic() + 300
    for _ in range(4):
        if (
            url.scheme != "https"
            or url.host not in _HOSTS
            or url.userinfo
            or url.port not in (443, None)
        ):
            raise InvalidPackage("Unexpected release URL")
        with client.stream("GET", url) as response:
            if response.has_redirect_location:
                url = url.join(response.headers["location"])
                continue
            if response.status_code == 404:
                raise InvalidPackage("Missing signed release asset")
            response.raise_for_status()
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise InvalidPackage("Unexpected response")
            remaining = limit
            for block in response.iter_bytes(chunk_size=65536):
                remaining -= len(block)
                if remaining < 0 or monotonic() > deadline:
                    raise InvalidPackage("Release asset exceeded bounds")
                yield block
            return
    raise InvalidPackage("Too many redirects")


def download(
    folder: Path,
    tag: str,
    installed: bool,
    report: Progress,
    transport: httpx.BaseTransport | None = None,
) -> Package:
    name = manifest_name(tag)
    headers = {"Accept-Encoding": "identity", "User-Agent": "EarthLive"}
    with httpx.Client(
        timeout=15, transport=transport, headers=headers, follow_redirects=False
    ) as client:
        report("verify", 0)
        manifest = b"".join(_blocks(client, tag, name, 65536))
        signature = b"".join(_blocks(client, tag, name + ".sigstore.json", 262144))
        package = authenticate(tag, installed, manifest, signature)
        (folder / name).write_bytes(manifest)
        (folder / (name + ".sigstore.json")).write_bytes(signature)
        digest = hashlib.sha256()
        total = 0
        with (folder / package.name).open("xb") as output:
            for block in _blocks(client, tag, package.name, package.size):
                output.write(block)
                digest.update(block)
                total += len(block)
                report("download", total * 100 // package.size)
        if total != package.size or digest.hexdigest() != package.sha256:
            raise InvalidPackage("Release asset failed integrity check")
        return package
