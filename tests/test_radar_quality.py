import importlib.util
from pathlib import Path

def test_quality_filter():
    p=Path(__file__).resolve().parents[1]/"collection_management/radar_quality.py"
    spec=importlib.util.spec_from_file_location("radar_quality",p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    assert m.suspect("https://en.wikipedia.org/wiki/Athens","kinnisvara")
    assert not m.suspect("https://www.romolini.com/en/former_monastery_123","kloostrid")
    assert not m.suspect("https://en.wikipedia.org/wiki/Athens","dokumendid")
    assert "Kõikide radarite kvaliteet" in "\n".join(m.render(p.parents[1]))
