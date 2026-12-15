"""Hex of a record slice (max 256 bytes). Usage: peek.py ROOT KEY OFFSET LEN"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); d = ix.get(int(sys.argv[2], 16)); o = int(sys.argv[3]); n = min(256, int(sys.argv[4]))
for i in range(o, min(o + n, len(d)), 32): print(f"+{i:5d} {d[i:min(i+32, o+n)].hex(' ', 4)}")
