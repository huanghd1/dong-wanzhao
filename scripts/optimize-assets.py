#!/usr/bin/env python3
"""
Fast Asset Optimizer & Thumbnail Generator for 东东设计万物.

Eliminates slow image/animation loading on GitHub Pages without losing HD Lightbox quality:
  1. Generates crisp 360px static WebP thumbnails (~6-12 KB each) into assets/refs/thumbs/<stem>.webp
     for EVERY raster image & animated WebP/GIF (picking a non-black hero poster frame for animations).
  2. Compacts bloated animated WebPs (> 260 KB, e.g. 1-3 MB legacy clips) down to <= 240 KB
     at 520-600px / 14-16 smooth frames while preserving exact original playback speed.
  3. Re-encodes oversized static JPGs (> 180 KB) to crisp progressive 1200px JPEGs so slow links
     paint visibly from the very first packet, and optimizes oversized PNGs (> 250 KB).
  4. Prunes orphaned thumbnails whose source image no longer exists.

Usage:
  python scripts/optimize-assets.py
  python scripts/optimize-assets.py --dry-run
  python scripts/optimize-assets.py --refs-dir /path/to/test-refs
"""
import argparse
import io
import sys
from pathlib import Path
from PIL import Image, ImageOps, ImageStat

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REFS_DIR = ROOT / "assets" / "refs"
RASTER_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def frame_interest(im):
    """Simple luminance + variance check to avoid picking an all-black fade-in frame as poster."""
    g = im.convert("L").resize((64, 40), Image.Resampling.BILINEAR)
    st = ImageStat.Stat(g)
    mean = st.mean[0]
    std = st.stddev[0]
    # Penalize near-black or near-white blank frames
    if mean < 12 or mean > 246:
        return std * 0.25
    return std


def pick_poster_frame(im):
    """Pick the cleanest non-blank poster frame from a static or animated Pillow image."""
    n = getattr(im, "n_frames", 1)
    if n <= 1:
        return im.convert("RGB").copy()
    probe_indices = sorted({0, min(2, n - 1), n // 4, n // 2})
    best_fr = None
    best_score = -1.0
    for idx in probe_indices:
        im.seek(idx)
        fr = im.convert("RGB").copy()
        sc = frame_interest(fr)
        # Prefer frame 0 unless a later frame is dramatically richer (e.g. black intro)
        if idx == 0 and sc >= 22.0:
            return fr
        if sc > best_score:
            best_score = sc
            best_fr = fr
    return best_fr


def generate_thumb(src_path, thumb_path, max_w=360, quality=74):
    """Save a crisp 360px static WebP thumbnail (~6-12 KB) for fast 3-column Inspector display."""
    with Image.open(src_path) as im:
        poster = pick_poster_frame(im)
    w, h = poster.size
    if w > max_w:
        nh = max(1, int(round(h * max_w / w)))
        poster = poster.resize((max_w, nh), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    poster.save(buf, format="WEBP", quality=quality, method=4)
    data = buf.getvalue()
    tmp = thumb_path.with_suffix(".webp.tmp")
    tmp.write_bytes(data)
    tmp.replace(thumb_path)
    return len(data)


def compact_animated_webp(path, trigger_kb=260, target_kb=240):
    """Re-encode bloated animated WebP (> trigger_kb) down to <= target_kb preserving playback speed."""
    orig_size = path.stat().st_size
    if orig_size <= trigger_kb * 1024:
        return 0

    with Image.open(path) as im:
        n_frames = getattr(im, "n_frames", 1)
        if n_frames <= 1:
            # Static oversized WebP -> re-encode cleanly
            rgb = im.convert("RGB").copy()
            w, h = rgb.size
            if w > 1200:
                rgb = rgb.resize((1200, max(1, int(round(h * 1200 / w)))), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="WEBP", quality=78, method=4)
            data = buf.getvalue()
            if len(data) < orig_size * 0.92:
                tmp = path.with_suffix(".webp.tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
                return orig_size - len(data)
            return 0

        frames, durs = [], []
        for i in range(n_frames):
            im.seek(i)
            frames.append(im.convert("RGB").copy())
            durs.append(max(40, int(im.info.get("duration", 95) or 95)))

    orig_total_ms = sum(durs)
    ow, oh = frames[0].size

    # Keep playback speed identical when subsampling frames
    presets = [
        (min(ow, 600), 16, 72),
        (min(ow, 560), 15, 68),
        (min(ow, 520), 14, 62),
        (min(ow, 480), 12, 58),
        (min(ow, 440), 10, 54),
    ]
    best_data = None
    for tw, max_fr, qual in presets:
        count = min(len(frames), max_fr)
        if count < 6:
            count = len(frames)
        step = len(frames) / float(count)
        idxs = [min(len(frames) - 1, int(round(i * step))) for i in range(count)]
        # Deduplicate while keeping order
        dedup_idxs = []
        for idx in idxs:
            if not dedup_idxs or idx != dedup_idxs[-1]:
                dedup_idxs.append(idx)
        sel_frames = [frames[i] for i in dedup_idxs]
        per_ms = max(70, min(320, int(round(orig_total_ms / max(len(sel_frames), 1)))))
        sel_durs = [per_ms] * len(sel_frames)

        th = max(2, int(round(oh * tw / max(ow, 1))))
        scaled = [
            f if f.size == (tw, th) else f.resize((tw, th), Image.Resampling.LANCZOS)
            for f in sel_frames
        ]
        buf = io.BytesIO()
        scaled[0].save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=scaled[1:],
            duration=sel_durs,
            loop=0,
            quality=qual,
            method=4,
        )
        data = buf.getvalue()
        best_data = data
        if len(data) <= target_kb * 1024:
            break

    if not best_data or len(best_data) >= orig_size * 0.92:
        return 0

    # Verify decoded frame count before replacing
    with Image.open(io.BytesIO(best_data)) as chk:
        if getattr(chk, "n_frames", 1) < min(6, n_frames):
            return 0

    tmp = path.with_suffix(".webp.tmp")
    tmp.write_bytes(best_data)
    tmp.replace(path)
    return orig_size - len(best_data)


def compact_jpg(path, trigger_kb=180, max_w=1200, quality=82):
    """Re-encode oversized static JPGs into crisp progressive JPEGs."""
    orig_size = path.stat().st_size
    if orig_size <= trigger_kb * 1024:
        return 0
    with Image.open(path) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
    w, h = rgb.size
    if w > max_w:
        rgb = rgb.resize((max_w, max(1, int(round(h * max_w / w)))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, progressive=True, optimize=True)
    data = buf.getvalue()
    if len(data) < orig_size * 0.90:
        tmp = path.with_suffix(".jpg.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return orig_size - len(data)
    return 0


def compact_png(path, trigger_kb=250, max_w=1200):
    """Downscale/optimize oversized static PNGs without changing filename."""
    orig_size = path.stat().st_size
    if orig_size <= trigger_kb * 1024:
        return 0
    with Image.open(path) as im:
        rgba = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
    w, h = rgba.size
    if w > max_w:
        rgba = rgba.resize((max_w, max(1, int(round(h * max_w / w)))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgba.save(buf, format="PNG", optimize=True, compress_level=9)
    data = buf.getvalue()
    if len(data) < orig_size * 0.90:
        tmp = path.with_suffix(".png.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return orig_size - len(data)
    return 0


def optimize_directory(refs_dir, force_thumbs=False, dry_run=False, target_webp_kb=240):
    refs_dir = Path(refs_dir)
    thumbs_dir = refs_dir / "thumbs"
    if not dry_run:
        thumbs_dir.mkdir(parents=True, exist_ok=True)

    raster_files = sorted(
        f for f in refs_dir.iterdir()
        if f.is_file() and f.suffix.lower() in RASTER_EXTS
    )
    valid_stems = {f.stem for f in raster_files}

    saved_bytes = 0
    compacted_webp = 0
    compacted_jpg = 0
    compacted_png = 0
    thumbs_created = 0
    thumb_bytes_total = 0

    for f in raster_files:
        ext = f.suffix.lower()
        try:
            if not dry_run:
                if ext == ".webp":
                    delta = compact_animated_webp(f, trigger_kb=target_webp_kb + 20, target_kb=target_webp_kb)
                    if delta > 0:
                        saved_bytes += delta
                        compacted_webp += 1
                elif ext in (".jpg", ".jpeg"):
                    delta = compact_jpg(f, trigger_kb=180, max_w=1200, quality=82)
                    if delta > 0:
                        saved_bytes += delta
                        compacted_jpg += 1
                elif ext == ".png":
                    delta = compact_png(f, trigger_kb=250, max_w=1200)
                    if delta > 0:
                        saved_bytes += delta
                        compacted_png += 1

            thumb_path = thumbs_dir / f"{f.stem}.webp"
            if force_thumbs or not thumb_path.exists():
                if not dry_run:
                    tb = generate_thumb(f, thumb_path, max_w=360, quality=74)
                    thumb_bytes_total += tb
                thumbs_created += 1
        except Exception as e:
            print(f"[WARN] optimize failed for {f.name}: {e}", file=sys.stderr, flush=True)

    # Remove orphaned thumbnails
    pruned_thumbs = 0
    if thumbs_dir.exists():
        for tf in list(thumbs_dir.glob("*.webp")):
            if tf.stem not in valid_stems:
                if not dry_run:
                    tf.unlink()
                pruned_thumbs += 1

    print(
        f"[OPTIMIZE DONE] scanned={len(raster_files)} | "
        f"compacted(webp={compacted_webp}, jpg={compacted_jpg}, png={compacted_png}) | "
        f"saved={saved_bytes / 1024 / 1024:.2f} MB | "
        f"thumbs_created={thumbs_created} ({thumb_bytes_total / 1024:.0f} KB total) | "
        f"pruned_thumbs={pruned_thumbs}",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description="Optimize assets/refs media and generate 360px WebP thumbnails")
    parser.add_argument("--refs-dir", type=Path, default=DEFAULT_REFS_DIR, help="Path to assets/refs directory")
    parser.add_argument("--target-webp-kb", type=int, default=240, help="Target max KB for animated WebPs (default: 240)")
    parser.add_argument("--force-thumbs", action="store_true", help="Regenerate all thumbnails even if present")
    parser.add_argument("--dry-run", action="store_true", help="Report planned work without writing files")
    args = parser.parse_args()
    optimize_directory(
        args.refs_dir,
        force_thumbs=args.force_thumbs,
        dry_run=args.dry_run,
        target_webp_kb=args.target_webp_kb,
    )


if __name__ == "__main__":
    main()
