"""Pack a self-deployable source archive including the built client and MV3 bundle."""

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
patterns = (
    ".gitattributes",
    ".gitignore",
    ".env.example",
    ".dockerignore",
    ".github/workflows/ci.yml",
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.txt",
    "Dockerfile",
    "compose.yaml",
    "pyproject.toml",
    "uv.lock",
    "start.cmd",
    "buptpower/*.py",
    "buptpower/schema.sql",
    "tests/test_*.py",
    "tools/*.py",
    "docs/*.md",
    "docs/overview.png",
    "examples/synthetic.csv",
    "collector/manifest.json",
    "collector/*.mjs",
    "collector/*.js",
    "collector/*.css",
    "collector/*.html",
    "web/index.html",
    "web/.prettier*",
    "web/vite.config.ts",
    "web/playwright.config.mjs",
    "web/tsconfig.json",
    "web/package*.json",
    "web/src/*.vue",
    "web/src/*.ts",
    "web/src/*.css",
    "web/tests/*.mjs",
    "web/public/logo.svg",
    "web/dist/index.html",
    "web/dist/collector.zip",
    "web/dist/logo.svg",
    "web/dist/assets/*.js",
    "web/dist/assets/*.css",
    "web/dist/assets/*.woff2",
)


def main():
    version = json.loads((root / "web/package.json").read_text(encoding="utf8"))["version"]
    base = root / "dist"
    base.mkdir(exist_ok=True)
    out = base / f"BUPTPower-{version}.zip"
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        for pattern in patterns:
            found = sorted(root.glob(pattern))
            if not found:
                raise FileNotFoundError(pattern)
            for f in found:
                if f.is_symlink() or not f.is_file() or f.name == ".env":
                    raise ValueError(f)
                data = f.read_bytes()
                if f.suffix == ".cmd":
                    data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                z.writestr("BUPTPower/" + f.relative_to(root).as_posix(), data)
    with ZipFile(out) as z:
        if z.testzip() is not None:
            raise RuntimeError("Archive check failed")
        print(len(z.namelist()), "files")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix(".zip.sha256").write_text(digest + "  " + out.name + "\n", encoding="ascii")
    print(out, digest)


if __name__ == "__main__":
    main()
