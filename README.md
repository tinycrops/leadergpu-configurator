# Compute Compass

A static GitHub Pages tool that recommends a LeaderGPU configuration for a
workload and exposes the scraped catalog as JSON and CSV.

## Refresh the catalog on Kaggle CPU

The private Kaggle kernel has internet enabled and no GPU:

```bash
cd kaggle
kaggle kernels push -p .
kaggle kernels output athviii/leadergpu-catalog-scraper -p output
cp output/leadergpu_offers.{json,csv} ../frontend/data/
```

The same scraper can be tested locally:

```bash
python3 kaggle/scrape_leadergpu.py --output-dir frontend/data
python3 -m unittest discover -s tests
```

## Preview

```bash
python3 -m http.server 8080 --directory frontend
```

Open <http://localhost:8080>.

## Data notes

- Source: <https://www.leadergpu.com/#choose-best>
- Prices are monthly, in EUR, and exclude VAT.
- `from` prices and variable GPU counts are preserved as such.
- Recommendations are estimates, not vendor guarantees or measured benchmarks.

