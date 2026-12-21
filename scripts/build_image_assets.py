"""Rebuild small, lossless UI assets from the retained PNG source artwork."""

from pathlib import Path

from PIL import Image


ASSETS = Path(__file__).resolve().parents[1] / "discussions" / "static" / "discussions" / "img"


def main():
    for source_name, prefix, widths in (
        ("icon.png", "logo", (32, 64)),
        ("anbloq_verify.png", "verify", (20, 40)),
    ):
        with Image.open(ASSETS / source_name) as source:
            for width in widths:
                image = source.convert("RGBA")
                image.thumbnail((width, width), Image.Resampling.LANCZOS)
                target = ASSETS / f"{prefix}-{width}.webp"
                image.save(target, "WEBP", lossless=True, method=6)
                print(f"{target.name}: {target.stat().st_size} bytes")
                if prefix == "logo" and width == 32:
                    image.save(ASSETS / "favicon.png", "PNG", optimize=True)


if __name__ == "__main__":
    main()
