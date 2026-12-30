#!/usr/bin/env python3
"""Download the 75 Liber Primus page images (00.jpg-74.jpg) the Workbench needs.

Source: the public scream314/cicada3301 archive on GitHub (same files the Workbench was built on).
Saved to <repo>/images/liber-primus-complete/ (gitignored).
The Workbench uses the first existing folder: LPKNIFE_IMAGES,
<repo>/../images/scream314/assets/2014/liber-primus-complete, then <repo>/images/liber-primus-complete/. Each file is checked against
data/lp_images_sha256.json. Run:  python workbench/fetch_images.py  [--dest DIR]
"""
import argparse, hashlib, json, sys, urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPO = BASE.parent
URL = 'https://raw.githubusercontent.com/scream314/cicada3301/master/assets/2014/liber-primus-complete/{}'
DEFAULT_DEST = REPO / 'images' / 'liber-primus-complete'


def fetch(dest=DEFAULT_DEST, quiet=False):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    sums = json.loads((BASE / 'data' / 'lp_images_sha256.json').read_text())
    bad = []
    for name, want in sums.items():
        out = dest / name
        if out.exists() and hashlib.sha256(out.read_bytes()).hexdigest() == want:
            continue
        if not quiet:
            print(f'downloading {name}', flush=True)
        try:
            data = urllib.request.urlopen(URL.format(name), timeout=60).read()
        except Exception as exc:
            bad.append(f'{name}: {exc}')
            continue
        if hashlib.sha256(data).hexdigest() != want:
            bad.append(f'{name}: checksum mismatch')
            continue
        tmp = out.with_suffix('.part')
        tmp.write_bytes(data)
        tmp.replace(out)
    if bad:
        print('Some images failed:\n  ' + '\n  '.join(bad), file=sys.stderr)
        return False
    if not quiet:
        print(f'All 75 images ready in {dest}')
    return True


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--dest', default=str(DEFAULT_DEST))
    sys.exit(0 if fetch(ap.parse_args().dest) else 1)
