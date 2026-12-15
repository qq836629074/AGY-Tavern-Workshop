#!/usr/bin/env python3
"""AGY-Tavern Workshop Index Builder & Security Auditor (100% Python stdlib).

Scans `packs/<pack_id>/` directories, audits each `.agypack.zip` for:
- No Zip-Slip path traversal
- Strictly pure-data assets only (blocks .js, .py, .sh, .bat, .exe, .html, .svg, etc.)
- Size ceiling & valid JSON integrity
- Valid `meta.json` metadata schema

Generates root `index.json` ready for consumption by AGY-Tavern clients.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = ROOT / "packs"
INDEX_PATH = ROOT / "index.json"

DEFAULT_REPO = "qq836629074/AGY-Tavern-Workshop"
DEFAULT_BRANCH = "main"

VALID_CATEGORIES = frozenset(("scenario", "character", "lorebook", "preset", "theme"))
ALLOWED_ZIP_EXTS = frozenset((".json", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp3", ".wav", ".ogg", ".txt", ".md"))
FORBIDDEN_EXTS = frozenset((
    ".js", ".mjs", ".cjs", ".ts", ".py", ".pyc", ".sh", ".bat", ".cmd",
    ".ps1", ".exe", ".dll", ".so", ".html", ".htm", ".svg", ".php",
    ".epub", ".docx", ".doc", ".mobi", ".azw3", ".pdf",
))
ALLOWED_TOP_FOLDERS = frozenset(("characters", "lorebooks", "personas", "presets", "scenarios", "directives", "avatars", "themes", "quick_replies"))
MAX_PLAIN_TEXT_BYTES = 64 * 1024  # Prevent smuggling full novels inside .txt/.md files
MAX_ZIP_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_UNZIPPED_BYTES = 60 * 1024 * 1024
MAX_ZIP_FILES = 300
SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,62}$")


def audit_zip_file(zip_path: Path) -> tuple[dict[str, Any], dict[str, int]]:
    """Audit a single `.agypack.zip` package and return (manifest, asset_counts)."""
    size = zip_path.stat().st_size
    if size <= 0 or size > MAX_ZIP_BYTES:
        raise ValueError(f"{zip_path.name}: 压缩包体积超出限制 ({size} bytes)")

    counts: dict[str, int] = {
        "characters": 0,
        "lorebooks": 0,
        "personas": 0,
        "presets": 0,
        "scenarios": 0,
        "directives": 0,
        "avatars": 0,
        "themes": 0,
        "quick_replies": 0,
    }
    manifest: dict[str, Any] = {}
    total_unpacked = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if not infos or len(infos) > MAX_ZIP_FILES:
            raise ValueError(f"{zip_path.name}: 文件数量异常 ({len(infos)})")

        for info in infos:
            name = info.filename.replace("\\", "/").lstrip("/")
            if not name or name.startswith("/") or ".." in Path(name).parts:
                raise ValueError(f"{zip_path.name}: 检测到非法路径 {info.filename!r}")
            ext = Path(name).suffix.lower()
            if ext in FORBIDDEN_EXTS or (ext and ext not in ALLOWED_ZIP_EXTS):
                raise ValueError(f"{zip_path.name}: 禁止包含非纯数据或原著电子书文件 {name!r}")
            if ext in (".txt", ".md") and int(info.file_size or 0) > MAX_PLAIN_TEXT_BYTES:
                raise ValueError(f"{zip_path.name}: 文本文件过大（禁止夹带原著小说正文） {name!r}")

            total_unpacked += int(info.file_size or 0)
            if total_unpacked > MAX_UNZIPPED_BYTES:
                raise ValueError(f"{zip_path.name}: 解压总大小超过安全上限")

            raw = zf.read(info)
            if name == "manifest.json":
                manifest = json.loads(raw.decode("utf-8"))
                if not isinstance(manifest, dict):
                    raise ValueError(f"{zip_path.name}: manifest.json 必须为 JSON 对象")
                continue

            if "/" not in name:
                raise ValueError(f"{zip_path.name}: 根目录仅允许 manifest.json，发现 {name!r}")
            top = name.split("/", 1)[0]
            if top not in ALLOWED_TOP_FOLDERS:
                raise ValueError(f"{zip_path.name}: 不支持的资源目录 {top!r}")
            if ext == ".json":
                json.loads(raw.decode("utf-8"))
            counts[top] = counts.get(top, 0) + 1

    if not manifest:
        raise ValueError(f"{zip_path.name}: 缺少 manifest.json")
    if manifest.get("format") != "agy-tavern-worldpack":
        raise ValueError(f"{zip_path.name}: manifest.json 的 format 必须为 'agy-tavern-worldpack'")
    return manifest, counts


def build_workshop_index(
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
) -> dict[str, Any]:
    """Scan `packs/` and build the complete workshop index payload."""
    if not PACKS_DIR.is_dir():
        raise FileNotFoundError(f"找不到 packs 目录: {PACKS_DIR}")

    raw_base = f"https://raw.githubusercontent.com/{repo}/{branch}"
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for pack_dir in sorted(p for p in PACKS_DIR.iterdir() if p.is_dir()):
        pid = pack_dir.name.strip()
        if not SAFE_ID_RE.match(pid):
            raise ValueError(f"目录名不合法（仅允许小写字母/数字/_/-）: {pid!r}")
        if pid in seen_ids:
            raise ValueError(f"重复的工坊 ID: {pid!r}")
        seen_ids.add(pid)

        zips = sorted(pack_dir.glob("*.agypack.zip"))
        if len(zips) != 1:
            raise ValueError(f"{pid}: 必须且只能包含 1 个 .agypack.zip 文件，当前有 {len(zips)} 个")
        zip_path = zips[0]

        manifest, counts = audit_zip_file(zip_path)

        meta_path = pack_dir / "meta.json"
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                raise ValueError(f"{pid}/meta.json 必须是 JSON 对象")

        name = str(meta.get("name") or manifest.get("name") or pid).strip()
        category = str(meta.get("category") or manifest.get("category") or "scenario").strip().lower()
        if category not in VALID_CATEGORIES:
            raise ValueError(f"{pid}: 无效分类 {category!r}，可选: {sorted(VALID_CATEGORIES)}")
        author = str(meta.get("author") or manifest.get("author") or "AGY Community").strip()
        version = str(meta.get("version") or manifest.get("version") or "1.0.0").strip()
        desc = str(meta.get("description") or manifest.get("description") or "").strip()
        if not name or not desc:
            raise ValueError(f"{pid}: name 和 description 不能为空")

        tags_raw = meta.get("tags") or manifest.get("tags") or []
        tags = [str(t).strip() for t in tags_raw if str(t).strip()][:10]
        rating = str(meta.get("rating") or "safe").strip().lower()
        if rating != "safe":
            raise ValueError(f"{pid}: 官方主工坊仅收录全年龄 safe 内容，当前 rating={rating!r}")

        zip_bytes = zip_path.read_bytes()
        sha256 = hashlib.sha256(zip_bytes).hexdigest()

        cover_url = str(meta.get("cover_url") or "").strip()
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            cp = pack_dir / f"cover{ext}"
            if cp.is_file():
                cover_url = f"{raw_base}/packs/{pid}/cover{ext}"
                break

        items.append({
            "id": pid,
            "name": name,
            "category": category,
            "author": author,
            "author_url": str(meta.get("author_url") or "").strip(),
            "version": version,
            "min_app_version": str(meta.get("min_app_version") or "0.6.0").strip(),
            "description": desc,
            "tags": tags,
            "rating": rating,
            "featured": bool(meta.get("featured", False)),
            "updated_at": str(meta.get("updated_at") or manifest.get("exported_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d")),
            "download_url": f"{raw_base}/packs/{pid}/{zip_path.name}",
            "filename": zip_path.name,
            "size_bytes": len(zip_bytes),
            "sha256": sha256,
            "cover_url": cover_url,
            "counts": {k: v for k, v in counts.items() if v > 0},
            "changelog": str(meta.get("changelog") or "").strip(),
        })

    items.sort(key=lambda x: (0 if x.get("featured") else 1, x.get("updated_at", ""), x["id"]), reverse=False)
    return {
        "schema_version": 1,
        "registry_id": "official_agy_workshop",
        "registry_name": "AGY-Tavern 官方创意工坊",
        "registry_url": f"https://github.com/{repo}",
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(items),
        "items": items,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit packs and build AGY-Tavern Workshop index.json")
    parser.add_argument("--check-only", action="store_true", help="Audit all packs without writing index.json")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--branch", default=DEFAULT_BRANCH)
    args = parser.parse_args()

    try:
        index_obj = build_workshop_index(repo=args.repo, branch=args.branch)
    except Exception as exc:
        print(f"[AUDIT FAILED] {exc}", file=sys.stderr)
        return 1

    print(f"[AUDIT OK] Verified {index_obj['count']} workshop pack(s).")
    if not args.check_only:
        INDEX_PATH.write_text(json.dumps(index_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[WROTE] {INDEX_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
