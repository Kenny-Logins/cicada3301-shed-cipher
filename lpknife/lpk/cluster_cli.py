"""CLI for page clustering."""
from __future__ import annotations

import json
import os
import sys

from .cluster import cluster_pages
from . import data


def add_cluster_parser(sub):
    p = sub.add_parser('cluster', help='cluster pages by IoC, profiles and pairwise tests')
    p.add_argument('--pages', default='unsolved',
                   help='37 | 16-71 | unsolved | all | primes | lp2:21')
    p.add_argument('--include-solved', action='store_true',
                   help='also cluster already-solved master pages (1-15, 72, 73); excluded by default')
    p.add_argument('--threshold', type=float, default=0.89,
                   help='average-linkage merge threshold on the blended similarity')
    p.add_argument('--out', help='write report.txt, matrix.json and assignments.json under this folder')
    return p


def handle_cluster(a):
    include = bool(a.include_solved)
    # Guard is applied inside select_pages / cluster_pages.
    nums = data.select_pages(a.pages, include_solved=include)
    if not nums:
        print(data.no_pages_message(a.pages), file=sys.stderr, flush=True)
        return 1
    result = cluster_pages(pages=a.pages, include_solved=include, threshold=a.threshold)
    print(result['report'], end='')
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, 'report.txt'), 'w', encoding='utf-8') as f:
            f.write(result['report'])
        serial_matrix = []
        labels = result['pages']
        for i, row in enumerate(result['matrix']):
            serial_matrix.append({labels[j]: row[j] for j in range(len(labels))})
        with open(os.path.join(a.out, 'matrix.json'), 'w', encoding='utf-8') as f:
            json.dump(dict(pages=labels, matrix=serial_matrix), f, indent=1)
        with open(os.path.join(a.out, 'assignments.json'), 'w', encoding='utf-8') as f:
            json.dump(dict(assignments=result['assignments'], clusters=result['clusters'],
                           threshold=result['threshold']), f, indent=1)
        print(f"Folder: {a.out}")
    return 0
