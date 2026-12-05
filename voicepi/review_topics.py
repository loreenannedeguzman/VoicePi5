"""Original worked explanations for selected generative-model topics."""


TOPICS = {
    "Autoencoders": (
        r"autoencoders?|\bae\b",
        "Autoencoder",
        "https://doi.org/10.1126/science.1127647",
        (
            ("Reconstruction objective", "z = fφ(x),  x̂ = gθ(z),  L = (1/n) Σᵢ ‖xᵢ − x̂ᵢ‖².",
             "Assume pθ(x | z) is an isotropic Gaussian centered at gθ(z) with fixed variance σ². Taking its negative log gives ‖x − gθ(z)‖²/(2σ²) plus a constant. Minimizing that negative log likelihood over training pairs therefore gives the MSE objective."),
            ("Linear bottleneck and PCA", "For centered X and UᵀU = I, ‖X − XUUᵀ‖²_F = ‖X‖²_F − tr(UᵀXᵀXU).",
             "UUᵀ is a symmetric idempotent projector. Expand the square and use the trace identity tr(AB) = tr(BA). The constant term drops when optimizing. Maximizing the remaining trace chooses the k largest covariance eigenvectors. The optimal subspace is what PCA identifies."),
            ("Denoising training", "x̃ ∼ q(x̃ | x),  L = Eₓ,ₓ̃ ‖x − gθ(fφ(x̃))‖².",
             "Train with the corrupted sample as input and the clean sample as target. At a fixed corrupted input y, expand E[‖x − h(y)‖² | y] around E[x | y]. The cross term vanishes. The minimum is the conditional mean, explaining why this squared-loss setup averages plausible clean inputs."),
        ),
        "If input variance is concentrated on two axes, a one-dimensional linear autoencoder retains the larger-variance axis. A small reconstruction error alone gives no sampling distribution for the latent space.",
    ),
    "Variational autoencoders": (
        r"variational\s+autoencoders?|\bvae\b",
        "Variational Autoencoder",
        "https://arxiv.org/abs/1312.6114",
        (
            ("Evidence lower bound", "log pθ(x) = ELBO(x) + KL(qφ(z | x) ‖ pθ(z | x));  ELBO = E_q[log pθ(x | z)] − KL(qφ(z | x) ‖ p(z)).",
             "Expand KL(q ‖ pθ(z | x)), replace the posterior with pθ(x,z)/pθ(x), then rearrange. Expanding log pθ(x,z) into log pθ(x | z) + log p(z) gives the second identity. The nonnegative posterior KL makes ELBO a lower bound."),
            ("Gaussian KL", "KL(N(μ, diag σ²) ‖ N(0,I)) = ½ Σⱼ (μⱼ² + σⱼ² − 1 − log σⱼ²).",
             "Start from E_q[log q − log p]. Under q, E[(zⱼ−μⱼ)²/σⱼ²] = 1 and E[zⱼ²] = μⱼ²+σⱼ². Insert these moments into the two Gaussian log densities. The shared normalizing constants cancel."),
            ("Reparameterization and conditioning", "ε ∼ N(0,I),  z = μφ(x) + σφ(x) ⊙ ε.  CVAE uses qφ(z | x,c), pθ(x | z,c), and a chosen p(z | c).",
             "A translated and scaled standard normal has the desired mean and variance. Sampling ε independently lets the chain rule differentiate the decoder loss through μ and σ. For a CVAE, repeat the ELBO derivation with every distribution conditioned on c."),
        ),
        "For μ=1 and σ²=1 in one latent dimension, KL=0.5 nat. Train by minimizing negative ELBO. Samples at inference come from the prior and then the decoder.",
    ),
    "Generative adversarial networks": (
        r"generative\s+adversarial\s+networks?|\bgan\b",
        "Generative Adversarial Network",
        "https://arxiv.org/abs/1406.2661",
        (
            ("Minimax objective", "min_G max_D V(D,G) = E_data[log D(x)] + E_z[log(1 − D(G(z)))].",
             "For fixed G, maximize a log D + b log(1−D) separately for each x, with a=p_data(x) and b=p_G(x). Set a/D − b/(1−D)=0. This gives D*(x)=a/(a+b) where a+b>0. The second derivative is negative inside (0,1)."),
            ("Jensen–Shannon divergence", "V(D*,G) = −log 4 + 2 JS(p_data ‖ p_G).",
             "Substitute D*. Let m=(p_data+p_G)/2. The first integral becomes KL(p_data‖m)−log 2 and the second becomes KL(p_G‖m)−log 2. At equal distributions D*=½ wherever the common density is positive."),
            ("Training and conditioning", "Non-saturating generator loss is −E_z log D(G(z)).  A conditional GAN uses G(z,c) and D(x,c).",
             "When D confidently rejects generated samples, minimizing log(1−D(G(z))) has a weak gradient with respect to the discriminator logit. The derivative of −log sigmoid(s) is sigmoid(s)−1, giving a usable signal for negative logits. Alternate updates and detach fake samples during the discriminator update."),
        ),
        "A GAN can generate convincing samples while missing modes. Compare conditional and unconditional inputs and use held-out sample diagnostics to check diversity.",
    ),
    "Normalizing flows": (
        r"normaliz(?:ing|ation)\s+flows?",
        "Normalizing Flows",
        "https://arxiv.org/abs/1605.08803",
        (
            ("Change of variables", "z = f(x),  log p_X(x) = log p_Z(f(x)) + log |det ∂f/∂x|.",
             "Probability mass is preserved by an invertible map. A small region at x has its volume multiplied by |det J_f(x)|. Equate p_X(x)dx and p_Z(z)dz. If your convention maps base samples to data, use its inverse to evaluate a data likelihood and reverse the determinant sign."),
            ("Composition and affine coupling", "If f=f_K∘…∘f₁, log |det J_f| = Σₖ log |det J_fₖ|.  z_a=x_a,  z_b=x_b ⊙ exp s(x_a)+t(x_a).",
             "The chain rule multiplies Jacobians, so determinants multiply and their logs add. In coupling, the upper-right block is zero. The other diagonal blocks are identity and diag(exp s), giving log absolute determinant Σs. Inverting uses the unchanged block x_a=z_a followed by x_b=(z_b−t(z_a))⊙exp(−s(z_a))."),
            ("Continuous limit", "dx_t/dt = v_t(x_t),  d log p_t(x_t)/dt = −∇·v_t(x_t).",
             "Expand conservation of probability ∂ₜp+∇·(pv)=0. Divide by p and use the chain rule along a trajectory. Integrating divergence gives the likelihood correction for a continuous normalizing flow."),
        ),
        "For f(x)=2x, log p_X(x)=log p_Z(2x)+log 2. Tracking which direction f maps is the easiest way to catch a sign error.",
    ),
    "Flow matching": (
        r"flow\s+matching|\bflow\s+match\b",
        "Flow Matching",
        "https://arxiv.org/abs/2210.02747",
        (
            ("Path and velocity", "For a base sample x₀ and a data sample x₁, x_t=(1−t)x₀+tx₁ and u_t=x₁−x₀, for t∈[0,1].",
             "Differentiate the interpolant with respect to t while holding both endpoints fixed. For a conditional Gaussian path x_t=μ_t+σ_tε, the same calculation gives u_t=μ̇_t+σ̇_tε. The choice of coupling and path determines the training targets."),
            ("Conditional regression", "L = E[t,x₀,x₁] ‖vθ(t,x_t) − u_t‖²;  v*(t,x)=E[u_t | t,x_t=x].",
             "Condition the squared loss on t and x_t. Write u_t as its conditional mean plus a zero-mean residual. The cross term vanishes. The conditional variance remains constant with respect to v, leaving regression toward the marginal velocity."),
            ("Sampling", "Draw x₀ from the base distribution and integrate dx_t/dt=vθ(t,x_t) toward t=1.",
             "The velocity rotates or transports probability through the continuity equation. Training uses the sampled interpolant and its known target velocity. During generation the solver uses only the current state, time, and learned field."),
        ),
        "One Euler step sends x_t to x_t + Δt·vθ(t,x_t). Compare solver error with model error and check the direction of time before changing endpoints.",
    ),
    "Diffusion models": (
        r"diffusion\s+models?|\bddpm\b",
        "Diffusion Models",
        "https://arxiv.org/abs/2006.11239",
        (
            ("Forward process", "α_t=1−β_t,  ᾱ_t=∏ₛ₌₁ᵗ α_s.  x_t=√ᾱ_t x₀+√(1−ᾱ_t)ε,  ε∼N(0,I).",
             "Each step scales x_{t−1} by √α_t and adds independent N(0,β_tI) noise. Inductively the mean coefficient multiplies. The new variance is α_t(1−ᾱ_{t−1})+(1−α_t)=1−ᾱ_t. Training can therefore sample x_t directly for a random t."),
            ("Reverse posterior", "β̃_t=β_t(1−ᾱ_{t−1})/(1−ᾱ_t).  μ̃_t=(√ᾱ_{t−1}β_t x₀ + √α_t(1−ᾱ_{t−1})x_t)/(1−ᾱ_t).",
             "Apply Bayes: q(x_{t−1}|x_t,x₀) is proportional to q(x_t|x_{t−1})q(x_{t−1}|x₀). Multiply the Gaussians as functions of x_{t−1}. Adding precision gives β̃_t, and the precision-weighted linear term gives μ̃_t. The displayed positive-variance formula is for t>1."),
            ("Noise prediction and reverse sampling", "μθ(x_t,t)=(x_t − β_t εθ(x_t,t)/√(1−ᾱ_t))/√α_t.  L_simple=E ‖ε − εθ(x_t,t)‖².",
             "Substitute x₀=(x_t−√(1−ᾱ_t)ε)/√ᾱ_t into the posterior mean. Replacing ε with εθ gives the learned mean. With fixed reverse variance, the reverse-step Gaussian KL is a weighted squared mean error and thus a weighted noise loss. DDPM's simplified objective drops that timestep-dependent weight."),
        ),
        "When ᾱ_t tends to zero, the forward marginal becomes almost pure standard noise. At generation start from noise and apply the learned reverse updates. The forward corruption schedule and the reverse noise choice serve different roles.",
    ),
}
