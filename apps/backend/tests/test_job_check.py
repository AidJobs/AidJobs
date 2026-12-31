"""Per-job check: system detection, fetch plans, verdicts and superseded copies (plan 8.3)."""
import dataclasses
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from contracts import job_check

FIXTURES = Path(__file__).parent / "fixtures" / "job_check"
CASES = json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 30, 15, 0, tzinfo=timezone.utc)
TITLE = "Senior Programme Officer"
FILLER = "<p>" + "The officer supports field teams across the region. " * 12 + "</p>"

VALIDATED = {
    "greenhouse", "workable", "sites", "successfactors", "lever", "workday", "bamboohr",
    "teamtailor", "jobvite", "cornerstone", "eploy", "jazzhr", "personio", "ashby",
}
UUID = "0b8f6c1e-2a3d-4e5f-8a9b-0c1d2e3f4a5b"
ORACLE = "https://ekjd.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites"
TALEO = "https://phg.tbe.taleo.net/phg01/ats/careers/v2"

# system: (careers address, apply address)
ADDRESSES = {
    "greenhouse": ("https://job-boards.greenhouse.io/acme",
                   "https://job-boards.greenhouse.io/acme/jobs/5064150007"),
    "workable": ("https://apply.workable.com/acme/",
                 "https://apply.workable.com/acme/j/ABCDEF1234/"),
    "sites": ("https://jobs.unicef.org/jobs/search", "https://jobs.unicef.org/jobs/123456"),
    "successfactors": ("https://jobs.example.org/search/",
                       "https://jobs.example.org/job/Paris-Officer/1381923455"),
    "lever": ("https://jobs.lever.co/acme", f"https://jobs.lever.co/acme/{UUID}"),
    "workday": ("https://acme.wd5.myworkdayjobs.com/External",
                "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Geneva/Officer_R12345"),
    "bamboohr": ("https://acme.bamboohr.com/careers", "https://acme.bamboohr.com/careers/56"),
    "teamtailor": ("https://acme.teamtailor.com/jobs",
                   "https://acme.teamtailor.com/jobs/8449569-officer"),
    "jobvite": ("https://jobs.jobvite.com/earthjustice/jobs",
                "https://jobs.jobvite.com/earthjustice/job/oUbcBfwC"),
    "cornerstone": ("https://projecthope.csod.com/ux/ats/careersite/2/home",
                    "https://projecthope.csod.com/ux/ats/careersite/2/home/requisition/2010"
                    "?c=projecthope"),
    "eploy": ("https://careers.example.org.uk/vacancies/vacancy-search-results.aspx",
              "https://careers.example.org.uk/vacancies/13573/shop-manager.html"),
    "jazzhr": ("https://acme.applytojob.com/apply",
               "https://acme.applytojob.com/apply/wN5CpHca6J/Officer"),
    "personio": ("https://acme.jobs.personio.com/", "https://acme.jobs.personio.com/job/2933478"),
    "ashby": ("https://jobs.ashbyhq.com/Acme%20Fund", f"https://jobs.ashbyhq.com/Acme%20Fund/{UUID}"),
    "un": ("https://careers.un.org/jobfeed",
           "https://careers.un.org/jobSearchDescription/123456?language=en"),
    "taleo": (f"{TALEO}/searchResults?org=ACME&cws=37",
              f"{TALEO}/viewRequisition?org=ACME&cws=37&rid=971"),
    "breezy": ("https://acme.breezy.hr/", "https://acme.breezy.hr/p/e527d896783a-officer"),
    "oracle": (f"{ORACLE}/CX/jobs", f"{ORACLE}/CX/job/22044"),
    "icims": ("https://careers-acme.icims.com/jobs/search",
              "https://careers-acme.icims.com/jobs/4570/officer/job"),
    "other": ("https://careers.example.org/careers",
              "https://careers.example.org/careers/some-role"),
}
PAGE_SYSTEMS = sorted(VALIDATED - {"greenhouse", "cornerstone"})
UNVALIDATED_PAGES = ["taleo", "breezy", "icims", "other"]


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def target(system="lever", title=TITLE, apply=None, careers=None, recent=False):
    board, job = ADDRESSES[system]
    return job_check.CheckTarget("j1", "s1", title, job if apply is None else apply,
                                 board if careers is None else careers, recent)


def page(head="", body="", title=None):
    if title is not None:
        head = f"<title>{title}</title>" + head
    return f"<html><head>{head}</head><body>{body}</body></html>"


def ld(title):
    data = json.dumps({"@context": "https://schema.org", "@type": "JobPosting", "title": title})
    return f'<script type="application/ld+json">{data}</script>'


def classify(t, body="", status=200, final=None, headers=None, plan=None, **kw):
    plan = plan or job_check.plan_check(t)
    result = job_check.classify_response(plan, t, status=status, final_url=final or plan.url,
                                         headers=headers or {}, body=body, **kw)
    assert result.reason in job_check.REASONS
    assert result.link_status in {"ok", "hard_404", "soft_404", "inconclusive"}
    return result


def case(name, **kw):
    c = CASES[name]
    t = job_check.CheckTarget("j1", "s1", c["title"], c["apply"], c["careers"])
    plan = job_check.plan_check(t)
    if name.startswith("greenhouse_page"):
        plan = dataclasses.replace(plan, url=c["url"], validated=True)
    return classify(t, fixture(c["file"]), c["status"], c["final"], plan=plan, **kw)


# --- constants and detection ---------------------------------------------------------------


def test_constants():
    assert (job_check.OPEN, job_check.CLOSED, job_check.UNKNOWN) == ("open", "closed", "unknown")
    assert (job_check.FETCHED, job_check.REFUSED, job_check.NETWORK, job_check.OWN_LIMIT,
            job_check.ERROR, job_check.NO_FETCH) == (
        "fetched", "refused", "network", "own_limit", "error", "no_fetch")
    assert set(job_check.VALIDATED_SYSTEMS) == VALIDATED
    assert set(job_check.NO_FETCH_SYSTEMS) == {"un"}
    assert dict(job_check.FIXED_HOST_LIMITS) == {"sites": 3, "workday": 10}
    assert set(job_check.SITES_HOSTS) == {"jobs.unicef.org", "careers.worldvision.com.au"}


def test_reasons_are_short_fixed_codes():
    assert job_check.REASONS
    assert all(re.fullmatch(r"[a-z][a-z0-9_]{1,31}", r) for r in job_check.REASONS)


@pytest.mark.parametrize("system", sorted(ADDRESSES))
def test_system_detection(system):
    careers, apply = ADDRESSES[system]
    assert job_check.system_for(careers, apply) == system
    assert job_check.system_for("", apply) == system
    assert job_check.system_for(careers) == ("other" if system == "successfactors" else system)


@pytest.mark.parametrize("careers,apply,system", [
    ("https://britishcouncil.jobs2web.com/search/", "", "successfactors"),
    ("https://careers.icrc.org/go/Global-Opportunities/8821501/", "", "successfactors"),
    ("https://jobs.ebrd.com/search/?q=&locationsearch=", "", "successfactors"),
    ("https://careers.plancanada.ca/go/All-Jobs/2697117/",
     "https://careers.plancanada.ca/job/Toronto-Administrator%2C-Donor-ON/609016317",
     "successfactors"),
    ("https://careers.isdb.org/search",
     "https://careers.isdb.org/job/Project-Manager-%28International%29-Dakar/1380775855/",
     "successfactors"),
    ("https://careers.redcross.org.uk/vacancies/vacancy-search-results.aspx", "", "eploy"),
    ("https://acme.eploy.net/", "", "eploy"),
    ("https://careers.worldvision.com.au/jobs/search", "", "sites"),
    ("https://boards.greenhouse.io/kivaorg", "", "greenhouse"),
    ("https://example.org/careers", "https://example.org/careers?gh_jid=4538448009",
     "greenhouse"),
    ("https://jobs.eu.lever.co/acme", "", "lever"),
    ("https://acme.jobs.personio.de/", "", "personio"),
    ("https://example.org/careers", f"https://jobs.lever.co/acme/{UUID}", "lever"),
    ("https://example.org/careers", "https://careers.un.org/jobSearchDescription/1", "un"),
    (f"{ORACLE}/JoinAbt/jobs", "", "oracle"),
])
def test_detection_shapes(careers, apply, system):
    assert job_check.system_for(careers, apply) == system


@pytest.mark.parametrize("careers,apply", [
    ("", ""),
    ("not a url", "http://[bad"),
    ("https://builtin.com/jobs", "https://builtin.com/job/director-finance/11052440"),
    ("https://example.org/careers", "https://example.org/job/some-role/1234567890"),
    ("https://example.org/search", "https://elsewhere.org/job/Some-Role/1234567890"),
    ("https://example.org/search", "https://example.org/job/some-role/12345"),
    ("https://example.org/go/donate/12", ""),
    ("https://www.acted.org/en/get-involved/join-us/vacancies/", ""),
    ("https://example.org/vacancies", "https://example.org/vacancies/2026/officer"),
    ("https://jobs.oxfam.org.uk/jobs/home/",
     "https://jobs.oxfam.org.uk/jobs/vacancy/shop-manager/25186/description/"),
    ("https://tpl.catsone.com/careers/", ""),
    ("https://www.greenhouse.io/", ""),
    ("https://www.workable.com/pricing", ""),
    ("https://www.bamboohr.com/careers", ""),
    ("https://www.teamtailor.com/", ""),
    ("https://www.applytojob.com/apply", ""),
    ("https://notgreenhouse.io/acme", "https://jobs.lever.co.example.org/acme/1"),
    ("https://example.org/jobs.lever.co/acme", ""),
    ("https://www.un.org/en/", ""),
    ("https://www.unicef.org/careers", ""),
    ("https://example.oraclecloud.com/", ""),
    ("https://wd3.myworkdaysite.com/recruiting/wfp/job_openings", ""),
])
def test_unrelated_sites_stay_other(careers, apply):
    assert job_check.system_for(careers, apply) == "other"


# --- plans ---------------------------------------------------------------------------------


@pytest.mark.parametrize("system", sorted(ADDRESSES))
def test_plan_per_system(system):
    plan = job_check.plan_check(target(system))
    assert plan.system == system
    assert plan.validated is (system in VALIDATED)
    assert plan.fetch is (system != "un")
    assert plan.fixed_limit == {"sites": 3, "workday": 10}.get(system)
    assert plan.needs_lock is (system == "sites")
    grouped = {"greenhouse", "workable", "lever", "workday", "teamtailor", "jobvite",
               "cornerstone", "jazzhr", "personio", "ashby", "taleo", "breezy", "oracle"}
    assert plan.group == (system if system in grouped else None)
    if system not in {"greenhouse", "cornerstone", "oracle", "un"}:
        assert plan.url == ADDRESSES[system][1]
        assert plan.host == ADDRESSES[system][1].split("/")[2]


def test_groups_match_the_readers():
    from crawler_v2 import readers

    for system, (careers, _) in ADDRESSES.items():
        if system in {"jobvite", "bamboohr", "un"}:
            continue
        reader, _ = readers.resolve_feed_request(readers.api_readers(),
                                                 {"careers_url": careers, "source_type": "api"})
        assert job_check.plan_check(target(system)).group == getattr(
            reader, "budget_group", None), system
    assert job_check.plan_check(target("jobvite")).group == readers.JobviteReader.budget_group
    assert readers.BambooHRFeedReader.budget_group is None


def test_world_vision_needs_the_lock():
    plan = job_check.plan_check(target(careers="https://careers.worldvision.com.au/jobs/search",
                                       apply="https://careers.worldvision.com.au/jobs/officer"))
    assert (plan.system, plan.validated, plan.fixed_limit, plan.needs_lock) == (
        "sites", True, 3, True)


def test_greenhouse_plan_uses_the_single_job_api():
    from crawler_v2.ats_feeds import greenhouse_job_url

    for apply in (ADDRESSES["greenhouse"][1],
                  "https://boards.greenhouse.io/acme/jobs/5064150007?gh_jid=5064150007",
                  "https://example.org/careers/?gh_jid=5064150007&gh_jid=5064150007"):
        plan = job_check.plan_check(target("greenhouse", apply=apply))
        assert plan.url == greenhouse_job_url("acme", "5064150007")
        assert (plan.host, plan.group, plan.validated) == (
            "boards-api.greenhouse.io", "greenhouse", True)


@pytest.mark.parametrize("careers,apply", [
    ("https://example.org/careers", "https://example.org/careers?gh_jid=5064150007"),
    ("https://example.org/careers", "https://job-boards.greenhouse.io/acme/jobs/5064150007"),
    ("", "https://job-boards.greenhouse.io/acme/jobs/5064150007"),
    ("https://job-boards.eu.greenhouse.io/acme",
     "https://job-boards.greenhouse.io/acme/jobs/5064150007"),
    ("https://job-boards.greenhouse.io/acme", "https://example.org/careers/officer"),
    ("https://job-boards.greenhouse.io/acme",
     "https://example.org/careers?gh_jid=5064150007&gh_jid=5064150008"),
    ("https://job-boards.greenhouse.io/acme",
     "https://job-boards.greenhouse.io/other/jobs/5064150007"),
])
def test_greenhouse_fallback_is_an_unvalidated_page(careers, apply):
    plan = job_check.plan_check(target(careers=careers, apply=apply))
    assert (plan.system, plan.url, plan.validated, plan.fetch) == (
        "greenhouse", apply, False, True)
    assert plan.host == apply.split("/")[2]


def test_greenhouse_api_follows_the_reader(monkeypatch):
    from crawler_v2 import ats_feeds

    monkeypatch.setattr(ats_feeds, "greenhouse_token", lambda url: None)
    plan = job_check.plan_check(target("greenhouse"))
    assert (plan.url, plan.validated) == (ADDRESSES["greenhouse"][1], False)


@pytest.mark.parametrize("odd", [5, b"https://example.org/", ["x"], object()])
def test_plan_with_odd_addresses(odd):
    plan = job_check.plan_check(target("other", apply=odd, careers=odd))
    assert (plan.system, plan.url, plan.validated, plan.fetch) == ("other", "", False, True)
    plan = job_check.plan_check(target("greenhouse", apply=odd))
    assert (plan.system, plan.url, plan.validated) == ("greenhouse", "", False)


def test_plan_raises_unexpected_failures(monkeypatch):
    def broken(target):
        raise RuntimeError("private detail")

    monkeypatch.setattr(job_check, "_greenhouse_target", broken)
    with pytest.raises(RuntimeError, match="private detail"):
        job_check.plan_check(target("greenhouse"))


def test_oracle_plan():
    from crawler_v2.oracle import oracle_detail_url

    host = "ekjd.fa.em2.oraclecloud.com"
    assert job_check.plan_check(target("oracle")).url == oracle_detail_url(host, "CX", "22044")
    plan = job_check.plan_check(target(careers=f"{ORACLE}/CX_2019/jobs",
                                       apply=f"{ORACLE}/CX_2019/job/83"))
    assert plan.url == oracle_detail_url(host, "CX_2019", "83")
    plan = job_check.plan_check(target(careers=f"{ORACLE}/JoinAbt/jobs",
                                       apply=f"{ORACLE}/JoinAbt/job/83"))
    assert (plan.system, plan.url, plan.validated) == ("oracle", f"{ORACLE}/JoinAbt/job/83",
                                                       False)
    assert plan.group == "oracle"


def test_cornerstone_plan_names_the_detail_address():
    plan = job_check.plan_check(target("cornerstone"))
    assert plan.host == "projecthope.csod.com"
    assert "/services/x/job-requisition/v2/requisitions/2010/jobDetails" in plan.url


@pytest.mark.parametrize("system,apply", [
    ("sites", "https://www.unicef.org/careers/internships"),
    ("lever", "https://example.org/careers/officer"),
    ("lever", "https://jobs.lever.co/acme"),
    ("workable", "https://apply.workable.com/acme/"),
    ("bamboohr", "https://acme.bamboohr.com/careers"),
    ("workday", "https://acme.wd5.myworkdayjobs.com/job/Geneva/Officer_R12345"),
    ("successfactors", "https://jobs.example.org/content/About-Us/"),
    ("eploy", "https://careers.example.org.uk/about.aspx"),
    ("cornerstone", "https://other.csod.com/ux/ats/careersite/2/home/requisition/2010"),
])
def test_an_address_that_is_not_a_job_of_the_system_is_unvalidated(system, apply):
    careers = ADDRESSES[system][0]
    if system == "successfactors":
        careers = "https://jobs.example.org/go/All-Jobs/2697117/"
    plan = job_check.plan_check(target(system, careers=careers, apply=apply))
    assert (plan.system, plan.url, plan.validated) == (system, apply, False)
    assert plan.host == apply.split("/")[2]
    if system == "sites":
        assert (plan.fixed_limit, plan.needs_lock) == (None, False)


def test_limits_follow_the_fetched_host():
    plan = job_check.plan_check(target("lever", apply="https://jobs.unicef.org/jobs/123456"))
    assert (plan.system, plan.validated, plan.fixed_limit, plan.needs_lock, plan.group) == (
        "lever", False, 3, True, None)


# --- verdicts on excerpts ------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(n for n in CASES if n.endswith("_open")))
def test_open_excerpts(name):
    result = case(name)
    assert (result.verdict, result.outcome, result.link_status) == ("open", "fetched", "ok")
    assert result.fetched is True and result.status == 200


@pytest.mark.parametrize("name", sorted(n for n in CASES if "_closed" in n))
def test_closed_excerpts(name):
    result = case(name, board_exists=True)
    assert (result.verdict, result.outcome) == ("closed", "fetched")
    assert result.link_status == ("hard_404" if CASES[name]["status"] == 404 else "soft_404")


def test_every_trial_system_has_an_open_excerpt():
    covered = {n.split("_")[0] for n in CASES if n.endswith("_open")}
    assert covered == set(ADDRESSES) - {"un", "oracle", "icims"}


def test_lever_noindex_is_unknown():
    result = case("lever_noindex")
    assert (result.verdict, result.reason) == ("unknown", "lever_noindex")


def test_un_shell_is_unknown():
    assert case("un_shell").verdict == "unknown"


def test_icims_open():
    t = target("icims", title="Youth Career Navigator")
    assert classify(t, fixture("icims_open.html")).verdict == "open"


@pytest.mark.parametrize("system", sorted(set(ADDRESSES) - {"un", "oracle"}))
@pytest.mark.parametrize("status", [404, 410])
def test_404_and_410_close(system, status):
    result = classify(target(system), status=status, board_exists=True)
    assert (result.verdict, result.outcome, result.link_status, result.status) == (
        "closed", "fetched", "hard_404", status)


@pytest.mark.parametrize("system", sorted(set(ADDRESSES) - {"un"}))
def test_200_without_evidence_is_unknown(system):
    result = classify(target(system), page(title="Careers", body=FILLER))
    assert (result.verdict, result.outcome, result.link_status) == (
        "unknown", "fetched", "inconclusive")


@pytest.mark.parametrize("status,headers,body", [
    (401, {}, ""), (403, {}, ""), (429, {}, ""), (202, {}, ""),
    (202, {"x-amzn-waf-action": "challenge"}, ""),
    (200, {"cf-mitigated": "challenge"}, page(title=TITLE)),
    (200, {}, page(title="Just a moment...")),
    (503, {"cf-mitigated": "challenge"}, ""),
])
def test_refusals(status, headers, body):
    result = classify(target(), body, status, headers=headers)
    assert (result.verdict, result.outcome, result.link_status) == (
        "unknown", "refused", "inconclusive")


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_5xx_is_network(status):
    result = classify(target(), status=status)
    assert (result.verdict, result.outcome) == ("unknown", "network")


@pytest.mark.parametrize("status", [301, 400, 405, 451])
def test_odd_status_is_unknown(status):
    result = classify(target(), page(title=TITLE), status)
    assert (result.verdict, result.outcome) == ("unknown", "fetched")


# --- evidence ------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [
    page(head=ld(TITLE)),
    page(title=f"{TITLE} | Acme"),
    page(head=f'<meta property="og:title" content="{TITLE}">'),
    page(body=f"<h1>{TITLE}</h1>"),
    page(head='<script type="application/ld+json">{"@graph": [{"@type": ["JobPosting"], '
              f'"title": "{TITLE}"}}]}}</script>'),
    page(head='<script type="application/ld+json">{"@type": "JobPosting", '
              f'"title": "{TITLE}", }}</script>'),
])
def test_each_kind_of_evidence(body):
    assert classify(target(), body).verdict == "open"


@pytest.mark.parametrize("body", [
    page(body=FILLER),
    page(title="Careers", body=f"<h2>{TITLE}</h2><h3>{TITLE}</h3>{FILLER}"),
    page(title="Careers", body=f"<p>{TITLE}</p>{FILLER}"),
    page(title="Finance Director", body=FILLER),
    page(head=ld(TITLE) + ld("Driver") + ld("Cook")),
    json.dumps({"title": TITLE}),
    "",
])
def test_no_evidence(body):
    assert classify(target(), body).verdict == "unknown"


def test_empty_stored_title_is_never_open():
    assert classify(target(title=""), page(title=TITLE)).verdict == "unknown"


def test_loose_title_matching():
    t = target(title="Chargé(e) de Suivi & Évaluation")
    assert classify(t, page(title="Charge(e) de suivi and evaluation - Acme")).verdict == "open"
    t = target(title="Regional Communications Coordinator")
    assert classify(t, page(title="Regional Communication Coordinator")).verdict == "open"


def test_very_long_heading_is_bounded():
    body = page(body="<h1>" + "word " * 50000 + "</h1>")
    assert classify(target(), body).verdict == "unknown"


# --- closed phrases ------------------------------------------------------------------------


@pytest.mark.parametrize("phrase", [
    "Sorry, this position has been filled.",
    "This job is no longer available",
    "We are no longer accepting applications.",
    "Applications for this role are now closed.",
    "Unfortunately the vacancy you selected has now closed.",
    "Cette offre n'est plus disponible",
    "Esta oferta ya no está disponible",
])
def test_closed_phrases(phrase):
    result = classify(target("teamtailor"), page(title=TITLE, body=f"<p>{phrase}</p>"))
    assert (result.verdict, result.reason, result.link_status) == (
        "closed", "closed_phrase", "soft_404")


@pytest.mark.parametrize("phrase", [
    *(f"Applications are reviewed {word} the position is filled."
      for word in ("until", "till", "'til", "once", "when", "before", "after", "if")),
    "Once the position has been filled, we will notify candidates.",
    "We keep your details until this job posting has expired.",
    "If the application has closed, contact us.",
    "If applications are closed, contact us.",
    "This position is not open to external candidates.",
    "This position is not open for job share.",
    "This role is not available for remote work.",
    "This role is not available to candidates abroad.",
    "Unfortunately, this position is not available to candidates requiring sponsorship.",
    "Sorry, we review applications for this position until the position is filled.",
])
def test_conditional_wording_is_not_a_closed_notice(phrase):
    body = page(title=TITLE, body=f"<p>{phrase}</p>")
    assert classify(target("jobvite"), body).verdict == "open"
    later = page(title=TITLE, body=f"<p>{phrase}</p><p>This job is closed.</p>")
    assert classify(target("jobvite"), later).reason == "closed_phrase"


@pytest.mark.parametrize("phrase", [
    "This job is not available.",
    "This position is not open.",
    "This position is not available anymore.",
    "This job is no longer open for applications.",
    "This job is not available for applications.",
    "This job is not available for application.",
    "This job is not available to view.",
    "This job is not open for applications.",
    "Unfortunately the vacancy you selected is not available.",
    "Unfortunately this position is not available for applications.",
])
def test_plain_unavailability_still_closes(phrase):
    body = page(title=TITLE, body=f"<p>{phrase}</p>")
    assert classify(target("jobvite"), body).reason == "closed_phrase"


def test_closed_phrase_beyond_8000_characters():
    body = page(title=TITLE, body=FILLER * 60 + "<p>This position has been filled.</p>")
    assert body.index("has been filled") > 30000
    assert classify(target("successfactors"), body).verdict == "closed"


def test_closed_phrase_in_a_script_is_ignored():
    body = page(title=TITLE, body="<script>var m = 'This job is closed';</script>")
    assert classify(target(), body).verdict == "open"


def test_not_found_heading():
    result = classify(target(), page(title="Page not found", body=FILLER))
    assert (result.verdict, result.link_status) == ("closed", "soft_404")


@pytest.mark.parametrize("control", [
    '<a href="/apply/1">Apply</a>',
    '<a class="btn apply dialogApplyBtn" href="/talentcommunity/apply/1/">Apply now »</a>',
    '<a class="apply dialogApplyBtn" href="/talentcommunity/apply/1/">Jetzt bewerben</a>',
    "<button><span>Apply for this job</span></button>",
    '<a href="#" onclick="open()">Apply</a>',
    '<input type="submit" value="Submit application">',
    "<button>Postuler à ce poste</button>",
    '<a href="/x">Postúlate</a>',
    '<div role="button">Apply online</div>',
    '<a href="/jobs/123-officer/applications/new?x=1">Go</a>',
])
def test_closed_phrase_beside_apply_is_unknown(control):
    body = page(title=TITLE, body=f"<p>This position is closed.</p>{control}")
    result = classify(target("successfactors"), body)
    assert (result.verdict, result.reason) == ("unknown", "closed_with_apply")


@pytest.mark.parametrize("control", [
    '<a href="/how-to-apply">How to Apply</a>',
    '<a href="/content/process">Application process</a>',
    '<a href="/acme/apply">General Application</a>',
    '<a class="jv-button-apply-later">Apply Later</a>',
    '<a href="/faq">Applying and FAQs</a>',
    "<button disabled>Apply</button>",
    '<button aria-disabled="true">Apply now</button>',
    "<p>Apply now</p>",
    '<a href="/jobs/officer/apply">Go</a>',
    '<div data-call-to-action--form-kind-value="form"></div>',
])
def test_controls_that_are_not_a_live_apply(control):
    body = page(title=TITLE, body=f"<p>This position is closed.</p>{control}")
    assert classify(target("successfactors"), body).verdict == "closed"


def test_sites_apply_block_counts_as_a_live_apply():
    c = CASES["sites_open"]
    t = target("sites", title=c["title"], apply=c["apply"], careers=c["careers"])
    body = fixture(c["file"]).replace("</body>", "<p>This position is closed.</p></body>")
    result = classify(t, body)
    assert (result.verdict, result.reason) == ("unknown", "closed_with_apply")
    assert classify(t, body.replace("apply_url", "form")).verdict == "closed"


def test_overlong_href_is_skipped():
    link = '<a href="/{}/123/apply">Go</a>'
    notice = "<p>This position is closed.</p>"
    short = page(title=TITLE, body=notice + link.format("a" * 100))
    assert classify(target(), short).reason == "closed_with_apply"
    long = page(title=TITLE, body=notice + link.format("a" * 2000))
    assert classify(target(), long).reason == "closed_phrase"
    crafted = page(body=notice + f'<a href="/{"a1" * 200000}">x</a>')
    started = time.monotonic()
    assert classify(target(), crafted).verdict == "closed"
    assert time.monotonic() - started < 10


def test_postings_compared_are_capped(monkeypatch):
    from contracts import job_check_page

    seen = []
    real = job_check_page.title_matches

    def counting(title, candidate):
        seen.append(candidate)
        return real(title, candidate)

    monkeypatch.setattr(job_check_page, "title_matches", counting)
    items = [{"@type": "JobPosting", "title": f"Driver {n}"} for n in range(500)]
    body = page(head=f'<script type="application/ld+json">{json.dumps(items)}</script>',
                title=TITLE)
    result = classify(target(), body)
    assert (result.verdict, result.reason) == ("unknown", "many_postings")
    assert len(seen) <= 20
    seen.clear()
    result = classify(target(), body, final="https://example.org/moved/x")
    assert (result.verdict, result.reason) == ("unknown", "redirect_other")
    assert len(seen) <= 20


def test_broken_posting_data_is_bounded():
    raw = "JobPosting " + '"title":"\\' * 20000
    body = page(head=f'<script type="application/ld+json">{raw}</script>', title=TITLE)
    started = time.monotonic()
    assert classify(target(), body).verdict == "open"
    assert time.monotonic() - started < 10


# --- redirects -----------------------------------------------------------------------------

SF = "https://jobs.example.org"


@pytest.mark.parametrize("final,verdict,reason", [
    (f"{SF}/job/Paris-Officer/1381923455/", "open", "title"),
    (f"{SF}/job/Paris-New-Title/1381923455", "open", "title"),
    (f"{SF}/errorpage/?errortype=Exception", "unknown", "redirect_fault"),
    (f"{SF}/errorpage/?errortype=500", "unknown", "redirect_fault"),
    (f"{SF}/error/500", "unknown", "redirect_fault"),
    (f"{SF}/errorpage/503", "unknown", "redirect_fault"),
    (f"{SF}/error?code=503", "unknown", "redirect_fault"),
    (f"{SF}/Error.aspx?aspxerrorpath=/job/Paris-Officer/1381923455", "unknown",
     "redirect_fault"),
    (f"{SF}/search/?error=500", "unknown", "redirect_fault"),
    (f"{SF}/errorpage/?errortype=404", "closed", "redirect_error"),
    (f"{SF}/error/404?code=500", "closed", "redirect_error"),
    (f"{SF}/errorpage/", "closed", "redirect_error"),
    (f"{SF}/search/?error=404", "closed", "redirect_error"),
    (f"{SF}/brand/job/Paris-Officer/1381923455?expired=true", "unknown", "error_keeps_job"),
    (f"{SF}/job-not-found?from=1381923455", "unknown", "error_keeps_job"),
    (f"{SF}/404", "closed", "redirect_error"),
    (f"{SF}/job-not-found", "closed", "redirect_error"),
    (f"{SF}/search/?error=true", "closed", "redirect_error"),
    (f"{SF}/search/", "closed", "redirect_listing"),
    (f"{SF}/", "closed", "redirect_listing"),
    (f"{SF}/careers", "closed", "redirect_listing"),
    (f"{SF}/login?next=/x", "unknown", "redirect_login"),
    (f"{SF}/maintenance.html", "unknown", "redirect_login"),
    (f"{SF}/content/About-Us/", "unknown", "redirect_other"),
    # Markers count only as whole segments.
    (f"{SF}/content/error-handling-team", "unknown", "redirect_other"),
    (f"{SF}/content/4040-road", "unknown", "redirect_other"),
    (f"{SF}/content/closed-loop-recycling", "unknown", "redirect_other"),
    (f"{SF}/content/associate-author", "unknown", "redirect_other"),
    (f"{SF}/content/about?terror=true", "unknown", "redirect_other"),
])
def test_redirect_kinds(final, verdict, reason):
    result = classify(target("successfactors"), page(title=TITLE, body=FILLER), final=final)
    assert (result.verdict, result.reason) == (verdict, reason)


def test_redirect_elsewhere_with_one_matching_posting_is_open():
    result = classify(target("successfactors"), page(head=ld(TITLE)), final=f"{SF}/moved/x")
    assert result.verdict == "open"


def test_short_bamboohr_id_kept_on_redirect():
    t = target("bamboohr")
    result = classify(t, page(title=TITLE), final="https://acme.bamboohr.com/jobs/view.php?id=56")
    assert result.verdict == "open"
    result = classify(t, page(title="BambooHR"), final="https://acme.bamboohr.com/careers")
    assert (result.verdict, result.reason) == ("closed", "redirect_listing")


UNICEF = "https://jobs.unicef.org"
SLUG = f"{UNICEF}/jobs/finance-officer-nairobi"


@pytest.mark.parametrize("system,apply,final", [
    ("ashby", None, f"https://acme.org/careers?ashby_jid={UUID}"),
    ("lever", None, f"https://acme.org/careers?lever-job={UUID.upper()}"),
    ("jobvite", None, "https://acme.org/careers?p=job/oUbcBfwC"),
    ("eploy", None, "https://careers.example.org.uk/vacancies/apply.aspx?VacancyID=13573"),
    ("successfactors", None, f"{SF}/job?career_job_req_id=1381923455"),
    ("sites", SLUG, f"{SLUG}/apply"),
    ("sites", SLUG, f"{UNICEF}/en/jobs/finance-officer-nairobi"),
    ("sites", None, f"{UNICEF}/jobs/123456/apply"),
])
def test_redirect_that_keeps_the_job(system, apply, final):
    result = classify(target(system, apply=apply), page(title=TITLE), final=final)
    assert (result.verdict, result.reason) == ("open", "title")


@pytest.mark.parametrize("system,apply,final", [
    ("eploy", None, "https://careers.example.org.uk/vacancies/apply.aspx?VacancyID=135730"),
    ("bamboohr", None, "https://acme.org/careers?page=56"),
    ("sites", SLUG, f"{SLUG}-2/apply"),
    ("sites", SLUG, f"{UNICEF}/jobs/search"),
])
def test_redirect_that_drops_the_job(system, apply, final):
    result = classify(target(system, apply=apply), page(title=TITLE), final=final)
    assert (result.verdict, result.reason) == ("closed", "redirect_listing")


def test_listing_redirect_with_one_matching_posting_is_unknown():
    t, final = target("successfactors"), f"{SF}/careers"
    result = classify(t, page(head=ld(TITLE)), final=final)
    assert (result.verdict, result.reason) == ("unknown", "listing_with_posting")
    for head in (ld("Finance Director"), ld(TITLE) + ld("Finance Director")):
        assert classify(t, page(head=head), final=final).reason == "redirect_listing"


def test_listing_redirect_ignores_other_jobs_apply_controls():
    body = page(title="Jobs", body='<a href="/x/apply">Apply</a>')
    assert classify(target("successfactors"), body, final=f"{SF}/search/").verdict == "closed"


def test_query_id_dropped():
    t = target("taleo")
    plan = dataclasses.replace(job_check.plan_check(t), validated=True)
    final = f"{TALEO}/searchResults?org=ACME&cws=37"
    assert classify(t, page(title="Career Center"), final=final, plan=plan).verdict == "closed"
    same = f"{TALEO}/viewRequisition?rid=971&cws=37&org=ACME"
    assert classify(t, page(title=TITLE), final=same, plan=plan).verdict == "open"


# --- system rules --------------------------------------------------------------------------


def test_workday_posting_unavailable():
    flag = "<script>window.workday = { postingAvailable: false };</script>"
    result = classify(target("workday"), page(body=flag))
    assert (result.verdict, result.reason) == ("closed", "workday_unavailable")
    assert classify(target("workday"), page(head=ld(TITLE), body=flag)).verdict == "open"
    assert classify(target("lever"), page(body=flag)).verdict == "unknown"


def test_noindex_only_matters_on_lever():
    body = page(head='<meta content="noindex, nofollow" name="robots">', title=TITLE)
    assert classify(target("lever"), body).verdict == "unknown"
    assert classify(target("ashby"), body).verdict == "open"
    assert classify(target("lever"), page(title=TITLE),
                    headers={"X-Robots-Tag": "noindex"}).verdict == "unknown"


def csod(status, title=TITLE):
    return json.dumps({"status": 0, "data": {"displayTitle": title,
                                             "requisitionStatusId": status}})


@pytest.mark.parametrize("body,verdict", [
    (csod(2), "open"), (csod(3), "closed"), (csod(4), "closed"),
    (csod(2, "Finance Director"), "unknown"), (csod(1), "unknown"), (csod(5), "unknown"),
    (csod(None), "unknown"), (csod("3"), "unknown"), ('{"data": []}', "unknown"),
    ("not json", "unknown"), (page(title=TITLE), "unknown"),
])
def test_cornerstone_status(body, verdict):
    assert classify(target("cornerstone"), body).verdict == verdict


def gh(title=TITLE, job_id=5064150007, **extra):
    return json.dumps({"id": job_id, "title": title, **extra})


def test_greenhouse_api():
    t = target("greenhouse")
    assert classify(t, gh()).verdict == "open"
    assert classify(t, gh("Finance Director")).verdict == "unknown"
    assert classify(t, gh(job_id=1)).verdict == "unknown"
    assert classify(t, gh("Finance Director", location={"name": TITLE})).verdict == "unknown"
    assert classify(t, page(title=TITLE)).verdict == "unknown"
    moved = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
    assert classify(t, gh(), final=moved).verdict == "unknown"


def test_greenhouse_404_needs_the_board():
    t = target("greenhouse")
    assert classify(t, status=404).verdict == "unknown"
    assert classify(t, status=404, board_exists=False).verdict == "unknown"
    assert classify(t, status=404, board_exists=True).verdict == "closed"
    recent = target("greenhouse", recent=True)
    assert classify(recent, status=404).verdict == "closed"
    assert classify(recent, status=404, board_exists=False).verdict == "unknown"


def test_oracle_detail():
    t = target("oracle", title="Senior Planning Officer")
    assert classify(t, fixture("oracle_open.json")).verdict == "open"
    missing = classify(t, fixture("oracle_missing.json"))
    assert (missing.verdict, missing.reason) == ("unknown", "oracle_missing")
    assert classify(t, fixture("oracle_open.json").replace("22044", "1")).verdict == "unknown"
    assert classify(target("oracle"), fixture("oracle_open.json")).verdict == "unknown"
    assert classify(t, status=404).verdict == "unknown"


# --- unvalidated systems -------------------------------------------------------------------


@pytest.mark.parametrize("system", UNVALIDATED_PAGES)
def test_unvalidated_systems(system):
    t = target(system)
    root = "/".join(t.apply_url.split("/")[:3])
    assert classify(t, page(title=TITLE)).verdict == "open"
    assert classify(t, status=404).verdict == "closed"
    assert classify(t, page(title=TITLE, body="<p>This job is closed.</p>")).verdict == "unknown"
    assert classify(t, page(title="Page not found")).verdict == "unknown"
    assert classify(t, page(title=TITLE), final=f"{root}/404").verdict == "unknown"
    assert classify(t, page(title=TITLE), final=f"{root}/").verdict == "unknown"


def test_a_system_dropped_from_validation_keeps_only_404():
    for system, body in (("cornerstone", csod(3)),
                         ("workday", page(body="<script>x={postingAvailable: false}</script>"))):
        t = target(system)
        plan = dataclasses.replace(job_check.plan_check(t), validated=False)
        assert classify(t, body, plan=plan).verdict == "unknown"
        assert classify(t, status=404, plan=plan).verdict == "closed"


# --- results without a fetch ---------------------------------------------------------------


def test_fixed_results():
    result = job_check.no_fetch_result(job_check.plan_check(target("un")))
    assert (result.verdict, result.outcome, result.fetched, result.link_status) == (
        "unknown", "no_fetch", False, "inconclusive")
    result = job_check.superseded_result()
    assert (result.verdict, result.outcome, result.reason, result.fetched) == (
        "closed", "no_fetch", "superseded", False)


# --- superseded copies ---------------------------------------------------------------------

SAME = {
    "greenhouse": ("https://boards.greenhouse.io/acme/jobs/5064150007?gh_jid=5064150007",
                   "https://job-boards.greenhouse.io/acme/jobs/5064150008"),
    "workable": ("https://apply.workable.com/acme/j/ABCDEF1234/apply/",
                 "https://apply.workable.com/acme/j/ABCDEF1235"),
    "lever": (f"https://jobs.lever.co/acme/{UUID}/apply",
              f"https://jobs.lever.co/acme/{UUID[:-1]}0"),
    "workday": ("https://acme.wd5.myworkdayjobs.com/External/job/Rome/New-Title_R12345",
                "https://acme.wd5.myworkdayjobs.com/External/job/Geneva/Officer_R12345-1"),
    "successfactors": ("https://jobs.example.org/job/Paris-New-Title/1381923455/",
                       "https://jobs.example.org/job/Paris-Officer/1381923456"),
    "jazzhr": ("https://acme.applytojob.com/apply/wN5CpHca6J/New-Title",
               "https://acme.applytojob.com/apply/wN5CpHca6K/Officer"),
    "eploy": ("https://careers.example.org.uk/vacancies/13573/new-title.html",
              "https://careers.example.org.uk/vacancies/13574/shop-manager.html"),
    "cornerstone": ("https://projecthope.csod.com/ux/ats/careersite/2/home/requisition/2010",
                    "https://projecthope.csod.com/ux/ats/careersite/2/home/requisition/2011"),
    "un": ("https://careers.un.org/jobSearchDescription/123456?language=fr",
           "https://careers.un.org/jobSearchDescription/123457?language=en"),
}


def row(job_id, url, days_ago):
    return job_check.CopyRow(job_id, url, NOW - timedelta(days=days_ago))


def superseded(system, others, url=None, days_ago=10):
    return job_check.find_superseded(system, row("old", url or ADDRESSES[system][1], days_ago),
                                     others, now=NOW)


@pytest.mark.parametrize("system", sorted(SAME))
def test_superseded_per_system(system):
    same, different = SAME[system]
    assert job_check.employer_job_id(system, ADDRESSES[system][1])
    assert superseded(system, [row("new", same, 1)]) == "new"
    assert superseded(system, [row("new", different, 1)]) is None


@pytest.mark.parametrize("system,other", [
    ("greenhouse", "https://job-boards.greenhouse.io/other/jobs/5064150007"),
    ("workable", "https://apply.workable.com/other/j/ABCDEF1234"),
    ("lever", f"https://jobs.lever.co/other/{UUID}"),
    ("workday", "https://other.wd5.myworkdayjobs.com/External/job/Geneva/Officer_R12345"),
    ("successfactors", "https://jobs.other.org/job/Paris-Officer/1381923455"),
    ("jazzhr", "https://other.applytojob.com/apply/wN5CpHca6J/Officer"),
    ("eploy", "https://careers.other.org.uk/vacancies/13573/shop-manager.html"),
    ("cornerstone", "https://other.csod.com/ux/ats/careersite/2/home/requisition/2010"),
])
def test_identifiers_include_the_employer(system, other):
    assert superseded(system, [row("new", other, 1)]) is None


@pytest.mark.parametrize("system", sorted(set(ADDRESSES) - set(SAME)))
def test_no_identifier_for_other_systems(system):
    url = ADDRESSES[system][1]
    assert job_check.employer_job_id(system, url) is None
    assert superseded(system, [row("new", url, 1)]) is None


def test_distinct_taleo_rids_never_match():
    url = ADDRESSES["taleo"][1]
    other = [row("new", url.replace("rid=971", "rid=972"), 1)]
    for system in ["taleo", *SAME]:
        assert superseded(system, other, url=url) is None


@pytest.mark.parametrize("system", sorted(SAME))
def test_no_path_fallback(system):
    url = "https://example.org/careers/some-role"
    assert job_check.employer_job_id(system, url) is None
    assert superseded(system, [row("new", url, 1)], url=url) is None


def test_greenhouse_employer_domain_identifier():
    a = "https://example.org/careers/?gh_jid=7760602"
    b = "https://example.org/jobs?gh_jid=7760602&gh_jid=7760602"
    assert superseded("greenhouse", [row("new", b, 1)], url=a) == "new"
    c = "https://example.org/jobs?gh_jid=7760603"
    assert superseded("greenhouse", [row("new", c, 1)], url=a) is None


def test_workday_identifier_shapes():
    base = "https://wri.wd501.myworkdayjobs.com/WRI/job/Hague/"
    a = job_check.employer_job_id("workday", base + "Analyst-_2026-JR100617")
    assert a and a == job_check.employer_job_id("workday", base + "Other_2026-JR100617")
    assert job_check.employer_job_id("workday", base + "No-Identifier") is None


def test_superseded_timing():
    url = ADDRESSES["lever"][1]
    assert superseded("lever", [row("new", url, 7)]) == "new"
    assert superseded("lever", [row("new", url, 7.01)]) is None
    assert superseded("lever", [row("new", url, 3)], days_ago=3) is None
    assert superseded("lever", [row("new", url, 4)], days_ago=3) is None
    assert superseded("lever", [row("old", url, 1)]) is None
    assert superseded("lever", [row("a", url, 3), row("b", url, 1), row("c", url, 2)]) == "b"
    assert superseded("lever", iter([row("new", url, 1)])) == "new"


def test_canonical_link_is_not_used():
    body = page(head='<link rel="canonical" href="https://jobs.unicef.org/jobs/999">'
                + ld(TITLE))
    assert classify(target("sites"), body).verdict == "open"


def test_fixtures_are_small_and_clean():
    files = list(FIXTURES.iterdir())
    assert sum(f.stat().st_size for f in files) < 100_000
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", text), f.name
        assert "hiringManager" not in text
