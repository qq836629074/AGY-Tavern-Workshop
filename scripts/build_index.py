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
MAX_JSON_BYTES = 1536 * 1024  # 1.5 MB per JSON file (prevents smuggling full copyrighted novels inside JSON)
MAX_ZIP_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_UNZIPPED_BYTES = 60 * 1024 * 1024
MAX_ZIP_FILES = 300
IMAGE_EXTS = frozenset((".png", ".jpg", ".jpeg", ".webp", ".gif"))
AUDIO_EXTS = frozenset((".mp3", ".wav", ".ogg"))
SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,62}$")


def audit_zip_file(zip_path: Path) -> tuple[dict[str, Any], dict[str, int], dict[str, Any]]:
    """Audit a single `.agypack.zip` package and return (manifest, asset_counts, review_info)."""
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
    file_list: list[str] = []
    image_files: list[str] = []
    audio_files: list[str] = []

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
            if ext == ".json" and int(info.file_size or 0) > MAX_JSON_BYTES:
                raise ValueError(f"{zip_path.name}: 单个 JSON 文件超过 1.5MB 安全上限（禁止夹带原著正文） {name!r}")

            total_unpacked += int(info.file_size or 0)
            if total_unpacked > MAX_UNZIPPED_BYTES:
                raise ValueError(f"{zip_path.name}: 解压总大小超过安全上限")

            raw = zf.read(info)
            if ext == ".json" and len(raw) > MAX_JSON_BYTES:
                raise ValueError(f"{zip_path.name}: 单个 JSON 解压体积超过 1.5MB 安全上限 {name!r}")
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
            file_list.append(name)
            if ext in IMAGE_EXTS:
                image_files.append(name)
            elif ext in AUDIO_EXTS:
                audio_files.append(name)
            counts[top] = counts.get(top, 0) + 1

    if not manifest:
        raise ValueError(f"{zip_path.name}: 缺少 manifest.json")
    if manifest.get("format") != "agy-tavern-worldpack":
        raise ValueError(f"{zip_path.name}: manifest.json 的 format 必须为 'agy-tavern-worldpack'")
    review_info = {
        "files": file_list,
        "images": image_files,
        "audios": audio_files,
        "unpacked_bytes": total_unpacked,
    }
    return manifest, counts, review_info


def build_workshop_index(
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    review_rows_out: list[dict[str, Any]] | None = None,
    packs_dir: Path | None = None,
) -> dict[str, Any]:
    """Scan `packs/` and build the complete workshop index payload."""
    target_packs_dir = packs_dir or PACKS_DIR
    if not target_packs_dir.is_dir():
        raise FileNotFoundError(f"找不到 packs 目录: {target_packs_dir}")

    raw_base = f"https://raw.githubusercontent.com/{repo}/{branch}"
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for pack_dir in sorted(p for p in target_packs_dir.iterdir() if p.is_dir()):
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

        manifest, counts, review_info = audit_zip_file(zip_path)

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

        if review_rows_out is not None:
            review_rows_out.append({
                "id": pid,
                "name": name,
                "category": category,
                "author": author,
                "rating": rating,
                "size_kb": round(len(zip_bytes) / 1024.0, 1),
                "images": len(review_info["images"]),
                "audios": len(review_info["audios"]),
                "files": review_info["files"][:12],
                "file_total": len(review_info["files"]),
                "desc_preview": desc.replace("\n", " ")[:180],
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


def render_review_markdown(rows: list[dict[str, Any]]) -> str:
    lines = [
        "### 🛡️ AGY-Tavern Workshop 自动安检 & 人工审稿预览",
        "",
        "| ID | 名称 | 分类 | 分级 | 体积 | 图片/音频 | 简介预览 |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for r in rows:
        desc_safe = str(r["desc_preview"]).replace("|", "\\|")
        lines.append(
            f"| `{r['id']}` | {r['name']} | `{r['category']}` | `{r['rating']}` "
            f"| {r['size_kb']} KB | {r['images']} 图 / {r['audios']} 音 | {desc_safe} |"
        )
    lines.append("")
    lines.append("<details><summary>📦 展开查看各包内文件清单</summary>")
    lines.append("")
    for r in rows:
        extra = f" ...（共 {r['file_total']} 个文件）" if r["file_total"] > len(r["files"]) else ""
        flist = ", ".join(f"`{f}`" for f in r["files"]) + extra
        lines.append(f"- **`{r['id']}`** ({r['author']}): {flist}")
    lines.append("")
    lines.append("</details>")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit packs and build AGY-Tavern Workshop index.json")
    parser.add_argument("--check-only", action="store_true", help="Audit all packs without writing index.json")
    parser.add_argument("--summary-md", default="", help="Optional path to append a Markdown review summary")
    parser.add_argument("--root", default="", help="Repository root containing packs/ (defaults to script parent or CWD)")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--branch", default=DEFAULT_BRANCH)
    args = parser.parse_args()

    repo_root = Path(args.root).resolve() if args.root else (ROOT if PACKS_DIR.is_dir() else Path.cwd().resolve())
    packs_dir = repo_root / "packs"
    index_path = repo_root / "index.json"

    review_rows: list[dict[str, Any]] = []
    try:
        index_obj = build_workshop_index(
            repo=args.repo,
            branch=args.branch,
            review_rows_out=review_rows,
            packs_dir=packs_dir,
        )
    except Exception as exc:
        print(f"[AUDIT FAILED] {exc}", file=sys.stderr)
        return 1

    print(f"[AUDIT OK] Verified {index_obj['count']} workshop pack(s).")
    if args.summary_md:
        md = render_review_markdown(review_rows)
        with Path(args.summary_md).open("a", encoding="utf-8") as fh:
            fh.write(md)
    if not args.check_only:
        index_path.write_text(json.dumps(index_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[WROTE] {index_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
