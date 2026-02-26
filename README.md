# snapchat-memories-fixer

Fix date metadata on exported Snapchat memories so **iOS Photos (and other apps) show the correct original dates** instead of the download/import date.

Also supports **merging Snapchat overlay stickers and filters** back onto photos and videos.

## The Problem

When you export memories from Snapchat and import them into iOS Photos, every photo and video shows up as "today" because the exported files have no embedded date metadata. This tool reads the date from each filename and embeds it as:

- **EXIF `DateTimeOriginal`** for images (what iOS Photos reads)
- **QuickTime `creation_time`** for videos (what iOS Photos reads)
- **File modification time** for all files

## Exporting from Snapchat

1. Login to [Snapchat](https://accounts.snapchat.com/)
2. Go to [Download My Data](https://accounts.snapchat.com/accounts/downloadmydata)
3. Select **Export your Memories** and download the zip
4. Extract the zip — you'll get files named like `2019-01-04_ea0e84c8-...-main.jpg`

## Usage

### Requirements

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/) (required for video metadata and overlay merging)

### Setup

```bash
git clone https://github.com/user/snapchat-memories-fixer.git
cd snapchat-memories-fixer
pip install -r requirements.txt
brew install ffmpeg  # macOS — or your system's package manager
```

### Basic: Fix dates only

Place your exported Snapchat files in `./downloads/` and run:

```bash
python main.py
```

Processed files with correct date metadata will be saved to `./processed/`.

### With overlay merging

Snapchat exports stickers and filters as separate `-overlay.png` files. Use `--merge` to composite them back onto the matching photos and videos, just like they looked in Snapchat:

```bash
python main.py --merge
```

### Options

```
usage: main.py [-h] [-o OUTPUT] [--merge] [directory]

positional arguments:
  directory             Directory containing exported Snapchat memories
                        (default: ./downloads)

options:
  -h, --help            show this help message and exit
  -o, --output OUTPUT   Output directory for processed files
                        (default: ./processed)
  --merge               Composite overlay PNGs (stickers/filters) onto
                        matching photos and videos
```

### Examples

```bash
# Process files from a custom directory
python main.py ~/Desktop/snapchat-export -o ~/Desktop/fixed

# Process with overlays merged
python main.py --merge

# Process specific export folder with overlays
python main.py ./my-export -o ./ready-for-ios --merge
```

## How It Works

| File type | Date source | Metadata embedded | Overlay support |
|-----------|------------|-------------------|-----------------|
| `.jpg` / `.jpeg` | Filename (`YYYY-MM-DD`) | EXIF `DateTimeOriginal`, `DateTimeDigitized`, `DateTime` | Composited via Pillow |
| `.mp4` / `.mov` | Filename (`YYYY-MM-DD`) | QuickTime `creation_time` via ffmpeg | Composited via ffmpeg overlay filter |
| `-overlay.png` | — | Skipped (used for merging only) | — |

### Snapchat export file structure

```
downloads/
  2019-01-04_ea0e84c8-...-main.jpg        # photo
  2019-01-04_ea0e84c8-...-overlay.png      # its sticker/filter overlay
  2019-01-04_7c67a710-...-main.mp4         # video
  memories.html                             # Snapchat's viewer (ignored)
```

The UUID in each filename links a `-main` file to its `-overlay` counterpart.

## After Processing

Transfer the files from `./processed/` to your iPhone via:
- **AirDrop** (recommended)
- USB import via Photos app
- iCloud Drive

iOS Photos will read the embedded EXIF/QuickTime dates and sort everything by the original capture date.
