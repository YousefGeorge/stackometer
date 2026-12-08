import json

import pytest

from stackometer.skills import (
    CANONICAL,
    CATEGORIES,
    PROMPT_TEMPLATE,
    RESPONSE_FORMAT,
    build_prompt,
    extract_skills,
    normalize,
    parse_response,
)


def test_prompt_contains_title_and_truncated_description():
    p = build_prompt("Python Dev", "x" * 50, max_chars=10)
    assert "Title: Python Dev" in p
    assert p.endswith("x" * 10)
    assert "x" * 11 not in p


def test_prompt_handles_missing_fields():
    p = build_prompt(None, None)
    assert "Title: \n" in p
    assert "{" not in p


def test_template_has_exactly_one_of_each_placeholder():
    # silver.prompt_column splits on these
    assert PROMPT_TEMPLATE.count("{title}") == 1
    assert PROMPT_TEMPLATE.count("{description}") == 1


def test_response_format_is_valid_json_schema_with_all_categories():
    rf = json.loads(RESPONSE_FORMAT)
    item = rf["json_schema"]["schema"]["properties"]["skills"]["items"]
    assert item["properties"]["category"]["enum"] == list(CATEGORIES)
    assert "'" not in RESPONSE_FORMAT  # embedded in a SQL string literal


@pytest.mark.parametrize("text", [
    '{"skills": [{"name": "Python", "category": "programming_language", "required": true}]}',
    '```json\n{"skills": [{"name": "Python", "category": "programming_language", "required": true}]}\n```',
    '[{"name": "Python", "category": "programming_language", "required": true}]',
])
def test_parse_response_accepts_common_shapes(text):
    assert parse_response(text) == [{"name": "Python", "category": "programming_language", "required": True}]


@pytest.mark.parametrize("text", [None, "", "not json", '{"skills": "Python"}', "42"])
def test_parse_response_returns_empty_for_garbage(text):
    assert parse_response(text) == []


def test_parse_response_skips_bad_items_and_defaults_fields():
    text = json.dumps({"skills": [
        "Docker",
        {"name": "  "},
        {"category": "database"},
        {"name": "Go", "category": 5, "required": "yes"},
        17,
    ]})
    assert parse_response(text) == [
        {"name": "Docker", "category": None, "required": True},
        {"name": "Go", "category": None, "required": True},
    ]


@pytest.mark.parametrize("raw, expected", [
    ("k8s", ("Kubernetes", "devops")),
    ("KUBERNETES", ("Kubernetes", "devops")),
    ("Java 17", ("Java", "programming_language")),
    ("Python 3.12", ("Python", "programming_language")),
    ("Windows 11", ("Windows", "systems_infrastructure")),
    ("Windows Server 2022", ("Windows Server", "systems_infrastructure")),
    (".NET Core", (".NET", "framework")),
    ("NET Framework", (".NET", "framework")),
    ("MS SQL", ("Microsoft SQL Server", "database")),
    ("SPS", ("PLC", "embedded_automation")),
    ("Siemens SIMATIC Step7", ("Siemens STEP 7", "embedded_automation")),
    ("  Azure.  ", ("Microsoft Azure", "cloud")),
    ("Office 365", ("Microsoft 365", "tool")),
    ("M365", ("Microsoft 365", "tool")),
    ("SharePoint Online", ("SharePoint", "tool")),
    ("Vue.js", ("Vue.js", "framework")),
    ("CI/CD pipelines", ("CI/CD", "devops")),
    ("Infrastructure as Code", ("Infrastructure as Code", "devops")),
    ("Siemens SINAMICS S120", ("Siemens SINAMICS", "embedded_automation")),
    ("SINAMICS G120", ("Siemens SINAMICS", "embedded_automation")),
])
def test_normalize_known_skills(raw, expected):
    assert normalize(raw, "other") == expected


def test_normalize_keeps_unknown_skills_with_model_category():
    assert normalize("Palantir Foundry", "data_ai") == ("Palantir Foundry", "data_ai")
    assert normalize("Palantir Foundry", "made_up") == ("Palantir Foundry", "other")
    # a version is only stripped when the rest is a known skill
    assert normalize("Beckhoff TwinCAT 3", "embedded_automation") == ("Beckhoff TwinCAT 3", "embedded_automation")


@pytest.mark.parametrize("raw", [None, "", " - ", "Deutsch", "Teamfähigkeit", "IT-Kenntnisse"])
def test_normalize_drops_non_skills(raw):
    assert normalize(raw, "other") is None


def test_alias_table_is_consistent():
    seen = {}
    for canonical, (category, aliases) in CANONICAL.items():
        assert category in CATEGORIES, canonical
        for a in [canonical, *aliases]:
            assert seen.setdefault(a.lower(), canonical) == canonical, f"{a!r} maps to two skills"


def test_extract_skills_dedupes_after_normalization():
    text = json.dumps({"skills": [
        {"name": "k8s", "category": "devops", "required": False},
        {"name": "Kubernetes", "category": "devops", "required": True},
        {"name": "Englisch", "category": "other", "required": True},
        {"name": "dbt", "category": "tool", "required": False},
    ]})
    assert extract_skills(text) == [
        {"skill": "Kubernetes", "category": "devops", "required": True, "raw_name": "k8s"},
        {"skill": "dbt", "category": "data_ai", "required": False, "raw_name": "dbt"},
    ]


def test_old_os_category_maps_to_systems_infrastructure():
    assert normalize("FreeBSD", "os") == ("FreeBSD", "systems_infrastructure")


@pytest.mark.parametrize("raw, expected", [
    ("Azure AD", ("Microsoft Entra ID", "cloud")),
    ("Entra ID", ("Microsoft Entra ID", "cloud")),
    ("MS Teams", ("Microsoft Teams", "tool")),
    ("Amazon Web Services (AWS)", ("AWS", "cloud")),
    ("Switch", ("Switches", "networking")),
    ("Webservices", ("Web Services", "other")),
    ("BSI-Grundschutz", ("BSI IT-Grundschutz", "security")),
    ("ISO/IEC 27001", ("ISO 27001", "security")),
    ("SAP Extended Warehouse Management", ("SAP EWM", "enterprise_software")),
    ("IPSec", ("IPsec", "networking")),
    ("Checkpoint", ("Check Point", "security")),
    ("F‑Secure", ("F-Secure", "security")),  # non-breaking hyphen
    ("VMware ESXi", ("VMware", "systems_infrastructure")),
])
def test_merged_aliases(raw, expected):
    assert normalize(raw, "other") == expected


@pytest.mark.parametrize("raw", ["Microsoft", "Learning", "Log Loss", "Brier Score"])
def test_generic_terms_are_dropped(raw):
    assert normalize(raw, "other") is None


def test_multi_word_case_is_unified():
    assert normalize("Data modeling", "other") == normalize("Data Modeling", "other")
    assert normalize("Network management", "networking") == ("Network Management", "networking")
    assert normalize("Business Continuity Management (BCM)", "methodology")[0] == \
        "Business Continuity Management (BCM)"
    assert normalize("dbt", "data_ai") == ("dbt", "data_ai")


def test_extra_aliases_belong_to_known_skills_and_dont_clash():
    from stackometer.skills import EXTRA_ALIASES
    assert set(EXTRA_ALIASES) <= set(CANONICAL)
    owner = {}
    for canonical, (_, aliases) in CANONICAL.items():
        for a in [canonical, *aliases, *EXTRA_ALIASES.get(canonical, [])]:
            assert owner.setdefault(a.lower(), canonical) == canonical, f"{a!r} maps to two skills"


@pytest.mark.parametrize("raw, expected", [
    ("S/4", "SAP S/4HANA"), ("S/4 HANA", "SAP S/4HANA"), ("SAP ECC", "SAP"),
    ("T-SQL", "SQL"), ("C/C++", "C++"), ("Windows 10/11", "Windows"), ("Linux Server", "Linux"),
    ("Azure Databricks", "Databricks"), ("PLC programming", "PLC"),
])
def test_proactive_aliases(raw, expected):
    assert normalize(raw, "other")[0] == expected
