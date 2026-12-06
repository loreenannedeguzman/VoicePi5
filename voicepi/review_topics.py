"""Aliases for finding topics in a course catalog."""


TOPICS = {
    'Autoencoders': ('autoencoders?|\\bae\\b', 'Autoencoder'),
    'Variational autoencoders': ('variational\\s+autoencoders?|\\bvae\\b', 'Variational Autoencoder'),
    'Generative adversarial networks': ('generative\\s+adversarial\\s+networks?|\\bgan\\b', 'Generative Adversarial Network'),
    'Normalizing flows': ('normaliz(?:ing|ation)\\s+flows?', 'Normalizing Flows'),
    'Flow matching': ('flow\\s+matching|\\bflow\\s+match\\b', 'Flow Matching'),
    'Diffusion models': ('diffusion\\s+models?|\\bddpm\\b', 'Diffusion Models'),
}
