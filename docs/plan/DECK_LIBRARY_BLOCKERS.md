# Deck library: blockers

- **SigLIP 2 is not available.** No torch and no model weights in this environment, and bundling weights would add a third-party asset to the repo. The semantic step uses a hashed text vector and the library's perceptual features instead. To add SigLIP 2 later, store image embeddings in the registry's vectors table (the column already takes any dimension).
- **Picture prices.** The per-image prices in rules.yaml are estimates. They need checking against the gateway's price list before generated pictures are turned on for users.
- **Stock pictures.** No Pexels or Unsplash key here, so the stock step is tested only with mocked responses.
- **Generated picture aspect.** design.ImageClient always crops to 16:9, so a portrait frame gets a crop of a landscape image at lower resolution.
- **Anchor gate superseded by hand labels.** Detection alone reached 46%, 63% and 58% on three hand checks of 100 tiles. All 796 built-in items now carry hand labels that the registry reads as ground truth, so detection only measures boxes and capacities. Detection still agrees with the labels on only 58% of kinds, 67% of counts and 51% of roles, so a library added later without labels falls back to detection and its weaker picks.
- **Library share about 40%, target 90%.** Adapted library layouts still add dead space, lopsided bodies and overlaps on many briefs; the build guard redraws those slides natively, which keeps the deck clean but caps the share. The next step is fitting text and re-spacing parts so more layouts pass the same checks.
- **Other library in the slide-templates repo.** Its 8,523 other items are not used: part of them is third-party material whose licence is unclear.
