# Deck library: blockers

- **SigLIP 2 is not available.** No torch and no model weights in this environment, and bundling weights would add a third-party asset to the repo. The semantic step uses a hashed text vector and the library's perceptual features instead. To add SigLIP 2 later, store image embeddings in the registry's vectors table (the column already takes any dimension).
- **Picture prices.** The per-image prices in rules.yaml are estimates. They need checking against the gateway's price list before generated pictures are turned on for users.
- **Stock pictures.** No Pexels or Unsplash key here, so the stock step is tested only with mocked responses.
- **Generated picture aspect.** design.ImageClient always crops to 16:9, so a portrait frame gets a crop of a landscape image at lower resolution.
- **Anchor gate.** The first hand check of 100 tiles gave 46% correct (radial counts, part fragments, chart labels). Detection was changed for all three. The registry PR states the result of the second check.
