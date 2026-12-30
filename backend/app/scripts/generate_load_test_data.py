"""Generate a larger, deterministic test corpus for scale / load testing.

Two fictional organisations. Each gets one long PDF (for the knowledge graph) and one large CSV
(for Chat with CSV). The PDF and the CSV of one organisation share the same people, products and
sites, so answers from the graph and from the table can be cross-checked:

    zentrova/  Zentrova Systems - a B2B software company
        zentrova-engineering-handbook.pdf   departments, ~200 people, 36 projects, tech radar, incidents
        zentrova_sales_orders.csv           orders 2023-2025 (default 120k rows)
    verdant/   Verdant Ridge Health Network - a hospital chain
        verdant-operations-report.pdf       6 hospitals, ~150 doctors, 18 programs, vendors, 1 scanned page
        verdant_patient_visits.csv          patient visits 2023-2025 (default 120k rows)

README.md is written next to them: what each file is for, plus test questions whose expected answers
are computed from the very same generated data. Everything is seeded, so reruns give identical files.

    python -m app.scripts.generate_load_test_data [output_dir] [--rows N]
"""

from __future__ import annotations

import argparse
import bisect
import calendar
import csv
import itertools
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------- shared helpers
FIRST = [
    "Aarav", "Ananya", "Rohan", "Priya", "Vikram", "Neha", "Arjun", "Kavya", "Siddharth", "Meera", "Karan",
    "Isha", "Aditya", "Pooja", "Rahul", "Sneha", "Nikhil", "Divya", "Varun", "Tanvi", "Harsh", "Riya", "Kunal",
    "Shreya", "Manish", "Aisha", "Imran", "Fatima", "Zoya", "Farhan", "Daniel", "Sophie", "Lukas", "Emma",
    "Mateo", "Chloe", "Noah", "Hannah", "Liam", "Olivia", "Kenji", "Mei", "Wei", "Yuki", "Omar", "Leila",
    "Tomas", "Ingrid", "Rafael", "Elena", "Gaurav", "Nandini", "Sameer", "Lakshmi", "Yusuf", "Sana",
]
LAST = [
    "Sharma", "Verma", "Iyer", "Nair", "Reddy", "Kapoor", "Mehta", "Joshi", "Kulkarni", "Desai", "Banerjee",
    "Chatterjee", "Gupta", "Malhotra", "Bhatia", "Khan", "Qureshi", "Siddiqui", "Fernandes", "Pereira",
    "Schneider", "Novak", "Silva", "Costa", "Tanaka", "Chen", "Wong", "Haddad", "Lindqvist", "Rossi",
    "Moreau", "Okafor", "Mensah", "Patel", "Singh", "Rao", "Pillai", "Saxena", "Agarwal", "Menon",
]


class NamePool:
    """Unique full names across both organisations (so the entity resolver never merges two people)."""

    def __init__(self, rng: random.Random) -> None:
        combos = [f"{f} {last}" for f in FIRST for last in LAST]
        rng.shuffle(combos)
        self._names = iter(combos)

    def take(self, n: int = 1) -> list[str]:
        return [next(self._names) for _ in range(n)]

    def one(self) -> str:
        return next(self._names)


def weighted(rng: random.Random, options: dict[Any, float]) -> Any:
    return rng.choices(list(options), weights=list(options.values()))[0]


def join_names(items: list[str]) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


YEAR_WEIGHTS = {2023: 0.28, 2024: 0.33, 2025: 0.39}


def random_date(rng: random.Random, month_weights: list[float]) -> date:
    year = weighted(rng, YEAR_WEIGHTS)
    month = rng.choices(range(1, 13), weights=month_weights)[0]
    return date(year, month, rng.randint(1, calendar.monthrange(year, month)[1]))


def quarter(d: date) -> str:
    return f"Q{(d.month - 1) // 3 + 1}"


def pct(n: float, d: float) -> float:
    return round(100 * n / d, 2) if d else 0.0


# --------------------------------------------------------------------------- PDF writer
class PdfWriter:
    """Tiny flowing-text layout on top of PyMuPDF: headings, paragraphs, table rows, scanned pages."""

    W, H, M = 595, 842, 56  # A4 points, margin

    def __init__(self, title: str, author: str, footer: str) -> None:
        import pymupdf

        self.pm = pymupdf
        self.doc = pymupdf.open()
        self.title, self.author, self.footer = title, author, footer
        self.page: Any = None
        self.y = 0.0
        self.new_page()

    def new_page(self) -> None:
        self.page = self.doc.new_page(width=self.W, height=self.H)
        self.y = self.M
        self.page.insert_text((self.M, self.H - 28), f"{self.footer} | Page {len(self.doc)}",
                              fontsize=7.5, fontname="helv", color=(0.45, 0.45, 0.45))

    def _box(self, text: str, size: float, font: str, gap: float, color: tuple[float, float, float]) -> None:
        for _ in range(2):
            if self.y > self.H - self.M - size * 2:  # no room left for even one line
                self.new_page()
            rect = self.pm.Rect(self.M, self.y, self.W - self.M, self.H - self.M)
            spare = self.page.insert_textbox(rect, text, fontsize=size, fontname=font, color=color)
            if spare >= 0:
                self.y += rect.height - spare + gap
                return
            self.new_page()  # did not fit (PyMuPDF writes nothing then): retry on a fresh page
        raise ValueError(f"block taller than a page: {text[:60]}")

    def h1(self, text: str) -> None:
        if self.y > self.M + 1:
            self.new_page()
        self._box(text, 20, "hebo", 14, (0.15, 0.12, 0.45))

    def h2(self, text: str) -> None:
        if self.y > self.H - self.M - 110:
            self.new_page()
        self._box(text, 13.5, "hebo", 6, (0.1, 0.1, 0.1))

    def p(self, text: str) -> None:
        self._box(text, 10.5, "helv", 8, (0, 0, 0))

    def row(self, text: str, bold: bool = False) -> None:
        self._box(text, 7.6, "cobo" if bold else "cour", 1.5, (0, 0, 0))

    def table(self, header: list[str], rows: list[list[str]], widths: list[int]) -> None:
        def fmt(cells: list[str]) -> str:
            return "  ".join(str(c)[:w].ljust(w) for c, w in zip(cells, widths, strict=True))

        self.row(fmt(header), bold=True)
        for r in rows:
            if self.y > self.H - self.M - 14:
                self.new_page()
                self.row(fmt(header), bold=True)
            self.row(fmt(r))
        self.y += 8

    def scanned_page(self, title: str, text: str) -> None:
        """A page that is only an image (no text layer), so the ingestion pipeline has to OCR it."""
        tmp = self.pm.open()
        src = tmp.new_page(width=self.W, height=self.H)
        src.insert_textbox(self.pm.Rect(self.M, self.M + 20, self.W - self.M, self.H - self.M),
                           f"{title}\n\n{text}", fontsize=12, fontname="tiro")
        pix = src.get_pixmap(dpi=150, colorspace=self.pm.csGRAY)
        tmp.close()
        page = self.doc.new_page(width=self.W, height=self.H)
        page.insert_image(page.rect, pixmap=pix)
        self.new_page()

    def save(self, path: Path) -> int:
        if self.y <= self.M + 1:  # drop a trailing empty page
            self.doc.delete_page(-1)
        self.doc.set_metadata({"title": self.title, "author": self.author})
        pages = len(self.doc)
        self.doc.save(path, garbage=3, deflate=True)
        self.doc.close()
        return pages


# =========================================================================== ZENTROVA (software company)
Z_COMPANY = "Zentrova Systems"
Z_OFFICES = {
    "Pune": "Zentrova Tower, Baner Road (headquarters)",
    "Bangalore": "Outer Ring Road tech park, Bellandur",
    "Hyderabad": "HITEC City, Madhapur",
    "Berlin": "Friedrichstrasse innovation hub",
    "Toronto": "King Street West research office",
    "Singapore": "Marina Bay commercial centre",
}
# name, office, roles, tech pool
Z_DEPARTMENTS: list[tuple[str, str, list[str], list[str]]] = [
    ("Platform Engineering", "Pune", ["Senior Software Engineer", "Software Engineer", "Staff Engineer"],
     ["Java", "Spring Boot", "Kafka", "PostgreSQL", "Redis", "gRPC", "Kubernetes", "Elasticsearch"]),
    ("Payments Engineering", "Bangalore", ["Senior Software Engineer", "Software Engineer", "Solutions Architect"],
     ["Java", "Kotlin", "Kafka", "PostgreSQL", "Redis", "Debezium", "Cassandra", "gRPC"]),
    ("Data and Analytics", "Hyderabad", ["Data Engineer", "Senior Data Engineer", "Analytics Engineer"],
     ["Spark", "Airflow", "Snowflake", "dbt", "Kafka", "Flink", "ClickHouse", "Python"]),
    ("Mobile Engineering", "Bangalore", ["Mobile Engineer", "Senior Mobile Engineer", "Software Engineer"],
     ["Kotlin", "React", "TypeScript", "GraphQL", "Node.js", "Redis"]),
    ("Security Engineering", "Berlin", ["Security Engineer", "Senior Security Engineer", "Security Analyst"],
     ["Rust", "Python", "Elasticsearch", "Kibana", "Terraform", "Istio", "AWS"]),
    ("Cloud Infrastructure", "Pune", ["Site Reliability Engineer", "DevOps Engineer", "Cloud Architect"],
     ["Kubernetes", "Terraform", "Helm", "AWS", "GCP", "Prometheus", "Grafana", "Istio", "Docker"]),
    ("Machine Learning", "Toronto", ["ML Engineer", "Data Scientist", "Senior ML Engineer"],
     ["Python", "PyTorch", "TensorFlow", "Spark", "FastAPI", "Airflow", "Neo4j", "Redis"]),
    ("Quality Engineering", "Hyderabad", ["QA Engineer", "Senior QA Engineer", "Test Automation Engineer"],
     ["Python", "TypeScript", "Docker", "Jenkins", "GitHub Actions", "Grafana"]),
    ("Product Design", "Berlin", ["Product Designer", "Senior Product Designer", "UX Researcher"],
     ["React", "TypeScript", "GraphQL"]),
    ("Customer Success", "Singapore", ["Customer Success Manager", "Support Engineer", "Implementation Consultant"],
     ["Elasticsearch", "Python"]),
    ("Enterprise Sales", "Singapore", ["Account Executive"], []),
]
Z_PRODUCTS = [  # name, what it does, base price per seat per year (USD)
    ("Zentrova Pay", "payment orchestration across cards, bank transfers and wallets", 42.0),
    ("Zentrova Ledger", "double-entry accounting and automated reconciliation", 55.0),
    ("Zentrova Insight", "self-service business intelligence dashboards", 68.0),
    ("Zentrova Shield", "real-time fraud and risk detection", 74.0),
    ("Zentrova Connect", "an API integration hub with 300 prebuilt connectors", 31.0),
    ("Zentrova Flow", "low-code workflow automation", 46.0),
    ("Zentrova Vault", "encrypted document storage with retention policies", 58.0),
    ("Zentrova Pulse", "customer engagement analytics", 36.0),
]
Z_PROJECTS = [
    "Helios", "Orion", "Atlas", "Nimbus", "Vega", "Polaris", "Quasar", "Zephyr", "Titan", "Aurora", "Cobalt",
    "Falcon", "Meridian", "Nova", "Pegasus", "Phoenix", "Raven", "Sentinel", "Solstice", "Tempest", "Umbra",
    "Vertex", "Willow", "Xenon", "Yarrow", "Zenith", "Beacon", "Cascade", "Drift", "Ember", "Fjord", "Glacier",
    "Harbor", "Iris", "Juniper", "Kestrel",
]
Z_PURPOSES = {
    "Platform Engineering": ["a shared service mesh for internal APIs", "a multi-tenant configuration service",
                             "an event-driven notification platform", "a unified search service"],
    "Payments Engineering": ["real-time settlement of card payments", "a cross-border payouts engine",
                             "a subscription billing engine", "instant refunds for marketplace sellers"],
    "Data and Analytics": ["a company-wide data lakehouse", "near real-time revenue reporting",
                           "a customer 360 data model", "streaming product telemetry"],
    "Mobile Engineering": ["the merchant mobile app", "offline-first field sales app", "a mobile SDK for partners"],
    "Security Engineering": ["zero-trust access for internal tools", "secrets rotation automation",
                             "a security event monitoring pipeline"],
    "Cloud Infrastructure": ["a migration of workloads to Kubernetes", "multi-region disaster recovery",
                             "cost-optimised compute autoscaling", "a self-service developer platform"],
    "Machine Learning": ["fraud scoring models", "demand forecasting", "a recommendation engine",
                         "document understanding for invoices"],
    "Quality Engineering": ["contract testing for all public APIs", "a performance testing farm"],
    "Product Design": ["a new design system", "accessibility improvements across products"],
}
Z_VENDORS = [
    ("Brightwave Analytics Ltd", "London", "data quality audits"),
    ("Cobaltline Networks Inc", "Seattle", "dedicated network links between regions"),
    ("Northgate Cloud Services LLC", "Dublin", "managed database support"),
    ("Pixelforge Design Labs", "Amsterdam", "usability research studies"),
    ("Quantra Security GmbH", "Berlin", "penetration testing"),
    ("Tidewater Data Solutions", "Toronto", "labelled training data"),
    ("Lumenridge Consulting Group", "Singapore", "regulatory compliance reviews"),
    ("Arcwell Telemetry Systems", "San Francisco", "observability tooling"),
]
TECH_NOTES = {
    "Kafka": "the event backbone; topics are replicated three times across availability zones",
    "PostgreSQL": "the default relational database for transactional services",
    "Redis": "a low-latency cache and rate-limiting store",
    "Kubernetes": "the runtime for all stateless services",
    "Java": "the main language for backend services",
    "Kotlin": "used for Android apps and newer JVM services",
    "Spring Boot": "the standard framework for JVM microservices",
    "gRPC": "service-to-service communication with strict contracts",
    "Elasticsearch": "full-text search and log analytics",
    "Debezium": "change data capture from PostgreSQL into Kafka",
    "Cassandra": "high write throughput storage for ledgers and events",
    "Spark": "large batch transformations in the lakehouse",
    "Airflow": "orchestration of batch pipelines",
    "Snowflake": "the analytical warehouse for finance and product teams",
    "dbt": "SQL transformations with tests and lineage",
    "Flink": "stateful stream processing",
    "ClickHouse": "sub-second analytical queries on event data",
    "Python": "data, ML and automation work",
    "React": "all web front ends",
    "TypeScript": "type-safe front-end and Node.js code",
    "GraphQL": "the API layer for mobile and web clients",
    "Node.js": "backend-for-frontend services",
    "Rust": "performance-critical security agents",
    "Kibana": "dashboards over security logs",
    "Terraform": "infrastructure as code for every cloud account",
    "Istio": "mutual TLS and traffic policy inside clusters",
    "AWS": "the primary cloud provider",
    "GCP": "the secondary cloud used for disaster recovery",
    "Helm": "packaging of Kubernetes applications",
    "Prometheus": "metrics collection and alerting",
    "Grafana": "operational dashboards",
    "Docker": "container images for every service",
    "PyTorch": "deep learning model training",
    "TensorFlow": "legacy models still in production",
    "FastAPI": "model serving endpoints",
    "Neo4j": "graph features for fraud rings",
    "Jenkins": "legacy CI pipelines being retired",
    "GitHub Actions": "the standard CI system",
}
Z_REGIONS: dict[str, list[tuple[str, str]]] = {
    "APAC": [("India", "Pune"), ("India", "Bangalore"), ("India", "Mumbai"), ("Singapore", "Singapore"),
             ("Japan", "Tokyo"), ("Australia", "Sydney")],
    "EMEA": [("Germany", "Berlin"), ("Germany", "Munich"), ("United Kingdom", "London"), ("France", "Paris"),
             ("United Arab Emirates", "Dubai"), ("Netherlands", "Amsterdam")],
    "North America": [("United States", "New York"), ("United States", "San Francisco"),
                      ("United States", "Seattle"), ("United States", "Austin"), ("Canada", "Toronto"),
                      ("Canada", "Vancouver")],
    "LATAM": [("Brazil", "Sao Paulo"), ("Mexico", "Mexico City"), ("Chile", "Santiago"), ("Colombia", "Bogota")],
}


@dataclass
class Person:
    name: str
    role: str
    unit: str  # department / hospital-department
    office: str
    manager: str | None = None
    projects: list[str] = field(default_factory=list)


@dataclass
class Project:
    name: str
    unit: str
    purpose: str
    manager: str
    product: str
    team: list[str]
    tech: list[str]
    depends_on: list[str]
    status: str
    start: str
    budget: float
    vendor: tuple[str, str, str] | None = None
    sites: list[str] = field(default_factory=list)  # Verdant: hospitals where it runs
    clinical_lead: str | None = None


def build_zentrova(rng: random.Random, names: NamePool) -> dict[str, Any]:
    execs = {
        "Chief Executive Officer": names.one(), "Chief Technology Officer": names.one(),
        "Chief Financial Officer": names.one(), "Chief Operating Officer": names.one(),
        "Vice President of Sales": names.one(),
    }
    people: dict[str, Person] = {}
    for title, name in execs.items():
        boss = None if title == "Chief Executive Officer" else execs["Chief Executive Officer"]
        people[name] = Person(name, title, "Executive Office", "Pune", boss)

    depts: dict[str, dict[str, Any]] = {}
    for dname, office, roles, _tech in Z_DEPARTMENTS:
        head = names.one()
        boss = execs["Vice President of Sales"] if dname in ("Customer Success", "Enterprise Sales") else (
            execs["Chief Technology Officer"])
        people[head] = Person(head, f"Head of {dname}", dname, office, boss)
        n_mgr = 4 if dname == "Enterprise Sales" else 3
        managers = names.take(n_mgr)
        for m in managers:
            title = "Regional Sales Director" if dname == "Enterprise Sales" else "Engineering Manager"
            if dname in ("Customer Success", "Product Design"):
                title = f"{dname} Manager"
            people[m] = Person(m, title, dname, office if rng.random() < 0.75 else rng.choice(list(Z_OFFICES)), head)
        n_ic = 20 if dname == "Enterprise Sales" else rng.randint(11, 16)
        ics = names.take(n_ic)
        for i, ic in enumerate(ics):
            mgr = managers[i % len(managers)]
            people[ic] = Person(ic, rng.choice(roles), dname, office if rng.random() < 0.8 else
                                rng.choice(list(Z_OFFICES)), mgr)
        depts[dname] = {"head": head, "office": office, "managers": managers, "ics": ics}

    # Sales territories: each regional director and their reps own one region.
    regions = list(Z_REGIONS)
    sales = depts["Enterprise Sales"]
    territory: dict[str, str] = {}
    reps_by_region: dict[str, list[str]] = defaultdict(list)
    for i, director in enumerate(sales["managers"]):
        territory[director] = regions[i]
    for ic in sales["ics"]:
        region = territory[people[ic].manager]  # type: ignore[index]
        territory[ic] = region
        reps_by_region[region].append(ic)

    products: dict[str, dict[str, Any]] = {}
    for pname, what, price in Z_PRODUCTS:
        owner = rng.choice(depts["Product Design"]["managers"] + depts["Product Design"]["ics"][:3])
        products[pname] = {"what": what, "price": price, "owner": owner, "projects": []}

    eng_depts = [d for d in Z_PURPOSES]
    projects: dict[str, Project] = {}
    for i, code in enumerate(Z_PROJECTS):
        pname = f"Project {code}"
        dname = eng_depts[i % len(eng_depts)]
        d = depts[dname]
        tech_pool = next(t for n, _o, _r, t in Z_DEPARTMENTS if n == dname)
        team = rng.sample(d["ics"], k=min(len(d["ics"]), rng.randint(4, 6)))
        if rng.random() < 0.5:  # a cross-functional member
            other = rng.choice([x for x in eng_depts if x != dname])
            team.append(rng.choice(depts[other]["ics"]))
        earlier = list(projects)
        deps = rng.sample(earlier, k=min(len(earlier), rng.choice([0, 1, 1, 2]))) if earlier else []
        proj = Project(
            name=pname, unit=dname, purpose=rng.choice(Z_PURPOSES[dname]),
            manager=rng.choice(d["managers"]), product=rng.choice(list(products)), team=team,
            tech=rng.sample(tech_pool, k=min(len(tech_pool), rng.randint(3, 5))), depends_on=deps,
            status=weighted(rng, {"Active": 0.55, "Pilot": 0.2, "Planning": 0.12, "Completed": 0.13}),
            start=f"{rng.choice(['Q1', 'Q2', 'Q3', 'Q4'])} {rng.choice([2023, 2024, 2025])}",
            budget=round(rng.uniform(0.4, 6.5), 1),
            vendor=rng.choice(Z_VENDORS) if rng.random() < 0.35 else None,
        )
        projects[pname] = proj
        products[proj.product]["projects"].append(pname)
        for member in team:
            people[member].projects.append(pname)
        people[proj.manager].projects.append(pname)
    return {"execs": execs, "people": people, "depts": depts, "projects": projects, "products": products,
            "territory": territory, "reps_by_region": dict(reps_by_region)}


def write_zentrova_pdf(z: dict[str, Any], orders: list[dict[str, Any]], rng: random.Random, path: Path) -> int:
    people: dict[str, Person] = z["people"]
    depts, projects, products, execs = z["depts"], z["projects"], z["products"], z["execs"]
    pdf = PdfWriter(f"{Z_COMPANY} Engineering Handbook 2025", f"{Z_COMPANY} Engineering Office",
                    f"{Z_COMPANY} - Engineering Handbook 2025 - Internal")

    pdf.h1(f"{Z_COMPANY} Engineering Handbook 2025")
    pdf.p(f"{Z_COMPANY} is a business software company headquartered in Pune, India. {Z_COMPANY} builds "
          f"{len(products)} products for finance and operations teams and sells them to small businesses, "
          "mid-market firms and large enterprises in APAC, EMEA, North America and LATAM.")
    pdf.p(f"{execs['Chief Executive Officer']} is the Chief Executive Officer of {Z_COMPANY}. "
          f"{execs['Chief Technology Officer']} is the Chief Technology Officer and reports to "
          f"{execs['Chief Executive Officer']}. {execs['Chief Financial Officer']} is the Chief Financial Officer, "
          f"{execs['Chief Operating Officer']} is the Chief Operating Officer and {execs['Vice President of Sales']} "
          "is the Vice President of Sales; all of them report to the Chief Executive Officer.")
    pdf.p("This handbook describes how engineering is organised: the departments and who leads them, the "
          "products, every active engineering project with its team, technologies and dependencies, the "
          "technology radar, the offices, a log of major incidents from 2025 and a full staff directory.")

    pdf.h1("Offices")
    for city, address in Z_OFFICES.items():
        here = [p for p in people.values() if p.office == city]
        units = sorted({p.unit for p in here} - {"Executive Office"})
        pdf.h2(f"{city} office")
        pdf.p(f"The {city} office of {Z_COMPANY} is located at {address}. It hosts {len(here)} employees. "
              f"Teams based in {city}: {join_names(units) or 'none'}.")

    pdf.h1("Departments")
    for dname, office, _roles, tech in Z_DEPARTMENTS:
        d = depts[dname]
        head = people[d["head"]]
        pdf.h2(f"{dname} Department")
        pdf.p(f"The {dname} Department is based in {office}. {d['head']} is the Head of {dname} and reports to "
              f"{head.manager}. The department has {1 + len(d['managers']) + len(d['ics'])} people.")
        for m in d["managers"]:
            reports = [ic for ic in d["ics"] if people[ic].manager == m]
            extra = ""
            if dname == "Enterprise Sales":
                extra = f" {m} owns the {z['territory'][m]} sales territory."
            pdf.p(f"{m} is a {people[m].role} in the {dname} Department and reports to {d['head']}.{extra} "
                  f"The following people report to {m}: {join_names(reports)}.")
        if tech:
            pdf.p(f"The {dname} Department mainly uses {join_names(tech)}.")

    pdf.h1("Products")
    for pname, info in products.items():
        pdf.h2(pname)
        pdf.p(f"{pname} provides {info['what']}. {info['owner']} is the product owner of {pname}. "
              f"The list price starts at {info['price']:.0f} US dollars per seat per year on the Basic plan; "
              "the Pro plan costs 1.8 times and the Enterprise plan 3 times the Basic price.")
        if info["projects"]:
            pdf.p(f"Projects that belong to {pname}: {join_names(info['projects'])}.")

    pdf.h1("Engineering Projects")
    for proj in projects.values():
        head = depts[proj.unit]["head"]
        pdf.h2(proj.name)
        pdf.p(f"{proj.name} is an initiative of the {proj.unit} Department to deliver {proj.purpose}. "
              f"{proj.name} belongs to the {proj.product} product line. {proj.manager} manages {proj.name}. "
              f"{proj.manager} reports to {head}, the Head of {proj.unit}.")
        lines = []
        for member in proj.team:
            mp = people[member]
            where = "" if mp.unit == proj.unit else f" from the {mp.unit} Department"
            lines.append(f"{member} works on {proj.name} as a {mp.role}{where}, based in {mp.office}.")
        pdf.p("Team. " + " ".join(lines))
        tech_text = "; ".join(f"{t} for {TECH_NOTES.get(t, 'core functionality')}" for t in proj.tech)
        pdf.p(f"Technology. {proj.name} uses {join_names(proj.tech)}. In detail: {tech_text}.")
        if proj.depends_on:
            pdf.p(f"Dependencies. {proj.name} depends on {join_names(proj.depends_on)}. A delay in "
                  f"{proj.depends_on[0]} directly delays the next release of {proj.name}.")
        else:
            pdf.p(f"Dependencies. {proj.name} has no dependency on other internal projects.")
        if proj.vendor:
            vname, vcity, service = proj.vendor
            pdf.p(f"Partners. {proj.name} works with {vname}, an external vendor based in {vcity}, for {service}.")
        pdf.p(f"Status and budget. {proj.name} started in {proj.start} and its status is {proj.status}. "
              f"The approved budget for 2025 is {proj.budget} million US dollars. Next milestone: "
              f"{rng.choice(['general availability', 'a beta with five customers', 'a security review', 'load testing at 3x peak traffic', 'migration of the last legacy tenant'])} "
              f"in {rng.choice(['Q1', 'Q2', 'Q3', 'Q4'])} 2026. Main risk: "
              f"{rng.choice(['hiring of senior engineers', 'vendor delivery dates', 'data migration quality', 'regulatory approval in the EU', 'on-call load on a small team'])}.")

    pdf.h1("Technology Radar")
    users: dict[str, list[str]] = defaultdict(list)
    for proj in projects.values():
        for t in proj.tech:
            users[t].append(proj.name)
    for tech in sorted(users, key=lambda t: (-len(users[t]), t)):
        ring = "Adopt" if len(users[tech]) >= 4 else "Trial" if len(users[tech]) >= 2 else "Assess"
        pdf.h2(f"{tech} ({ring})")
        pdf.p(f"{tech} is {TECH_NOTES.get(tech, 'part of the approved stack')}. It is used by "
              f"{len(users[tech])} projects: {join_names(users[tech])}.")

    pdf.h1("Incident Log 2025")
    incidents = []
    for n in range(1, 25):
        proj = rng.choice(list(projects.values()))
        d = date(2025, rng.randint(1, 12), rng.randint(1, 28))
        tech = rng.choice(proj.tech)
        responder = rng.choice(proj.team)
        dependents = [p.name for p in projects.values() if proj.name in p.depends_on]
        minutes = rng.randint(12, 240)
        severity = weighted(rng, {"SEV-1": 0.2, "SEV-2": 0.45, "SEV-3": 0.35})
        incidents.append((f"INC-2025-{n:03d}", d, proj.name, severity, minutes))
        pdf.h2(f"INC-2025-{n:03d}: {severity} in {proj.name}")
        impact = (f" {join_names(dependents)}, which depend on {proj.name}, were degraded for the same period."
                  if dependents else "")
        pdf.p(f"On {d.strftime('%d %B %Y')}, {proj.name} had a {severity} incident lasting {minutes} minutes. "
              f"The root cause was a {rng.choice(['misconfigured', 'overloaded', 'expired certificate on', 'version mismatch in', 'disk pressure on'])} "
              f"{tech} component. {responder} led the incident response and {proj.manager} approved the "
              f"post-incident review.{impact}")

    pdf.h1("Quarterly Business Review 2025")
    pdf.p("Figures below are completed orders only (refunded, cancelled and pending orders are excluded), in "
          "US dollars, taken from the sales order system.")
    rev: dict[tuple[str, str], float] = defaultdict(float)
    rep_rev: dict[str, float] = defaultdict(float)
    for o in orders:
        if o["order_status"] == "Completed" and o["order_date"].year == 2025:
            rev[(o["region"], quarter(o["order_date"]))] += o["net_amount_usd"]
            if o["sales_rep"]:
                rep_rev[o["sales_rep"]] += o["net_amount_usd"]
    for region in Z_REGIONS:
        director = next(m for m in depts["Enterprise Sales"]["managers"] if z["territory"][m] == region)
        total = sum(rev[(region, q)] for q in ("Q1", "Q2", "Q3", "Q4"))
        best = max(z["reps_by_region"][region], key=lambda r: rep_rev[r])
        pdf.h2(f"{region}")
        pdf.p(f"{director} is the Regional Sales Director for {region}. Completed revenue in {region} for 2025 was "
              f"{total:,.0f} US dollars: " + ", ".join(f"{q} {rev[(region, q)]:,.0f}" for q in ("Q1", "Q2", "Q3", "Q4"))
              + f". The top account executive in {region} was {best} with {rep_rev[best]:,.0f} US dollars of "
              "completed revenue.")

    pdf.h1("Team Profiles")
    years = {p.name: rng.randint(2014, 2025) for p in people.values()}
    for person in sorted(people.values(), key=lambda p: (p.unit, p.name)):
        skills = sorted({t for pr in person.projects for t in projects[pr].tech})
        text = (f"{person.name} joined {Z_COMPANY} in {years[person.name]} and is a {person.role} in the "
                f"{person.unit}{'' if person.unit == 'Executive Office' else ' Department'}, based in the "
                f"{person.office} office.")
        if person.manager:
            text += f" {person.name} reports to {person.manager}."
        if person.projects:
            text += f" {person.name} works on {join_names(sorted(set(person.projects)))}."
        if skills:
            text += f" Main skills: {join_names(skills[:6])}."
        if person.name in z["territory"]:
            text += f" Sales territory: {z['territory'][person.name]}."
        pdf.p(text)

    pdf.h1("Staff Directory")
    rows = [[p.name, p.role, p.unit, p.office, p.manager or "-"]
            for p in sorted(people.values(), key=lambda p: (p.unit, p.name))]
    pdf.table(["Name", "Role", "Department", "Office", "Reports to"], rows, [18, 26, 20, 9, 18])
    z["incidents"] = incidents
    return pdf.save(path)


def write_zentrova_csv(z: dict[str, Any], rng: random.Random, path: Path, n_rows: int) -> list[dict[str, Any]]:
    customers = []
    for i in range(1, 6001):
        region = weighted(rng, {"APAC": 0.34, "EMEA": 0.27, "North America": 0.29, "LATAM": 0.10})
        country, city = rng.choice(Z_REGIONS[region])
        seg = weighted(rng, {"SMB": 0.55, "Mid-Market": 0.32, "Enterprise": 0.13})
        customers.append((f"ZC-{i:05d}", region, country, city, seg))
    cum = list(itertools.accumulate(1 / (r + 1) ** 0.6 for r in range(len(customers))))
    month_w = [1.0, 0.95, 1.1, 1.0, 1.0, 1.05, 0.95, 0.95, 1.1, 1.05, 1.25, 1.4]
    tier_mult = {"Basic": 1.0, "Pro": 1.8, "Enterprise": 3.0}
    price_rise = {2023: 1.0, 2024: 1.05, 2025: 1.134}
    prod_w = {"Zentrova Pay": 1.4, "Zentrova Ledger": 1.0, "Zentrova Insight": 0.9, "Zentrova Shield": 0.7,
              "Zentrova Connect": 1.2, "Zentrova Flow": 0.9, "Zentrova Vault": 0.6, "Zentrova Pulse": 0.8}
    prices = {n: p for n, _w, p in Z_PRODUCTS}
    raw = []
    for _ in range(n_rows):
        cid, region, country, city, seg = customers[bisect.bisect_left(cum, rng.random() * cum[-1])]
        d = random_date(rng, month_w)
        channel = weighted(rng, {"SMB": {"Online": 0.7, "Partner": 0.2, "Direct Sales": 0.1},
                                 "Mid-Market": {"Online": 0.3, "Partner": 0.3, "Direct Sales": 0.4},
                                 "Enterprise": {"Online": 0.05, "Partner": 0.25, "Direct Sales": 0.7}}[seg])
        product = weighted(rng, prod_w)
        tier = weighted(rng, {"SMB": {"Basic": 0.6, "Pro": 0.35, "Enterprise": 0.05},
                              "Mid-Market": {"Basic": 0.25, "Pro": 0.55, "Enterprise": 0.2},
                              "Enterprise": {"Basic": 0.05, "Pro": 0.35, "Enterprise": 0.6}}[seg])
        seats = (rng.randint(3, 40) if seg == "SMB" else rng.randint(25, 300) if seg == "Mid-Market"
                 else max(100, min(3000, int(rng.lognormvariate(5.6, 0.6)))))
        unit = round(prices[product] * tier_mult[tier] * price_rise[d.year], 2)
        disc = rng.choice({"SMB": [0, 0, 0, 5, 10], "Mid-Market": [0, 5, 10, 15],
                           "Enterprise": [10, 15, 20, 25, 30]}[seg]) + (5 if channel == "Partner" else 0)
        status = weighted(rng, {"Completed": 0.9, "Refunded": 0.04, "Cancelled": 0.035, "Pending": 0.025})
        if status == "Pending" and d < date(2025, 11, 1):
            status = "Completed"
        payments = ["Credit Card", "Bank Transfer", "Invoice (Net 30)", "PayPal"] + (["UPI"] if country == "India" else [])
        csat: Any = weighted(rng, {5: 0.38, 4: 0.32, 3: 0.15, 2: 0.08, 1: 0.07})
        if status == "Refunded":
            csat = rng.choice([1, 1, 2, 2, 3])
        if rng.random() < 0.18:
            csat = ""  # survey not answered
        raw.append({
            "order_date": d, "region": region, "country": country, "city": city, "channel": channel,
            "customer_id": cid, "customer_segment": seg, "product": product, "plan_tier": tier, "seats": seats,
            "unit_price_usd": unit, "discount_pct": disc,
            "net_amount_usd": round(seats * unit * (1 - disc / 100), 2),
            "sales_rep": "" if channel == "Online" else rng.choice(z["reps_by_region"][region]),
            "payment_method": rng.choice(payments), "order_status": status, "csat_score": csat,
        })
    raw.sort(key=lambda r: (r["order_date"], r["customer_id"]))
    seen: set[str] = set()
    cols = ["order_id", "order_date", "region", "country", "city", "channel", "customer_id", "customer_segment",
            "product", "plan_tier", "seats", "unit_price_usd", "discount_pct", "net_amount_usd", "sales_rep",
            "payment_method", "order_status", "is_renewal", "csat_score"]
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for i, r in enumerate(raw, start=1):
            r["order_id"] = f"ZS-{i:07d}"
            r["is_renewal"] = "Yes" if r["customer_id"] in seen else "No"
            seen.add(r["customer_id"])
            w.writerow({**r, "order_date": r["order_date"].isoformat()})
    return raw


# =========================================================================== VERDANT (hospital chain)
V_NETWORK = "Verdant Ridge Health Network"
V_HOSPITALS = [  # name, city, beds
    ("Verdant Ridge Hospital Mumbai", "Mumbai", 620), ("Verdant Ridge Hospital Pune", "Pune", 410),
    ("Verdant Ridge Hospital Hyderabad", "Hyderabad", 480), ("Verdant Ridge Hospital Chennai", "Chennai", 450),
    ("Verdant Ridge Hospital Kolkata", "Kolkata", 380), ("Verdant Ridge Hospital Jaipur", "Jaipur", 300),
]
V_CLINICAL = {  # department: (diagnosis groups, visit-type weights, inpatient LOS range, base bill INR)
    "Cardiology": (["Coronary artery disease", "Heart failure", "Arrhythmia", "Hypertension"],
                   {"Outpatient": 0.55, "Inpatient": 0.3, "Emergency": 0.1, "Day Care": 0.05}, (2, 9), 9000),
    "Oncology": (["Breast cancer", "Lung cancer", "Lymphoma", "Colorectal cancer"],
                 {"Outpatient": 0.4, "Inpatient": 0.2, "Emergency": 0.03, "Day Care": 0.37}, (3, 14), 15000),
    "Orthopedics": (["Fracture", "Knee osteoarthritis", "Spine disorder", "Sports injury"],
                    {"Outpatient": 0.55, "Inpatient": 0.25, "Emergency": 0.15, "Day Care": 0.05}, (2, 8), 7000),
    "Pediatrics": (["Respiratory infection", "Gastroenteritis", "Asthma", "Neonatal care"],
                   {"Outpatient": 0.7, "Inpatient": 0.15, "Emergency": 0.13, "Day Care": 0.02}, (1, 6), 3500),
    "Neurology": (["Stroke", "Epilepsy", "Migraine", "Parkinson disease"],
                  {"Outpatient": 0.6, "Inpatient": 0.25, "Emergency": 0.12, "Day Care": 0.03}, (3, 12), 8500),
    "Emergency Medicine": (["Trauma", "Chest pain", "Poisoning", "Acute abdomen"],
                           {"Outpatient": 0.05, "Inpatient": 0.15, "Emergency": 0.8, "Day Care": 0.0}, (1, 5), 6000),
    "General Medicine": (["Diabetes", "Fever", "Thyroid disorder", "Anaemia"],
                         {"Outpatient": 0.8, "Inpatient": 0.15, "Emergency": 0.03, "Day Care": 0.02}, (1, 6), 2500),
    "Nephrology": (["Chronic kidney disease", "Dialysis session", "Kidney stones", "Acute kidney injury"],
                   {"Outpatient": 0.35, "Inpatient": 0.15, "Emergency": 0.05, "Day Care": 0.45}, (2, 10), 6500),
}
V_OFFICES = ["Digital Health Office", "Quality and Patient Safety Office", "Supply Chain Office", "Finance Office"]
V_PROGRAMS = [  # code, office, purpose, tech
    ("Lotus", "Digital Health Office", "a network-wide electronic health record built on HL7 FHIR",
     ["HL7 FHIR", "PostgreSQL", "Kafka", "Java", "Kubernetes"]),
    ("Banyan", "Digital Health Office", "a telemedicine platform for follow-up consultations",
     ["React", "Node.js", "PostgreSQL", "Azure"]),
    ("Saffron", "Digital Health Office", "a patient mobile app for appointments and reports",
     ["Kotlin", "React", "GraphQL", "Azure"]),
    ("Neem", "Quality and Patient Safety Office", "early-warning scores for deteriorating inpatients",
     ["Python", "PyTorch", "Kafka", "HL7 FHIR"]),
    ("Tulsi", "Quality and Patient Safety Office", "hand-hygiene and infection-control audits",
     ["Python", "PostgreSQL", "Grafana"]),
    ("Jasmine", "Digital Health Office", "an AI assistant that drafts radiology reports",
     ["Python", "TensorFlow", "FastAPI", "Azure"]),
    ("Marigold", "Supply Chain Office", "automated pharmacy inventory replenishment",
     ["Python", "Airflow", "PostgreSQL", "Snowflake"]),
    ("Peacock", "Finance Office", "insurance claim automation and denial analytics",
     ["Python", "Spark", "Snowflake", "dbt"]),
    ("Sandalwood", "Quality and Patient Safety Office", "a 30-day readmission reduction program",
     ["Python", "Snowflake", "PyTorch"]),
    ("Indigo", "Digital Health Office", "a single patient identity across all hospitals",
     ["Java", "PostgreSQL", "Elasticsearch", "HL7 FHIR"]),
    ("Coral", "Supply Chain Office", "expansion of dialysis capacity", ["PostgreSQL", "Python"]),
    ("Lantern", "Digital Health Office", "bed management and patient flow dashboards",
     ["React", "Kafka", "ClickHouse", "Grafana"]),
    ("Compass", "Finance Office", "cost-per-case reporting for every department", ["Snowflake", "dbt", "Airflow"]),
    ("Anchor", "Digital Health Office", "a cyber security upgrade of hospital networks",
     ["Terraform", "Azure", "Elasticsearch", "Kibana"]),
    ("Lighthouse", "Quality and Patient Safety Office", "emergency department waiting time reduction",
     ["Python", "Kafka", "Grafana"]),
    ("Monsoon", "Supply Chain Office", "cold-chain monitoring for vaccines and blood products",
     ["Python", "Kafka", "MongoDB"]),
    ("Cedar", "Digital Health Office", "a laboratory information system replacement",
     ["Java", "Spring Boot", "PostgreSQL", "HL7 FHIR"]),
    ("Orchid", "Finance Office", "a patient billing portal with online payments", ["React", "Node.js", "PostgreSQL"]),
]
V_VENDORS = [
    ("Asterline Medical Supplies Ltd", "Mumbai", "surgical consumables"),
    ("Novaview Imaging Systems", "Bangalore", "MRI and CT scanner maintenance"),
    ("Healix Diagnostics Labs", "Hyderabad", "specialised pathology tests"),
    ("Carewave Telehealth Solutions", "Pune", "video consultation infrastructure"),
    ("Sterigen Biomedical Corp", "Chennai", "sterilisation equipment"),
    ("Pathway Logistics Group", "Delhi", "cold-chain transport"),
]


def build_verdant(rng: random.Random, names: NamePool) -> dict[str, Any]:
    def dr() -> str:
        return f"Dr. {names.one()}"

    execs = {"Chief Executive Officer": names.one(), "Chief Medical Officer": dr(),
             "Chief Information Officer": names.one(), "Chief Financial Officer": names.one(),
             "Director of Nursing": names.one()}
    people: dict[str, Person] = {}
    for title, n in execs.items():
        people[n] = Person(n, title, "Network Executive Office", "Mumbai",
                           None if title == "Chief Executive Officer" else execs["Chief Executive Officer"])
    hospitals: dict[str, dict[str, Any]] = {}
    doctors_at: dict[tuple[str, str], list[str]] = {}
    for hname, city, beds in V_HOSPITALS:
        director = dr()
        people[director] = Person(director, "Medical Director", hname, city, execs["Chief Medical Officer"])
        heads = {}
        for dept in V_CLINICAL:
            head = dr()
            people[head] = Person(head, f"Head of {dept}", f"{dept}, {hname}", city, director)
            heads[dept] = head
            docs = [head]
            for _ in range(rng.choice([1, 2, 2, 3])):
                doc = dr()
                people[doc] = Person(doc, rng.choice(["Consultant", "Senior Consultant", "Associate Consultant"]),
                                     f"{dept}, {hname}", city, head)
                docs.append(doc)
            doctors_at[(hname, dept)] = docs
        hospitals[hname] = {"city": city, "beds": beds, "director": director, "heads": heads}
    offices: dict[str, dict[str, Any]] = {}
    for office in V_OFFICES:
        lead = names.one()
        boss = execs["Chief Information Officer"] if office == "Digital Health Office" else (
            execs["Chief Financial Officer"] if office in ("Finance Office", "Supply Chain Office")
            else execs["Chief Medical Officer"])
        people[lead] = Person(lead, f"Director, {office}", office, "Mumbai", boss)
        staff = names.take(rng.randint(5, 7))
        for s in staff:
            people[s] = Person(s, rng.choice(["Program Manager", "Business Analyst", "Clinical Informatics Lead",
                                              "Data Analyst", "Solutions Architect"]), office,
                               rng.choice([h[1] for h in V_HOSPITALS[:3]]), lead)
        offices[office] = {"lead": lead, "staff": staff}
    programs: dict[str, Project] = {}
    for code, office, purpose, tech in V_PROGRAMS:
        pname = f"Project {code}"
        o = offices[office]
        pms = [s for s in o["staff"] if people[s].role == "Program Manager"] or o["staff"]
        sites = rng.sample([h[0] for h in V_HOSPITALS], k=rng.randint(1, 4))
        dept = rng.choice(list(V_CLINICAL))
        lead_doc = hospitals[sites[0]]["heads"][dept]
        team = rng.sample(o["staff"], k=min(3, len(o["staff"])))
        earlier = list(programs)
        deps = rng.sample(earlier, k=min(len(earlier), rng.choice([0, 1, 1, 2]))) if earlier else []
        if code == "Coral":
            sites, dept, lead_doc = ["Verdant Ridge Hospital Pune"], "Nephrology", hospitals[
                "Verdant Ridge Hospital Pune"]["heads"]["Nephrology"]
        prog = Project(name=pname, unit=office, purpose=purpose, manager=rng.choice(pms), product="", team=team,
                       tech=tech, depends_on=deps,
                       status=weighted(rng, {"Live": 0.4, "Pilot": 0.3, "Planning": 0.2, "Completed": 0.1}),
                       start=f"{rng.choice(['Q1', 'Q2', 'Q3', 'Q4'])} {rng.choice([2023, 2024, 2025])}",
                       budget=round(rng.uniform(1.5, 40.0), 1),
                       vendor=rng.choice(V_VENDORS) if rng.random() < 0.4 else None, sites=sites,
                       clinical_lead=lead_doc)
        programs[pname] = prog
    return {"execs": execs, "people": people, "hospitals": hospitals, "doctors_at": doctors_at,
            "offices": offices, "programs": programs}


def write_verdant_csv(v: dict[str, Any], rng: random.Random, path: Path, n_rows: int) -> list[dict[str, Any]]:
    hosp_w = {h[0]: h[2] for h in V_HOSPITALS}
    readmit_bias = {h[0]: b for h, b in zip(V_HOSPITALS, [0.11, 0.09, 0.13, 0.08, 0.15, 0.10], strict=True)}
    sat_bias = {h[0]: b for h, b in zip(V_HOSPITALS, [0.3, 0.6, 0.0, 0.8, -0.4, 0.2], strict=True)}
    dept_w = {"Cardiology": 1.1, "Oncology": 0.8, "Orthopedics": 1.0, "Pediatrics": 1.2, "Neurology": 0.7,
              "Emergency Medicine": 1.3, "General Medicine": 1.8, "Nephrology": 0.6}
    patients = []
    for i in range(1, 45001):
        patients.append((f"VP-{i:06d}", rng.choice(["Male", "Female"]) if rng.random() > 0.005 else "Other",
                         rng.randint(0, 92)))
    payers = {"Government Scheme": 0.34, "Private Insurance": 0.33, "Corporate Panel": 0.13, "Self Pay": 0.20}
    month_w = [1.05, 1.0, 0.95, 0.9, 0.9, 1.0, 1.15, 1.2, 1.15, 1.05, 1.0, 1.1]  # monsoon-season peak
    rows = []
    for _ in range(n_rows):
        hname = weighted(rng, hosp_w)
        city = v["hospitals"][hname]["city"]
        dept = weighted(rng, dept_w)
        diags, type_w, (los_lo, los_hi), base_bill = V_CLINICAL[dept]
        pid, gender, age = rng.choice(patients)
        if dept == "Pediatrics":
            age = rng.randint(0, 17)
        vtype = weighted(rng, type_w)
        los = rng.randint(los_lo, los_hi) if vtype == "Inpatient" else (rng.choice([0, 0, 1, 2]) if vtype == "Emergency" else 0)
        mult = {"Outpatient": 0.25, "Day Care": 1.2, "Emergency": 1.5, "Inpatient": 1.0}[vtype]
        bill = base_bill * mult * (1 + 0.9 * los) * rng.uniform(0.7, 1.4)
        if rng.random() < 0.01:
            bill *= rng.uniform(4, 8)  # a few very expensive outliers (ICU stays, implants)
        readmit = "Yes" if vtype == "Inpatient" and rng.random() < readmit_bias[hname] else "No"
        wait = int(rng.expovariate(1 / {"Emergency": 25, "Outpatient": 45, "Day Care": 30, "Inpatient": 60}[vtype]))
        sat: Any = max(1, min(10, round(rng.gauss(7.4 + sat_bias[hname] - wait / 120, 1.6))))
        if rng.random() < 0.22:
            sat = ""
        rows.append({
            "visit_date": random_date(rng, month_w), "hospital": hname, "city": city, "department": dept,
            "doctor_name": rng.choice(v["doctors_at"][(hname, dept)]), "patient_id": pid, "patient_age": age,
            "gender": gender, "visit_type": vtype, "diagnosis_group": rng.choice(diags),
            "length_of_stay_days": los, "wait_time_minutes": wait, "bill_amount_inr": round(bill, 2),
            "payer_type": weighted(rng, payers), "readmitted_30d": readmit, "satisfaction_score": sat,
        })
    rows.sort(key=lambda r: (r["visit_date"], r["hospital"]))
    cols = ["visit_id", "visit_date", "hospital", "city", "department", "doctor_name", "patient_id", "patient_age",
            "gender", "visit_type", "diagnosis_group", "length_of_stay_days", "wait_time_minutes",
            "bill_amount_inr", "payer_type", "readmitted_30d", "satisfaction_score"]
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for i, r in enumerate(rows, start=1):
            r["visit_id"] = f"VV-{i:07d}"
            w.writerow({**r, "visit_date": r["visit_date"].isoformat()})
    return rows


def hospital_stats(rows: list[dict[str, Any]], year: int) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for hname, *_ in V_HOSPITALS:
        mine = [r for r in rows if r["hospital"] == hname and r["visit_date"].year == year]
        inpat = [r for r in mine if r["visit_type"] == "Inpatient"]
        sats = [r["satisfaction_score"] for r in mine if r["satisfaction_score"] != ""]
        out[hname] = {
            "visits": len(mine), "inpatient": len(inpat),
            "avg_los": round(sum(r["length_of_stay_days"] for r in inpat) / max(1, len(inpat)), 2),
            "readmit": pct(sum(r["readmitted_30d"] == "Yes" for r in inpat), len(inpat)),
            "sat": round(sum(sats) / max(1, len(sats)), 2),
            "by_q": Counter(quarter(r["visit_date"]) for r in mine),
        }
    return out


def write_verdant_pdf(v: dict[str, Any], rows: list[dict[str, Any]], rng: random.Random, path: Path) -> int:
    people: dict[str, Person] = v["people"]
    execs, hospitals, programs, offices = v["execs"], v["hospitals"], v["programs"], v["offices"]
    stats = hospital_stats(rows, 2025)
    pdf = PdfWriter(f"{V_NETWORK} Annual Operations Report 2025", f"{V_NETWORK} Strategy Office",
                    f"{V_NETWORK} - Annual Operations Report 2025 - Confidential")

    pdf.h1(f"{V_NETWORK} Annual Operations Report 2025")
    total_beds = sum(h[2] for h in V_HOSPITALS)
    pdf.p(f"{V_NETWORK} operates {len(V_HOSPITALS)} multi-speciality hospitals in India with a combined "
          f"capacity of {total_beds} beds. The network is headquartered in Mumbai.")
    pdf.p(f"{execs['Chief Executive Officer']} is the Chief Executive Officer of {V_NETWORK}. "
          f"{execs['Chief Medical Officer']} is the Chief Medical Officer, {execs['Chief Information Officer']} is the "
          f"Chief Information Officer, {execs['Chief Financial Officer']} is the Chief Financial Officer and "
          f"{execs['Director of Nursing']} is the Director of Nursing. All of them report to "
          f"{execs['Chief Executive Officer']}. Every Medical Director reports to the Chief Medical Officer.")
    pdf.p(f"In 2025 the network recorded {sum(s['visits'] for s in stats.values()):,} patient visits, of which "
          f"{sum(s['inpatient'] for s in stats.values()):,} were inpatient admissions.")

    pdf.h1("Hospitals")
    for hname, city, beds in V_HOSPITALS:
        h, s = hospitals[hname], stats[hname]
        pdf.h2(hname)
        pdf.p(f"{hname} is located in {city} and has {beds} beds. {h['director']} is the Medical Director of "
              f"{hname} and reports to {execs['Chief Medical Officer']}.")
        pdf.p("Clinical departments and their heads: " + "; ".join(
            f"{h['heads'][d]} heads {d}" for d in V_CLINICAL) + f". Every department head reports to {h['director']}.")
        by_q = ", ".join(f"{q}: {s['by_q'][q]:,}" for q in ("Q1", "Q2", "Q3", "Q4"))
        pdf.p(f"Performance in 2025: {s['visits']:,} visits ({by_q}), "
              f"{s['inpatient']:,} inpatient admissions, an average inpatient length of stay of {s['avg_los']} days, "
              f"a 30-day readmission rate of {s['readmit']}% and an average patient satisfaction of {s['sat']} out of 10.")

    pdf.h1("Clinical Departments and Medical Staff")
    for dept in V_CLINICAL:
        pdf.h2(dept)
        for hname, city, _b in V_HOSPITALS:
            docs = v["doctors_at"][(hname, dept)]
            head, others = docs[0], docs[1:]
            text = f"At {hname}, {head} is the Head of {dept}."
            if others:
                text += " " + " ".join(f"{d} is a {people[d].role} in {dept} and reports to {head}." for d in others)
            pdf.p(text)

    pdf.h1("Monthly Operations 2025")
    monthly: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r["visit_date"].year == 2025:
            monthly[(r["hospital"], r["visit_date"].month)].append(r)
    for hname, _city, _beds in V_HOSPITALS:
        pdf.h2(f"{hname} - month by month")
        for m in range(1, 13):
            mr = monthly[(hname, m)]
            er = [r for r in mr if r["visit_type"] == "Emergency"]
            busiest = Counter(r["department"] for r in mr).most_common(1)[0][0] if mr else "-"
            pdf.p(f"{calendar.month_name[m]} 2025 at {hname}: {len(mr):,} visits, {len(er):,} emergency visits "
                  f"with an average wait of {sum(r['wait_time_minutes'] for r in er) / max(1, len(er)):.0f} "
                  f"minutes, and {busiest} was the busiest department.")

    pdf.h1("Doctor Profiles")
    for d in sorted((p for p in people.values() if p.name.startswith("Dr.")), key=lambda p: (p.unit, p.name)):
        dept = d.unit.split(", ")[0] if ", " in d.unit else None
        hosp = d.unit.split(", ")[-1]
        text = f"{d.name} is the {d.role} at {hosp}." if not dept else (
            f"{d.name} is a {d.role} in {dept} at {hosp} with {rng.randint(4, 32)} years of clinical experience.")
        if d.manager:
            text += f" {d.name} reports to {d.manager}."
        leads = [p.name for p in programs.values() if p.clinical_lead == d.name]
        if leads:
            text += f" {d.name} is the clinical lead of {join_names(leads)}."
        text += (f" Outpatient clinic days: {', '.join(sorted(rng.sample(['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'], 3)))}."
                 f" Languages: {join_names(['English'] + rng.sample(['Hindi', 'Marathi', 'Telugu', 'Tamil', 'Bengali', 'Rajasthani', 'Urdu'], 2))}.")
        pdf.p(text)

    pdf.h1("Network Offices")
    for office, o in offices.items():
        pdf.h2(office)
        pdf.p(f"The {office} of {V_NETWORK} is led by {o['lead']}, who reports to {people[o['lead']].manager}. "
              + " ".join(f"{s} works in the {office} as a {people[s].role} and reports to {o['lead']}." for s in o["staff"]))

    pdf.h1("Strategic Programs")
    for prog in programs.values():
        pdf.h2(prog.name)
        pdf.p(f"{prog.name} delivers {prog.purpose}. It is run by the {prog.unit}. {prog.manager} manages "
              f"{prog.name} and reports to {offices[prog.unit]['lead']}. {prog.clinical_lead} is the clinical lead "
              f"of {prog.name}.")
        pdf.p(f"{prog.name} runs at {join_names(prog.sites)}. {join_names(prog.team)} work on {prog.name}. "
              f"{prog.name} uses {join_names(prog.tech)}.")
        if prog.depends_on:
            pdf.p(f"{prog.name} depends on {join_names(prog.depends_on)}.")
        if prog.vendor:
            pdf.p(f"{prog.name} works with {prog.vendor[0]}, a vendor based in {prog.vendor[1]}, for {prog.vendor[2]}.")
        pdf.p(f"{prog.name} started in {prog.start}, its status is {prog.status} and its 2025 budget is "
              f"{prog.budget} crore rupees.")

    pdf.h1("Suppliers and Partners")
    for vname, vcity, service in V_VENDORS:
        using = [p.name for p in programs.values() if p.vendor and p.vendor[0] == vname]
        pdf.p(f"{vname} is a supplier based in {vcity} that provides {service} to {V_NETWORK}."
              + (f" It supports {join_names(using)}." if using else ""))

    pdf.h1("Quality and Compliance")
    worst = max(stats, key=lambda h: stats[h]["readmit"])
    best = max(stats, key=lambda h: stats[h]["sat"])
    pdf.p(f"In 2025 the highest 30-day readmission rate was recorded at {worst} ({stats[worst]['readmit']}%). "
          f"Project Sandalwood was asked to prioritise {worst} in 2026. The best patient satisfaction was at "
          f"{best} ({stats[best]['sat']} out of 10).")
    for _ in range(6):
        h = rng.choice(V_HOSPITALS)[0]
        pdf.p(f"{h} passed its {rng.choice(['fire safety', 'infection control', 'blood bank', 'pharmacy', 'radiation safety'])} "
              f"audit in {rng.choice(['February', 'April', 'June', 'August', 'October'])} 2025 with "
              f"{rng.randint(0, 4)} minor observations, all closed within 30 days.")

    pune = hospitals["Verdant Ridge Hospital Pune"]
    pdf.scanned_page(
        "INTERNAL MEMO - SCANNED COPY",
        f"Date: 14 March 2025\nFrom: {pune['director']}, Medical Director, Verdant Ridge Hospital Pune\n"
        f"To: {execs['Chief Medical Officer']}, Chief Medical Officer\n\n"
        "Subject: Expansion of the Nephrology dialysis unit\n\n"
        "I approve the expansion of the dialysis unit at Verdant Ridge Hospital Pune from 18 stations to 30 "
        f"stations. Project Coral will manage the expansion and {pune['heads']['Nephrology']}, Head of Nephrology, "
        "is the clinical lead. The new stations will be commissioned in two phases: 6 stations in July 2025 and "
        "6 stations in November 2025. The estimated capital cost is 4.2 crore rupees.",
    )

    pdf.h1("Medical Staff Directory")
    doc_rows = [[p.name, "Department Head" if p.role.startswith("Head of") else p.role, p.unit.split(", ")[0] if ", " in p.unit else "-",
                 p.unit.split(", ")[-1].replace("Verdant Ridge Hospital ", "VR "), p.manager or "-"]
                for p in sorted(people.values(), key=lambda p: (p.unit, p.name)) if p.name.startswith("Dr.")]
    pdf.table(["Name", "Role", "Department", "Hospital", "Reports to"], doc_rows, [22, 20, 18, 12, 22])
    return pdf.save(path)


# =========================================================================== expected answers
def zentrova_answers(z: dict[str, Any], orders: list[dict[str, Any]]) -> list[str]:
    projects: dict[str, Project] = z["projects"]
    people: dict[str, Person] = z["people"]
    out = ["### Zentrova - knowledge graph questions (upload the PDF on the Documents page, ask on Chat)", ""]
    p1 = next(iter(projects.values()))
    dependents: dict[str, list[str]] = defaultdict(list)
    for p in projects.values():
        for d in p.depends_on:
            dependents[d].append(p.name)
    hub = max(dependents, key=lambda k: len(dependents[k]))
    kafka = [p.name for p in projects.values() if "Kafka" in p.tech]
    multi = list(projects.values())[7]
    cross = next(p for p in projects.values() if any(people[m].unit != p.unit for m in p.team))
    outsider = next(m for m in cross.team if people[m].unit != cross.unit)
    qa = [
        (f"Who manages {p1.name}?", p1.manager),
        (f"Which technologies does {p1.name} use?", join_names(p1.tech)),
        (f"Who does {p1.manager} report to?", people[p1.manager].manager),
        (f"Which projects depend on {hub}?", join_names(dependents[hub])),
        ("Which projects use Kafka?", join_names(kafka)),
        (f"Who heads the department that runs {multi.name}? (multi-hop)",
         f"{z['depts'][multi.unit]['head']} (Head of {multi.unit})"),
        (f"Which product does {multi.name} belong to, and who owns that product? (multi-hop)",
         f"{multi.product}, owned by {z['products'][multi.product]['owner']}"),
        (f"Which department is {outsider} from, and which project do they work on outside it?",
         f"{people[outsider].unit}; {cross.name} ({cross.unit})"),
        ("Which vendor does Zentrova use for penetration testing?", "Quantra Security GmbH"),
    ]
    out += [f"{i}. **{q}**  \n   Expected: {a}" for i, (q, a) in enumerate(qa, 1)]
    out += ["", "### Zentrova - Chat with CSV questions (upload zentrova_sales_orders.csv)", ""]
    done = [o for o in orders if o["order_status"] == "Completed"]
    by_year = Counter()
    for o in done:
        by_year[o["order_date"].year] += o["net_amount_usd"]
    r25: Counter[str] = Counter()
    p25: Counter[str] = Counter()
    rep25: Counter[str] = Counter()
    month25: Counter[int] = Counter()
    for o in done:
        if o["order_date"].year == 2025:
            r25[o["region"]] += o["net_amount_usd"]
            p25[o["product"]] += o["net_amount_usd"]
            month25[o["order_date"].month] += o["net_amount_usd"]
            if o["sales_rep"]:
                rep25[o["sales_rep"]] += o["net_amount_usd"]
    chan_total = Counter(o["channel"] for o in orders)
    chan_ref = Counter(o["channel"] for o in orders if o["order_status"] == "Refunded")
    seg_disc: dict[str, list[int]] = defaultdict(list)
    for o in orders:
        seg_disc[o["customer_segment"]].append(o["discount_pct"])
    top_rep, top_rep_amt = rep25.most_common(1)[0]
    peak = max(month25, key=lambda m: month25[m])
    csat = [o["csat_score"] for o in orders if o["csat_score"] != ""]
    qa = [
        ("How many orders are in the file?", f"{len(orders):,}"),
        ("What is the total net revenue of completed orders per year?",
         "; ".join(f"{y}: {by_year[y]:,.2f} USD" for y in sorted(by_year))),
        ("Which region had the highest completed net revenue in 2025?",
         f"{r25.most_common(1)[0][0]} ({r25.most_common(1)[0][1]:,.2f} USD)"),
        ("Top 3 products by completed net revenue in 2025",
         "; ".join(f"{p} ({a:,.2f})" for p, a in p25.most_common(3))),
        ("Refund rate (% of orders refunded) by channel",
         "; ".join(f"{c}: {pct(chan_ref[c], chan_total[c])}%" for c in sorted(chan_total))),
        ("Average discount_pct by customer segment",
         "; ".join(f"{s}: {sum(v) / len(v):.2f}" for s, v in sorted(seg_disc.items()))),
        ("Which sales rep had the most completed net revenue in 2025? (Online orders have no rep)",
         f"{top_rep} ({top_rep_amt:,.2f} USD, territory {z['territory'][top_rep]})"),
        ("Which month of 2025 had the highest completed revenue?", calendar.month_name[peak]),
        ("Average csat_score, ignoring blanks", f"{sum(csat) / len(csat):.2f} ({len(orders) - len(csat):,} rows blank)"),
        ("How many distinct customers placed an order?", f"{len({o['customer_id'] for o in orders}):,}"),
    ]
    out += [f"{i}. **{q}**  \n   Expected: {a}" for i, (q, a) in enumerate(qa, 1)]
    return out


def verdant_answers(v: dict[str, Any], rows: list[dict[str, Any]]) -> list[str]:
    programs: dict[str, Project] = v["programs"]
    people: dict[str, Person] = v["people"]
    hospitals = v["hospitals"]
    out = ["### Verdant - knowledge graph questions (upload the PDF on the Documents page, ask on Chat)", ""]
    fhir = [p.name for p in programs.values() if "HL7 FHIR" in p.tech]
    lotus = programs["Project Lotus"]
    some_doc = v["doctors_at"][("Verdant Ridge Hospital Chennai", "Neurology")][-1]
    stats = hospital_stats(rows, 2025)
    worst = max(stats, key=lambda h: stats[h]["readmit"])
    qa = [
        ("Who is the Medical Director of Verdant Ridge Hospital Pune?", hospitals["Verdant Ridge Hospital Pune"]["director"]),
        ("Who heads Cardiology at Verdant Ridge Hospital Mumbai?", hospitals["Verdant Ridge Hospital Mumbai"]["heads"]["Cardiology"]),
        (f"Who does {some_doc} report to, and who does that person report to? (multi-hop)",
         f"{people[some_doc].manager}, who reports to {people[people[some_doc].manager].manager}"
         if people[some_doc].manager else "-"),
        ("Who manages Project Lotus and which technologies does it use?",
         f"{lotus.manager}; {join_names(lotus.tech)}"),
        ("Which programs use HL7 FHIR?", join_names(fhir)),
        ("How many dialysis stations will Verdant Ridge Hospital Pune have after the expansion? (only on the scanned page - tests OCR)",
         "30 (up from 18)"),
        ("Which hospital had the highest 30-day readmission rate in 2025?", f"{worst} ({stats[worst]['readmit']}%)"),
    ]
    out += [f"{i}. **{q}**  \n   Expected: {a}" for i, (q, a) in enumerate(qa, 1)]
    out += ["", "### Verdant - Chat with CSV questions (upload verdant_patient_visits.csv)", ""]
    y25 = [r for r in rows if r["visit_date"].year == 2025]
    inp = [r for r in rows if r["visit_type"] == "Inpatient"]
    los_by_dept: dict[str, list[int]] = defaultdict(list)
    for r in inp:
        los_by_dept[r["department"]].append(r["length_of_stay_days"])
    bill_by_type: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        bill_by_type[r["visit_type"]].append(r["bill_amount_inr"])
    doc_visits = Counter(r["doctor_name"] for r in y25)
    payer_rev = Counter()
    for r in rows:
        payer_rev[r["payer_type"]] += r["bill_amount_inr"]
    longest = max(los_by_dept, key=lambda d: sum(los_by_dept[d]) / len(los_by_dept[d]))
    top_doc, top_n = doc_visits.most_common(1)[0]
    qa = [
        ("How many visits are in the file?", f"{len(rows):,}"),
        ("Number of visits per hospital in 2025",
         "; ".join(f"{h.replace('Verdant Ridge Hospital ', '')}: {stats[h]['visits']:,}" for h in stats)),
        ("30-day readmission rate of inpatients by hospital in 2025",
         "; ".join(f"{h.replace('Verdant Ridge Hospital ', '')}: {stats[h]['readmit']}%" for h in stats)),
        ("Which department has the longest average inpatient length of stay (all years)?",
         f"{longest} ({sum(los_by_dept[longest]) / len(los_by_dept[longest]):.2f} days)"),
        ("Average bill_amount_inr by visit_type",
         "; ".join(f"{t}: {sum(b) / len(b):,.2f}" for t, b in sorted(bill_by_type.items()))),
        ("Which doctor had the most visits in 2025?", f"{top_doc} ({top_n:,} visits)"),
        ("Total billed amount by payer_type",
         "; ".join(f"{p}: {a:,.2f}" for p, a in payer_rev.most_common())),
        ("Average satisfaction_score by hospital in 2025, ignoring blanks",
         "; ".join(f"{h.replace('Verdant Ridge Hospital ', '')}: {stats[h]['sat']}" for h in stats)),
    ]
    out += [f"{i}. **{q}**  \n   Expected: {a}" for i, (q, a) in enumerate(qa, 1)]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out_dir", nargs="?", default=str(Path(__file__).resolve().parents[2] / "data" / "load_test"))
    parser.add_argument("--rows", type=int, default=120_000, help="rows per CSV (default 120000)")
    parser.add_argument("--seed", type=int, default=2025)
    args = parser.parse_args()
    out = Path(args.out_dir)
    (out / "zentrova").mkdir(parents=True, exist_ok=True)
    (out / "verdant").mkdir(parents=True, exist_ok=True)
    names = NamePool(random.Random(args.seed))

    z_rng = random.Random(args.seed + 1)
    z = build_zentrova(z_rng, names)
    orders = write_zentrova_csv(z, z_rng, out / "zentrova" / "zentrova_sales_orders.csv", args.rows)
    z_pages = write_zentrova_pdf(z, orders, z_rng, out / "zentrova" / "zentrova-engineering-handbook.pdf")

    v_rng = random.Random(args.seed + 2)
    v = build_verdant(v_rng, names)
    visits = write_verdant_csv(v, v_rng, out / "verdant" / "verdant_patient_visits.csv", args.rows)
    v_pages = write_verdant_pdf(v, visits, v_rng, out / "verdant" / "verdant-operations-report.pdf")

    def size(p: Path) -> str:
        return f"{p.stat().st_size / 1024 / 1024:.1f} MB"

    files = [
        ("zentrova/zentrova-engineering-handbook.pdf", f"{z_pages} pages, {len(z['people'])} people, "
         f"{len(z['projects'])} projects"),
        ("zentrova/zentrova_sales_orders.csv", f"{len(orders):,} rows x 19 columns"),
        ("verdant/verdant-operations-report.pdf", f"{v_pages} pages (1 scanned), {len(v['people'])} people, "
         f"{len(v['programs'])} programs"),
        ("verdant/verdant_patient_visits.csv", f"{len(visits):,} rows x 17 columns"),
    ]
    readme = [
        "# Load-test data", "",
        "Generated by `make load-test-data` (seeded: rerunning gives the same files).",
        "Both organisations are fictional. Each PDF and CSV pair shares the same people, products and sites, "
        "so a graph answer can be checked against the table.", "",
        "| File | Contents | Size |", "|---|---|---|",
        *[f"| `{f}` | {d} | {size(out / f)} |" for f, d in files], "",
        "## How to test", "",
        "1. **Documents** page: upload both PDFs. Watch every stage; the Verdant PDF has one image-only page "
        "that must go through OCR.",
        "2. **Knowledge Graph** page: check that people, projects, technologies and hospitals appear, with "
        "MANAGES / REPORTS_TO / USES / DEPENDS_ON edges.",
        "3. **Chat** page: ask the graph questions below.",
        "4. **Chat with CSV** page: upload each CSV (both are under the 25 MB upload limit) and ask the CSV "
        "questions below.",
        "5. For a heavier run: `make load-test-data ROWS=150000` (the visits CSV stays under the 25 MB "
        "upload limit up to about 150k rows).", "",
        "The CSVs contain realistic gaps on purpose: `sales_rep` is blank for Online orders, and "
        "`csat_score` / `satisfaction_score` are blank when the survey was not answered.", "",
        "## Test questions with expected answers", "",
        *zentrova_answers(z, orders), "", *verdant_answers(v, visits), "",
    ]
    (out / "README.md").write_text("\n".join(readme))
    for f, d in files:
        print(f"{f:48s} {d:60s} {size(out / f)}")
    print(f"Written to {out}")


if __name__ == "__main__":
    main()
