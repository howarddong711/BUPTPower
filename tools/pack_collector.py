"""Create the browser bundle without including local settings or test fixtures."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = ("manifest.json", "popup.css", "popup.html", "popup.js", "worker.js", "read.mjs")


def main():
    dest = ROOT / "web" / "dist" / "collector.zip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(dest, "w") as z:
        for name in FILES:
            z.writestr(
                ZipInfo(name), (ROOT / "collector" / name).read_bytes(), compress_type=ZIP_DEFLATED
            )
    print("Built", dest)


if __name__ == "__main__":
    main()
