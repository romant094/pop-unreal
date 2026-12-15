#!/usr/bin/env python3
"""Dump Jade AI functions (.ofc bytecode) of PoP: The Sands of Time as readable pseudo-code. Stdlib only.

Data (see docs/scripts.md):
  AI instance (8 bytes: model key, vars key) <- .gao;  AI model = list of (key, tag) (.ofc functions, .ova vars...)
  Function: i32 local stack size, u32 node bytes, nodes (i32 parameter, u16 type, u8 flags, u8 category),
            u32 string bytes, strings (string literals: the parameter is an offset into this buffer).
  Execution is a postfix stack machine: types/variables push, keywords and engine functions pop,
  JumpFalse/JumpTrue/Jump jump relative (target = node index + parameter); JumpFalse to a JumpFalseSP node is the
  left side of a short-circuit && (JumpTrue -> JumpTrueSP: ||). "Ultra" pops an object: the next call runs on it
  (printed obj.Func()). AI_dum nodes are separators. Return/Stop end the function.
Names: node types and engine functions from Ray1Map's link tables (tools/ai_links.py -> extracted/ai/links.json);
  script function names by key from the same tables (PS2 prototype; ~half of the PC functions match).
User procedure calls (PopProc with a node type) are printed proc_t<type>; PopProc nodes with type 0 are parameter
  parameter-passing nodes (arity inferred like calls, printed arg(...)). Known gaps: procedure parameter passing (Push/Pop) is not reconstructed, so some
  statements show "left on stack".
Engine function arity is not stored: it is inferred per function from all calls (the stack must balance at every
  statement boundary). Calls whose arity stays unknown are printed with the whole pending stack and '?'.

Output: OUT_DIR/<model>/<function>.txt (one file per function), OUT_DIR/_index.json (models, functions,
  users = gao names), OUT_DIR/_arity.json, and a summary line.
Usage: ai_dump.py UNPACKED_ROOT LINKS_JSON OUT_DIR [--only SUBSTRING]
"""
import collections
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jade import Index  # noqa: E402

BIN = {"Plus": "+", "Minus": "-", "Mul": "*", "Div": "/", "Equal": "==", "Different": "!=", "Great": ">",
       "Less": "<", "GreatEq": ">=", "LessEq": "<=", "OrOp": "||", "AndOp": "&&", "XorOp": "^", "SLeft": "<<",
       "SRight": ">>", "ObjEqual": "==", "ObjDifferent": "!=", "VecPlus": "+", "VecMinus": "-", "VecMul": "*",
       "VecDiv": "/", "VecMul2": "*", "VecEqual": "==", "VecDifferent": "!=", "TextPlus": "+"}
UN = {"Not": "!", "Neg": "-", "Invert": "~", "ObjNot": "!", "VecNeg": "-"}
AFF = {"Affect": "=", "PlusAffect": "+=", "MinusAffect": "-=", "MulAffect": "*=", "DivAffect": "/=",
       "OrAffect": "|=", "AndAffect": "&=", "XorAffect": "^=", "SLeftAffect": "<<=", "SRightAffect": ">>=",
       "VecAffect": "=", "VecPlusAffect": "+=", "VecMinusAffect": "-=", "VecMulAffect": "*=", "VecDivAffect": "/=",
       "MsgAffect": "=", "TextAffect": "="}
POSTFIX1 = {"IncAffect": "++", "DecAffect": "--"}


def short(n):
    return re.sub(r"^AI_Eval(Type|Keyword|Func|Field|Categ)_", "", n or "")


class Ctx:
    def __init__(self, ix, links_json):
        self.ix = ix
        L = json.load(open(links_json))
        self.links = {int(k): v for k, v in L["links"].items()}
        self.fnames = {int(k, 16): v for k, v in L["functions"].items()}
        self.gao_names = {}
        for k in ix.loc:
            d = ix.get(k)
            if d[:4] == b".gao":
                nl = struct.unpack_from("<I", d, 16)[0]
                self.gao_names[k] = d[20:20 + nl].split(b"\0")[0].decode("latin-1").rsplit(".gao", 1)[0]

    def lname(self, t):
        return self.links.get(t, {}).get("name")


def models(ix):
    out = {}
    for k in ix.loc:
        d = ix.get(k)
        if len(d) < 16 or len(d) % 8:
            continue
        pairs = [(struct.unpack_from("<I", d, i)[0], d[i + 4:i + 8]) for i in range(0, len(d), 8)]
        if all(t[:1] == b"." and all(97 <= c <= 122 for c in t[1:]) for _, t in pairs):
            out[k] = [(key, t.decode()) for key, t in pairs]
    return out


def parse_function(d):
    stack, nb = struct.unpack_from("<iI", d, 0)
    nodes = [struct.unpack_from("<iHBB", d, 8 + 8 * i) for i in range(nb // 8)]
    sb = struct.unpack_from("<I", d, 8 + nb)[0]
    return stack, nodes, d[12 + nb:12 + nb + sb]


def node_kind(ctx, node):
    """-> (kind, name). kind: push, bin, un, aff, post, jf, jt, jmp, ret, stop, func, proc, nop, other"""
    par, t, fl, cg = node
    cat = short(ctx.lname(cg)) or f"cat{cg}"
    name = short(ctx.lname(t)) or f"t{t}"
    if cat in ("Type", "LocalVar", "GlobalVar", "LocalVarRef", "GlobalVarRef", "GlobalVarArray", "LocalVarArray",
               ):
        return "push", name
    if cat in ("GlobalVarArray2", "LocalVarArray2"):
        return "arr2", name
    if cat == "Field":
        return "field", name
    if cat == "Function":
        return "func", name
    if cat.startswith("PopProc") or cat.startswith("cat1"):
        return ("proc", name) if t else ("frame", cat)  # type 0: procedure parameter passing
    if cat == "Keyword":
        if name in BIN:
            return "bin", name
        if name in UN:
            return "un", name
        if name in AFF:
            return "aff", name
        if name in POSTFIX1:
            return "post", name
        if name in ("JumpFalse", "JumpFalseSP", "JumpFF"):
            return "jf", name
        if name in ("JumpTrue", "JumpTrueSP"):
            return "jt", name
        if name == "Jump":
            return "jmp", name
        if name in ("Return", "ReturnTrack"):
            return "ret", name
        if name in ("Stop",):
            return "stop", name
        if name == "Ultra":
            return "ultra", name
        if name in ("dum", "Meta", "Push", "Pop", "PopSP", "PopNow", "During", "DuringInit"):
            return "nop", name
    if name == "AI_dum" or cat == "AI_dum" or name.startswith("dum"):
        return "nop", name
    return "other", name


NEED = {"aff": 2, "jf": 1, "jt": 1, "jmp": 0, "stop": 0}


def call_key(ctx, k, nm, node):
    if k == "frame":
        return f"frame_{nm}"
    return nm if k == "func" else f"proc_t{node[1]}"


def segments(ctx, nodes):
    """Split into statements: lists of (index, kind, name); boundary = last element."""
    segs, cur = [], []
    for i, n in enumerate(nodes):
        k, nm = node_kind(ctx, n)
        if k == "nop":
            continue
        if k == "frame":
            k, nm = "proc", call_key(ctx, "frame", nm, n)
        cur.append((i, k, call_key(ctx, k, nm, n) if k == "func" or (k == "proc" and not nm.startswith("frame_")) else nm, n))
        if k in NEED or k in ("ret", "post"):
            segs.append(cur)
            cur = []
    if cur:
        segs.append(cur)
    return segs


USES_VALUE = ("aff", "jf", "jt", "bin", "un", "field", "ultra", "post")


def simulate(seg, arity):
    """Stack depth simulation; returns final depth or None on underflow/contradiction.
    A call whose result is consumed right away (next op is an operator/assignment/jump) must return a value."""
    depth = 0
    for j, (i, k, nm, n) in enumerate(seg):
        if k == "push":
            depth += 1
        elif k == "field":
            if depth < 1:
                return None
        elif k == "bin":
            if depth < 2:
                return None
            depth -= 1
        elif k == "un":
            if depth < 1:
                return None
        elif k == "ultra":
            if depth < 1:
                return None
            depth -= 1
        elif k == "arr2":
            if depth < 2:
                return None
            depth -= 1
        elif k in ("func", "proc"):
            a, r = arity.get(nm, (None, None))
            if a is None:
                return "unknown"
            if depth < a:
                return None
            nxt = seg[j + 1][1] if j + 1 < len(seg) else None
            if nxt in USES_VALUE and r == 0:
                return None
            depth += r - a
        elif k in ("aff", "jf", "jt"):
            if depth < NEED[k]:
                return None
            depth -= NEED[k]
        elif k == "post":
            if depth < 1:
                return None
            depth -= 1
        elif k == "ret":
            depth = 0
    return depth


def infer_arity(ctx, funcs):
    arity, votes = {}, collections.defaultdict(collections.Counter)
    segs = [s for f in funcs for s in segments(ctx, f)]
    for _ in range(4):
        votes.clear()
        for s in segs:
            unk = {nm for i, k, nm, n in s if k in ("func", "proc") and nm not in arity}
            if len(unk) != 1:
                continue
            nm = unk.pop()
            for a in range(0, 9):
                for r in (0, 1):
                    trial = dict(arity)
                    trial[nm] = (a, r)
                    if simulate(s, trial) == 0:
                        votes[nm][(a, r)] += 1
        changed = False
        for nm, c in votes.items():
            (best, n), *rest = c.most_common(2) + [((None, None), 0)]
            if n >= 2 and n > rest[0][1] * 2:
                arity[nm] = best
                changed = True
        if not changed:
            break
    return arity


def value_text(ctx, node, strings):
    par, t, fl, cg = node
    lk = ctx.links.get(t, {})
    vt, nm, cat = lk.get("vartype"), short(lk.get("name")), short(ctx.lname(cg))
    if cat in ("LocalVar", "LocalVarRef", "LocalVarArray"):
        return f"local_{par}"
    if cat in ("GlobalVar", "GlobalVarRef", "GlobalVarArray", "GlobalVarArray2"):
        return f"var_{par}"
    if vt == "Float":
        return repr(round(struct.unpack("<f", struct.pack("<i", par))[0], 5))
    if vt == "Bool":
        return "true" if par else "false"
    if vt == "String":
        e = strings.find(b"\0", par)
        return json.dumps(strings[par:e].decode("latin-1")) if 0 <= par < len(strings) else f"str@{par}"
    if vt in ("GAO", "Key", "Function", "Model", "Network", "Sound", "PointerRef"):
        k = par & 0xFFFFFFFF
        if k in (0, 0xFFFFFFFF):
            return "none"
        if k in ctx.gao_names:
            return f"@{ctx.gao_names[k]}"
        if k in ctx.fnames:
            return ctx.fnames[k]
        return f"{vt.lower()}:{k:08x}"
    return str(par)


def decompile(ctx, nodes, strings, arity):
    lines, stack = [], []
    kinds = [node_kind(ctx, n) for n in nodes]
    targets = {i + n[0] for i, (n, (k, _)) in enumerate(zip(nodes, kinds)) if k in ("jf", "jt", "jmp")}
    pending = collections.defaultdict(list)  # short-circuit: JumpFalse -> JumpFalseSP (&&), JumpTrue -> SP (||)
    this = None
    for i, n in enumerate(nodes):
        k, nm = node_kind(ctx, n)
        if i in targets:
            lines.append(f"L{i}:")
        if k == "nop":
            continue
        if k == "push":
            stack.append(value_text(ctx, n, strings))
        elif k == "field":
            stack.append(f"{stack.pop() if stack else '?'}.{nm.replace('Field_', '')}" if nm.startswith("Field") else f"{value_text(ctx, n, strings)}[{stack.pop() if stack else '?'}]")
        elif k == "bin":
            b = stack.pop() if stack else "?"
            a = stack.pop() if stack else "?"
            stack.append(f"({a} {BIN[nm]} {b})")
        elif k == "un":
            stack.append(f"{UN[nm]}{stack.pop() if stack else '?'}")
        elif k == "ultra":
            this = stack.pop() if stack else "?"
        elif k == "arr2":
            b = stack.pop() if stack else "?"
            a = stack.pop() if stack else "?"
            stack.append(f"{value_text(ctx, n, strings)}[{a}][{b}]")
        elif k == "frame":
            a, r = arity.get(f"frame_{nm}", (None, None))
            if a:
                args = stack[len(stack) - a:]
                del stack[len(stack) - a:]
                lines.append(f"    arg({', '.join(args)})")
            if r:
                stack.append("ret")
        elif k in ("func", "proc"):
            label = nm if k == "func" else f"proc_t{n[1]}"
            if this is not None:
                label, this = f"{this}.{label}", None
            a, r = arity.get(call_key(ctx, k, nm, n), (None, None))
            if a is None:
                args, stack = stack, []
                lines.append(f"    {label}({', '.join(args)}) /*?*/")
                continue
            args = stack[len(stack) - a:] if a else []
            if a:
                del stack[len(stack) - a:]
            call = f"{label}({', '.join(args)})"
            if r:
                stack.append(call)
            else:
                lines.append("    " + call)
        elif k == "aff":
            v = stack.pop() if stack else "?"
            t = stack.pop() if stack else "?"
            lines.append(f"    {t} {AFF[nm]} {v}")
        elif k == "post":
            lines.append(f"    {stack.pop() if stack else '?'}{POSTFIX1[nm]}")
        elif k in ("jf", "jt"):
            c = stack.pop() if stack else "?"
            t = i + n[0]
            if 0 <= t < len(nodes) and kinds[t][0] == k and kinds[t][1].endswith("SP") and not nm.endswith("SP"):
                pending[t].append(c)  # left operand of && / ||, merged at the SP node
            else:
                conds = pending.pop(i, []) + [c]
                op = " && " if k == "jf" else " || "
                cond = op.join(conds) if len(conds) > 1 else c
                lines.append(f"    if {'!' if k == 'jf' else ''}({cond}) goto L{t}")
        elif k == "jmp":
            lines.append(f"    goto L{i + n[0]}")
        elif k == "ret":
            lines.append(f"    return{(' ' + stack.pop()) if stack else ''}")
            stack = []
        elif k == "stop":
            lines.append("    stop")
        else:
            lines.append(f"    /* {nm} {n[0]} */")
        if k in NEED and stack:
            lines.append(f"    /* left on stack: {', '.join(stack)} */")
            stack = []
    if stack:
        lines.append(f"    /* left on stack: {', '.join(stack)} */")
    return lines


def main():
    root, links_json, out = sys.argv[1:4]
    only = sys.argv[sys.argv.index("--only") + 1].lower() if "--only" in sys.argv else None
    ix = Index(root)
    ctx = Ctx(ix, links_json)
    mods = models(ix)
    # users: gao -> AI instance (model, vars) -> model
    inst = {k: struct.unpack_from("<I", ix.get(k))[0] for k in ix.loc
            if len(ix.get(k)) == 8 and struct.unpack_from("<I", ix.get(k))[0] in mods}
    users = collections.defaultdict(set)
    for g, name in ctx.gao_names.items():
        d = ix.get(g)
        for j in range(20, len(d) - 3):
            v = struct.unpack_from("<I", d, j)[0]
            if v in inst:
                users[inst[v]].add(name)
                break
    funcs = {}
    for m, pairs in mods.items():
        for key, tag in pairs:
            if tag == ".ofc" and key in ix.loc and key not in funcs:
                try:
                    funcs[key] = parse_function(ix.get(key))
                except struct.error:
                    pass
    arity = infer_arity(ctx, [f[1] for f in funcs.values()])
    os.makedirs(out, exist_ok=True)
    index, st = {}, collections.Counter()
    for m, pairs in mods.items():
        fn = [k for k, t in pairs if t == ".ofc"]
        if not fn:
            continue
        mname = ""
        names = [ctx.fnames.get(k, "") for k in fn]
        pref = [n.split("_")[0] for n in names if n]
        if pref:
            mname = max(set(pref), key=pref.count)
        us = sorted(users.get(m, []))
        if not mname and us:
            mname = re.sub(r"\d+$", "", us[0])
        mname = re.sub(r"[^A-Za-z0-9_@-]", "_", f"{mname or 'model'}_{m:08x}")
        if only and only not in mname.lower() and not any(only in u.lower() for u in us):
            continue
        os.makedirs(os.path.join(out, mname), exist_ok=True)
        entry = {"key": f"{m:08x}", "users": us[:50], "n_users": len(us), "functions": []}
        for k in fn:
            if k not in funcs:
                continue
            stack, nodes, strings = funcs[k]
            fname = ctx.fnames.get(k) or f"func_{k:08x}"
            body = decompile(ctx, nodes, strings, arity)
            unk = sum(1 for l in body if "/*?*/" in l and not re.search(r"proc_t\d+\(", l))
            st["unknown_proc_calls"] += sum(1 for l in body if "/*?*/" in l and re.search(r"proc_t\d+\(", l))
            st["functions"] += 1
            st["named"] += k in ctx.fnames
            st["lines"] += len(body)
            st["unknown_calls"] += unk
            st["calls"] += sum(1 for n in nodes if node_kind(ctx, n)[0] in ("func", "proc"))
            st["leftover"] += sum(1 for l in body if "left on stack" in l)
            head = [f"// {fname}  key {k:08x}  model {m:08x}  nodes {len(nodes)}  locals {stack} bytes",
                    f"// used by {len(us)} object(s): {', '.join(us[:6])}{' ...' if len(us) > 6 else ''}"]
            with open(os.path.join(out, mname, re.sub(r'[^A-Za-z0-9_@-]', '_', fname) + ".txt"), "w") as f:
                f.write("\n".join(head + body) + "\n")
            entry["functions"].append({"key": f"{k:08x}", "name": fname, "nodes": len(nodes), "unknown_calls": unk})
        index[mname] = entry
    json.dump(index, open(os.path.join(out, "_index.json"), "w"), indent=1)
    json.dump({k: list(v) for k, v in sorted(arity.items())}, open(os.path.join(out, "_arity.json"), "w"), indent=0)
    print(f"models {len(index)}, functions {st['functions']} (named {st['named']}), lines {st['lines']}, "
          f"calls {st['calls']}, engine calls with unknown arity {st['unknown_calls']}, "
          f"user procedure calls printed with pending args {st['unknown_proc_calls']}, "
          f"statements with stack left over {st['leftover']}, arities inferred {len(arity)}")


if __name__ == "__main__":
    main()
