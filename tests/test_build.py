import sys, unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build

def rss(items):
    body = "".join(f"<item><title>{t}</title><link>{l}</link><description>{d}</description>"
                   f"<pubDate>Thu, 24 Dec 2026 05:00:00 +0000</pubDate></item>" for t, l, d in items)
    return f"<rss><channel>{body}</channel></rss>".encode()

class T(unittest.TestCase):
    def test_cluster_and_choice(self):
        now = datetime(2026, 12, 24, 6, 0, tzinfo=timezone.utc)
        a = build.parse_feed(rss([("El Gobierno aprueba el decreto de vivienda con 2.000 millones", "http://a/1",
                                   "El Consejo de Ministros aprobó el decreto de vivienda con 2.000 millones para alquiler asequible " * 3),
                                  ("Partido de liga esta noche", "http://a/2", "Previa del partido")]),
                            {"name": "A", "weight": 1})
        b = build.parse_feed(rss([("¡BRUTAL! El Gobierno aprueba el decreto de vivienda!", "http://b/1", "Mira lo que pasa")]),
                             {"name": "B", "weight": 1})
        stories = build.build_section(a + b, now, 10)
        top = stories[0]
        self.assertEqual(top["source"], "A")
        self.assertEqual(top["covered_by"], 2)
        self.assertEqual(top["others"][0]["source"], "B")
        self.assertIn("sensacionalista", top["why"])
        self.assertEqual(len(stories), 2)

if __name__ == "__main__":
    unittest.main()
