# Pictures of the app before the redesign

89 screens on Sara's home, taken on 23 December 2026 at the code of `design/integration`. Names: `<area>/<screen>-<light or dark>-<width>-<en or ar>.webp`. Here are five of the eight sets: light and dark at 1440 in English, light at 760 in English, light at 1440 in Arabic, dark at 760 in Arabic. All eight, as PNG, are made in about 25 minutes:

```
. testkit/swarm_env.sh
testkit/heavy.sh node testkit/look_shots.js                                          # all, to /tmp/mp-look/before
testkit/heavy.sh node testkit/look_shots.js --area reply --mode dark --size 1440 --lang en --port 9770 --out /tmp/mp-look/after
node testkit/look_shots.js --list                                                    # the areas and their screens
testkit/heavy.sh python3 testkit/look_profile.py small /tmp/mp-look/after --out docs/plan/look/after --only light-1440-en
```

There is no picture of the quick window: the app has none yet. The Office panel is not here either: `testkit/office_panel.js` draws it.
The question card is drawn from its event, because a normal chat has no tool that asks (the card itself is the app's own).
