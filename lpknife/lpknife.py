#!/usr/bin/env python3
"""lpknife: Liber Primus solving Swiss Army knife. Try: python lpknife.py wizard"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lpk.cli import main

if __name__ == '__main__':
    main()
