# LeaderGPU Configurator

- Keep the deployed site static and dependency-free under `frontend/`.
- Treat `frontend/data/leadergpu_offers.json` and `.csv` as generated files.
- Update catalog data through `kaggle/scrape_leadergpu.py`; do not hand-edit prices.
- Keep ranking logic deterministic and explain each recommendation in the UI.
- Prices are source observations, excluding VAT, and must display their scrape time.

