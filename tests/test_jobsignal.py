import json
from pathlib import Path

import pytest

from jobsignal import report
from jobsignal.cli import main
from jobsignal.extract import Posting, extract, parse_remote, parse_salary, parse_years
from jobsignal.io import load
from jobsignal.taxonomy import Taxonomy

EX = Path(__file__).resolve().parents[1] / "examples" / "postings.jsonl"
TAX = Taxonomy.default()


def run(title, text, location=""):
    return extract(Posting(id="t", title=title, location=location, text=text), TAX)


def test_short_names_need_exact_case_and_boundaries():
    found = TAX.find("We go fast. Golang and R are used; React is not R. C++ and Node.js too.")
    assert "Go" in found and "R" in found and "C++" in found and "Node.js" in found
    assert "Go" not in TAX.find("we go fast and ship")      # lower-case word is not the language
    assert "R" not in TAX.find("our R&D team")             # 'R&D' is not R
    assert "JavaScript" not in TAX.find("built with Next.js")


def test_nice_to_have_section_and_inline_phrases():
    r = run("Data Engineer", "Requirements:\n- Python and SQL\nNice to have:\n- dbt\n- Kafka\n\nAirflow is a plus.")
    assert r.skills_required == ["Python", "SQL"]
    assert r.skills_nice == ["Airflow", "dbt", "Kafka"]


def test_skill_in_title_is_always_required():
    r = run("Python Developer", "Nice to have: Python 3.12 typing experience.")
    assert "Python" in r.skills_required and "Python" not in r.skills_nice


@pytest.mark.parametrize("text,lo,hi,cur,period", [
    ("CTC ₹25-35 LPA", 2_500_000, 3_500_000, "INR", "year"),
    ("INR 18,00,000 - 24,00,000 per annum", 1_800_000, 2_400_000, "INR", "year"),
    ("Salary $120k-$150k", 120_000, 150_000, "USD", "year"),
    ("$40/hr contract", 40, 40, "USD", "hour"),
    ("Offered 12-18 LPA", 1_200_000, 1_800_000, "INR", "year"),
])
def test_salary_formats(text, lo, hi, cur, period):
    s = parse_salary(text, usd_to_inr=85)
    assert (s.low, s.high, s.currency, s.period) == (lo, hi, cur, period)


def test_salary_normalised_to_annual_inr():
    s = parse_salary("$40/hr", usd_to_inr=85, hours_per_year=2000)
    assert s.annual_inr_low == 40 * 85 * 2000
    assert parse_salary("no money mentioned, 5 years needed") is None


def test_years_takes_strictest_requirement():
    assert parse_years("2+ years of Python, 5+ years overall, 3-5 years with Spark") == (5, None)
    assert parse_years("3-5 years") == (3, 5)
    assert parse_years("founded 40 years ago") == (None, None)


def test_seniority_from_title_then_years_then_llm():
    assert run("Sr. Backend Engineer", "").seniority == "senior"
    assert run("Engineer II", "").seniority == "mid"
    r = run("Backend Engineer", "8+ years building APIs")
    assert (r.seniority, r.seniority_source) == ("lead", "years")
    r2 = extract(Posting("x", "Backend Engineer", text="no level info"), TAX, llm=lambda prompt: "Senior\n")
    assert (r2.seniority, r2.seniority_source) == ("senior", "llm")
    r3 = extract(Posting("x", "Backend Engineer", text="no level info"), TAX, llm=lambda prompt: "rockstar")
    assert r3.seniority == "unknown"                         # unknown LLM answers are ignored


def test_remote_policy_and_regions():
    assert parse_remote("Remote - India", "") == ("remote", ["India"])
    assert parse_remote("Remote", "Remote (US only).")[1] == ["US"]
    assert parse_remote("Bengaluru", "Hybrid, 3 days in office")[0] == "hybrid"
    assert parse_remote("Pune", "On-site in Pune")[0] == "onsite"
    assert parse_remote("", "We build tools for remote teams. Office in Delhi, on-site only.")[0] == "onsite"


def test_example_report_numbers():
    rows = [extract(p, TAX) for p in load(EX)]
    s = report.summary(rows)
    assert s["postings"] == 12 and s["remote_open_to_india"] == 6
    assert s["with_salary"] == 6 and s["hourly_rates"] == 1
    top = report.demand(rows, TAX)[0]
    assert (top["skill"], top["postings"], top["required"], top["nice_to_have"]) == ("Python", 9, 8, 1)


def test_loaders_csv_folder_and_errors(tmp_path):
    (tmp_path / "a.csv").write_text("job_id,job_title,description\n1,Data Engineer,Python and Airflow\n", encoding="utf-8")
    assert load(tmp_path / "a.csv")[0].title == "Data Engineer"
    d = tmp_path / "posts"
    d.mkdir()
    (d / "one.txt").write_text("Python Developer\nCompany: Acme\nLocation: Remote - India\nDjango and PostgreSQL", encoding="utf-8")
    p = load(d)[0]
    assert (p.company, p.location, p.text) == ("Acme", "Remote - India", "Django and PostgreSQL")
    (tmp_path / "dup.jsonl").write_text('{"id":"1","title":"A"}\n{"id":"1","title":"B"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load(tmp_path / "dup.jsonl")


def test_cli_outputs(tmp_path, capsys):
    assert main(["report", str(EX), "--format", "json", "-o", str(tmp_path / "r.json")]) == 0
    data = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert data["summary"]["postings"] == 12 and len(data["postings"]) == 12
    assert main(["extract", str(EX)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("id,title,company,skills_required")
    assert main(["report", str(tmp_path / "missing.jsonl")]) == 2


def test_custom_taxonomy_rejects_duplicates(tmp_path):
    (tmp_path / "s.yaml").write_text("a: [Python]\nb: [python]\n", encoding="utf-8")
    with pytest.raises(ValueError):
        Taxonomy.from_yaml(tmp_path / "s.yaml")
