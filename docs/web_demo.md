# Phase 5 — bilingual browser demo / Fase 5 — demo web

The demo is a separate, read-only analytical presentation of the same validated local warehouse, **not an embedded Power BI Service report**. No live query, refresh or Azure resource is involved. It is intentionally limited to historical, aggregated research.

- Competition: filter tournament and stage; compare goals, xG, shot production and weighted pass completion.
- Selection: tournament-level team summaries; compare per-appearance rates and sort the table.
- Players: curated top-12 lists by xG or pressure count, with other summary metrics. No player-match rows; no per-90 claim.
- Operations: global source coverage and quality counts, architecture and controlled-failure test summary.

All analytical contributions come from the pinned StatsBomb Open Data revision; the logo and link remain visible in both languages. No club data, database, raw events or bulk player/team-match files are published.

## Reproduce / reproducir

From the repository root, after building the private Power BI CSV bundle:

```bash
python -m fdp.web_demo --data output/powerbi-local/data --out docs/index.html
python -m unittest discover -s tests -p test_web_demo.py -v
```

Open `docs/index.html` directly in a browser. All necessary data, code and attribution image are in that document. Use `?lang=en` for English or the language button. The browser test is optional: install Playwright separately (`npm install --prefix /tmp/fdp-web-test playwright` and `/tmp/fdp-web-test/node_modules/.bin/playwright install chromium`), then run `NODE_PATH=/tmp/fdp-web-test/node_modules node web/test_demo.cjs`. Set `FDP_CHROMIUM_PATH` to an alternate Chromium binary if needed. Create the local `output` folder for screenshots first.

## Public hosting / publicación

In the GitHub repository: Settings → Pages → Build and deployment → Deploy from a branch → `main` and `/docs` → Save. Wait for successful deployment and test the public URL before embedding it in Framer. The English embed may use the same URL with `?lang=en`; the default is Spanish.

No paid Azure or Power BI Service subscription is needed. The local Power BI project remains private and independent.
