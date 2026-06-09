#!/usr/bin/env python3
"""Build a normalized GPU price catalog from official provider sources."""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen


SOURCES = {
    "Modal": "https://modal.com/pricing",
    "Lambda": "https://lambda.ai/pricing",
    "Runpod": "https://www.runpod.io/pricing",
    "Vast.ai": "https://console.vast.ai/api/v0/bundles/",
    "LeaderGPU": "https://www.leadergpu.com/",
}
DEFAULT_OUTPUT = (
    Path("/kaggle/working")
    if Path("/kaggle/working").exists()
    else Path(__file__).resolve().parents[1] / "frontend" / "data"
)
USER_AGENT = "LaunchSpec/1.0 (+https://github.com/tinycrops/launchspec)"
HOURS_PER_MONTH = 730
GPU_SPECS = {
    "B200": (180, "Blackwell"),
    "H200": (141, "Hopper"),
    "H100": (80, "Hopper"),
    "H100 NVL": (94, "Hopper"),
    "GH200": (96, "Hopper"),
    "RTX PRO 6000": (96, "Blackwell"),
    "RTX 6000 ADA": (48, "Ada"),
    "A100 80GB": (80, "Ampere"),
    "A100 40GB": (40, "Ampere"),
    "A100": (80, "Ampere"),
    "L40S": (48, "Ada"),
    "L40": (48, "Ada"),
    "A40": (48, "Ampere"),
    "A6000": (48, "Ampere"),
    "RTX A6000": (48, "Ampere"),
    "A10": (24, "Ampere"),
    "L4": (24, "Ada"),
    "T4": (16, "Turing"),
    "RTX 5090": (32, "Blackwell"),
    "RTX 4090": (24, "Ada"),
    "RTX 3090": (24, "Ampere"),
    "RTX A5000": (24, "Ampere"),
    "V100": (16, "Volta"),
    "RTX 6000": (24, "Turing"),
}


def fetch(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"})
    with urlopen(request, timeout=60) as response:
        return response.read()


def clean(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def canonical_gpu(name: str, vram: int | None = None) -> str:
    upper = clean(name).upper().replace("NVIDIA ", "").replace("NVIDIA® ", "")
    upper = upper.replace("HGX ", "").replace("TESLA ", "")
    if "RTX PRO 6000" in upper:
        return "RTX PRO 6000"
    if "H100 NVL" in upper:
        return "H100 NVL"
    if "RTX 6000 ADA" in upper or "6000ADA" in upper:
        return "RTX 6000 Ada"
    if "A100" in upper:
        size = vram or (40 if "40" in upper else 80)
        return f"A100 {size}GB"
    for key in ("B200", "H200", "GH200", "H100", "L40S", "L40", "A40", "RTX A6000", "A6000",
                "A10", "L4", "T4", "RTX 5090", "RTX 4090", "RTX 3090", "RTX A5000", "V100"):
        if key in upper:
            return key
    return clean(name).replace("Nvidia ", "").replace("NVIDIA ", "")


def gpu_spec(name: str, observed_vram: int | None = None) -> tuple[int, str]:
    canonical = canonical_gpu(name, observed_vram).upper()
    if canonical in GPU_SPECS:
        return GPU_SPECS[canonical]
    if observed_vram:
        return observed_vram, "Unknown"
    raise ValueError(f"No VRAM specification for {name!r}")


def make_offer(
    provider: str,
    gpu: str,
    hourly_usd: float,
    service_model: str,
    source_url: str,
    launch_url: str,
    *,
    vram_gb: int | None = None,
    gpu_count: int = 1,
    host_ram_gb: int | None = None,
    vcpus: int | None = None,
    price_scope: str = "complete_instance",
    billing_granularity: str = "hour",
    availability: str = "published",
    notes: str = "",
    native_price: str | None = None,
    market_low_usd: float | None = None,
    sample_size: int | None = None,
) -> dict[str, object]:
    vram, architecture = gpu_spec(gpu, vram_gb)
    gpu_name = canonical_gpu(gpu, vram)
    return {
        "id": re.sub(r"[^a-z0-9]+", "-", f"{provider}-{service_model}-{gpu_name}-{gpu_count}".lower()).strip("-"),
        "provider": provider,
        "service_model": service_model,
        "gpu": gpu_name,
        "gpu_count": gpu_count,
        "vram_per_gpu_gb": vram,
        "total_vram_gb": vram * gpu_count,
        "architecture": architecture,
        "hourly_usd": round(hourly_usd, 4),
        "monthly_730h_usd": round(hourly_usd * HOURS_PER_MONTH, 2),
        "market_low_usd": round(market_low_usd, 4) if market_low_usd is not None else None,
        "native_price": native_price or f"${hourly_usd:.4f}/hr",
        "price_scope": price_scope,
        "billing_granularity": billing_granularity,
        "host_ram_gb": host_ram_gb,
        "vcpus": vcpus,
        "availability": availability,
        "sample_size": sample_size,
        "notes": notes,
        "source_url": source_url,
        "launch_url": launch_url,
    }


def parse_modal(html: bytes) -> list[dict[str, object]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    offers = []
    for row in soup.select(".line-item"):
        text = clean(row.get_text(" ", strip=True))
        if not text.lower().startswith("nvidia ") or "/ sec" not in text:
            continue
        match = re.match(r"Nvidia (.+?) \$([0-9.]+) / sec", text, re.IGNORECASE)
        if not match:
            continue
        raw_name, per_second = match.groups()
        vram = 80 if "80 GB" in raw_name else 40 if "40 GB" in raw_name else None
        offers.append(make_offer(
            "Modal", raw_name, float(per_second) * 3600, "serverless",
            SOURCES["Modal"], "https://modal.com/signup",
            vram_gb=vram, price_scope="gpu_only", billing_granularity="second",
            notes="GPU rate only; CPU and memory are billed separately. Scales to zero.",
        ))
    if len(offers) < 8:
        raise ValueError(f"Modal parser found only {len(offers)} GPU rates")
    return offers


def parse_runpod(html: bytes) -> list[dict[str, object]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    offers = []
    for row in soup.select(".gpu_table-row"):
        name_node = row.select_one(".gpu_name")
        price_node = row.select_one(".gpu_table-price[data-secure]")
        if not name_node or not price_node:
            continue
        tags = [clean(tag.get_text(" ", strip=True)) for tag in row.select(".gpu_table-tag")]
        vram = next((int(m.group(1)) for tag in tags if (m := re.search(r"(\d+)\s*GB VRAM", tag))), None)
        ram = next((int(m.group(1)) for tag in tags if (m := re.search(r"(\d+)\s*GB RAM", tag))), None)
        vcpus = next((int(m.group(1)) for tag in tags if (m := re.search(r"(\d+)\s*vCPUs", tag))), None)
        link = row.select_one("a[href]")
        offers.append(make_offer(
            "Runpod", clean(name_node.get_text(" ", strip=True)), float(price_node["data-secure"]),
            "secure cloud pod", SOURCES["Runpod"], link["href"] if link else "https://console.runpod.io/",
            vram_gb=vram, host_ram_gb=ram, vcpus=vcpus, billing_granularity="second",
            notes=f"Secure Cloud published rate. Community Cloud listed from ${price_node.get('data-community')}/hr.",
        ))
    if len(offers) < 12:
        raise ValueError(f"Runpod parser found only {len(offers)} pod rates")
    return offers


def parse_lambda(html: bytes) -> list[dict[str, object]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find(string=lambda text: text and clean(text) == "Instances pricing")
    section = heading.parent.parent if heading else soup
    tables = section.find_all("table")
    if not tables:
        tables = soup.find_all("table")
    offers = []
    # The final table is Lambda's 1x instance table.
    table = tables[-1]
    for row in table.select("tbody tr"):
        cells = [clean(cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"])]
        if len(cells) < 6 or not cells[-1].startswith("$"):
            continue
        name, vram_text, vcpus_text, ram_text, _storage, price_text = cells[:6]
        vram_match = re.search(r"(\d+)\s*GB", vram_text)
        ram_match = re.search(r"(\d+)\s*GiB", ram_text)
        offers.append(make_offer(
            "Lambda", name, float(price_text.lstrip("$")), "on-demand instance",
            SOURCES["Lambda"], "https://cloud.lambda.ai/instances",
            vram_gb=int(vram_match.group(1)) if vram_match else None,
            host_ram_gb=int(ram_match.group(1)) if ram_match else None,
            vcpus=int(vcpus_text), notes="1x on-demand instance rate; applicable sales tax may apply.",
        ))
    if len(offers) < 6:
        raise ValueError(f"Lambda parser found only {len(offers)} 1x instance rates")
    return offers


def parse_vast(payload: bytes) -> list[dict[str, object]]:
    data = json.loads(payload)
    groups: dict[str, list[dict[str, object]]] = {}
    for offer in data.get("offers", []):
        count = int(offer.get("num_gpus") or 0)
        if count != 1:
            continue
        vram = round(float(offer.get("gpu_ram") or 0) / 1024)
        key = canonical_gpu(str(offer["gpu_name"]), vram)
        groups.setdefault(key, []).append(offer)

    results = []
    for gpu, offers in groups.items():
        prices = sorted(float(offer["dph_total"]) for offer in offers)
        median = statistics.median(prices)
        representative = min(offers, key=lambda offer: abs(float(offer["dph_total"]) - median))
        vram = round(statistics.median(float(offer.get("gpu_ram") or 0) / 1024 for offer in offers))
        results.append(make_offer(
            "Vast.ai", gpu, median, "verified marketplace",
            "https://docs.vast.ai/api-reference/search/search-offers", "https://cloud.vast.ai/create/",
            vram_gb=vram, host_ram_gb=round(float(representative.get("cpu_ram") or 0) / 1024),
            vcpus=int(representative.get("cpu_cores") or 0), billing_granularity="second",
            availability="live marketplace", market_low_usd=min(prices), sample_size=len(prices),
            notes="Median of live, verified, rentable 1-GPU on-demand offers. Host specs and transfer costs vary.",
        ))
    if len(results) < 12:
        raise ValueError(f"Vast API yielded only {len(results)} GPU groups")
    return results


def parse_leadergpu(html: bytes, eur_usd: float) -> list[dict[str, object]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    offers = []
    for row in soup.select("table.pricing-table tr.gpu-row"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 5:
            continue
        name_node = cells[0].select_one(".gpu-name")
        name = clean(name_node.get_text(" ", strip=True) if name_node else cells[0].get_text(" ", strip=True))
        config = clean(cells[1].get_text(" ", strip=True))
        vram_text = clean(cells[2].get_text(" ", strip=True))
        price_text = clean(cells[4].get_text(" ", strip=True))
        counts = [int(value) for value in re.findall(r"\d+", config)]
        count = counts[0]
        vram = int(re.search(r"(\d+)\s*GB", vram_text).group(1))
        monthly_eur = int(re.search(r"€\s*([\d,]+)", price_text).group(1).replace(",", ""))
        hourly_usd = monthly_eur * eur_usd / HOURS_PER_MONTH
        link = row.select_one("a[href]")
        offers.append(make_offer(
            "LeaderGPU", name, hourly_usd, "monthly bare metal",
            SOURCES["LeaderGPU"], urljoin(SOURCES["LeaderGPU"], link["href"]) if link else SOURCES["LeaderGPU"],
            vram_gb=vram, gpu_count=count, billing_granularity="month",
            availability="published monthly configuration", native_price=f"€{monthly_eur:,}/month",
            notes="Effective hourly rate assumes all 730 hours are used. Whole bare-metal server; VAT excluded.",
        ))
    if len(offers) < 10:
        raise ValueError(f"LeaderGPU parser found only {len(offers)} rates")
    return offers


def post_json(url: str, payload: dict[str, object]) -> bytes:
    request = Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=90) as response:
        return response.read()


def fetch_eur_usd() -> tuple[float, str]:
    data = json.loads(fetch("https://api.frankfurter.app/latest?from=EUR&to=USD"))
    return float(data["rates"]["USD"]), data["date"]


def build_catalog() -> dict[str, object]:
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    eur_usd, fx_date = fetch_eur_usd()
    offers = []
    offers.extend(parse_modal(fetch(SOURCES["Modal"])))
    offers.extend(parse_lambda(fetch(SOURCES["Lambda"])))
    offers.extend(parse_runpod(fetch(SOURCES["Runpod"])))
    vast_payload = post_json(SOURCES["Vast.ai"], {
        "limit": 2000,
        "type": "on-demand",
        "verified": {"eq": True},
        "rentable": {"eq": True},
        "rented": {"eq": False},
    })
    offers.extend(parse_vast(vast_payload))
    offers.extend(parse_leadergpu(fetch(SOURCES["LeaderGPU"]), eur_usd))
    offers.sort(key=lambda offer: (offer["gpu"], offer["hourly_usd"], offer["provider"]))
    return {
        "schema_version": 2,
        "fetched_at": fetched_at,
        "hours_per_month": HOURS_PER_MONTH,
        "eur_usd": eur_usd,
        "fx_date": fx_date,
        "provider_count": len({offer["provider"] for offer in offers}),
        "offer_count": len(offers),
        "sources": SOURCES,
        "offers": offers,
    }


def write_outputs(catalog: dict[str, object], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "compute_offers.json"
    csv_path = output_dir / "compute_offers.csv"
    json_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    fields = [
        "provider", "service_model", "gpu", "gpu_count", "vram_per_gpu_gb", "total_vram_gb",
        "hourly_usd", "monthly_730h_usd", "market_low_usd", "native_price", "price_scope",
        "billing_granularity", "host_ram_gb", "vcpus", "availability", "sample_size", "notes",
        "source_url", "launch_url",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for offer in catalog["offers"]:
            writer.writerow({field: offer.get(field) for field in fields})
    print(f"Wrote {catalog['offer_count']} offers from {catalog['provider_count']} providers", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    write_outputs(build_catalog(), args.output_dir)


if __name__ == "__main__":
    main()
