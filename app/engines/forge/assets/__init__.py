"""The deck asset registry and the code that fits what it finds to a slide.

    signature.py   one key for filing and lookup (job|count|density|visual|data|scope|slots|aspect)
    ids.py         content ids (BLAKE3 of the bytes) and canonical structure ids
    registry.py    one content-addressed index over every library, the house kit, chart presets and icons
    adapt.py       subset, scale and fit, re-count, compose, restyle, swap: deterministic and native
    icons.py       one icon set and style per deck, recolour, one media part per variant
    pictures.py    the cheapest picture that meets a picture anchor (no picture, cache, library, stock, generated)

Everything here reads the libraries and writes only to kb.cache_dir(). With every library off it returns nothing
and the engine draws exactly what it drew before.
"""
