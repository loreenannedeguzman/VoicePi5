"""Render the same cited findings for the browser and a PNG download."""
from html import escape
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont


def study_html(filename, findings, *, title="Study findings", introduction=""):
    cards = "".join(f"<section><h2>{escape(locator)}</h2><p>{escape(body)}</p></section>"
                    for locator, body in findings)
    overview = f"<p>{escape(introduction)}</p>" if introduction else ""
    return ("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>{escape(title)}</title>"
            "<style>body{font:18px/1.55 system-ui,sans-serif;color:#142621;background:#edf5ef;margin:0}main"
            "{max-width:70rem;margin:auto;padding:3rem 1.5rem}h1{font:clamp(2.5rem,6vw,5rem)/1.05 Georgia}"
            "article{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:1rem}"
            "section{background:white;border-top:5px solid #31795d;padding:1.4rem;border-radius:.6rem}"
            f"h2{{font-size:1rem;color:#31795d}}</style><main><h1>{escape(title)}</h1><p>"
            + escape(filename) + "</p>" + overview + "<article>" + cards + "</article></main>").encode()


def wrap_pixels(text, font, width):
    lines = []
    current = ""
    for word in text.split():
        combined = f"{current} {word}".strip()
        if current and font.getlength(combined) > width:
            lines.append(current)
            current = word
        else:
            current = combined
    return "\n".join([*lines, current])


def study_png(filename, findings):
    width, margin, inset = 1200, 68, 32
    ink, green = "#142621", "#256449"
    heading, label, body = (ImageFont.load_default(size=size) for size in (66, 25, 32))
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    caption = wrap_pixels(filename, label, width - 2 * margin)
    y = 170 + measure.multiline_textbbox((0, 0), caption, font=label, spacing=8)[3]
    cards = []
    for locator, text in findings:
        display = wrap_pixels(text, body, width - 2 * (margin + inset))
        height = 106 + measure.multiline_textbbox((0, 0), display, font=body, spacing=10)[3]
        cards.append((y, height, locator, display))
        y += height + 24
    image = Image.new("RGB", (width, y + 42), "#edf5ef")
    draw = ImageDraw.Draw(image)
    draw.text((margin, 48), "Study findings", font=heading, fill=ink)
    draw.multiline_text((margin, 122), caption, font=label, fill=green, spacing=8)
    for top, height, locator, display in cards:
        draw.rounded_rectangle((margin, top, width - margin, top + height), radius=18, fill="white")
        draw.text((margin + inset, top + 21), locator, font=label, fill=green)
        draw.multiline_text((margin + inset, top + 61), display, font=body, fill=ink, spacing=10)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()
