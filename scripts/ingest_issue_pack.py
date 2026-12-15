#!/usr/bin/env python3
"""Ingest a Workshop submission .zip attached to a GitHub Issue (100% Python stdlib).

Security model:
- Only executes when triggered on main by a maintainer applying the `approved` label.
- Only downloads `.zip` URLs hosted on GitHub official attachment domains
  (`https://github.com/user-attachments/files/...` or `https://github.com/<repo>/files/...`).
- Enforces strict archive size limits, magic-byte validation on optional cover images,
  pure-data file whitelist, and full `build_index.py` security audit before writing `index.json`.
- Prevents self-featuring (`featured` is forced to False unless already featured on main).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_index  # noqa: E402

MAX_DOWNLOAD_BYTES = 30 * 1024 * 1024  # 30 MB outer submission zip ceiling
MAX_COVER_BYTES = 3 * 1024 * 1024  # 3 MB cover image ceiling
ALLOWED_COVER_EXTS = frozenset((".png", ".jpg", ".jpeg", ".webp"))

# Strict GitHub attachment URL allowlist (blocks arbitrary external servers / SSRF)
_GITHUB_ATTACH_URL_RE = re.compile(
    r"https://github\.com/(?:user-attachments/files/\d+/[^\s\)\"<>]+\.zip"
    r"|[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/files/\d+/[^\s\)\"<>]+\.zip)",
    re.IGNORECASE,
)


def extract_github_zip_urls(issue_body: str) -> list[str]:
    """Extract GitHub-hosted .zip attachment URLs from Issue body."""
    if not issue_body:
        return []
    found = _GITHUB_ATTACH_URL_RE.findall(issue_body)
    # Deduplicate preserving order
    seen: set[str] = set()
    urls: list[str] = []
    for u in found:
        clean = u.rstrip(".,;:")
        if clean not in seen:
            seen.add(clean)
            urls.append(clean)
    return urls


def download_zip_bytes(url: str) -> bytes:
    """Download a GitHub attachment zip with a strict streaming byte cap."""
    if not _GITHUB_ATTACH_URL_RE.fullmatch(url):
        raise ValueError(f"仅允许从 GitHub 官方附件链接下载投稿包，已拦截非法地址：{url}")
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AGY-Tavern-Workshop-Bot/1.0",
            "Accept": "application/zip, application/octet-stream, */*",
        },
    )
    buf = io.BytesIO()
    with urllib.request.urlopen(req, timeout=45) as resp:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            if buf.tell() + len(chunk) > MAX_DOWNLOAD_BYTES:
                raise ValueError(f"投稿压缩包超过 {MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB 安全上限")
            buf.write(chunk)
    raw = buf.getvalue()
    if not raw:
        raise ValueError("下载到的投稿压缩包为空")
    return raw


def _detect_cover_ext(raw: bytes) -> str:
    if not raw or len(raw) < 12:
        return ""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if raw.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return ""


def _parse_submission_zip(raw_zip: bytes) -> tuple[str, dict[str, bytes]]:
    """Extract and validate a single `packs/<pack_id>/` bundle from an uploaded submission zip.

    Returns (pack_id, {relative_filename: bytes}) where keys are strictly limited to:
    - `<pack_id>.agypack.zip` (exactly 1 inner pack zip)
    - `meta.json` (valid JSON object)
    - optional `cover.{png,jpg,jpeg,webp}` (magic-byte verified <= 3 MB)
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_zip), "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("上传的文件不是有效的 .zip 压缩包") from exc

    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if not infos:
            raise ValueError("投稿压缩包为空")
        if len(infos) > 20:
            raise ValueError(f"外层投稿压缩包包含过多文件 ({len(infos)})，请使用酒馆「打包投稿作品」功能生成标准投稿包")

        candidate_files: dict[str, dict[str, bytes]] = {}
        for info in infos:
            norm = info.filename.replace("\\", "/").lstrip("/")
            if not norm or norm.startswith("/") or ".." in Path(norm).parts:
                raise ValueError(f"检测到非法路径：{info.filename!r}")
            parts = Path(norm).parts
            # Ignore top-level helper readme (`投稿说明.txt`) or macOS metadata
            if parts[0] == "__MACOSX" or Path(norm).name.startswith("._"):
                continue
            if len(parts) == 1 and parts[0].lower() in ("投稿说明.txt", "readme.txt", "readme.md"):
                continue

            # Support both `packs/<pack_id>/<file>` and `<pack_id>/<file>`
            if len(parts) == 3 and parts[0] == "packs":
                pid, fname = parts[1], parts[2]
            elif len(parts) == 2 and parts[0] != "packs":
                pid, fname = parts[0], parts[1]
            else:
                raise ValueError(
                    f"投稿压缩包目录结构不合法：{norm!r}（应为 packs/<pack_id>/<pack_id>.agypack.zip + meta.json）"
                )

            if not build_index.SAFE_ID_RE.match(pid):
                raise ValueError(f"作品英文 ID 不合法（仅允许 2~63 位小写字母/数字/_/-）：{pid!r}")

            raw = zf.read(info)
            candidate_files.setdefault(pid, {})[fname] = raw

    if len(candidate_files) != 1:
        raise ValueError(
            f"每个投稿 Issue 仅允许提交 1 个作品包，当前检测到 {len(candidate_files)} 个目录：{sorted(candidate_files)}"
        )

    pack_id, files_map = next(iter(candidate_files.items()))
    inner_zips = [fn for fn in files_map if fn.endswith(".agypack.zip")]
    if len(inner_zips) != 1:
        raise ValueError(f"{pack_id}: 必须且只能包含 1 个 .agypack.zip 文件，当前找到 {len(inner_zips)} 个")
    inner_zip_name = inner_zips[0]

    if "meta.json" not in files_map:
        raise ValueError(f"{pack_id}: 缺少 meta.json 文件")

    # Reject any unexpected extra files in packs/<pack_id>/
    cover_entry: tuple[str, bytes] | None = None
    for fn, content in files_map.items():
        if fn in (inner_zip_name, "meta.json"):
            continue
        p_fn = Path(fn)
        if p_fn.stem == "cover" and p_fn.suffix.lower() in ALLOWED_COVER_EXTS:
            if cover_entry is not None:
                raise ValueError(f"{pack_id}: 检测到多个封面图文件，仅允许保留 1 张 cover.*")
            if len(content) > MAX_COVER_BYTES:
                raise ValueError(f"{pack_id}: 封面图超过 3 MB 上限")
            real_ext = _detect_cover_ext(content)
            if not real_ext:
                raise ValueError(f"{pack_id}: 封面图文件头校验失败（仅支持真实 PNG/JPG/WebP 图片）")
            cover_entry = (f"cover{real_ext}", content)
            continue
        raise ValueError(f"{pack_id}: 包含未授权文件 {fn!r}（仅允许 .agypack.zip、meta.json 与可选 cover.png/jpg/webp）")

    # Validate meta.json
    try:
        meta_obj = json.loads(files_map["meta.json"].decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"{pack_id}/meta.json 不是合法的 UTF-8 JSON：{exc}") from exc
    if not isinstance(meta_obj, dict):
        raise ValueError(f"{pack_id}/meta.json 必须为 JSON 对象")

    out_files: dict[str, bytes] = {
        f"{pack_id}.agypack.zip": files_map[inner_zip_name],
        "meta.json": json.dumps(meta_obj, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
    }
    if cover_entry:
        out_files[cover_entry[0]] = cover_entry[1]
    return pack_id, out_files


def ingest_submission(
    repo_root: Path,
    raw_zip: bytes,
    repo: str = build_index.DEFAULT_REPO,
    branch: str = build_index.DEFAULT_BRANCH,
) -> dict[str, Any]:
    """Validate, stage into `packs/<pack_id>/`, audit all packs, and rebuild `index.json`."""
    pack_id, out_files = _parse_submission_zip(raw_zip)
    packs_dir = repo_root / "packs"
    packs_dir.mkdir(parents=True, exist_ok=True)
    target_dir = packs_dir / pack_id

    # Preserve `featured: True` only if the pack already existed on main with featured=True
    keep_featured = False
    old_meta_path = target_dir / "meta.json"
    if old_meta_path.is_file():
        try:
            old_meta = json.loads(old_meta_path.read_text(encoding="utf-8"))
            if isinstance(old_meta, dict) and old_meta.get("featured") is True:
                keep_featured = True
        except Exception:
            keep_featured = False

    meta_obj = json.loads(out_files["meta.json"].decode("utf-8"))
    meta_obj["featured"] = keep_featured
    out_files["meta.json"] = (json.dumps(meta_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    # Stage into a temp sibling dir first so audit failure never leaves partial/corrupt files
    backup_dir: Path | None = None
    if target_dir.exists():
        backup_dir = packs_dir / f".backup_{pack_id}"
        if backup_dir.exists():
            shutil.rmtree(backup_dir)
        shutil.move(str(target_dir), str(backup_dir))

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        for fn, content in out_files.items():
            (target_dir / fn).write_bytes(content)

        # Run full official auditor + rebuild index.json
        index_obj = build_index.build_workshop_index(repo=repo, branch=branch, packs_dir=packs_dir)
        index_path = repo_root / "index.json"
        index_path.write_text(json.dumps(index_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        # Roll back cleanly on any audit error
        if target_dir.exists():
            shutil.rmtree(target_dir)
        if backup_dir and backup_dir.exists():
            shutil.move(str(backup_dir), str(target_dir))
        raise
    else:
        if backup_dir and backup_dir.exists():
            shutil.rmtree(backup_dir)

    item = next((it for it in index_obj["items"] if it["id"] == pack_id), {})
    return {
        "ok": True,
        "pack_id": pack_id,
        "name": item.get("name", pack_id),
        "category": item.get("category", ""),
        "author": item.get("author", ""),
        "version": item.get("version", ""),
        "size_bytes": item.get("size_bytes", 0),
        "has_cover": bool(item.get("cover_url")),
        "counts": item.get("counts", {}),
        "total_packs": index_obj.get("count", 0),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest an approved GitHub Issue Workshop submission zip")
    parser.add_argument("--root", default=".", help="Workshop repository root")
    parser.add_argument("--zip-file", default="", help="Optional local zip path (for local testing)")
    parser.add_argument("--repo", default=build_index.DEFAULT_REPO)
    parser.add_argument("--branch", default=build_index.DEFAULT_BRANCH)
    parser.add_argument("--out-json", default="", help="Optional output path for structured JSON result")
    args = parser.parse_args()

    repo_root = Path(args.root).resolve()
    result: dict[str, Any]
    try:
        if args.zip_file:
            raw_zip = Path(args.zip_file).read_bytes()
        else:
            issue_body = os.environ.get("ISSUE_BODY", "")
            urls = extract_github_zip_urls(issue_body)
            if not urls:
                raise ValueError(
                    "在 Issue 正文中未找到 GitHub 上传的 .zip 附件链接。请把酒馆导出的 `*_workshop_submit.zip` 直接拖进 Issue 正文并等待上传完成后再试。"
                )
            # Use the last .zip link in case the author edited the Issue to attach a newer zip
            raw_zip = download_zip_bytes(urls[-1])

        result = ingest_submission(repo_root, raw_zip, repo=args.repo, branch=args.branch)
    except Exception as exc:
        result = {"ok": False, "error": str(exc)}
        if args.out_json:
            Path(args.out_json).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[INGEST FAILED] {exc}", file=sys.stderr)
        return 1

    if args.out_json:
        Path(args.out_json).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[INGEST OK] Published {result['pack_id']} ({result['name']} v{result['version']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
