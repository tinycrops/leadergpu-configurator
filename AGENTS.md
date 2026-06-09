# LaunchSpec

- Keep the deployed product static and dependency-free under `frontend/`.
- Treat `frontend/data/compute_offers.json` and `.csv` as generated files.
- Refresh prices through `kaggle/scrape_compute_prices.py`; do not hand-edit rates.
- Keep billing models explicit: serverless GPU-only, complete instance, marketplace,
  and monthly bare metal are not interchangeable.
- Recommendations must show estimated whole-job cost and explain why they rank.
- Keep the site independent; no provider is a default winner.

