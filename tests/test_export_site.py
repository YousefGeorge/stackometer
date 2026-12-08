from datetime import date, datetime, timezone

from stackometer import export_site


def test_queries_reject_bad_catalog():
    import pytest
    with pytest.raises(ValueError):
        export_site.queries("x; DROP TABLE y")
    assert "stackometer.gold.skill_demand" in export_site.queries("stackometer")["skills"]


def test_convert_types():
    assert export_site._convert("3", "LONG") == 3
    assert export_site._convert("1.5", "DECIMAL") == 1.5
    assert export_site._convert("true", "BOOLEAN") is True
    assert export_site._convert('["a","b"]', "ARRAY") == ["a", "b"]
    assert export_site._convert(None, "INT") is None


def test_shape_sample():
    files = export_site.shape(export_site.sample_rows(date(2026, 12, 6)),
                              datetime(2026, 12, 6, tzinfo=timezone.utc))
    meta, skills, weekly = files["meta.json"], files["skills.json"], files["weekly.json"]
    assert meta["as_of"] == "2026-12-06" and meta["window_days"] == 30
    assert meta["skills_count"] == len(skills) and skills[0]["rank"] == 1
    assert len(weekly["weeks"]) == 12 == len(weekly["totals"])
    assert all(len(v) == 12 for v in weekly["skills"].values())
    top = skills[0]["skill"]
    assert files["details.json"][top]["pairs"] and files["details.json"][top]["examples"]



def test_shape_regions():
    rows = export_site.sample_rows(date(2026, 12, 6))
    regions = export_site.shape(rows, datetime(2026, 12, 6, tzinfo=timezone.utc))["regions.json"]
    assert len(regions["totals"]) == 16 and regions["unknown"] > 0
    postings, required = regions["skills"][rows["skills"][0]["skill"]]["Bayern"]
    assert 0 <= required <= postings


def test_shape_without_regions():
    rows = export_site.sample_rows(date(2026, 12, 6))
    rows["regions"] = []
    regions = export_site.shape(rows, datetime(2026, 12, 6, tzinfo=timezone.utc))["regions.json"]
    assert regions == {"totals": {}, "unknown": 0, "skills": {}}


def test_static_index():
    files = export_site.shape(export_site.sample_rows(date(2026, 12, 6)),
                              datetime(2026, 12, 6, 6, 0, tzinfo=timezone.utc))
    files["skills.json"][0]["skill"] = "C<script>"
    parts = export_site.static_parts(files["meta.json"], files["skills.json"])
    assert parts["static"].count("<li>") == export_site.STATIC_TOP
    assert "C&lt;script&gt;" in parts["static"] and "<script>" not in parts["static"]
    assert "6 December 2026" in parts["static"] and "og:description" in parts["meta"]

    page = ("<head>\n  <!-- meta: x -->\n  old\n  <!-- /meta -->\n</head><body><noscript>"
            "<!-- static -->old<!-- /static --></noscript></body>")
    once = export_site.fill_index(page, parts)
    assert "old" not in once and once.count("<!-- /static -->") == 1
    assert export_site.fill_index(once, parts) == once

    import pytest
    with pytest.raises(ValueError):
        export_site.fill_index("<html></html>", parts)
