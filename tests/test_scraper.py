import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "kaggle" / "scrape_leadergpu.py"
SPEC = importlib.util.spec_from_file_location("scraper", SCRIPT)
scraper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scraper)


class ScraperHelpersTest(unittest.TestCase):
    def test_parse_eur(self):
        self.assertEqual(scraper.parse_eur("from €1,995"), (1995, True))
        self.assertEqual(scraper.parse_eur("€299"), (299, False))

    def test_parse_gpu_count(self):
        self.assertEqual(scraper.parse_gpu_count("1–8x"), (1, 8, False))
        self.assertEqual(scraper.parse_gpu_count("8x NVLink"), (8, 8, True))

    def test_parse_vram(self):
        self.assertEqual(scraper.parse_vram("48 GB GDDR6 ECC"), (48, "GDDR6 ECC", True))

    def test_parse_specs(self):
        specs = scraper.parse_specs(
            "CPU (8x config) 2x Intel Xeon RAM 384 GB Storage 2000 GB NVME Network 10 Gbps + 10 TB traffic"
        )
        self.assertEqual(specs["cpu"], "2x Intel Xeon")
        self.assertEqual(specs["ram"], "384 GB")


if __name__ == "__main__":
    unittest.main()

