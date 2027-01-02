#!/usr/bin/env python3
"""Validate manifest/assets and build a Chrome Web Store zip for InfiniBot (stdlib only)."""

import argparse
import json
import pathlib
import re
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXT_DIR = ROOT / "extension"
MANIFEST_PATH = EXT_DIR / "manifest.json"
REPO_NAME = "infinibot"


def _manifest_referenced_files(mf: dict) -> list[str]:
    paths: list[str] = []
    for p in (mf.get("icons") or {}).values():
        paths.append(p)
    if mf.get("options_page"):
        paths.append(mf["options_page"])
    action = mf.get("action") or {}
    if action.get("default_popup"):
        paths.append(action["default_popup"])
    for p in (action.get("default_icon") or {}).values():
        paths.append(p)
    bg = mf.get("background") or {}
    if bg.get("service_worker"):
        paths.append(bg["service_worker"])
    for p in bg.get("scripts") or []:
        paths.append(p)
    for cs in mf.get("content_scripts") or []:
        for p in cs.get("js") or []:
            paths.append(p)
        for p in cs.get("css") or []:
            paths.append(p)
    return paths


def validate(
    expected_version: str | None = None,
    *,
    ext_dir: pathlib.Path = EXT_DIR,
) -> tuple[str, list[str]]:
    errors: list[str] = []
    manifest_path = ext_dir / "manifest.json"
    version = ""

    if not manifest_path.is_file():
        return "", [f"missing manifest: {manifest_path}"]

    try:
        mf = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return "", [f"invalid JSON in manifest.json: {exc}"]

    version = str(mf.get("version") or "").strip()
    if not re.match(r"^\d+\.\d+\.\d+(?:\.\d+)?$", version):
        errors.append(f"invalid version {version!r} (expected X.Y.Z)")

    if mf.get("manifest_version") != 3:
        errors.append(f"expected manifest_version 3, got {mf.get('manifest_version')!r}")

    if not str(mf.get("name") or "").strip():
        errors.append("manifest missing non-empty 'name'")

    if not str(mf.get("description") or "").strip():
        errors.append("manifest missing non-empty 'description'")

    for rel in _manifest_referenced_files(mf):
        if not (ext_dir / rel).is_file():
            errors.append(f"manifest references missing file: {rel}")

    if expected_version and version and version != expected_version:
        errors.append(f"tag/expected version {expected_version!r} != manifest version {version!r}")

    for html_path in sorted(ext_dir.rglob("*.html")):
        rel = html_path.relative_to(ext_dir).as_posix()
        text = html_path.read_text(encoding="utf-8")
        ids = re.findall(r'\bid="([^"]+)"', text)
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            errors.append(f"{rel}: duplicate HTML id(s): {dupes}")
        for attr_val in re.findall(r'(?:src|href)="(/[^"]+)"', text):
            target = attr_val.lstrip("/")
            if not (ext_dir / target).is_file():
                errors.append(f"{rel}: missing local asset {attr_val}")

    for css_path in sorted(ext_dir.rglob("*.css")):
        rel = css_path.relative_to(ext_dir).as_posix()
        css = css_path.read_text(encoding="utf-8")
        if css.count("{") != css.count("}"):
            errors.append(
                f"{rel}: unbalanced braces ({css.count('{')} open vs {css.count('}')} close)"
            )

    return version, errors


def _iter_extension_files(ext_dir: pathlib.Path = EXT_DIR):
    for child in sorted(ext_dir.rglob("*")):
        rel_parts = child.relative_to(ext_dir).parts
        if child.is_file() and not any(part.startswith(".") for part in rel_parts):
            yield child, child.relative_to(ext_dir).as_posix()


def build_zip(
    out_dir: pathlib.Path,
    version: str,
    *,
    ext_dir: pathlib.Path = EXT_DIR,
) -> pathlib.Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{REPO_NAME}-{version}-chrome.zip"

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for src_path, arcname in _iter_extension_files(ext_dir):
            zf.write(src_path, arcname)

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names, f"{zip_path.name}: missing manifest.json"
        assert not any(n.startswith((".git", "publish/", ".github/")) for n in names)
        packed_mf = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert packed_mf["version"] == version
        for ref in _manifest_referenced_files(packed_mf):
            assert ref in names, f"{zip_path.name}: missing referenced file {ref}"

    print(f"Built {zip_path} ({zip_path.stat().st_size} bytes, {len(names)} files)")
    return zip_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and package InfiniBot extension zip.")
    parser.add_argument("--out-dir", default=str(ROOT / "dist"), help="Output directory for zip")
    parser.add_argument("--verify-only", action="store_true", help="Only validate; do not build zip")
    parser.add_argument(
        "--expect-version",
        default=None,
        help="Fail if manifest version differs (e.g. 1.1.0 or v1.1.0)",
    )
    args = parser.parse_args(argv)

    expected = args.expect_version.lstrip("v") if args.expect_version else None
    version, errors = validate(expected_version=expected)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(f"Validation passed (version {version}).")
    if not args.verify_only:
        build_zip(pathlib.Path(args.out_dir), version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
