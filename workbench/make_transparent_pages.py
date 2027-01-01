#!/usr/bin/env python3
"""Make transparent-background RGBA PNGs of Liber Primus page scans.

Soft matte: alpha comes from the darkness of min(R, G, B) relative to the paper
level (90th percentile), so black and red ink stay and white/off-white paper
becomes clear.

The source JPGs are not stored in this repo. The Workbench downloads them into
images/liber-primus-complete/ (gitignored). This script reads that folder, or
LPKNIFE_IMAGES, or a folder you pass, and writes transparent_pages/00.png
through 74.png.

    python3 workbench/make_transparent_pages.py
    python3 workbench/make_transparent_pages.py --src /path/to/jpgs --out transparent_pages
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO / 'transparent_pages'


def default_src():
    cands = []
    if os.environ.get('LPKNIFE_IMAGES'):
        cands.append(Path(os.environ['LPKNIFE_IMAGES']))
    cands.append(REPO.parent / 'images' / 'scream314' / 'assets' / '2014' / 'liber-primus-complete')
    cands.append(REPO / 'images' / 'liber-primus-complete')
    for path in cands:
        if path.is_dir() and any(path.glob('*.jpg')):
            return path
    return None


def make_page(src_path, dest_path):
    im = np.asarray(Image.open(src_path).convert('RGB')).astype(np.float32)
    lum = im.min(axis=2)
    paper = np.percentile(lum, 90)
    ink = np.clip((paper - 15 - lum) / (paper - 15 - 120), 0, 1)
    rgba = np.dstack([im.astype(np.uint8), (ink * 255).astype(np.uint8)])
    Image.fromarray(rgba, 'RGBA').save(dest_path, optimize=True)


def make_transparent_pages(src, out):
    src = Path(src)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(glob.glob(str(src / '*.jpg')))
    if not files:
        raise SystemExit(f'No JPG page scans found in {src}')
    written = []
    for path in files:
        name = os.path.basename(path)
        dest = out / (name[:-4] + '.png')
        make_page(path, dest)
        written.append(dest)
        print(f'wrote {dest.name}', flush=True)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--src', help='Folder of NN.jpg page scans')
    parser.add_argument('--out', default=str(DEFAULT_OUT), help='Output folder for NN.png files')
    args = parser.parse_args(argv)
    src = Path(args.src) if args.src else default_src()
    if src is None:
        raise SystemExit(
            'No page JPG folder found. Download them with python3 workbench/fetch_images.py '
            'or pass --src /path/to/jpgs'
        )
    make_transparent_pages(src, args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
