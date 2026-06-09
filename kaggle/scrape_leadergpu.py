#!/usr/bin/env python3
"""Scrape LeaderGPU's public pricing table into normalized JSON and CSV."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen


SOURCE_URL = "https://www.leadergpu.com/"
DEFAULT_OUTPUT = (
    Path("/kaggle/working")
    if Path("/kaggle/working").exists()
    else Path(__file__).resolve().parents[1] / "frontend" / "data"
)
USER_AGENT = "ComputeCompass/1.0 (+https://github.com/tinycrops/leadergpu-configurator)"


def clean_text(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def parse_eur(value: str) -> tuple[int | None, bool]:
    match = re.search(r"€\s*([\d,]+)", value)
    return (int(match.group(1).replace(",", "")), value.lower().startswith("from")) if match else (None, False)


def parse_gpu_count(value: str) -> tuple[int, int, bool]:
    numbers = [int(number) for number in re.findall(r"\d+", value)]
    if not numbers:
        raise ValueError(f"Could not parse GPU count from {value!r}")
    return numbers[0], numbers[-1], "nvlink" in value.lower()


def parse_vram(value: str) -> tuple[int, str, bool]:
    match = re.search(r"(\d+)\s*GB\s+(.+)", value, re.IGNORECASE)
    if not match:
        raise ValueError(f"Could not parse VRAM from {value!r}")
    memory_type = clean_text(match.group(2))
    return int(match.group(1)), memory_type, "ecc" in memory_type.lower() or "hbm" in memory_type.lower()


def parse_specs(text: str) -> dict[str, str]:
    labels = ("CPU", "RAM", "Storage", "Network")
    starts: list[tuple[str, int, int]] = []
    cursor = 0
    for label in labels:
        match = re.search(rf"\b{label}\b", text[cursor:], re.IGNORECASE)
        if not match:
            raise ValueError(f"Missing {label} in specification row: {text!r}")
        start = cursor + match.start()
        end = cursor + match.end()
        starts.append((label.lower(), start, end))
        cursor = end

    result: dict[str, str] = {}
    for index, (label, _start, end) in enumerate(starts):
        next_start = starts[index + 1][1] if index + 1 < len(starts) else len(text)
        value = clean_text(text[end:next_start])
        value = re.sub(r"^\(8x config\)\s*", "", value, flags=re.IGNORECASE)
        if label == "cpu":
            value = re.sub(r"^CPU\s+", "", value, flags=re.IGNORECASE)
        result[label] = value
    return result


def gpu_capabilities(name: str, vram_gb: int, memory_type: str, nvlink: bool) -> dict[str, object]:
    key = name.lower()
    consumer = any(model in key for model in ("rtx 3090", "rtx 4090", "rtx 5090"))
    datacenter = any(model in key for model in ("h200", "h100", "a100", "l40s", "a40", "l20", "a10", "gaudi"))
    return {
        "vendor": "Intel" if "intel" in name or "habana" in key else "NVIDIA",
        "consumer_gpu": consumer,
        "datacenter_gpu": datacenter,
        "supports_cuda": "gaudi" not in key,
        "supports_nvlink": nvlink or any(model in key for model in ("h100", "a100")),
        "ecc_memory": "ecc" in memory_type.lower() or "hbm" in memory_type.lower(),
        "large_model_ready": vram_gb >= 48,
    }


def scrape_catalog(html: str, fetched_at: str) -> dict[str, object]:
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise RuntimeError("BeautifulSoup is required: pip install beautifulsoup4") from exc

    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.pricing-table")
    if table is None:
        raise ValueError("LeaderGPU pricing table was not found")

    offers: list[dict[str, object]] = []
    category = ""
    rows = table.select("tr")
    for index, row in enumerate(rows):
        if "gpu-row" not in (row.get("class") or []):
            cells = row.find_all(["th", "td"], recursive=False)
            if len(cells) == 1 and "VRAM" in clean_text(cells[0].get_text(" ", strip=True)):
                category = clean_text(cells[0].get_text(" ", strip=True))
            continue

        cells = row.find_all("td", recursive=False)
        if len(cells) < 5:
            raise ValueError(f"Unexpected pricing row with {len(cells)} cells")

        name_node = cells[0].select_one(".gpu-name")
        name = clean_text(name_node.get_text(" ", strip=True) if name_node else cells[0].get_text(" ", strip=True))
        badges = [clean_text(node.get_text(" ", strip=True)) for node in cells[0].select(".badge")]
        config_text = clean_text(cells[1].get_text(" ", strip=True))
        vram_text = clean_text(cells[2].get_text(" ", strip=True))
        per_card_text = clean_text(cells[3].get_text(" ", strip=True))
        total_text = clean_text(cells[4].get_text(" ", strip=True))
        link = row.select_one("a[href]")

        if index + 1 >= len(rows) or "spec-strip" not in (rows[index + 1].get("class") or []):
            raise ValueError(f"Missing specification row after {name}")

        specs = parse_specs(clean_text(rows[index + 1].get_text(" ", strip=True)))
        gpu_min, gpu_max, nvlink = parse_gpu_count(config_text)
        vram_gb, memory_type, ecc = parse_vram(vram_text)
        per_card_eur, per_card_from = parse_eur(per_card_text)
        total_eur, total_from = parse_eur(total_text)
        capabilities = gpu_capabilities(name, vram_gb, memory_type, nvlink)
        capabilities["ecc_memory"] = ecc

        offers.append(
            {
                "id": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
                "gpu": name,
                "badges": badges,
                "category": category,
                "gpu_count_min": gpu_min,
                "gpu_count_max": gpu_max,
                "interconnect": "NVLink" if nvlink else "PCIe / unspecified",
                "vram_per_gpu_gb": vram_gb,
                "total_vram_min_gb": vram_gb * gpu_min,
                "total_vram_max_gb": vram_gb * gpu_max,
                "memory_type": memory_type,
                "monthly_per_gpu_eur": per_card_eur,
                "monthly_per_gpu_is_from": per_card_from,
                "monthly_total_eur": total_eur,
                "monthly_total_is_from": total_from,
                "cpu": specs["cpu"],
                "ram": specs["ram"],
                "storage": specs["storage"],
                "network": specs["network"],
                "detail_url": urljoin(SOURCE_URL, link["href"]) if link else SOURCE_URL,
                "capabilities": capabilities,
            }
        )

    if len(offers) < 8:
        raise ValueError(f"Only parsed {len(offers)} offers; refusing to publish incomplete data")

    return {
        "schema_version": 1,
        "source": SOURCE_URL,
        "source_label": "LeaderGPU public GPU Server Pricing table",
        "fetched_at": fetched_at,
        "currency": "EUR",
        "billing_period": "month",
        "prices_exclude_vat": True,
        "offer_count": len(offers),
        "offers": offers,
    }


def fetch_html() -> tuple[str, str]:
    request = Request(SOURCE_URL, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urlopen(request, timeout=45) as response:
        encoding = response.headers.get_content_charset() or "utf-8"
        html = response.read().decode(encoding, errors="replace")
    return html, datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_outputs(catalog: dict[str, object], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "leadergpu_offers.json"
    csv_path = output_dir / "leadergpu_offers.csv"
    json_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    fields = [
        "gpu", "category", "gpu_count_min", "gpu_count_max", "interconnect",
        "vram_per_gpu_gb", "total_vram_min_gb", "total_vram_max_gb", "memory_type",
        "monthly_per_gpu_eur", "monthly_total_eur", "cpu", "ram", "storage",
        "network", "detail_url",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for offer in catalog["offers"]:
            writer.writerow({field: offer[field] for field in fields})

    print(f"Wrote {catalog['offer_count']} offers to {json_path} and {csv_path}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--html-file", type=Path, help="Parse a saved HTML fixture instead of downloading")
    args = parser.parse_args()

    if args.html_file:
        html = args.html_file.read_text(encoding="utf-8")
        fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    else:
        html, fetched_at = fetch_html()

    try:
        catalog = scrape_catalog(html, fetched_at)
        write_outputs(catalog, args.output_dir)
    except Exception as exc:
        print(f"Scrape failed: {exc}", file=sys.stderr)
        raise


if __name__ == "__main__":
    main()

