"""Render the README's architecture diagram as a light and a dark SVG, from a small JSON spec.

    python docs/diagrams/architecture.py docs/diagrams/architecture.json docs/media

Writes <out>/architecture.svg and <out>/architecture-dark.svg. Standard library only.
Embed them in the README with a <picture> element so GitHub picks the one matching the reader's theme:

    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/media/architecture-dark.svg">
      <img src="docs/media/architecture.svg" width="1200" alt="<one sentence: what calls what>">
    </picture>

Spec (see architecture.example.json):
    title, tag, inputs, alt          strings
    rows: list of rows, top to bottom. A row is either
        {"boxes": [box, ...]}        boxes side by side, or
        {"files": {...}}             a dashed strip of committed files / data stores.
    box:  id, title, tech (right-aligned, monospace), code (module name under the title), lines (list), children (list of
          {title, code, lines}), footer (one line under the children)
    files: id, title, note, columns: [{title, code}]
    edges: [{from, to, label, sub, both, dashed}]  between ids in consecutive rows
Keep every line short: nothing wraps.
"""
import json
import sys
from html import escape
from pathlib import Path

THEMES = {
    "light": dict(bg="#ffffff", ink="#1f2328", muted="#59636e", edge="#8c959f", border="#d0d7de",
                  group="#f6f8fa", panel="#ffffff"),
    "dark": dict(bg="#0d1117", ink="#e6edf3", muted="#9da7b3", edge="#8b949e", border="#30363d",
                 group="#161b22", panel="#0d1117"),
}
W, M, GAP = 1200, 40, 34          # canvas width, outer margin, gap between boxes and rows
LINE, ROW_GAP = 24, 96            # text line height, vertical space between rows (room for edge labels)


def box_height(b):
    h = 74 + LINE * len(b.get("lines", []))
    if b.get("children"):
        child_h = max(84 + 22 * len(c.get("lines", [])) for c in b["children"])
        h += 18 + child_h + 22
        if b.get("footer"):
            h += 44
    return h


def render(spec, t):
    out, places = [], {}
    rows = spec["rows"]
    y = 120 if spec.get("inputs") else 80
    layout = []
    for row in rows:
        if "files" in row:
            h = 140
            places[row["files"].get("id", "files")] = (M, y, W - 2 * M, h)
            layout.append(("files", row["files"], y, h))
        else:
            n = len(row["boxes"])
            bw = (W - 2 * M - GAP * (n - 1)) / n
            h = max(box_height(b) for b in row["boxes"])
            for i, b in enumerate(row["boxes"]):
                places[b["id"]] = (M + i * (bw + GAP), y, bw, h)
            layout.append(("boxes", row["boxes"], y, h))
        y += h + ROW_GAP
    height = int(y - ROW_GAP + 40)

    def text(x, y, s, cls="", anchor="start"):
        out.append(f'<text x="{x:.0f}" y="{y:.0f}" class="{cls}" text-anchor="{anchor}">{escape(s)}</text>')

    def rect(x, y, w, h, fill, dash=False):
        d = ' stroke-dasharray="5 5"' if dash else ""
        out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="6" fill="{t[fill]}" stroke="{t["border"]}" stroke-width="1.3"{d}/>')

    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" role="img" aria-labelledby="title desc">'
        f'<title id="title">{escape(spec["title"])}</title><desc id="desc">{escape(spec.get("alt", spec["title"]))}</desc>'
        f'<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M1 1 L9 5 L1 9" fill="none" stroke="{t["edge"]}" stroke-width="1.5"/></marker></defs>'
        f'<style>text{{font-family:Helvetica Neue,Helvetica,Arial,sans-serif;fill:{t["ink"]};font-size:18px}}'
        f'.heading{{font-size:23px;font-weight:600}}.sub{{font-size:20px;font-weight:600}}.title{{font-size:24px;font-weight:500}}'
        f'.meta{{fill:{t["muted"]};font-size:17px}}'
        f'.code{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:15px;fill:{t["muted"]}}}'
        f'.label{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:14px;letter-spacing:1px;fill:{t["muted"]}}}</style>'
        f'<rect width="{W}" height="{height}" fill="{t["bg"]}"/>'
    )
    text(M, 44, spec["title"], "title")
    if spec.get("tag"):
        text(W - M, 44, spec["tag"].upper(), "label", "end")
    if spec.get("inputs"):
        text(M, 86, "INPUTS", "label")
        text(M + 88, 86, spec["inputs"], "meta")

    for kind, item, y0, h in layout:
        if kind == "files":
            f = item
            rect(M, y0, W - 2 * M, h, "group", dash=True)
            text(M + 22, y0 + 34, f.get("title", "FILES").upper(), "label")
            if f.get("note"):
                text(W - M - 22, y0 + 34, f["note"], "meta", "end")
            cols = f.get("columns", [])
            cw = (W - 2 * M - 44) / max(1, len(cols))
            for i, c in enumerate(cols):
                x = M + 22 + i * cw
                text(x, y0 + 82, c["title"])
                if c.get("code"):
                    text(x, y0 + 110, c["code"], "code")
            continue
        for b in item:
            x, _, bw, _ = places[b["id"]]
            rect(x, y0, bw, h, "group")
            text(x + 22, y0 + 40, b["title"], "heading")
            if b.get("tech"):
                text(x + bw - 22, y0 + 40, b["tech"], "code", "end")
            if b.get("code"):
                text(x + 22, y0 + 66, b["code"], "code")
            ly = y0 + (90 if b.get("code") else 72)
            for line in b.get("lines", []):
                text(x + 22, ly, line, "meta" if line is not b["lines"][0] else "")
                ly += LINE
            kids = b.get("children", [])
            if kids:
                ky = ly - LINE + 34 if b.get("lines") else y0 + 104
                n = len(kids)
                kw = (bw - 44 - 20 * (n - 1)) / n
                kh = max(84 + 22 * len(c.get("lines", [])) for c in kids)
                for i, c in enumerate(kids):
                    kx = x + 22 + i * (kw + 20)
                    rect(kx, ky, kw, kh, "panel")
                    text(kx + 18, ky + 34, c["title"], "sub")
                    if c.get("code"):
                        text(kx + 18, ky + 58, c["code"], "code")
                    for j, line in enumerate(c.get("lines", [])):
                        text(kx + 18, ky + 84 + 22 * j, line, "meta")
                if b.get("footer"):
                    text(x + 22, ky + kh + 34, b["footer"], "meta")

    for e in spec.get("edges", []):
        sx, sy, sw, sh = places[e["from"]]
        tx, ty, tw, th = places[e["to"]]
        lo, hi = max(sx, tx), min(sx + sw, tx + tw)
        if hi - lo > 40:              # overlapping columns: a straight vertical arrow
            ex = sx + sw / 2 if tx <= sx + sw / 2 <= tx + tw else (lo + hi) / 2
            path = f"M{ex:.0f} {sy + sh:.0f} V{ty:.0f}"
            lx = ex
        else:                          # an elbow between the two centres
            x1, x2, my = sx + sw / 2, tx + tw / 2, sy + sh + ROW_GAP / 2
            path = f"M{x1:.0f} {sy + sh:.0f} V{my:.0f} H{x2:.0f} V{ty:.0f}"
            lx = x2
        attrs = (' stroke-dasharray="5 5"' if e.get("dashed") else "") + (' marker-start="url(#arrow)"' if e.get("both") else "")
        out.append(f'<path d="{path}" fill="none" stroke="{t["edge"]}" stroke-width="1.5" stroke-linejoin="round" marker-end="url(#arrow)"{attrs}/>')
        mid = sy + sh + ROW_GAP / 2
        if e.get("label"):
            text(lx + 22, mid - (4 if e.get("sub") else -6), e["label"], "code")
        if e.get("sub"):
            text(lx + 22, mid + 20, e["sub"], "meta")

    out.append("</svg>")
    return "\n".join(out)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for name, theme in THEMES.items():
        file = out / ("architecture.svg" if name == "light" else "architecture-dark.svg")
        file.write_text(render(spec, theme), encoding="utf-8", newline="\n")  # LF on every OS, so committed SVGs compare equal
        print("wrote", file)


if __name__ == "__main__":
    main()
