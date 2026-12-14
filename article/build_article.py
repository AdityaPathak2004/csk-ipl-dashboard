# Turns medium_article.md into medium_article.html: one self-contained page (images and fonts embedded)
# that can be read in any browser, printed to PDF, or copied and pasted into the Medium editor.
#   python article/build_article.py
# Uses only the Python standard library. The figures come from make_figures.py (run that first).

import base64
import html
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def data_uri(path, mime):
    with open(path, "rb") as f:
        return f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")


def inline(text):
    """the little Markdown used inside a paragraph: links, bold and italics"""
    text = html.escape(text, quote=False)
    text = re.sub(r"(https?://[^\s<]+[^\s<.,;:)])", r'<a href="\1">\1</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    return text


def to_html(md):
    out, para, items = [], [], []

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
        if items:
            out.append("<ol>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ol>")
            items.clear()

    for line in md.splitlines():
        s = line.strip()
        img = re.match(r"!\[(.*?)\]\((.*?)\)", s)
        if not s:
            flush()
        elif s.startswith("# "):
            flush(); out.append(f"<h1>{inline(s[2:])}</h1>")
        elif s.startswith("### "):
            flush(); out.append(f"<h3>{inline(s[4:])}</h3>")
        elif s.startswith("## "):
            flush(); out.append(f"<h2>{inline(s[3:])}</h2>")
        elif s == "---":
            flush(); out.append("<hr>")
        elif img:
            flush()
            path = os.path.normpath(os.path.join(HERE, img.group(2)))
            out.append(f'<figure><img src="{data_uri(path, "image/png")}" alt="{html.escape(img.group(1))}">'
                       f"<figcaption>{inline(img.group(1))}</figcaption></figure>")
        elif re.match(r"\d+\. ", s):
            if para:
                flush()
            items.append(re.sub(r"^\d+\. ", "", s))
        else:
            para.append(s)
    flush()
    return "\n".join(out)


def main():
    md = open(os.path.join(HERE, "medium_article.md"), encoding="utf-8").read()
    fonts = os.path.join(ROOT, "assets", "fonts")
    plex = {w: data_uri(os.path.join(fonts, f"ibm-plex-sans-latin-{w}-normal.woff2"), "font/woff2")
            for w in (400, 600)}
    serif = data_uri(os.path.join(fonts, "source-serif-4-latin-600-normal.woff2"), "font/woff2")
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chennai's spin problem: what 51,901 balls say about CSK's next auction</title>
<style>
@font-face {{ font-family: "Plex"; src: url({plex[400]}) format("woff2"); font-weight: 400; }}
@font-face {{ font-family: "Plex"; src: url({plex[600]}) format("woff2"); font-weight: 600; }}
@font-face {{ font-family: "SourceSerif"; src: url({serif}) format("woff2"); font-weight: 600; }}
:root {{ --navy: #1D418C; --ink: #14284F; --ink2: #56637C; --yellow: #F9CD05; --rule: #DCE2EE; }}
html {{ background: #fff; }}
body {{ margin: 0 auto; max-width: 42rem; padding: 3rem 1.5rem 4rem; color: var(--ink);
       font: 400 1.125rem/1.7 "Plex", "Helvetica Neue", Arial, sans-serif; }}
h1 {{ font: 600 2.45rem/1.15 "SourceSerif", Georgia, serif; color: var(--navy); margin: 0 0 1rem; }}
h2 {{ font: 600 1.55rem/1.25 "SourceSerif", Georgia, serif; color: var(--navy); margin: 2.6rem 0 .6rem; }}
h3 {{ font: 600 1.15rem/1.3 "Plex", sans-serif; color: var(--ink); margin: 2rem 0 .4rem; }}
h1 + p {{ font-size: 1.3rem; line-height: 1.5; color: var(--ink2); margin-top: 0; }}
p {{ margin: 0 0 1.1rem; }}
strong {{ font-weight: 600; }}
a {{ color: var(--navy); text-decoration-thickness: 1px; text-underline-offset: 2px; word-break: break-word; }}
hr {{ border: 0; border-top: 1px solid var(--rule); margin: 2rem 0; }}
hr + p {{ margin-top: 0; }}
figure {{ margin: 1.8rem 0 2rem; }}
figure img {{ width: 100%; height: auto; display: block; }}
figcaption {{ font-size: .9rem; line-height: 1.45; color: var(--ink2); margin-top: .5rem; }}
ol {{ padding-left: 1.4rem; }}
li {{ margin-bottom: .7rem; }}
li::marker {{ font-weight: 600; color: var(--navy); }}
@media print {{
  @page {{ size: Letter; margin: 0.75in 0.8in; }}
  body {{ max-width: none; padding: 0; font-size: 10.5pt; }}
  h1 {{ font-size: 25pt; }} h2 {{ font-size: 16pt; break-after: avoid; }}
  figure {{ break-inside: avoid; margin: 1rem 0 1.2rem; }}
  figure img {{ width: auto; max-width: 100%; max-height: 3.3in; margin: 0 auto; }}
  figcaption {{ text-align: center; }}
  h3 {{ break-after: avoid; }}
  a {{ color: var(--ink); }}
}}
</style></head>
<body>
{to_html(md)}
</body></html>
"""
    out = os.path.join(HERE, "medium_article.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print("wrote", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    main()
