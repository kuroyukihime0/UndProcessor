from __future__ import annotations

import os
from pathlib import Path
from typing import List


class AppConfig:
    """Runtime configuration loaded from environment variables."""

    def __init__(self) -> None:
        self.data_dir = Path(os.getenv("DATA_DIR", "./data")).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "undprocessor.db"

        raw_roots = os.getenv("MEDIA_ROOTS", "/media")
        roots: List[Path] = []
        for item in raw_roots.split(","):
            cleaned = item.strip()
            if cleaned:
                roots.append(Path(cleaned).resolve())
        self.media_roots: List[Path] = roots or [Path("/media").resolve()]

        self.mkvmerge_bin = os.getenv("MKVMERGE_BIN", "mkvmerge")
        self.mkvextract_bin = os.getenv("MKVEXTRACT_BIN", "mkvextract")
        self.mkvpropedit_bin = os.getenv("MKVPROPEDIT_BIN", "mkvpropedit")
        self.max_workers = max(1, int(os.getenv("MAX_WORKERS", "3")))
        self.log_level = os.getenv("LOG_LEVEL", "INFO")

    def is_path_allowed(self, target: Path) -> bool:
        resolved = target.resolve()
        for root in self.media_roots:
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                continue
        return False


config = AppConfig()
