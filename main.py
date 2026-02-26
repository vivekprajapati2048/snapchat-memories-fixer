import argparse
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import exif
from PIL import Image
from tqdm import tqdm


def extract_date_from_filename(filename: str) -> datetime | None:
    """Extract date from Snapchat export filename format: YYYY-MM-DD_UUID-main.ext"""
    match = re.match(r"(\d{4}-\d{2}-\d{2})_", filename)
    if match:
        return datetime.strptime(match.group(1), "%Y-%m-%d")
    return None


def find_overlay(source_dir: Path, main_file: Path) -> Path | None:
    """Find the matching overlay PNG for a main file (same UUID prefix)."""
    # 2019-01-04_ea0e84c8-...-main.jpg -> 2019-01-04_ea0e84c8-...-overlay.png
    base = main_file.name.replace("-main.", "-overlay.")
    overlay_path = source_dir / Path(base).with_suffix(".png")
    return overlay_path if overlay_path.exists() else None


def merge_overlay_image(main_path: Path, overlay_path: Path, dest_path: Path) -> bool:
    """Composite a transparent overlay PNG onto a main JPG image."""
    try:
        main = Image.open(main_path).convert("RGBA")
        overlay = Image.open(overlay_path).convert("RGBA")
        # Resize overlay to match main image dimensions
        if overlay.size != main.size:
            overlay = overlay.resize(main.size, Image.LANCZOS)
        composite = Image.alpha_composite(main, overlay)
        composite.convert("RGB").save(dest_path, "JPEG", quality=95)
        return True
    except Exception:
        return False


def merge_overlay_video(main_path: Path, overlay_path: Path, dest_path: Path,
                        date: datetime) -> bool:
    """Composite a transparent overlay PNG onto a video using ffmpeg."""
    dt_str = date.strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(main_path),
        "-i", str(overlay_path),
        "-filter_complex",
        "[1:v]scale=iw:ih:force_original_aspect_ratio=decrease,"
        "scale=iw+(mod(iw\\,2)):ih+(mod(ih\\,2)),"  # ensure even dimensions
        "format=rgba[ovr];"
        "[0:v][ovr]overlay=0:0:format=auto",
        "-metadata", f"creation_time={dt_str}",
        "-c:a", "copy",
        str(dest_path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=120)
        return result.returncode == 0
    except Exception:
        return False


def add_exif_data(image_path: Path, date: datetime) -> bool:
    """Set EXIF date metadata on a JPEG image."""
    try:
        with open(image_path, "rb") as f:
            img = exif.Image(f)

        dt_str = date.strftime("%Y:%m:%d %H:%M:%S")
        img.datetime_original = dt_str
        img.datetime_digitized = dt_str
        img.datetime = dt_str

        with open(image_path, "wb") as f:
            f.write(img.get_file())
        return True
    except Exception:
        return False


def add_video_metadata(video_path: Path, date: datetime) -> bool:
    """Set creation_time in MP4/MOV metadata using ffmpeg (stream copy, no re-encoding)."""
    dt_str = date.strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    temp_path = video_path.with_name(video_path.stem + "_temp" + video_path.suffix)

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(video_path),
        "-metadata", f"creation_time={dt_str}",
        "-c", "copy", str(temp_path),
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=60)
        if result.returncode == 0:
            temp_path.replace(video_path)
            return True
        else:
            temp_path.unlink(missing_ok=True)
            return False
    except Exception:
        temp_path.unlink(missing_ok=True)
        return False


def process_files(source_dir: Path, output_dir: Path, merge: bool):
    """Copy media files to output directory, optionally merge overlays, and add date metadata."""
    ffmpeg_available = shutil.which("ffmpeg") is not None
    if not ffmpeg_available:
        print("Warning: ffmpeg not found — video dates will not be embedded.")
        print("Install it with: brew install ffmpeg\n")

    output_dir.mkdir(parents=True, exist_ok=True)

    # Collect main media files (skip overlays, HTML, non-media)
    media_files = []
    overlay_count = 0
    for f in sorted(source_dir.iterdir()):
        if not f.is_file():
            continue
        if "-overlay." in f.name:
            overlay_count += 1
            continue
        if f.suffix.lower() in (".html",):
            continue
        if f.suffix.lower() in (".jpg", ".jpeg", ".mp4", ".mov"):
            media_files.append(f)

    print(f"Found {len(media_files)} media files to process")
    if merge:
        print(f"Merge mode ON — {overlay_count} overlays will be composited onto matching files")
    else:
        print(f"Skipping {overlay_count} overlay files (use --merge to composite them)")
    print(f"Output directory: {output_dir.resolve()}\n")

    stats = {"exif": 0, "video": 0, "mtime": 0, "merged_img": 0, "merged_vid": 0, "failed": 0}

    for src_path in tqdm(media_files, desc="Processing", unit="file"):
        date = extract_date_from_filename(src_path.name)
        if date is None:
            stats["failed"] += 1
            continue

        dest_path = output_dir / src_path.name
        ext = src_path.suffix.lower()
        overlay = find_overlay(source_dir, src_path) if merge else None

        if overlay and ext in (".jpg", ".jpeg"):
            # Merge overlay onto image, save merged result
            if merge_overlay_image(src_path, overlay, dest_path):
                stats["merged_img"] += 1
            else:
                # Fallback: copy without merge
                shutil.copy2(src_path, dest_path)
        elif overlay and ext in (".mp4", ".mov") and ffmpeg_available:
            # Merge overlay onto video (ffmpeg also sets creation_time)
            if merge_overlay_video(src_path, overlay, dest_path, date):
                stats["merged_vid"] += 1
            else:
                # Fallback: copy without merge
                shutil.copy2(src_path, dest_path)
        else:
            # No overlay or merge disabled — just copy
            shutil.copy2(src_path, dest_path)

        # Set file modification time
        timestamp = date.timestamp()
        os.utime(dest_path, (timestamp, timestamp))
        stats["mtime"] += 1

        # Set embedded metadata
        if ext in (".jpg", ".jpeg"):
            if add_exif_data(dest_path, date):
                stats["exif"] += 1
            else:
                stats["failed"] += 1
        elif ext in (".mp4", ".mov") and ffmpeg_available:
            # merge_overlay_video already sets creation_time, so skip if merged
            if overlay and dest_path.exists() and dest_path.stat().st_size > 0:
                stats["video"] += 1
            elif add_video_metadata(dest_path, date):
                stats["video"] += 1
            else:
                stats["failed"] += 1

    print(f"\n{'='*50}")
    print(f"Images — EXIF date set: {stats['exif']}")
    print(f"Videos — creation_time set: {stats['video']}")
    print(f"File modification dates set: {stats['mtime']}")
    if merge:
        print(f"Overlays merged (images): {stats['merged_img']}")
        print(f"Overlays merged (videos): {stats['merged_vid']}")
    if stats["failed"]:
        print(f"Failed: {stats['failed']}")
    print(f"{'='*50}")
    print(f"\nProcessed files are in: {output_dir.resolve()}")


def main():
    parser = argparse.ArgumentParser(
        description="Add date metadata to exported Snapchat memories so iOS Photos shows correct dates"
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default="./downloads",
        help="Directory containing exported Snapchat memories (default: ./downloads)",
    )
    parser.add_argument(
        "-o", "--output",
        default="./processed",
        help="Output directory for processed files (default: ./processed)",
    )
    parser.add_argument(
        "--merge",
        action="store_true",
        help="Composite overlay PNGs (stickers/filters) onto matching photos and videos",
    )
    args = parser.parse_args()

    source_dir = Path(args.directory)
    output_dir = Path(args.output)

    if not source_dir.is_dir():
        print(f"Error: Directory not found: {source_dir}")
        return

    process_files(source_dir, output_dir, args.merge)


if __name__ == "__main__":
    main()
