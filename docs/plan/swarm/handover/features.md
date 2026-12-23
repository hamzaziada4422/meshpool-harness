# Features session

Branch `swarm/cloud-features`. Order: G8, G11, G1, G2, G12, then G4, G3, G6, F2 (with G7), G5 (after B5 is merged by the lead).
Only this session edits this page. After a restart: do the setup in `README.md`, make local branches for the pushed `swarm/ITEM` branches (`git branch --track`), then go on from the table. One workflow per item (`tools/lanes.js`), three items at a time.

| Item | State | Commit | Open points |
|---|---|---|---|
| G8 more file types | fix being finished, then review | | |
| G11 connectors | merged | 3ad3aa35, and the commit after it | See below |
| G1 pictures in chat | fix being finished, then review | | |
| G2 speech | being built | | |
| G12 search by meaning | failing tests on the branch, waiting | | |
| G4 charts and widgets in a reply | waiting | | |
| G3 quick window | waiting | | |
| G6 sharing and export | waiting | | |
| F2 bundles, Download all (G7) | waiting | | |
| G5 artifacts | waiting for B5 | | |
| PARITY task table | being made | | |

## G11, open

- For the owner: register meshpool with each service (steps in `OWNER_ACTIONS.md`), then connect one real Odoo, Shopify and Salesforce. Everything here was tested against stand-ins only.
- Small, for later: Tab from "Set up" skips the guide's fields (they come before the button); focus is lost after Shopify connects; no pictures in the guide under 720 px; service descriptions and Connect are English in the Arabic interface.
