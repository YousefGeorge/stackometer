"""Skill extraction helpers that don't need Spark: prompt, response parsing, normalization.

The LLM returns skills as free text ("k8s", "Python 3.12", "MS SQL"). ``normalize`` maps them to
one canonical name and a category, so the counts in later layers add up. Unknown skills are
kept with the model's name and category, so new technologies still show up; add an alias
here when one of them turns out to be a spelling variant of a known skill.
"""

from __future__ import annotations

import json
import re
import unicodedata

CATEGORIES = (
    "programming_language",
    "framework",
    "database",
    "cloud",
    "devops",
    "data_ai",
    "systems_infrastructure",
    "networking",
    "security",
    "enterprise_software",
    "embedded_automation",
    "tool",
    "methodology",
    "other",
)

# Old category names in stored model responses -> current name. silver rebuilds
# posting_skills from the raw responses, so renamed categories apply to old postings too.
RENAMED_CATEGORIES = {"os": "systems_infrastructure"}

MAX_DESCRIPTION_CHARS = 6000

# The prompt is plain text with two placeholders so Spark can build the same string with
# concat() (see stackometer.silver.prompt_column). Keep it free of other {braces}.
PROMPT_TEMPLATE = (
    "You extract IT skills from German job postings.\n"
    "List every concrete technical skill the posting asks for: programming languages, "
    "frameworks, libraries, databases, cloud platforms and services, DevOps and infrastructure "
    "tools, operating systems, networking, security, data and AI tools, enterprise software "
    "(e.g. SAP modules), PLC/embedded systems, IT tools, methodologies (e.g. Scrum, ITIL) and IT "
    "certifications.\n"
    "Do NOT list soft skills, spoken languages, degrees, years of experience, driving licences, "
    "benefits, or generic phrases such as 'IT-Kenntnisse' or 'Softwareentwicklung'.\n"
    "Use the usual English product name (e.g. 'Kubernetes', 'Microsoft Azure', 'SAP S/4HANA'). "
    "One product or skill per entry: split lists like 'Java/Kotlin' and combined names like "
    "'Siemens Step7 TIA Portal and Classic' into 'Siemens STEP 7' and 'Siemens TIA Portal'. "
    "Do not list job roles or broad fields such as 'AI', 'Data Science' or 'IT-Support'.\n"
    "Also count skills named only in the title (e.g. 'SAP HCM Consultant' -> 'SAP HCM').\n"
    "category is one of: " + ", ".join(CATEGORIES) + ".\n"
    "systems_infrastructure covers operating systems, servers, virtualization and storage.\n"
    "required is false only when the posting marks the skill as optional "
    "(e.g. 'wünschenswert', 'von Vorteil', 'idealerweise', 'nice to have').\n"
    "If the posting asks for no technical skills, return an empty list.\n"
    "\n"
    "Title: {title}\n"
    "\n"
    "Posting:\n"
    "{description}"
)

# JSON schema passed to ai_query(..., responseFormat => ...), so the model returns valid JSON.
RESPONSE_FORMAT = json.dumps({
    "type": "json_schema",
    "json_schema": {
        "name": "posting_skills",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "skills": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "category": {"type": "string", "enum": list(CATEGORIES)},
                            "required": {"type": "boolean"},
                        },
                        "required": ["name", "category", "required"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["skills"],
            "additionalProperties": False,
        },
    },
}, separators=(",", ":"))


def build_prompt(title: str | None, description: str | None,
                 max_chars: int = MAX_DESCRIPTION_CHARS) -> str:
    return PROMPT_TEMPLATE.replace("{title}", title or "").replace(
        "{description}", (description or "")[:max_chars])


def parse_response(text: str | None) -> list[dict]:
    """Parse the model's JSON into ``[{"name", "category", "required"}]``.

    Tolerates code fences, a bare list instead of ``{"skills": [...]}``, plain strings as
    items, and missing fields. Returns [] for anything unparseable.
    """
    if not text:
        return []
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    try:
        data = json.loads(text)
    except ValueError:
        return []
    items = data.get("skills") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        if isinstance(item, str):
            item = {"name": item}
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        category = item.get("category")
        required = item.get("required")
        out.append({
            "name": name.strip(),
            "category": category if isinstance(category, str) else None,
            "required": required if isinstance(required, bool) else True,
        })
    return out


# canonical name -> (category, aliases). Aliases are matched case-insensitively after
# cleanup; the canonical name itself always matches.
CANONICAL: dict[str, tuple[str, list[str]]] = {
    # programming languages
    "Python": ("programming_language", []),
    "Java": ("programming_language", []),
    "JavaScript": ("programming_language", ["js", "java script", "ecmascript"]),
    "TypeScript": ("programming_language", ["ts"]),
    "C#": ("programming_language", ["c sharp", "csharp"]),
    "C++": ("programming_language", ["cpp"]),
    "C": ("programming_language", ["ansi c", "embedded c"]),
    "Go": ("programming_language", ["golang"]),
    "Kotlin": ("programming_language", []),
    "PHP": ("programming_language", []),
    "Rust": ("programming_language", []),
    "Scala": ("programming_language", []),
    "SQL": ("programming_language", []),
    "PowerShell": ("programming_language", ["power shell"]),
    "Bash": ("programming_language", ["shell scripting", "bash scripting", "shell"]),
    "ABAP": ("enterprise_software", ["sap abap", "abap oo"]),
    "VBA": ("programming_language", []),
    # frameworks
    "Spring Boot": ("framework", ["spring", "springboot", "spring framework"]),
    ".NET": ("framework", ["dotnet", ".net core", "asp.net", "asp.net core", ".net framework",
                           "net", "net core", "net framework"]),
    "React": ("framework", ["react.js", "reactjs"]),
    "Angular": ("framework", ["angularjs", "angular.js"]),
    "Vue.js": ("framework", ["vue", "vuejs"]),
    "Node.js": ("framework", ["node", "nodejs"]),
    "Django": ("framework", []),
    "Flask": ("framework", []),
    "FastAPI": ("framework", []),
    "Qt": ("framework", []),
    # databases
    "PostgreSQL": ("database", ["postgres", "postgre sql"]),
    "MySQL": ("database", []),
    "Microsoft SQL Server": ("database", ["ms sql", "mssql", "ms sql server", "sql server"]),
    "Oracle Database": ("database", ["oracle db", "oracle"]),
    "MongoDB": ("database", ["mongo"]),
    "Redis": ("database", []),
    # cloud
    "AWS": ("cloud", ["amazon web services", "amazon web services (aws)"]),
    "Microsoft Azure": ("cloud", ["azure", "ms azure"]),
    "Google Cloud": ("cloud", ["gcp", "google cloud platform", "google cloud platform (gcp)"]),
    "Microsoft 365": ("cloud", ["m365", "office 365", "o365", "ms 365"]),
    "Microsoft Entra ID": ("cloud", ["entra id", "azure ad", "azure active directory", "aad", "entra"]),
    "Microsoft Intune": ("cloud", ["intune", "ms intune"]),
    "Microsoft Teams": ("cloud", ["teams", "ms teams"]),
    "Exchange Online": ("cloud", ["microsoft exchange online"]),
    "SharePoint": ("cloud", ["microsoft sharepoint", "sharepoint online", "ms sharepoint"]),
    "SAP BTP": ("cloud", ["sap business technology platform"]),
    # devops
    "Kubernetes": ("devops", ["k8s"]),
    "Docker": ("devops", []),
    "Terraform": ("devops", []),
    "Ansible": ("devops", []),
    "Git": ("devops", []),
    "GitLab": ("devops", ["gitlab ci", "gitlab ci/cd"]),
    "GitHub Actions": ("devops", []),
    "Jenkins": ("devops", []),
    "Azure DevOps": ("devops", ["ado", "azure devops server", "tfs"]),
    "CI/CD": ("devops", ["ci / cd", "ci-cd", "ci/cd pipelines", "ci/cd pipeline", "ci/cd-pipelines",
                         "continuous integration", "continuous delivery"]),
    "Infrastructure as Code": ("devops", ["iac", "infrastructure-as-code"]),
    "OpenShift": ("devops", ["red hat openshift"]),
    "Helm": ("devops", []),
    "VMware": ("systems_infrastructure", ["vmware vsphere", "vsphere", "esxi", "vmware esxi"]),
    # data & AI
    "Apache Spark": ("data_ai", ["spark", "pyspark"]),
    "Databricks": ("data_ai", []),
    "Azure Synapse Analytics": ("data_ai", ["azure synapse", "synapse", "synapse analytics"]),
    "Azure Data Factory": ("data_ai", ["adf"]),
    "dbt": ("data_ai", ["data build tool"]),
    "Power BI": ("data_ai", ["powerbi", "ms power bi", "microsoft power bi"]),
    "Tableau": ("data_ai", []),
    "Apache Kafka": ("data_ai", ["kafka"]),
    "Machine Learning": ("data_ai", ["ml"]),
    # operating systems
    "Linux": ("systems_infrastructure", []),
    "Windows": ("systems_infrastructure", ["microsoft windows", "ms windows", "windows client"]),
    "Windows Server": ("systems_infrastructure", ["microsoft windows server", "ms windows server"]),
    "macOS": ("systems_infrastructure", ["mac os", "mac os x"]),
    "Hyper-V": ("systems_infrastructure", ["microsoft hyper-v", "ms hyper-v"]),
    "Backup": ("systems_infrastructure", ["backups", "backup/restore", "backup and recovery",
                                          "backup & recovery", "backup und recovery"]),
    # networking & security
    "Active Directory": ("networking", ["ad", "ms active directory", "microsoft active directory"]),
    "TCP/IP": ("networking", ["tcp / ip"]),
    "DNS": ("networking", []),
    "DHCP": ("networking", []),
    "Cisco": ("networking", []),
    "Firewall": ("security", ["firewalls"]),
    "Switches": ("networking", ["switch", "switching", "netzwerk-switches"]),
    "Routers": ("networking", ["router", "routing und switching"]),
    "IPsec": ("networking", ["ipsec vpn"]),
    "Check Point": ("security", ["checkpoint"]),
    "F-Secure": ("security", []),
    "Identity and Access Management": ("security", ["iam", "identity & access management",
                                                    "identity & access management (iam)",
                                                    "identity and access management (iam)"]),
    "ISO 27001": ("security", ["iso/iec 27001", "iso 27001:2022", "iso/iec 27001:2022"]),
    "BSI IT-Grundschutz": ("security", ["it-grundschutz", "bsi grundschutz", "bsi-grundschutz",
                                        "bsi it grundschutz"]),
    "Web Services": ("other", ["webservice", "webservices", "web service"]),
    "REST APIs": ("other", ["rest", "rest api", "restful", "restful apis", "api", "apis"]),
    "GraphQL": ("other", []),
    # enterprise software
    "SAP EWM": ("enterprise_software", ["sap extended warehouse management"]),
    "SAP VC": ("enterprise_software", ["sap variant configuration"]),
    "SAP CO": ("enterprise_software", ["sap controlling"]),
    "SAP FI": ("enterprise_software", ["sap finance", "sap financial accounting"]),
    "SAP S/4HANA": ("enterprise_software", ["s/4hana", "s4hana", "sap s4hana", "sap s/4 hana"]),
    "SAP": ("enterprise_software", ["sap erp", "sap r/3"]),
    "Microsoft Dynamics 365": ("enterprise_software", ["dynamics 365", "ms dynamics", "dynamics"]),
    "Salesforce": ("enterprise_software", []),
    # embedded & automation
    "PLC": ("embedded_automation", ["sps", "sps-programmierung", "speicherprogrammierbare steuerung"]),
    "Siemens TIA Portal": ("embedded_automation", ["tia portal", "tia", "siemens simatic tia portal"]),
    "Siemens SINAMICS": ("embedded_automation", ["sinamics"]),
    "Siemens STEP 7": ("embedded_automation", ["step 7", "step7", "simatic step 7", "simatic step7",
                                                   "siemens step7", "siemens simatic step7",
                                                   "siemens simatic step 7"]),
    # tools
    "Jira": ("tool", ["atlassian jira"]),
    "Confluence": ("tool", ["atlassian confluence"]),
    "Microsoft Office": ("tool", ["ms office", "office"]),
    "Microsoft Excel": ("tool", ["excel", "ms excel"]),
    "Microsoft Exchange": ("tool", ["exchange", "exchange server", "microsoft exchange server"]),
    # methodologies
    "Scrum": ("methodology", []),
    "Agile": ("methodology", ["agile methods", "agile methoden", "agile development"]),
    "ITIL": ("methodology", []),
    "Kanban": ("methodology", []),
}

# More spellings the model or postings are likely to use, added up front so the counts stay
# together before a variant first shows up. Kept apart from CANONICAL to keep that readable.
# Deliberately no bare one- or two-letter names ("R", "C", "Go" alone are in CANONICAL),
# and nothing that also names another product.
EXTRA_ALIASES: dict[str, list[str]] = {
    "Python": ["python 3", "python3", "python programming", "python-programmierung"],
    "Java": ["java se", "core java", "java 8", "java 11", "java 17", "java 21",
             "java-programmierung", "java programming"],
    "JavaScript": ["javascript es6", "es6", "vanilla js", "vanilla javascript"],
    "TypeScript": ["type script"],
    "C#": ["c#.net", "c# .net", "visual c#"],
    "C++": ["c/c++", "c / c++", "c++11", "c++14", "c++17", "c++20", "modern c++", "cplusplus"],
    "C": ["c programming", "programmiersprache c"],
    "Go": ["go lang", "go programming"],
    "Kotlin": ["kotlin/jvm"],
    "Scala": ["scala 3"],
    "SQL": ["t-sql", "tsql", "transact-sql", "pl/sql", "plsql", "sql-kenntnisse", "ansi sql"],
    "PowerShell": ["ps scripting", "powershell scripting", "windows powershell", "powershell core"],
    "Bash": ["bash script", "shell script", "shell-skripte", "shellscripting", "unix shell"],
    "ABAP": ["abap objects", "abap/4", "abap oo/ooa", "sap abap oo", "abap entwicklung"],
    "VBA": ["visual basic for applications", "excel vba"],
    "Spring Boot": ["spring-boot", "spring boot framework"],
    ".NET": [".net 6", ".net 7", ".net 8", ".net 9", "asp.net mvc", "dot net", ".net c#"],
    "React": ["react js"],
    "Angular": ["angular js", "angular 2+"],
    "Vue.js": ["vue 3", "vue js"],
    "Node.js": ["node js", "express.js", "expressjs"],
    "Django": ["django rest framework", "drf"],
    "Qt": ["qt framework", "qt/qml"],
    "PostgreSQL": ["postgresql database", "postgres db", "postgresql-datenbank"],
    "MySQL": ["mysql database"],
    "Microsoft SQL Server": ["sql-server", "microsoft sql", "ms-sql", "mssql server", "ms sql-server"],
    "Oracle Database": ["oracle database server", "oracle-datenbank", "oracle rdbms", "oracle sql"],
    "MongoDB": ["mongo db"],
    "AWS": ["amazon aws", "aws cloud", "amazon cloud"],
    "Microsoft Azure": ["azure cloud", "microsoft azure cloud", "azure services"],
    "Google Cloud": ["google cloud (gcp)", "gcp cloud"],
    "Microsoft 365": ["microsoft 365 (m365)", "m 365", "office365", "microsoft office 365"],
    "Microsoft Entra ID": ["microsoft entra", "azure ad (entra id)", "entra id (azure ad)", "azure-ad"],
    "Microsoft Intune": ["microsoft endpoint manager", "endpoint manager"],
    "Microsoft Teams": ["teams telefonie", "microsoft teams telephony"],
    "Exchange Online": ["exo"],
    "SharePoint": ["sharepoint server", "share point"],
    "SAP BTP": ["sap cloud platform", "sap scp", "btp"],
    "Kubernetes": ["k8", "kubernetes (k8s)", "aks", "eks", "gke"],
    "Docker": ["docker container", "docker compose", "docker-compose", "containerisierung"],
    "Terraform": ["hashicorp terraform", "terraform cloud"],
    "Ansible": ["red hat ansible", "ansible automation platform"],
    "Git": ["git version control", "git scm"],
    "GitLab": ["gitlab-ci", "gitlab ci/cd pipelines"],
    "GitHub Actions": ["github workflows", "gh actions"],
    "Jenkins": ["jenkins ci", "jenkins pipelines"],
    "Azure DevOps": ["azure devops services", "azure pipelines", "vsts", "team foundation server"],
    "CI/CD": ["ci/cd-pipeline", "continuous deployment", "build pipelines"],
    "OpenShift": ["openshift container platform"],
    "VMware": ["vmware vcenter", "vcenter", "vmware horizon", "vsan"],
    "Apache Spark": ["spark sql", "apache spark (pyspark)"],
    "Databricks": ["azure databricks", "databricks lakehouse"],
    "Azure Synapse Analytics": ["azure synapse analytics (asa)"],
    "Power BI": ["power-bi", "power bi desktop", "power bi service"],
    "Apache Kafka": ["confluent kafka", "kafka streams"],
    "Machine Learning": ["maschinelles lernen", "ml engineering", "machine-learning"],
    "Linux": ["linux os", "gnu/linux", "linux-server", "linux server", "linux administration",
              "linux-administration", "unix/linux", "linux/unix"],
    "Windows": ["windows 10", "windows 11", "windows 10/11", "microsoft windows 10/11",
                "microsoft windows (client)", "windows-client", "windows clients"],
    "Windows Server": ["windows-server", "windows server 2019", "windows server 2022",
                       "windows server administration"],
    "macOS": ["mac", "apple macos", "os x"],
    "Hyper-V": ["hyperv", "hyper v"],
    "Active Directory": ["active directory (ad)", "ad ds", "active directory domain services"],
    "DNS": ["domain name system"],
    "Cisco": ["cisco systems", "cisco networking"],
    "Firewall": ["firewall-systeme", "firewall systems", "firewalling", "next-generation firewall", "ngfw"],
    "Switches": ["network switches"],
    "Routers": ["routing"],
    "IPsec": ["ipsec-vpn"],
    "Identity and Access Management": ["identity management", "access management"],
    "ISO 27001": ["iso27001", "iso 27001 isms", "iso-27001"],
    "Web Services": ["soap web services", "soap"],
    "REST APIs": ["rest-api", "rest-apis", "restful api", "restful services", "rest services", "openapi"],
    "SAP EWM": ["sap ewm (extended warehouse management)", "s/4hana ewm", "ewm"],
    "SAP CO": ["sap co (controlling)"],
    "SAP FI": ["sap fi (financial accounting)", "sap fico", "sap fi-co"],
    "SAP S/4HANA": ["s/4", "s/4 hana", "sap s/4", "sap s4", "s4 hana", "sap s4/hana", "s4/hana",
                    "sap s/4hana on-premise"],
    "SAP": ["sap ecc", "sap ecc 6.0", "sap erp ecc", "sap-kenntnisse", "sap-systeme"],
    "Microsoft Dynamics 365": ["d365", "dynamics crm", "microsoft dynamics crm"],
    "Salesforce": ["salesforce crm", "salesforce.com", "sfdc"],
    "PLC": ["plc programming", "sps programmierung", "sps-programmierung (plc)", "plc-programmierung"],
    "Siemens TIA Portal": ["simatic tia portal", "tia-portal"],
    "Siemens STEP 7": ["simatic s7", "step 7 classic"],
    "Jira": ["jira software", "jira service management", "jsm"],
    "Confluence": ["confluence wiki"],
    "Microsoft Office": ["ms-office", "microsoft office suite", "office-anwendungen", "ms office-paket"],
    "Microsoft Excel": ["ms-excel"],
    "Microsoft Exchange": ["ms exchange", "exchange 2019"],
    "Scrum": ["scrum framework", "scrum methodik"],
    "Agile": ["agile methodologies", "agile methodik", "agile softwareentwicklung", "agil"],
    "ITIL": ["itil v4", "itil 4", "itil-prozesse", "itil processes"],
    "Kanban": ["kanban board"],
}

# Things the model sometimes returns although the prompt excludes them.
IGNORED = {
    "deutsch", "deutschkenntnisse", "englisch", "englischkenntnisse", "german", "english",
    "teamfähigkeit", "kommunikationsstärke", "teamwork", "communication", "führerschein",
    "it-kenntnisse", "it kenntnisse", "softwareentwicklung", "software development",
    "programmierung", "programming", "edv-kenntnisse", "edv kenntnisse",
    # too generic to tell anything (a vendor or field, not a skill)
    "microsoft", "hp", "learning", "networking", "it security", "it-security",
    # evaluation metrics and statistics terms from data science postings
    "brier score", "log loss", "average precision", "isotonic regression",
    "bootstrap confidence intervals", "distribution shift", "concept drift", "embargo",
}

# Small words that stay lowercase when a multi-word skill is title-cased.
_SMALL_WORDS = {"and", "or", "of", "for", "with", "to", "in", "on", "the", "und", "as", "a"}

_ALIASES: dict[str, str] = {}
for _canonical, (_cat, _aliases) in CANONICAL.items():
    for _a in [_canonical, *_aliases, *EXTRA_ALIASES.get(_canonical, [])]:
        _ALIASES[_a.lower()] = _canonical

_VERSION = re.compile(r"\s+v?\d+(?:\.\d+)*(?:\s*(?:lts|sp\d+))?$", re.IGNORECASE)
# Model numbers such as "SINAMICS S120" or "SINAMICS G120"
_MODEL = re.compile(r"\s+[a-z]{0,2}\d{2,4}[a-z]?$", re.IGNORECASE)


# Hyphen and dash look-alikes (e.g. the non-breaking hyphen in "F\u2011Secure").
_DASHES = re.compile("[\u2010\u2011\u2012\u2013\u2212]")


def _clean(name: str) -> str:
    name = _DASHES.sub("-", unicodedata.normalize("NFKC", name))
    name = re.sub(r"\s+", " ", name).strip(" -•*,;:")
    return name.rstrip(".")


def _title(name: str) -> str:
    """Capitalize lowercase words of multi-word names so "Data modeling" == "Data Modeling".

    Single words keep their case ("dbt", "macOS"); mixed-case words are left alone.
    """
    words = name.split(" ")
    if len(words) < 2:
        return name
    return " ".join(w if (i and w in _SMALL_WORDS) or not w.islower() else w[0].upper() + w[1:]
                    for i, w in enumerate(words))


def normalize(name: str | None, category: str | None = None) -> tuple[str, str] | None:
    """Map a raw skill to ``(canonical_name, category)``; ``None`` if it's not a skill."""
    if not name:
        return None
    cleaned = _clean(name)
    key = cleaned.lower()
    if not key or key in IGNORED:
        return None
    canonical = _ALIASES.get(key)
    if canonical is None:
        # "Python 3.12", "Windows 11" -> retry without the version
        for pattern in (_VERSION, _MODEL):
            stripped = pattern.sub("", cleaned)
            if stripped != cleaned and (canonical := _ALIASES.get(stripped.lower())):
                break
    if canonical is not None:
        return canonical, CANONICAL[canonical][0]
    category = RENAMED_CATEGORIES.get(category, category)
    return _title(cleaned), category if category in CATEGORIES else "other"


def extract_skills(response: str | None) -> list[dict]:
    """Parse + normalize one model response into unique ``{skill, category, required, raw_name}``.

    When the model lists a skill twice, it counts as required if either entry is required.
    """
    by_skill: dict[str, dict] = {}
    for item in parse_response(response):
        norm = normalize(item["name"], item["category"])
        if norm is None:
            continue
        skill, category = norm
        if skill in by_skill:
            by_skill[skill]["required"] = by_skill[skill]["required"] or item["required"]
        else:
            by_skill[skill] = {"skill": skill, "category": category,
                               "required": item["required"], "raw_name": item["name"]}
    return list(by_skill.values())
