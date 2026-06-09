# LaunchSpec

**Describe the job. Launch the machine.**

LaunchSpec is a static compute router. It turns a workload, memory requirement,
GPU count, and runtime into ranked launch paths across Modal, Lambda, Runpod,
Vast.ai, and LeaderGPU.

## Refresh the index on Kaggle CPU

```bash
cd kaggle
kaggle kernels push -p .
kaggle kernels output athviii/launchspec-gpu-price-index -p output
cp output/compute_offers.{json,csv} ../frontend/data/
```

Local validation:

```bash
python3 kaggle/scrape_compute_prices.py --output-dir frontend/data
python3 -m unittest discover -s tests
python3 -m http.server 8080 --directory frontend
```

## Sources and normalization

- Modal: published GPU task rates; CPU and RAM are billed separately.
- Lambda: published 1x on-demand instance rates.
- Runpod: published Secure Cloud Pod rates.
- Vast.ai: median and low price among live verified, rentable, 1-GPU on-demand
  offers returned by the official Search Offers API.
- LeaderGPU: monthly bare-metal prices converted to USD and divided by 730
  hours. Actual short-job cost remains the full monthly commitment.

Rates are observations, not guarantees. Storage, transfer, taxes, regions,
availability, and startup time may change the final bill.

