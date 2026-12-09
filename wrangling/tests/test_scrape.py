"""Tests for src/scrape.py. No test touches the internet."""
import copy
from pathlib import Path

import pandas as pd
import pytest
import yaml

from src import scrape

FIXTURE = Path(__file__).parent / "fixtures" / "governorates_sample.html"
CFG = yaml.safe_load(open("config.yaml", encoding="utf-8"))


def test_parse_strips_footnotes_commas_and_arabic_but_keeps_printed_name():
    g = scrape.parse_governorates(FIXTURE.read_text(encoding="utf-8"))
    assert g["governorate"].tolist() == ["Cairo", "Alexandria", "El-Minya Governorate", "Kafr El-Sheikh", "New Valley"]
    assert g["population"].tolist()[:4] == [9539673, 5200000, 5498095, 3362185]
    assert pd.isna(g["population"].iloc[4])                        # "—" stays missing, not 0
    assert g["governorate_norm"].tolist() == ["cairo", "alexandria", "minya", "kafr sheikh", "new valley"]
    assert str(g["population"].dtype) == "Int64"


def test_total_row_and_unrelated_tables_are_ignored():
    g = scrape.parse_governorates(FIXTURE.read_text(encoding="utf-8"))
    assert "Total" not in g["governorate"].tolist()


def test_no_table_raises_a_clear_error():
    with pytest.raises(ValueError, match="no table"):
        scrape.parse_governorates("<html><table><tr><th>A</th></tr></table></html>")


def test_to_int():
    assert scrape.to_int("9,539,673") == 9539673 and scrape.to_int("1 234") == 1234
    assert pd.isna(scrape.to_int("—")) and scrape.to_int("5,000 (2017 census)") == 5000


ROBOTS_OK = "User-agent: *\nDisallow: /w/\n"
ROBOTS_BLOCK = "User-agent: *\nDisallow: /wiki/\n"


def test_robots_txt_is_respected():
    url = "https://en.wikipedia.org/wiki/Subdivisions_of_Egypt"
    assert scrape.allowed_by_robots(url, "x", ROBOTS_OK)[0] is True
    assert scrape.allowed_by_robots(url, "x", ROBOTS_BLOCK)[0] is False



def test_user_agent_needs_a_real_contact_email():
    cfg = copy.deepcopy(CFG)

    # Test the placeholder independently of the real config.yaml.
    cfg["scrape"]["contact_email"] = "CHANGE-ME@example.com"

    with pytest.raises(ValueError, match="contact email"):
        scrape.build_user_agent(cfg)

    # A real contact email should be accepted.
    cfg["scrape"]["contact_email"] = "team@uni.edu"

    assert "team@uni.edu" in scrape.build_user_agent(cfg)



def test_cache_is_read_and_the_live_site_is_never_called(tmp_path, monkeypatch):
    cfg = copy.deepcopy(CFG)
    (tmp_path / f"{cfg['scrape']['cache_prefix']}_20261208.html").write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(scrape.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    html, source = scrape.get_page_html(cfg, tmp_path, tmp_path / "MANIFEST.csv")
    assert source == "cache" and "Governorate" in html


def test_live_download_refuses_when_robots_disallows(tmp_path, monkeypatch):
    cfg = copy.deepcopy(CFG); cfg["scrape"]["contact_email"] = "team@uni.edu"
    class R:  # minimal response stand-in
        text, content, url = ROBOTS_BLOCK, b"", "x"
        def raise_for_status(self): pass
    monkeypatch.setattr(scrape.requests, "get", lambda *a, **k: R())
    with pytest.raises(PermissionError):
        scrape.get_page_html(cfg, tmp_path, tmp_path / "MANIFEST.csv")
    assert not list(tmp_path.glob("*.html"))                          # nothing was saved


def test_live_download_saves_untouched_bytes_registers_manifest_then_caches(tmp_path, monkeypatch):
    cfg = copy.deepcopy(CFG); cfg["scrape"]["contact_email"] = "team@uni.edu"; cfg["scrape"]["min_pause_s"] = 0
    page = FIXTURE.read_bytes(); calls = []
    class R:
        def __init__(self, url, body): self.url, self.content, self.text = url, body, body.decode("utf-8")
        def raise_for_status(self): pass
    def fake_get(url, **k):
        calls.append(url); return R(url, ROBOTS_OK.encode() if url.endswith("robots.txt") else page)
    monkeypatch.setattr(scrape.requests, "get", fake_get)
    monkeypatch.setattr(scrape.time, "sleep", lambda s: calls.append(("sleep", s)))
    man = tmp_path / "MANIFEST.csv"
    html, source = scrape.get_page_html(cfg, tmp_path, man)
    saved = next(tmp_path.glob("*.html"))
    assert source == "live" and saved.read_bytes() == page           # byte for byte
    m = pd.read_csv(man, dtype=str)
    assert m["sha256"].iloc[0] == scrape.sha256(saved) and m["rows"].iloc[0] == "5"
    assert ("sleep", 1.0) in calls                                    # at least 1 s between requests
    n = len(calls); scrape.get_page_html(cfg, tmp_path, man)         # second run: cache only
    assert len(calls) == n
