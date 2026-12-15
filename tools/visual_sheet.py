#!/usr/bin/env python3
"""Build a local HTML review sheet of everything extracted (open OUT_DIR/index.html in a browser on devmac).

Sections: levels (visual preview | collision + zones preview), characters (rest | animation frame),
Prince locomotion strips, fonts, textures (contact sheets, incl. P4 / animated), sounds (assembled events and
the per-object sound map with audio players), videos, AI dump (links to the pseudo-code).
Every item has OK / Problem buttons and a note; answers are kept in the browser (localStorage) and the
"Export notes" button saves them as JSON for Claude. Renders are cached: existing images are not redone.
The page is local only (game assets), it is not published.

Usage: visual_sheet.py OUT_DIR [--size 360] [--skip-renders]
"""
import glob
import html
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)


def rel(out, p):
    return os.path.relpath(p, out)


def renders(out, size):
    os.makedirs(os.path.join(out, "levels"), exist_ok=True)
    for g in sorted(glob.glob(os.path.join(ROOT, "extracted/gltf/*.gltf"))):
        base = os.path.basename(g)[:-5]
        png = os.path.join(out, "levels", base + ".png")
        if not os.path.exists(png):
            sh([sys.executable, "tools/gltf_check.py", g, "--preview", png, "--size", str(size)])
        c = os.path.join(ROOT, "extracted/collision", base + ".gltf")
        cpng = os.path.join(out, "levels", base + "_col.png")
        if os.path.exists(c) and not os.path.exists(cpng):
            sh([sys.executable, "tools/gltf_check.py", c, "--preview", cpng, "--size", str(size)])
    chars = os.path.join(out, "characters")
    if not glob.glob(os.path.join(chars, "*_rest.png")):
        sh([BLENDER, "-b", "-P", "tools/blender_check.py", "--", "extracted/characters", chars, "ALL", "--anim", "1"])
    loco = os.path.join(out, "loco")
    if not glob.glob(os.path.join(loco, "*.png")):
        for act in ("act_003", "act_004", "act_006", "act_199"):
            d = os.path.join(loco, act)
            sh([BLENDER, "-b", "-P", "tools/blender_check.py", "--", "extracted/characters", d, "Prince",
                "--anim", "1,4,7,10,13", "--action", act])
            frames = sorted(glob.glob(os.path.join(d, "Prince_anim_*.png")))
            if frames:
                sh(["magick", *frames, "-trim", "-resize", "x300", "+append", os.path.join(loco, act + ".png")])
    tex = os.path.join(out, "textures")
    if not glob.glob(os.path.join(tex, "sheet_*.png")):
        os.makedirs(tex, exist_ok=True)
        man = json.load(open(os.path.join(ROOT, "extracted/textures/_textures.json")))
        man = man if isinstance(man, list) else man.get("textures", man)
        files = [os.path.join(ROOT, "extracted/textures", e["file"]) for e in man if e.get("file")]
        for i in range(0, len(files), 120):
            lst = os.path.join(tex, f"list_{i // 120:02d}.txt")
            open(lst, "w").write("\n".join(files[i:i + 120]))
            sh(["magick", "montage", "@" + lst, "-background", "#406080", "-geometry", "96x96+2+2", "-tile", "12x",
                os.path.join(tex, f"sheet_{i // 120:02d}.png")])
        p4 = [os.path.join(ROOT, "extracted/textures", e["file"]) for e in man if e["format_name"] == "P4"]
        open(os.path.join(tex, "p4.txt"), "w").write("\n".join(p4))
        sh(["magick", "montage", "@" + os.path.join(tex, "p4.txt"), "-background", "#406080", "-geometry",
            "160x160+3+3", "-tile", "8x", os.path.join(tex, "p4_sheet.png")])
    fonts = os.path.join(out, "fonts")
    if not glob.glob(os.path.join(fonts, "*.png")):
        os.makedirs(fonts, exist_ok=True)
        for j in sorted(glob.glob(os.path.join(ROOT, "extracted/popdata/fonts_decoded/*.json"))):
            sh([sys.executable, "tools/research/mft_render.py", j, "Принц Персии — Prince of Persia 0123 !?",
                os.path.join(fonts, os.path.basename(j)[:-5] + "_text.png")])


def page(out):
    items = []

    def item(section, key, title, body):
        items.append((section, key, title, body))

    for g in sorted(glob.glob(os.path.join(out, "levels", "*.png"))):
        if g.endswith("_col.png"):
            continue
        base = os.path.basename(g)[:-4]
        col = os.path.join(out, "levels", base + "_col.png")
        zones = os.path.join(ROOT, "extracted/collision", base + "_zones.json")
        scene = os.path.join(ROOT, "extracted/scene", base + ".json")
        info = []
        if os.path.exists(scene):
            sc = json.load(open(scene))
            info.append(f"lights {len(sc['lights'])}, fog {len(sc['fog'])}")
        if os.path.exists(zones):
            info.append(f"zones {sum(len(o['zones']) for o in json.load(open(zones))['objects'])}")
        imgs = f'<img src="{rel(out, g)}">' + (f'<img src="{rel(out, col)}">' if os.path.exists(col) else "")
        item("Levels", "lv:" + base, base, imgs + f"<div class=meta>{', '.join(info)}</div>")
    for g in sorted(glob.glob(os.path.join(out, "characters", "*_rest.png"))):
        base = os.path.basename(g)[:-9]
        anim = sorted(glob.glob(os.path.join(out, "characters", base + "_anim_*.png")))
        item("Characters", "ch:" + base, base, f'<img src="{rel(out, g)}">' +
             (f'<img src="{rel(out, anim[0])}">' if anim else ""))
    for g in sorted(glob.glob(os.path.join(out, "loco", "*.png"))):
        item("Prince locomotion", "loco:" + os.path.basename(g), os.path.basename(g)[:-4],
             f'<img class=wide src="{rel(out, g)}">')
    for g in sorted(glob.glob(os.path.join(out, "fonts", "*.png"))):
        item("Fonts", "font:" + os.path.basename(g), os.path.basename(g)[:-9], f'<img class=wide src="{rel(out, g)}">')
    for g in sorted(glob.glob(os.path.join(out, "textures", "*.png"))):
        item("Textures", "tex:" + os.path.basename(g), os.path.basename(g)[:-4], f'<img class=wide src="{rel(out, g)}">')
    try:
        for e in json.load(open(os.path.join(ROOT, "extracted/sound/events/_events.json"))):
            if e.get("wav"):
                p = os.path.join(ROOT, "extracted/sound/events", e["wav"])
                item("Sound events", f"ev:{e['bank']}:{e['id']}", f"{e['bank']} {e['id']:08x} {e['type']}",
                     f'<audio controls preload=none src="{rel(out, p)}"></audio>')
    except OSError:
        pass
    try:
        sm = json.load(open(os.path.join(ROOT, "extracted/sound/map/_sounds.json")))
        for sid, e in list((k, v) for k, v in sm.items() if v.get("wav"))[:80]:
            p = os.path.join(ROOT, "extracted/sound/wav", e["wav"])
            item("Sound map (objects)", "sm:" + sid, f"{sid} {e['bank']}",
                 f'<audio controls preload=none src="{rel(out, p)}"></audio>'
                 f"<div class=meta>{html.escape(', '.join(e['objects'][:6]))}</div>")
    except OSError:
        pass
    for v in sorted(glob.glob(os.path.join(ROOT, "extracted/video/*.mp4"))):
        item("Videos", "vid:" + os.path.basename(v), os.path.basename(v),
             f'<video controls preload=none width=480 src="{rel(out, v)}"></video>')
    try:
        idx = json.load(open(os.path.join(ROOT, "extracted/ai/dump/_index.json")))
        for m, e in sorted(idx.items())[:200]:
            links = " ".join(f'<a href="{rel(out, os.path.join(ROOT, "extracted/ai/dump", m, f["name"] + ".txt"))}">'
                             f'{html.escape(f["name"])}</a>' for f in e["functions"][:12])
            item("AI dump", "ai:" + m, f"{m} ({len(e['functions'])} functions, {e['n_users']} objects)",
                 f"<div class=meta>{links}</div>")
    except OSError:
        pass
    sections = []
    for sec in dict.fromkeys(s for s, *_ in items):
        rows = "".join(
            f'<div class=item data-key="{html.escape(k)}"><h3>{html.escape(t)}</h3>{b}'
            f'<div class=ctl><button class=ok>OK</button><button class=bad>Problem</button>'
            f'<input placeholder="note"></div></div>' for s, k, t, b in items if s == sec)
        n = sum(1 for s, *_ in items if s == sec)
        sections.append(f'<section><h2 id="{sec}">{sec} <small>({n})</small></h2><div class=grid>{rows}</div></section>')
    nav = " · ".join(f'<a href="#{s}">{s}</a>' for s in dict.fromkeys(s for s, *_ in items))
    doc = f"""<!doctype html><html lang=ru><head><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>PoP review sheet</title><style>
:root{{--bg:#f6f6f4;--fg:#1d1d1f;--card:#fff;--line:#ddd;--ok:#2e7d32;--bad:#c62828}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151516;--fg:#e8e8e8;--card:#202022;--line:#333}}}}
body{{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:14px/1.4 -apple-system,system-ui,sans-serif}}
header{{position:sticky;top:0;background:var(--bg);padding:8px 0;border-bottom:1px solid var(--line);z-index:1}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:12px}}
.item{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px}}
.item.okd{{border-color:var(--ok)}} .item.badd{{border-color:var(--bad);box-shadow:0 0 0 2px var(--bad)}}
.item h3{{margin:0 0 6px;font-size:13px;word-break:break-all}} img{{max-width:49%;height:auto}} img.wide{{max-width:100%}}
.meta{{font-size:12px;opacity:.75}} .ctl{{display:flex;gap:6px;margin-top:6px}} .ctl input{{flex:1;min-width:0}}
button{{cursor:pointer}} a{{color:inherit}}
</style></head><body><header><b>PoP review sheet</b> — {len(items)} items · {nav}
<br><button id=exp>Export notes</button> <span id=cnt></span> <label><input type=checkbox id=onlybad> only problems</label></header>
{''.join(sections)}
<script>
const K="pop-review";let S={{}};try{{S=JSON.parse(localStorage.getItem(K)||"{{}}")}}catch(e){{}}
function save(){{try{{localStorage.setItem(K,JSON.stringify(S))}}catch(e){{}};paint()}}
function paint(){{let o=0,b=0;document.querySelectorAll(".item").forEach(el=>{{const s=S[el.dataset.key]||{{}};
el.classList.toggle("okd",s.v==="ok");el.classList.toggle("badd",s.v==="bad");if(s.v==="ok")o++;if(s.v==="bad")b++;
el.querySelector("input").value=s.n||"";el.style.display=(document.getElementById("onlybad").checked&&s.v!=="bad")?"none":""}});
document.getElementById("cnt").textContent=`OK ${{o}} · problems ${{b}} · total {len(items)}`}}
document.querySelectorAll(".item").forEach(el=>{{const k=el.dataset.key;
el.querySelector(".ok").onclick=()=>{{S[k]={{...(S[k]||{{}}),v:"ok"}};save()}};
el.querySelector(".bad").onclick=()=>{{S[k]={{...(S[k]||{{}}),v:"bad"}};save()}};
el.querySelector("input").onchange=e=>{{S[k]={{...(S[k]||{{}}),n:e.target.value}};save()}}}});
document.getElementById("onlybad").onchange=paint;
document.getElementById("exp").onclick=()=>{{const a=document.createElement("a");
a.href=URL.createObjectURL(new Blob([JSON.stringify(S,null,1)],{{type:"application/json"}}));a.download="pop-review-notes.json";a.click()}};
paint();
</script></body></html>"""
    open(os.path.join(out, "index.html"), "w").write(doc)
    return len(items)


def main():
    out = os.path.abspath(sys.argv[1])
    size = int(sys.argv[sys.argv.index("--size") + 1]) if "--size" in sys.argv else 360
    os.makedirs(out, exist_ok=True)
    if "--skip-renders" not in sys.argv:
        renders(out, size)
    n = page(out)
    print(f"{n} review items -> {os.path.join(out, 'index.html')}")


if __name__ == "__main__":
    main()
