#!/usr/bin/env python3
"""Build the AI link table (node type id -> name, category, value type) and function names (key -> name) for
PoP: SoT from Ray1Map's Jade AI link sources (github.com/BinarySerializer/Ray1Map, PS2 prototype + BG&E PS2
2003-08-14 base tables). The tables are not copied into this repo (no licence there): this script downloads
the two C# files with `gh` (or reads them from --src) and writes OUT_JSON (generated data, keep in extracted/).

Usage: ai_links.py OUT_JSON [--src DIR_WITH_CS_FILES]
"""
import json
import os
import re
import subprocess
import sys

FILES = ["AI_Links_BGE_PS2_20030814.cs", "AI_Links_PoP_SoT_PS2_Proto.cs"]
BASE = "repos/BinarySerializer/Ray1Map/contents/Assets/Scripts/Games/Jade/Serializable/AI/Links/"
SECTIONS = ["InitCategories", "InitTypes", "InitKeywords", "InitFunctions", "InitFields", "InitFunctionDefs"]


def read(name, src):
    if src and os.path.exists(os.path.join(src, name)):
        return open(os.path.join(src, name), encoding="utf-8-sig").read()
    return subprocess.run(["gh", "api", BASE + name, "-H", "Accept: application/vnd.github.raw"],
                          capture_output=True, text=True, check=True).stdout


def sections(text):
    out, cur = {}, None
    for line in text.splitlines():
        m = re.search(r"void (Init\w+)\(", line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, [])
        elif cur:
            out[cur].append(line)
    return out


def main():
    out = sys.argv[1]
    src = sys.argv[sys.argv.index("--src") + 1] if "--src" in sys.argv else None
    links, funcdefs = {}, {}
    for name in FILES:  # later files override earlier ones (the PoP prototype overrides BG&E)
        sec = sections(read(name, src))
        for s, lines in sec.items():
            if s == "InitFunctionDefs":
                for k, n in re.findall(r'AI_FunctionDef\(0x([0-9A-Fa-f]+), "([^"]+)"', "\n".join(lines)):
                    funcdefs[int(k, 16)] = n
                continue
            if s not in SECTIONS:
                continue
            if any("new AI_Link(" in l for l in lines):
                for l in lines:
                    m = re.search(r'new AI_Link\((0x[0-9A-Fa-f]+|\d+), (0x[0-9A-Fa-f]+|\d+), "([^"]*)"(?:, AI_VarType\.(\w+))?', l)
                    if m:
                        links[int(m.group(1), 0)] = {"name": m.group(3), "size": int(m.group(2), 0),
                                                     "vartype": m.group(4), "section": s[4:]}
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump({"links": {str(k): v for k, v in sorted(links.items())},
               "functions": {f"{k:08x}": v for k, v in sorted(funcdefs.items())}}, open(out, "w"), indent=0)
    print(f"links {len(links)}, function names {len(funcdefs)} -> {out}")


if __name__ == "__main__":
    main()
