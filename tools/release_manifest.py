"""Build the manifest signed in the tag-bound Windows Release workflow."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import orjson

from application.releases import IS_PREVIEW, TARGET
from infrastructure.github_releases import version_from_tag
from infrastructure.portable_update import EXE, extract_portable
from infrastructure.update_package import (
    MAX_PACKAGE,
    manifest_name,
    package_name,
    sha256,
    verify_signature,
)


def write_manifest(root: Path, tag: str) -> Path:
    files = {}
    for installed in (False, True):
        name = package_name(tag, installed)
        asset = (root / "installer" / "output" if installed else root) / name
        size = asset.stat().st_size
        if not 0 < size <= MAX_PACKAGE:
            raise ValueError(f"Unexpected size for {name}")
        files[name] = {"size": size, "sha256": sha256(asset)}
    path = root / manifest_name(tag)
    path.write_bytes(orjson.dumps({"tag": tag, "files": files}, option=orjson.OPT_INDENT_2))
    return path


if __name__ == "__main__":
    tag = sys.argv[1]
    if IS_PREVIEW or version_from_tag(tag) != TARGET:
        raise SystemExit("Set the stable client version to the release tag before publishing.")
    if "--verify" in sys.argv:
        manifest = Path(manifest_name(tag))
        verify_signature(
            tag, manifest.read_bytes(), Path(str(manifest) + ".sigstore.json").read_bytes()
        )
    else:
        from infrastructure.windows_update import _check_build

        with TemporaryDirectory() as work, Path(package_name(tag, False)).open("rb") as stream:
            dest = Path(work) / "app"
            extract_portable(stream, dest)
            _check_build(dest / EXE, tag)
        write_manifest(Path.cwd(), tag)
