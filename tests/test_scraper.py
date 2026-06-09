import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "kaggle" / "scrape_compute_prices.py"
SPEC = importlib.util.spec_from_file_location("scraper", SCRIPT)
scraper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scraper)


class NormalizationTest(unittest.TestCase):
    def test_canonical_gpu(self):
        self.assertEqual(scraper.canonical_gpu("Nvidia A100, 80 GB"), "A100 80GB")
        self.assertEqual(scraper.canonical_gpu("NVIDIA RTX 6000 Ada"), "RTX 6000 Ada")
        self.assertEqual(scraper.canonical_gpu("A100 SXM4", 80), "A100 80GB")

    def test_offer_monthly_equivalent(self):
        offer = scraper.make_offer(
            "Example", "H100", 2.5, "test", "https://example.com", "https://example.com"
        )
        self.assertEqual(offer["monthly_730h_usd"], 1825.0)
        self.assertEqual(offer["vram_per_gpu_gb"], 80)

    def test_modal_fixture(self):
        html = b"""
        <div class="line-item"><p>Nvidia H100</p><p>$0.001097 <span>/ sec</span></p></div>
        <div class="line-item"><p>Nvidia H200</p><p>$0.001261 <span>/ sec</span></p></div>
        <div class="line-item"><p>Nvidia B200</p><p>$0.001736 <span>/ sec</span></p></div>
        <div class="line-item"><p>Nvidia L40S</p><p>$0.000542 <span>/ sec</span></p></div>
        <div class="line-item"><p>Nvidia A10</p><p>$0.000306 <span>/ sec</span></p></div>
        <div class="line-item"><p>Nvidia L4</p><p>$0.000222 <span>/ sec</span></p></div>
        <div class="line-item"><p>Nvidia T4</p><p>$0.000164 <span>/ sec</span></p></div>
        <div class="line-item"><p>Nvidia A100, 80 GB</p><p>$0.000694 <span>/ sec</span></p></div>
        """
        offers = scraper.parse_modal(html)
        h100 = next(offer for offer in offers if offer["gpu"] == "H100")
        self.assertAlmostEqual(h100["hourly_usd"], 3.9492)
        self.assertEqual(h100["price_scope"], "gpu_only")


if __name__ == "__main__":
    unittest.main()

