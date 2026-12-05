"""Render a visual companion to the worked study topics."""
from html import escape

from .review_topics import TOPICS


DIAGRAMS = {
    "Autoencoders": (
        (("Reconstruction", ("Input x", "Encoder fφ", "Bottleneck z", "Decoder gθ", "Reconstruction x̂")),
         ("Denoising", ("Corrupt x → x̃", "Encode and decode x̃", "Compare output with clean x"))),
        "The bottleneck limits what can pass through. The loss is measured in the input space.",
    ),
    "Variational autoencoders": (
        (("Training", ("Input x", "Encoder returns μ and σ", "z = μ + σ ⊙ ε", "Decoder likelihood pθ(x | z)")),
         ("Generation", ("Sample z from p(z)", "Decode z", "Sample or display x"))),
        "The reconstruction term rewards a useful code. The KL term regulates its distribution relative to the prior.",
    ),
    "Generative adversarial networks": (
        (("Real examples", ("Training data x", "Discriminator D", "Reward correct real labels")),
         ("Generated examples", ("Noise z", "Generator G", "Discriminator D", "Update the generator through D"))),
        "The two training paths meet at a shared discriminator. The two losses update different parameter sets.",
    ),
    "Normalizing flows": (
        (("Likelihood direction", ("Observed x", "Invertible blocks f₁ … fₖ", "Base coordinates z", "Base log density + log determinant")),
         ("Generation direction", ("Sample z from the base", "Apply the inverse blocks", "Generated sample x"))),
        "Each block transforms volume. The log determinants add across blocks.",
    ),
    "Flow matching": (
        (("Training", ("Sample base x₀ and data x₁", "Choose t and interpolate", "Compute target velocity", "Fit vθ(t,xₜ)")),
         ("Generation", ("Draw base x₀", "Integrate the learned ODE", "Reach a sample near t = 1"))),
        "The training path supplies a local velocity target. Sampling follows the learned field from base to data.",
    ),
    "Diffusion models": (
        (("Forward corruption", ("Clean x₀", "Add scheduled noise", "Noisy xₜ", "Near-Gaussian x_T")),
         ("Learned reverse process", ("Draw noise x_T", "Predict noise at each step", "Denoise toward t = 0", "Generated sample"))),
        "Noise prediction supplies the reverse-step mean. Training can sample a noised input directly at a random timestep.",
    ),
}


def render_diagrams(topics, catalog):
    content = []
    for index, topic in enumerate(topics, 1):
        lanes, takeaway = DIAGRAMS[topic]
        lanes_html = "".join(f'<div class="lane"><h3>{escape(label)}</h3><ol>' +
                             "".join(f"<li>{escape(step)}</li>" for step in steps) + "</ol></div>"
                             for label, steps in lanes)
        formula = TOPICS[topic][3][0][1]
        alternate = TOPICS[topic][2]
        content.append(f'<section id="topic-{index}"><h2>{escape(topic)}</h2>{lanes_html}'
                       f'<pre>{escape(formula)}</pre><p>{escape(takeaway)}</p>'
                       f'<p><a href="{escape(alternate, quote=True)}" target="_blank" rel="noopener">Primary reading</a></p></section>')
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
