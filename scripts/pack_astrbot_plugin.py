"""把 AstrBot 插件目录打成 zip，供 WebUI 上传安装。"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "integrations" / "astrbot" / "astrbot_plugin_treering"
OUT = ROOT / "dist" / "astrbot_plugin_treering.zip"


def main() -> None:
    if not (SRC / "metadata.yaml").is_file():
        raise SystemExit(f"插件目录不完整：{SRC}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SRC.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts:
                continue
            archive.write(path, path.relative_to(SRC))
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
