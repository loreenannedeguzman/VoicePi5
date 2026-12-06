"""Map study topics to their verified sources and page headings."""
from html import escape


def render_diagrams(topics, catalog, files):
    content = []
    for index, topic in enumerate(topics, 1):
        lanes = []
        for item in files:
            if topic not in item.get("topics", ()):
                continue
            url = escape(item["url"], quote=True)
            label = escape(item.get("label") or item["path"])
            steps = [f'<li><a href="{url}" target="_blank" rel="noopener">{label}</a></li>']
            steps.extend(f"<li>Page {page} · {escape(title)}</li>" for page, title in item.get("cues", ()))
            lanes.append('<div class="lane"><ol>' + "".join(steps) + "</ol></div>")
        content.append(f'<section id="topic-{index}"><h2>{escape(topic)}</h2>' + "".join(lanes) + "</section>")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Study diagrams</title><style>
body{{margin:0;background:#eff5f0;color:#19332c;font:16px/1.55 system-ui,sans-serif}}
main{{max-width:64rem;margin:auto;padding:2rem 1.25rem 4rem}}h1{{font-size:clamp(2rem,6vw,3.4rem);line-height:1.05}}
section{{background:#fff;border:1px solid #d1dfd5;border-radius:1rem;padding:1rem 1.2rem;margin:1.7rem 0}}
h2,h3{{line-height:1.2}}h3{{font-size:1rem}}a{{color:#12594a}}ol{{list-style:none;display:flex;gap:1.25rem;padding:0}}
li{{background:#dcefe6;flex:1;padding:.65rem;border-radius:.45rem;position:relative;font-weight:600}}
li+li::before{{content:"→";position:absolute;left:-1.13rem;color:#215b4e}}.lane:nth-of-type(even) li{{background:#e6ecf3}}
pre{{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f5ef;padding:.7rem;border-radius:.4rem}}
@media(max-width:630px){{ol{{display:grid;gap:1.25rem}}li+li::before{{content:"↓";top:-1.3rem;left:.7rem}}}}
</style></head><body><main><h1>Study diagrams</h1>
<p><a href="{escape(catalog, quote=True)}" target="_blank" rel="noopener">Pinned course catalog</a></p>
{''.join(content)}</main></body></html>"""
