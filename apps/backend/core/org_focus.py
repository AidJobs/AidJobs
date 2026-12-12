"""Organisation focus library (sector coverage plan §3.2 / Package 2).

Fixed lists in code (contract §5). Keyed by stable sources.id first, else a
normalised organisation / source display name. No database columns; no AI.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from core.browse_sectors import BROWSE_SECTOR_SET, normalise_sector_token

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s&]+", re.UNICODE)


@dataclass(frozen=True)
class OrgFocusProfile:
    """One employer / careers-site focus profile."""

    org_sectors: tuple[str, ...]  # browse labels and/or fine domains (1–3)
    org_sdgs: tuple[int, ...]  # 0–3
    evidence: str
    confidence: str  # high | medium
    # Optional stable sources.id; lookup also indexes normalised names.
    source_id: Optional[str] = None
    names: tuple[str, ...] = ()


def normalise_org_key(name: str) -> str:
    """Stable key for name fallback lookup."""
    text = (name or "").casefold().replace("\u2019", "'")
    text = _PUNCT_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    # Drop common legal / branding noise after first meaningful tokens.
    for suffix in (
        " international",
        " worldwide",
        " foundation",
        " inc",
        " ltd",
        " limited",
        " gmbh",
        " org",
        " the",
    ):
        if text.endswith(suffix) and len(text) > len(suffix) + 2:
            # Keep "clinton foundation" etc.; only strip trailing "inc/ltd".
            if suffix.strip() in {"inc", "ltd", "limited", "gmbh"}:
                text = text[: -len(suffix)].strip()
    if text.startswith("the "):
        text = text[4:]
    return text


def _validate_profile(profile: OrgFocusProfile) -> OrgFocusProfile:
    if profile.confidence not in ("high", "medium"):
        raise ValueError(f"bad confidence: {profile.confidence}")
    sectors = tuple(profile.org_sectors)
    if not (1 <= len(sectors) <= 3):
        raise ValueError(f"org_sectors must be 1–3, got {len(sectors)}")
    for token in sectors:
        if normalise_sector_token(token) is None and token not in BROWSE_SECTOR_SET:
            raise ValueError(f"unknown org sector token: {token}")
    if len(profile.org_sdgs) > 3:
        raise ValueError("org_sdgs cap is 3")
    for n in profile.org_sdgs:
        if not isinstance(n, int) or n < 1 or n > 17:
            raise ValueError(f"bad SDG number: {n}")
    if not (profile.evidence or "").strip():
        raise ValueError("evidence required for maintainers")
    return profile


def _p(
    *sectors: str,
    sdgs: tuple[int, ...] = (),
    evidence: str,
    confidence: str = "high",
    source_id: Optional[str] = None,
    names: tuple[str, ...] = (),
) -> OrgFocusProfile:
    return _validate_profile(
        OrgFocusProfile(
            org_sectors=sectors,
            org_sdgs=sdgs,
            evidence=evidence,
            confidence=confidence,
            source_id=source_id,
            names=names,
        )
    )


# Live sources as of Package 2 (39: ledger Live sources / read-only list 2 Dec 2026).
# Prefer browse-level for multi-mandate INGOs; commercial/mixed stay education/cultural.
_PROFILES: tuple[OrgFocusProfile, ...] = (
    _p(
        "Education",
        "Protection",
        "Humanitarian",
        sdgs=(4, 5, 16),
        evidence="unicef.org mission: children — education, protection, humanitarian response",
        source_id="9a421c9b-04f3-4928-9890-797cfdf8efd5",
        names=("UNICEF", "United Nations Children's Fund"),
    ),
    _p(
        "Humanitarian",
        "Protection",
        "Health",
        sdgs=(16, 3),
        evidence="icrc.org: impartial humanitarian protection and assistance in armed conflict",
        source_id="cdfe04d1-7de6-48af-bd08-51667a85b6bd",
        names=(
            "ICRC",
            "ICRC (or International Committee of the Red Cross)",
            "International Committee of the Red Cross",
        ),
    ),
    _p(
        "Humanitarian",
        "Food & agriculture",
        "Climate & nature",
        sdgs=(1, 2, 13),
        evidence="oxfam.org.uk: fight poverty and injustice; humanitarian programmes",
        source_id="8c331b1e-7ce0-4bfe-95a6-58772857fbf4",
        names=("Oxfam GB", "Oxfam"),
    ),
    _p(
        "Food & agriculture",
        "Climate & nature",
        sdgs=(2, 13),
        evidence="iita.org: agricultural research for food security in Africa",
        source_id="36620934-af59-4a8b-9663-874f1072712b",
        names=(
            "International Institute of Tropical Agriculture (IITA)",
            "IITA",
        ),
    ),
    _p(
        "Health",
        "Food & agriculture",
        "WASH & water",
        sdgs=(3, 6, 2),
        evidence="evidenceaction.org: deworming, safe water, agriculture evidence (EAII)",
        source_id="7a4f7997-b35f-4955-97dc-867f5dc34679",
        names=("Evidence Action", "EAII"),
    ),
    _p(
        "Humanitarian",
        "Evidence & learning",
        sdgs=(),
        evidence="impact-initiatives.org: REACH / humanitarian assessment and evidence",
        source_id="2377f432-5b46-4728-802a-cd0367b52385",
        names=("IMPACT Initiatives", "IMPACT"),
    ),
    _p(
        "Peace & governance",
        "Humanitarian",
        "Protection",
        sdgs=(16, 5),
        evidence="careers.un.org / UN Charter pillars: peace, human rights, development",
        source_id="9fb94e5b-cd64-4425-8ba4-c08494897051",
        names=("United Nations", "UN"),
        confidence="medium",
    ),
    _p(
        "Food & agriculture",
        "Economic opportunity",
        sdgs=(2, 8),
        evidence="oneacrefund.org: smallholder agriculture and farmer livelihoods in Africa",
        source_id="066d1ffa-f6bf-4499-b987-ae3399585cb8",
        names=("One Acre Fund",),
    ),
    _p(
        "Humanitarian",
        "Protection",
        "Food & agriculture",
        sdgs=(1, 2, 16),
        evidence="worldrelief.org: disaster response, refugees, community development",
        source_id="751a3e33-1426-49da-9e69-aaa1d5347f3c",
        names=("World Relief",),
    ),
    _p(
        "Food & agriculture",
        "Climate & nature",
        sdgs=(2, 13),
        evidence="cimmyt.org: maize and wheat research for food security",
        source_id="e78f8a6a-d4e0-4279-b1e2-af19d50cd46d",
        names=(
            "CIMMYT (International Maize and Wheat Improvement Center)",
            "CIMMYT",
        ),
    ),
    _p(
        "Education",
        "Protection",
        "Humanitarian",
        sdgs=(4, 16),
        evidence="street-child.org: education and protection for children in crisis",
        source_id="761cb33c-871e-49df-b809-4bf8ab5c1388",
        names=("Street Child",),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        sdgs=(1, 8),
        evidence="givedirectly.org: unconditional cash transfers to people in poverty",
        source_id="c7c6f46f-4aa0-449f-a5bc-363d21b77d9d",
        names=("GiveDirectly",),
    ),
    _p(
        "Economic opportunity",
        "Health",
        "Education",
        sdgs=(1, 3, 4),
        evidence="clintonfoundation.org: health, economic opportunity, and education initiatives",
        source_id="206267ce-57b3-44bc-acd0-048411207cb1",
        names=("Clinton Foundation",),
        confidence="medium",
    ),
    _p(
        "Evidence & learning",
        "Economic opportunity",
        "Peace & governance",
        sdgs=(),
        evidence="technopolis-group.com: policy research and evaluation for innovation and society",
        source_id="45def3de-16cf-40d5-98d1-18b5d21b3387",
        names=("Technopolis Group",),
        confidence="medium",
    ),
    _p(
        "Food & agriculture",
        "Climate & nature",
        "Economic opportunity",
        sdgs=(2, 13, 8),
        evidence="winrock.org: agriculture, environment, and economic opportunity programmes",
        source_id="f6aeae20-fab8-4719-9cd1-8bb056891322",
        names=("Winrock International", "Winrock"),
    ),
    _p(
        "Health",
        "Evidence & learning",
        sdgs=(3,),
        evidence="givewell.org: evidence-based charity evaluation focused on global health",
        source_id="7593b7e8-6f75-4d96-a3f1-9253b1b7bb9a",
        names=("GiveWell",),
    ),
    _p(
        "Health",
        "Humanitarian",
        sdgs=(3,),
        evidence="doctorswithoutborders.org / MSF USA: medical humanitarian action",
        source_id="f7ceb529-3a35-45e8-8958-c6753c4deefb",
        names=(
            "Médecins Sans Frontières USA (MSF USA)",
            "MSF USA",
            "Médecins Sans Frontières USA",
            "Doctors Without Borders",
        ),
    ),
    _p(
        "Climate & nature",
        "Evidence & learning",
        sdgs=(13, 12),
        evidence="cdp.net: environmental disclosure and climate data for markets and policy",
        source_id="be57b823-e7b4-49c4-8ca7-a985e676c4ad",
        names=("CDP Worldwide", "CDP"),
    ),
    _p(
        "WASH & water",
        "Health",
        sdgs=(6, 3),
        evidence="wateraid.org: water, sanitation and hygiene for the poorest communities",
        source_id="c04b8ac0-db05-4826-bd2e-2defcd5bdf2b",
        names=("WaterAid",),
    ),
    _p(
        "Health",
        "Humanitarian",
        sdgs=(3,),
        evidence="villagereach.org: health supply chains and last-mile delivery systems",
        source_id="9ac64e0b-2301-486c-adb2-2e574fb0c0ef",
        names=("VillageReach",),
    ),
    _p(
        "Food & agriculture",
        "Humanitarian",
        sdgs=(2,),
        evidence="wck.org: meals in response to humanitarian crises",
        source_id="471d373e-b57e-4f6a-86ca-1f1c46e58e11",
        names=("World Central Kitchen",),
    ),
    _p(
        "Food & agriculture",
        "Climate & nature",
        sdgs=(2, 14),
        evidence="worldfishcenter.org: aquatic food systems and fisheries research",
        source_id="ea96cef8-d2fa-4ff7-80b5-4fed10da8953",
        names=("WorldFish",),
    ),
    _p(
        "Humanitarian",
        "Peace & governance",
        sdgs=(16,),
        evidence="halotrust.org: mine clearance and weapons & ammunition management",
        source_id="0de1dc80-27b3-4cc9-9dec-182062b4746e",
        names=("The Halo Trust", "HALO Trust"),
    ),
    _p(
        "Health",
        "Education",
        "Evidence & learning",
        sdgs=(3, 4),
        evidence="chanzuckerberg.com: science, education, and community health initiatives",
        source_id="4dd687dc-9e36-4a83-8b72-5fde37bd31af",
        names=("Chan Zuckerberg Initiative", "CZI"),
        confidence="medium",
    ),
    _p(
        "Protection",
        "Peace & governance",
        sdgs=(16, 5),
        evidence="hrw.org: investigate and report on human rights abuses worldwide",
        source_id="f4d73850-d8bb-4be9-b57c-4616f3af64a8",
        names=("Human Rights Watch", "HRW"),
    ),
    _p(
        "Food & agriculture",
        "Climate & nature",
        sdgs=(2, 12),
        evidence="enveritas.org: verify sustainable coffee/cocoa production and farmer livelihoods",
        source_id="038bf486-c057-4d46-8970-7b02748a55d6",
        names=("Enveritas",),
    ),
    _p(
        "Health",
        sdgs=(3,),
        evidence="resolvetosavelives.org: prevent epidemics and cardiovascular disease",
        source_id="aec476c0-caca-4fb6-ace5-6406de421e92",
        names=("Resolve to Save Lives",),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        "Evidence & learning",
        sdgs=(8, 16),
        evidence="omidyar.com: equity-oriented investment and governance / tech & society",
        source_id="16c0b349-0c8e-44d4-85c8-d69df1726fb3",
        names=("Omidyar Network",),
        confidence="medium",
    ),
    _p(
        "Humanitarian",
        "Protection",
        "Food & agriculture",
        sdgs=(1, 2, 16),
        evidence="trocaire.org: overseas development and humanitarian justice programmes",
        source_id="02d2399f-0f50-4b62-a67a-8793f373fccd",
        names=("Trócaire", "Trocaire"),
    ),
    _p(
        "Climate & nature",
        "Food & agriculture",
        sdgs=(13, 15, 14),
        evidence="nature.org: conserve lands and waters; climate and biodiversity",
        source_id="f9c7b2f3-388e-4fd3-a5ea-601f3453b340",
        names=("Nature Conservancy", "The Nature Conservancy", "TNC"),
    ),
    _p(
        "Climate & nature",
        "Economic opportunity",
        "Evidence & learning",
        sdgs=(13, 7, 11),
        evidence="wri.org: research and solutions for climate, energy, cities, and forests",
        source_id="6f6fcfe8-fdff-4407-a905-d522e660903e",
        names=("World Resources Institute", "WRI"),
    ),
    _p(
        "Humanitarian",
        "Protection",
        "Food & agriculture",
        sdgs=(1, 2, 16),
        evidence="cwsglobal.org: refugees, disaster response, and development",
        source_id="e9b86c44-5ed2-4a61-9065-c9f901e44bfc",
        names=("Church World Service", "CWS"),
    ),
    _p(
        "Protection",
        "Education",
        "Humanitarian",
        sdgs=(1, 4, 16),
        evidence="sos-childrensvillages.org: care and education for children without parental care",
        source_id="f3e90402-b0a4-4c73-8fa8-e75c05aa17c8",
        names=("SOS Children's Villages", "SOS Children's Villages International"),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        "Education",
        sdgs=(8, 9, 4),
        evidence="isdb.org: multilateral development finance for member countries",
        source_id="8a9babaa-b251-4e38-8929-445a47d58ffe",
        names=("Islamic Development Bank", "IsDB"),
    ),
    _p(
        "Education",
        sdgs=(4,),
        evidence="britishcouncil.org: cultural relations and education (no invented SDGs)",
        source_id="a2a7dcea-2353-4434-8bf8-3b5bacd562bd",
        names=("British Council",),
    ),
    _p(
        "Protection",
        "Education",
        "Humanitarian",
        sdgs=(5, 4, 16),
        evidence="plancanada.ca / Plan International: girls' rights, education, protection",
        source_id="ca8b42eb-c84d-42b0-ac34-687b68e18fc8",
        names=("Plan International Canada Inc.", "Plan International Canada"),
    ),
    _p(
        "Protection",
        "Education",
        "Humanitarian",
        sdgs=(5, 4, 16),
        evidence="plan-international.org: advance children's rights and equality for girls",
        source_id="f6a5a300-dac3-4377-a952-66cbbcb7b543",
        names=("Plan International",),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        "Climate & nature",
        sdgs=(8, 9, 13),
        evidence="ebrd.com: development bank for market economies and sustainable transition",
        source_id="f8a45a26-aaa6-480f-8f4d-17a14eceb433",
        names=(
            "European Bank for Reconstruction and Development",
            "EBRD",
        ),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        "Climate & nature",
        sdgs=(8, 11, 13),
        evidence="coebank.org: CEB — social and sustainable investment",
        source_id="f64f096f-e297-47db-8c6d-b4399a170b5e",
        names=(
            "Council of Europe Development Bank",
            "CEB",
        ),
    ),
    _p(
        "Humanitarian",
        "Health",
        "Protection",
        sdgs=(3, 1, 10),
        evidence=(
            "redcross.org.uk: British Red Cross — emergency response, health, "
            "and support for people in crisis in the UK and internationally"
        ),
        source_id="424b4446-1929-4abd-b433-d1f432a90b6b",
        names=("British Red Cross",),
    ),
    _p(
        "Humanitarian",
        "Economic opportunity",
        "Climate & nature",
        sdgs=(1, 11, 13),
        evidence=(
            "acted.org: ACTED — humanitarian relief, recovery, and development "
            "across crisis-affected countries"
        ),
        source_id="47d26484-5ef6-459a-a9b2-913e090e8049",
        names=("ACTED",),
    ),
    _p(
        "Humanitarian",
        "Education",
        "Protection",
        sdgs=(1, 4, 16),
        evidence=(
            "avsi.org: Fondazione AVSI — development cooperation with focus on "
            "education, protection, and humanitarian response"
        ),
        source_id="198e6312-cbcc-4d89-a6cd-4b325e14e56f",
        names=("Fondazione AVSI", "AVSI"),
    ),
    _p(
        "Humanitarian",
        "Protection",
        "Education",
        sdgs=(1, 4, 16),
        evidence=(
            "worldvision.com.au: World Vision Australia — child-focused "
            "humanitarian and development programmes"
        ),
        source_id="8abb2d91-f6be-4cb1-afd5-df9b90d1a30b",
        names=("World Vision Australia",),
    ),
    _p(
        "Climate & nature",
        "Economic opportunity",
        "WASH & water",
        sdgs=(6, 8, 13),
        evidence=(
            "helvetas.org: Helvetas — rural development, water, and climate "
            "resilience with partner organisations"
        ),
        source_id="64c4be70-c3c5-4520-a428-c41e4ce34b99",
        names=("Helvetas",),
    ),
    _p(
        "Health",
        "Humanitarian",
        "Protection",
        sdgs=(3, 1, 16),
        evidence=(
            "medecinsdumonde.org: Médecins du Monde — medical humanitarian "
            "care and advocacy for people in crisis"
        ),
        source_id="e3289d0b-51c4-48ba-83e9-cfdd698ecbcb",
        names=("Médecins du Monde", "MdM", "Medecins du Monde"),
    ),
    _p(
        "Economic opportunity",
        "Evidence & learning",
        sdgs=(1, 8, 9),
        evidence=(
            "microsave.net: MicroSave Consulting — inclusive finance and "
            "digital financial services advisory"
        ),
        source_id="63aa4748-1823-481c-b334-62ea3589367d",
        names=("MicroSave Consulting", "MicroSave"),
    ),
    _p(
        "Humanitarian",
        "Health",
        "WASH & water",
        sdgs=(3, 6, 1),
        evidence=(
            "medair.org: Medair — emergency relief in health, WASH, and "
            "shelter for crisis-affected communities"
        ),
        source_id="d183476b-f932-4419-ab07-0e97bf2c1115",
        names=("Medair",),
    ),
    _p(
        "Economic opportunity",
        "Humanitarian",
        "Climate & nature",
        sdgs=(1, 8, 13),
        evidence=(
            "prosper.org / jobs.jobvite.com/prosperglobal: Prosper Global "
            "(formerly Mercy Corps) — humanitarian relief and economic "
            "opportunity programmes with climate resilience"
        ),
        source_id="071b6651-0a95-46aa-bce1-cd5c52f65648",
        names=("Prosper Global", "Mercy Corps"),
    ),
    _p(
        "Education",
        "Peace & governance",
        "Evidence & learning",
        sdgs=(4, 16, 17),
        evidence=(
            "eastwestcenter.org / eastwestcenter.bamboohr.com: East-West "
            "Center — education, research, and dialogue for US–Asia-Pacific "
            "understanding"
        ),
        source_id="d132ba58-4fab-4ea2-b064-d2f2c5306128",
        names=("East-West Center",),
    ),
    _p(
        "Protection",
        "Humanitarian",
        "Peace & governance",
        sdgs=(16,),
        evidence=(
            "civiliansinconflict.org / civilians.bamboohr.com: Center for "
            "Civilians in Conflict (CIVIC) — protection of civilians in "
            "armed conflict and advisory to armed actors"
        ),
        source_id="b13cc73b-8a44-4543-9774-4545be15cabc",
        names=(
            "Center for Civilians in Conflict",
            "CIVIC",
            "Center for Civilians in Conflict (CIVIC)",
        ),
    ),
    _p(
        "Climate & nature",
        "Evidence & learning",
        sdgs=(13, 11, 7),
        evidence=(
            "theicct.org / icct.bamboohr.com: International Council on Clean "
            "Transportation — independent research on clean transport and "
            "climate mitigation"
        ),
        source_id="620c845d-dc8e-495f-8756-4f8e08cf08d6",
        names=(
            "International Council on Clean Transportation",
            "ICCT",
        ),
    ),
    _p(
        "Economic opportunity",
        "Food & agriculture",
        "Climate & nature",
        sdgs=(1, 8, 13),
        evidence=(
            "acumen.org / job-boards.greenhouse.io/acumen: Acumen Fund — "
            "patient capital and impact investing for poverty solutions"
        ),
        source_id="1d770eec-745a-4d48-98a3-5b8e2f4e3389",
        names=("Acumen Fund", "Acumen"),
    ),
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(4, 8),
        evidence=(
            "experienceeducate.org / job-boards.greenhouse.io/educate: "
            "Educate! — youth skills and entrepreneurship education in Africa"
        ),
        source_id="0ea4afde-863e-4455-a6b8-92959bd01a75",
        names=("Educate!", "Educate"),
    ),
    _p(
        "Food & agriculture",
        "Climate & nature",
        sdgs=(2, 13, 15),
        evidence=(
            "icarda.org / apply.workable.com/icarda: International Center for "
            "Agricultural Research in the Dry Areas (ICARDA) — dryland crops "
            "and climate-resilient agriculture"
        ),
        source_id="04649f3e-3c1f-4138-b759-66185e953981",
        names=(
            "International Center for Agricultural Research in the Dry Areas",
            "ICARDA",
        ),
    ),
    _p(
        "WASH & water",
        "Economic opportunity",
        sdgs=(6, 1),
        evidence=(
            "water.org / apply.workable.com/waterorg: Water.org — safe water "
            "and sanitation access through affordable financing"
        ),
        source_id="ecf1abcd-988d-4d70-9bd4-338b4129365f",
        names=("Water.org", "Waterorg"),
    ),
    _p(
        "Climate & nature",
        "Evidence & learning",
        sdgs=(13, 15),
        evidence=(
            "cascadeclimate.org / jobs.lever.co/cascade-climate: Cascade "
            "Climate — research and field trials to scale durable carbon "
            "removal and climate solutions"
        ),
        source_id="8e16e68d-fa28-4483-ac4b-a402788b8782",
        names=("Cascade Climate", "Cascade Climate, Inc."),
    ),
    _p(
        "Protection",
        "Peace & governance",
        sdgs=(10, 16),
        evidence=(
            "disabilityrightsfund.org / apply.workable.com/disability-rights-fund: "
            "Disability Rights Fund — grants and advocacy advancing disability "
            "rights and inclusion (shared Workable board with DRAF)"
        ),
        source_id="2d8db7f0-39a2-462c-9ee5-dc7fa03e3074",
        names=(
            "Disability Rights Fund",
            "Disability Rights Advocacy Fund",
            "DRAF",
        ),
    ),
    _p(
        "Peace & governance",
        "Protection",
        "Climate & nature",
        sdgs=(16, 13, 10),
        evidence=(
            "eko.org / job-boards.greenhouse.io/sumofus: Ekō (formerly SumOfUs) "
            "— member-driven digital campaigns for corporate accountability "
            "and climate justice"
        ),
        source_id="1a085795-b1bb-41b8-b0fe-e556b83599df",
        names=("Ekō", "Eko", "SumOfUs", "SumOfUs.org"),
    ),
    _p(
        "Peace & governance",
        "Evidence & learning",
        "Protection",
        sdgs=(16,),
        evidence=(
            "c4ads.org / job-boards.greenhouse.io/c4ads: Center for Advanced "
            "Defense Studies (C4ADS) — data-driven analysis of conflict, "
            "corruption, and transnational threats"
        ),
        source_id="f8e07850-5c04-47d2-b704-b76b84451748",
        names=(
            "C4ADS",
            "Center for Advanced Defense Studies",
            "The Center for Advanced Defense Studies Inc",
        ),
    ),
    _p(
        "Economic opportunity",
        "Food & agriculture",
        "WASH & water",
        sdgs=(1, 2, 8),
        evidence=(
            "ideglobal.org / apply.workable.com/ide-global: iDE Global — "
            "market-based approaches to poverty reduction in agriculture, "
            "WASH, and rural enterprise"
        ),
        source_id="a6d18b9d-f2a9-488a-9984-0a4f67df17c1",
        names=("iDE Global", "iDE", "International Development Enterprises"),
    ),
    _p(
        "Economic opportunity",
        "Humanitarian",
        "Education",
        sdgs=(8, 4, 1),
        evidence=(
            "cusointernational.org / apply.workable.com/cuso-international: "
            "Cuso International — skilled volunteer placements and "
            "partnerships for inclusive development"
        ),
        source_id="8471c4ee-859b-4480-a74c-967152f97fce",
        names=("Cuso International",),
    ),
    _p(
        "Protection",
        "Humanitarian",
        sdgs=(5, 16, 8),
        evidence=(
            "destinyrescue.org / apply.workable.com/destiny-rescue: Destiny "
            "Rescue - rescue and aftercare for survivors of child trafficking"
        ),
        source_id="282aba63-ec12-43b3-8647-19994bfb6ce3",
        names=("Destiny Rescue", "Destiny Rescue USA Inc"),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        "Evidence & learning",
        sdgs=(9, 16, 4),
        evidence=(
            "mozillafoundation.org / job-boards.greenhouse.io/mozilla: Mozilla "
            "Foundation — open internet, digital rights, and trustworthy AI "
            "advocacy and programmes"
        ),
        source_id="61454c52-29a2-4c63-b53f-94ef900edf89",
        names=("Mozilla Foundation", "Mozilla"),
    ),
    _p(
        "Climate & nature",
        sdgs=(13, 14, 15),
        evidence=(
            "pacificenvironment.org / jobs.lever.co/pacific-environment: "
            "Pacific Environment — community-led conservation and climate "
            "solutions across the Pacific Rim"
        ),
        source_id="36636ad8-6cac-4007-9696-dfa8002679cd",
        names=("Pacific Environment",),
    ),
    _p(
        "Food & agriculture",
        "Climate & nature",
        "WASH & water",
        sdgs=(2, 6, 15),
        evidence=(
            "biosaline.org / vacancies: International Center for Biosaline "
            "Agriculture (ICBA) — research on saline and marginal environments, "
            "genebanks, and climate-resilient crops"
        ),
        source_id="40ea5457-d738-4eba-b100-ef4d2313ec6a",
        names=(
            "International Center for Biosaline Agriculture",
            "ICBA",
        ),
    ),
    _p(
        "Education",
        "Humanitarian",
        sdgs=(4, 1),
        evidence=(
            "amazima.org / jobs: Amazima Ministries — education and community "
            "programmes with vulnerable children and families in Uganda"
        ),
        source_id="b4c81316-1421-428b-9176-bd8076d60869",
        names=(
            "Amazima Ministries International Education and Empowerment for East",
            "Amazima Ministries",
            "Amazima",
        ),
    ),
    # CA-100 Batch 1 (7 Dec 2026) — GH/Workable/Lever; Street Child already profiled.
    _p(
        "Economic opportunity",
        "Humanitarian",
        sdgs=(11, 1, 10),
        evidence=(
            "midpen-housing.org / job-boards.greenhouse.io/midpenhousing: MidPen "
            "Housing — affordable housing development and resident services in "
            "the Bay Area"
        ),
        source_id="f4c9b31a-6953-4d72-9092-22506c4603d1",
        names=("MidPen Housing Corporation", "MidPen Housing"),
    ),
    _p(
        "Protection",
        "Humanitarian",
        "Health",
        sdgs=(3, 16),
        evidence=(
            "bluestarfam.org / job-boards.greenhouse.io/bluestarfamilies: Blue "
            "Star Families — support and advocacy for military families"
        ),
        source_id="ab706699-85e5-47c9-a26f-696052c51d39",
        names=("Blue Star Families",),
    ),
    _p(
        "Protection",
        "Health",
        "Education",
        sdgs=(3, 4, 10),
        evidence=(
            "abilitypath.org / job-boards.greenhouse.io/abilitypath: AbilityPath "
            "— disability inclusion, therapy, and education for children and "
            "adults with special needs"
        ),
        source_id="b72c9ed0-8051-48dd-a9c9-ae59d38ae70d",
        names=("AbilityPath",),
    ),
    _p(
        "Peace & governance",
        "Evidence & learning",
        sdgs=(16,),
        evidence=(
            "recidiviz.org / job-boards.greenhouse.io/recidiviz: Recidiviz — "
            "data platforms and tools for criminal justice agencies to reduce "
            "incarceration"
        ),
        source_id="ae3eb2ca-99df-44be-a97d-eb3ca1d19338",
        names=("Recidiviz", "Recidiviz Inc"),
    ),
    _p(
        "Health",
        "Protection",
        sdgs=(3, 16),
        evidence=(
            "westcoastchildrens.org / job-boards.greenhouse.io/"
            "westcoastchildrensclinic: Westcoast Children's Clinic — community "
            "mental health for children and families"
        ),
        source_id="e79fc7f6-f8b4-4fff-b6af-32ede0b82e0d",
        names=("Westcoast Childrens Clinic", "Westcoast Children's Clinic"),
    ),
    _p(
        "Economic opportunity",
        "Evidence & learning",
        sdgs=(8, 9),
        evidence=(
            "job-boards.greenhouse.io/granum: Granum Foundation — private "
            "foundation grantmaking (Greenhouse board)"
        ),
        confidence="medium",
        source_id="aeaa499e-9df0-4c83-b1a5-81463ca7272a",
        names=("Granum Foundation",),
    ),
    _p(
        "Climate & nature",
        "Food & agriculture",
        sdgs=(15, 12, 2),
        evidence=(
            "mercyforanimals.org / job-boards.greenhouse.io/mercyforanimals: "
            "Mercy for Animals — farmed animal protection and food-system "
            "advocacy"
        ),
        source_id="ed39dc1e-c6f4-4b68-8977-039844486d6d",
        names=("Mercy for Animals",),
    ),
    _p(
        "Peace & governance",
        "Protection",
        sdgs=(16,),
        evidence=(
            "pacificlegal.org / job-boards.greenhouse.io/pacificlegalfoundation: "
            "Pacific Legal Foundation — public-interest litigation for property "
            "rights and limited government"
        ),
        source_id="a7e8b829-fcc8-429b-bed0-9679d87ec280",
        names=("Pacific Legal Foundation",),
    ),
    _p(
        "Education",
        sdgs=(4,),
        evidence=(
            "imagineworldwide.org / job-boards.greenhouse.io/imagineworldwide: "
            "Imagine Worldwide — tablet-based literacy learning for children in "
            "low-resource settings"
        ),
        source_id="e60df37c-deeb-40b0-8fd8-03c9b24fe6af",
        names=("Imagine Worldwide",),
    ),
    _p(
        "Protection",
        sdgs=(16, 5),
        evidence=(
            "thorn.org / job-boards.greenhouse.io/thorn: Thorn — technology to "
            "defend children from sexual abuse and exploitation"
        ),
        source_id="858a7753-d588-4260-a349-cd5b6708f6e8",
        names=("Thorn",),
    ),
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(4, 8),
        evidence=(
            "missionbit.org / apply.workable.com/missionbit: Mission Bit — free "
            "computer science education for Bay Area youth"
        ),
        source_id="a22bcd70-9994-43c5-b926-e00a0f707f1c",
        names=("Mission Bit",),
    ),
    _p(
        "Economic opportunity",
        "Humanitarian",
        sdgs=(1, 10),
        evidence=(
            "tippingpoint.org / job-boards.greenhouse.io/tippingpointcommunity: "
            "Tipping Point Community — poverty solutions and community "
            "investments in the Bay Area"
        ),
        source_id="306e8e09-685b-4bfc-8a1d-f2ddaa7ae691",
        names=("Tipping Point Community",),
    ),
    _p(
        "Protection",
        "Peace & governance",
        sdgs=(5, 16),
        evidence=(
            "hbcfl.org / apply.workable.com/harriett-buhai-center-for-family-law: "
            "Harriett Buhai Center — free family-law services for low-income "
            "people in Los Angeles"
        ),
        source_id="d5b5279e-ab5b-4513-8d57-e1eae25a7f55",
        names=("Harriett Buhai Center for Family Law",),
    ),
    _p(
        "Evidence & learning",
        "Economic opportunity",
        sdgs=(9, 4),
        evidence=(
            "unitary.fund / apply.workable.com/unitary: Unitary Fund — open-source "
            "quantum technology research and grants"
        ),
        source_id="392da2f4-4836-4f5b-af5d-388751bac139",
        names=("Unitary Fund",),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        sdgs=(8, 16),
        evidence=(
            "newsrevenuehub.com / job-boards.greenhouse.io/newsrevenuehub: News "
            "Revenue Hub — sustainability and membership models for nonprofit "
            "newsrooms"
        ),
        source_id="0870f96e-9f45-4172-9e97-a2891d9f0d41",
        names=("News Revenue Hub",),
    ),
    _p(
        "Health",
        "Protection",
        sdgs=(3, 10),
        evidence=(
            "accessservices.org / apply.workable.com/access-services-3: Access "
            "Services — community transportation and disability support services"
        ),
        source_id="6361a2f1-0c1e-4247-a521-951483cb2ac5",
        names=("Access Services",),
    ),
    _p(
        "Health",
        "Protection",
        sdgs=(3,),
        evidence=(
            "cei.aging.org / job-boards.greenhouse.io/centerforeldersindependence: "
            "Center for Elders' Independence — PACE model elder care in the "
            "East Bay"
        ),
        source_id="e0222953-24c0-4281-bcce-6a824ecf80d7",
        names=("Center for Elders Independence", "Center for Elders' Independence"),
    ),
    _p(
        "Health",
        sdgs=(3,),
        evidence=(
            "dnwest.org / jobs.lever.co/dnwest: Donor Network West — organ and "
            "tissue donation recovery for transplant"
        ),
        source_id="1a5d2b45-9891-47b8-ab8a-e001b3ba5774",
        names=("Donor Network West",),
    ),
    # CA-100 Batch 2 (7 Dec 2026) — Tier A subset that passed Live probe.
    _p(
        "Economic opportunity",
        "Evidence & learning",
        sdgs=(8, 4),
        evidence=(
            "1stopasia.com / apply.workable.com/1-stopasia: 1-StopAsia Fund — "
            "language services and localisation programmes"
        ),
        source_id="6fb16b15-8dc0-4870-8b68-e3f84f4e7279",
        names=("1-StopAsia Fund", "1-StopAsia Fund Inc", "1-STOPASIA FUND INC"),
    ),
    _p(
        "Climate & nature",
        "Economic opportunity",
        sdgs=(15, 11, 13),
        evidence=(
            "tpl.org / tpl.catsone.com/careers: Trust for Public Land — parks, "
            "conservation, and land protection (canary: listing seen, 0 admit)"
        ),
        confidence="medium",
        source_id="885bfa5f-6740-47ea-b339-afeca9f09f23",
        names=("Trust for Public Land",),
    ),
    # CA-100 §13.4 Step 1 (7–8 Dec 2026) — Kiva Greenhouse; NRDC iCIMS.
    _p(
        "Economic opportunity",
        sdgs=(1, 8, 10),
        evidence=(
            "kiva.org / job-boards.greenhouse.io/kivaorg: Kiva — crowdfunded "
            "microloans and financial inclusion for underserved entrepreneurs"
        ),
        source_id="6c48cae2-7553-4298-a62f-7d40b7c55713",
        names=("Kiva", "Kiva.org", "Kiva Microfunds"),
    ),
    _p(
        "Climate & nature",
        "Evidence & learning",
        sdgs=(13, 15, 6),
        evidence=(
            "nrdc.org / careers-nrdc.icims.com: Natural Resources Defense "
            "Council — environmental advocacy, climate policy, and "
            "natural-resource protection"
        ),
        source_id="2d851ffc-c058-4105-9220-6682c5951ff7",
        names=(
            "Natural Resources Defense Council",
            "NRDC",
            "Natural Resources Defense Council, Inc.",
        ),
    ),
    # CA-100 §13.4 HTML wave canaries (8 Dec 2026) — 0-insert first crawls.
    _p(
        "Protection",
        sdgs=(10, 16),
        evidence=(
            "iibayarea.org / get-involved/careers: International Institute of "
            "the Bay Area (Immigration Institute) — immigration legal services "
            "and citizenship programmes (canary: listing seen, 0 admit)"
        ),
        confidence="medium",
        source_id="79897ade-90e6-473a-b792-54f71816da51",
        names=(
            "International Institute of the Bay Area",
            "Immigration Institute of the Bay Area",
            "IIBA",
        ),
    ),
    _p(
        "Health",
        sdgs=(3,),
        evidence=(
            "musohealth.org / careers: Muso — community health care delivery "
            "and health-system design in Mali and Côte d'Ivoire (canary: rows "
            "read, 0 admit)"
        ),
        confidence="medium",
        source_id="c0c9167c-904b-41a8-9ef7-1d836012bcb9",
        names=("Muso", "Muso Health"),
    ),
    _p(
        "Climate & nature",
        sdgs=(14, 6, 13),
        evidence=(
            "healthebay.org / our-openings: Heal the Bay — coastal and Santa "
            "Monica Bay water-quality protection and science (canary: rows "
            "read, 0 admit; ADP apply links)"
        ),
        confidence="medium",
        source_id="081589a7-6ae9-4d71-8f85-7ec4441c3ab6",
        names=("Heal the Bay",),
    ),
    # CA-100 §13.4 Lever dotted-site / Sandberg (8 Dec 2026).
    _p(
        "Protection",
        "Economic opportunity",
        sdgs=(5, 10, 8),
        evidence=(
            "sgff.org / jobs.lever.co/sgff.org: Sandberg Goldberg Bernthal "
            "Family Foundation — Lean In, Option B, and related programmes "
            "for gender equality and women's leadership"
        ),
        source_id="241b4687-a4f2-4f7a-b91b-b530fdd4d5d2",
        names=(
            "Sandberg Goldberg Bernthal Family Foundation",
            "SGBFF",
            "Sandberg Goldberg Bernthal Family Charitable Foundation",
        ),
    ),
    # CA-100 §13.4 BambooHR allowlist expand onboard (8 Dec 2026).
    _p(
        "Humanitarian",
        "Protection",
        "Food & agriculture",
        sdgs=(1, 2, 16),
        evidence=(
            "humanappeal.org.uk / humanappeal.bamboohr.com: Human Appeal — "
            "humanitarian relief, orphan care, and poverty reduction"
        ),
        source_id="c1e7be5d-8980-4b10-8a38-829e6c215acf",
        names=("Human Appeal", "Human Appeal Inc.", "Human Appeal USA"),
    ),
    _p(
        "Protection",
        "Economic opportunity",
        sdgs=(5, 10, 8),
        evidence=(
            "globalfundforwomen.org / globalfundforwomen.bamboohr.com: Global "
            "Fund for Women — feminist funding and advocacy for gender "
            "equality and women's rights"
        ),
        source_id="4c9c7e76-93e4-4414-adb0-2cd6fce2c7f0",
        names=("Global Fund for Women",),
    ),
    _p(
        "Education",
        sdgs=(4,),
        evidence=(
            "edify.org / edifyorg.bamboohr.com: Edify — Christ-centered "
            "education and school improvement in low-income communities"
        ),
        source_id="9ca54181-6097-413f-8e99-001d010b9d54",
        names=("Edify",),
    ),
    _p(
        "Health",
        "Evidence & learning",
        "Economic opportunity",
        sdgs=(3, 5, 8),
        evidence=(
            "ylabsglobal.org / ylabs.bamboohr.com: Youth Development Labs "
            "(YLabs) — youth-centred design research for health and "
            "economic opportunity"
        ),
        source_id="c4dbaaa6-9951-4269-aa49-d2e203e352b9",
        names=("YLabs", "Youth Development Labs"),
    ),
    _p(
        "Climate & nature",
        "Economic opportunity",
        sdgs=(12, 13, 15),
        evidence=(
            "textileexchange.org / textileexchange.bamboohr.com: Textile "
            "Exchange — preferred fibre standards and climate action for "
            "the textile industry"
        ),
        source_id="6d6db948-0aca-49a2-8de8-3099b15edc1a",
        names=("Textile Exchange",),
    ),
    _p(
        "Climate & nature",
        "Evidence & learning",
        sdgs=(7, 13),
        evidence=(
            "globalenergymonitor.org / globalenergymonitor.bamboohr.com: "
            "Global Energy Monitor — open data and research on fossil fuel "
            "and energy infrastructure"
        ),
        source_id="9a75771a-d1dd-48bd-a2b3-3daeb67ba45e",
        names=("Global Energy Monitor", "GEM"),
    ),
    # CA discovery wave 1 Tier A (8 Dec 2026) — existing Lever/GH/Workable.
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(4, 8, 10),
        evidence=(
            "missiongraduates.org / jobs.lever.co/missiongraduates: Mission "
            "Graduates — San Francisco youth education, college access, and "
            "family engagement"
        ),
        source_id="53c3109e-9227-4434-8fa6-8ce4b8d60e63",
        names=("Mission Graduates",),
    ),
    _p(
        "Economic opportunity",
        sdgs=(8, 10, 17),
        evidence=(
            "upstartbayarea.org / job-boards.greenhouse.io/upstartlab: UpStart "
            "Bay Area (UpStart Lab) — nonprofit capacity-building and "
            "entrepreneurship for social-impact organisations"
        ),
        source_id="8eec6b07-34db-4662-a81d-0cfb05716b66",
        names=("UpStart Bay Area", "UpStart Lab", "UpStart"),
    ),
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(4, 8, 10),
        evidence=(
            "tiltingfutures.org / job-boards.greenhouse.io/tiltingfuturescareers: "
            "Tilting Futures (formerly Global Citizen Year) — immersive "
            "gap-year and leadership programmes for young people"
        ),
        source_id="bb3c19a7-1c7a-4d15-b318-62ed3c6cc0db",
        names=("Tilting Futures", "Tilting Futures Incorporated", "Global Citizen Year"),
    ),
    _p(
        "Climate & nature",
        sdgs=(11, 13, 15),
        evidence=(
            "greenbelt.org / apply.workable.com/greenbelt-alliance: Greenbelt "
            "Alliance (IRS People for Open Space) — Bay Area land protection, "
            "climate resilience, and equitable planning"
        ),
        source_id="8b61f560-6418-4173-89d3-72064743db93",
        names=(
            "Greenbelt Alliance",
            "People for Open Space",
            "People for Open Space Inc",
        ),
    ),
    # CA discovery wave 2 Tier A (9 Dec 2026) — existing Lever/Greenhouse.
    _p(
        "Climate & nature",
        "Education",
        "Evidence & learning",
        sdgs=(13, 4, 14),
        evidence=(
            "calacademy.org / job-boards.greenhouse.io/californiaacademyofsciences: "
            "California Academy of Sciences — SF museum, biodiversity research, "
            "and science education"
        ),
        source_id="9ad9a572-915f-4365-9c64-8c583d9aaf9a",
        names=("California Academy of Sciences", "Cal Academy"),
    ),
    _p(
        "Humanitarian",
        "Protection",
        "Economic opportunity",
        sdgs=(1, 2, 10),
        evidence=(
            "glide.org / jobs.lever.co/glide: GLIDE Foundation — San Francisco "
            "Tenderloin social services, homelessness support, and community "
            "programmes"
        ),
        source_id="3cc169dd-9162-4c8d-9fce-db4bdd1ee961",
        names=("GLIDE Foundation", "GLIDE", "Glide Foundation"),
    ),
    _p(
        "Protection",
        "Education",
        "Economic opportunity",
        sdgs=(1, 4, 8),
        evidence=(
            "behively.org / jobs.lever.co/Hively: Hively (formerly Child Care "
            "Links) — Alameda County childcare access, family support, and "
            "community resources"
        ),
        source_id="8c6a3c33-d9f5-4eb0-ae26-3d0c86a2952c",
        names=("Hively", "Child Care Links"),
    ),
    _p(
        "Climate & nature",
        "Peace & governance",
        sdgs=(13, 16, 7),
        evidence=(
            "climatecabinet.org / job-boards.greenhouse.io/climatecabinet: "
            "Climate Cabinet (IRS Climate Cabinet Education) — state and local "
            "climate champions and clean-energy politics"
        ),
        source_id="50dfd065-e6f1-41c1-aa00-fc486bb6b2ad",
        names=("Climate Cabinet", "Climate Cabinet Education"),
    ),
    _p(
        "Humanitarian",
        "Economic opportunity",
        sdgs=(1, 11, 8),
        evidence=(
            "habitatgsf.org / job-boards.greenhouse.io/"
            "habitatforhumanitygreatersanfranciscoinc: Habitat for Humanity "
            "Greater San Francisco — affordable homeownership and housing "
            "retention in the Bay Area"
        ),
        source_id="1b97e2fb-9eca-4a7f-9218-0249b7e05779",
        names=(
            "Habitat for Humanity Greater San Francisco",
            "Habitat for Humanity GSF",
            "Habitat GSF",
        ),
    ),
    _p(
        "Economic opportunity",
        "Peace & governance",
        sdgs=(8, 10, 16),
        evidence=(
            "commonfuture.co / jobs.lever.co/commonfuture: Common Future — "
            "economic equity, community wealth, and inclusive capital"
        ),
        source_id="63bff0ec-bc04-40fb-ba81-a28caeb06dc1",
        names=("Common Future",),
    ),
    _p(
        "Evidence & learning",
        "Peace & governance",
        sdgs=(9, 16, 4),
        evidence=(
            "aiaf.org / job-boards.greenhouse.io/aiaf: AI Alignment Foundation — "
            "501(c)(3) technical AI alignment research and grantmaking"
        ),
        source_id="b6f7789f-4ce3-451b-81ee-5b3db708ba74",
        names=("AI Alignment Foundation", "AIAF"),
    ),
    # CA discovery wave 3 Tier A (9 Dec 2026) — existing GH/Lever.
    _p(
        "Humanitarian",
        "Economic opportunity",
        "Protection",
        sdgs=(1, 10, 11),
        evidence=(
            "epath.org / job-boards.greenhouse.io/epath: People Assisting the "
            "Homeless (PATH) — LA housing navigation, shelter, and supportive "
            "services for people experiencing homelessness"
        ),
        source_id="a408ce71-d138-4f51-b8ec-98cc1352adeb",
        names=("People Assisting the Homeless", "PATH", "epath"),
    ),
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(4, 11),
        evidence=(
            "lucasmuseum.org / jobs.lever.co/lucasmuseum: Lucas Museum of "
            "Narrative Art — LA museum collecting and interpreting narrative art"
        ),
        source_id="8c3b3d13-bd80-477a-ab2d-347d104191ee",
        names=("Lucas Museum of Narrative Art", "Lucas Museum"),
    ),
    _p(
        "Peace & governance",
        "Evidence & learning",
        "Economic opportunity",
        sdgs=(9, 10, 16),
        evidence=(
            "codeforamerica.org / job-boards.greenhouse.io/codeforamerica: Code "
            "for America Labs — civic technology improving delivery of public services"
        ),
        source_id="6b001667-0510-4415-90b2-7bb516d6c542",
        names=("Code for America Labs", "Code for America", "Code for America Lab"),
    ),
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(4, 11),
        evidence=(
            "sfmoma.org / jobs.lever.co/sfmoma: San Francisco Museum of Modern "
            "Art — modern and contemporary art museum"
        ),
        source_id="eeb7277f-96aa-48d4-a2a4-2314b5c5e4ba",
        names=(
            "San Francisco Museum of Modern Art",
            "SFMOMA",
            "SF Museum of Modern Art",
        ),
    ),
    _p(
        "Protection",
        "Peace & governance",
        sdgs=(10, 16),
        evidence=(
            "aclunc.org / job-boards.greenhouse.io/aclunc: ACLU Foundation of "
            "Northern California — civil liberties litigation, advocacy, and education"
        ),
        source_id="c0acad0b-2cce-4941-9eb1-ed14ad15391c",
        names=(
            "ACLU Foundation of Northern California",
            "ACLU of Northern California",
            "ACLU NC",
            "American Civil Liberties Union Foundation of Northern California",
        ),
    ),
    _p(
        "Food & agriculture",
        "Humanitarian",
        "Economic opportunity",
        sdgs=(2, 1, 10),
        evidence=(
            "cafoodbanks.org / job-boards.greenhouse.io/californiaassociationoffoodbanks: "
            "California Association of Food Banks — statewide food-bank network "
            "and anti-hunger advocacy"
        ),
        source_id="28b2f7a7-1a70-4bb5-97f1-d3e2c8508c92",
        names=(
            "California Association of Food Banks",
            "California Food Banks",
            "CA Food Banks",
        ),
    ),
    # CA discovery wave 3 Track B — Earthjustice Jobvite (9 Dec 2026).
    _p(
        "Climate & nature",
        "Peace & governance",
        "Protection",
        sdgs=(13, 16, 15),
        evidence=(
            "earthjustice.org / jobs.jobvite.com/earthjustice: Earthjustice — "
            "nonprofit environmental law firm litigating for climate, lands, "
            "and communities"
        ),
        source_id="b822e608-f335-4085-864e-41a84f8df674",
        names=("Earthjustice",),
    ),
    # CA discovery wave 4 Tier A (9 Dec 2026) — existing GH/Lever.
    _p(
        "Humanitarian",
        "Protection",
        "Economic opportunity",
        sdgs=(1, 3, 10),
        evidence=(
            "larkinstreet.org / job-boards.greenhouse.io/larkinstreetyouthservices: "
            "Larkin Street Youth Services — San Francisco housing, health, and "
            "education for young people experiencing homelessness"
        ),
        source_id="fed5fdb9-b4f9-4a71-9335-6beb27642c9a",
        names=(
            "Larkin Street Youth Services",
            "Larkin Street",
            "larkinstreetyouthservices",
        ),
    ),
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(3, 4),
        evidence=(
            "esalen.org / jobs.lever.co/esalen: Esalen Institute — Big Sur "
            "nonprofit retreat and cultural center for personal and social "
            "transformation"
        ),
        source_id="2fa4a4da-3bda-4bfc-b429-13142377bbf1",
        names=("Esalen Institute", "Esalen"),
    ),
    _p(
        "Evidence & learning",
        "Peace & governance",
        sdgs=(9, 16),
        evidence=(
            "metr.org / jobs.lever.co/metr: Model Evaluation and Threat Research "
            "(METR) — nonprofit evaluating AI systems for catastrophic risk"
        ),
        source_id="1ed79b80-e3fe-4055-a9b7-acbfb1680a43",
        names=(
            "Model Evaluation and Threat Research",
            "METR",
        ),
    ),
    # Ashby W-40 Wave A — The Agency Fund (9 Dec 2026).
    _p(
        "Health",
        "Education",
        "Economic opportunity",
        sdgs=(3, 4, 8),
        evidence=(
            "agency.fund / jobs.ashbyhq.com/The%20Agency%20Fund: The Agency Fund — "
            "foundation investing in tech-enabled nonprofits in health, education, "
            "livelihoods and citizen services"
        ),
        source_id="037a592f-fd74-43f6-9a63-8e7f3a018508",
        names=("The Agency Fund", "Agency Fund"),
    ),
    # CA discovery wave 4 Track B — Save the Redwoods League BambooHR (9 Dec 2026).
    _p(
        "Climate & nature",
        sdgs=(15, 13),
        evidence=(
            "savetheredwoods.org / savetheredwoods.bamboohr.com/careers: Save the "
            "Redwoods League — nonprofit protecting and restoring California "
            "redwood forests and connecting people to them"
        ),
        source_id="bda3661b-434f-42ec-9a87-26a69ecbfe5c",
        names=(
            "Save the Redwoods League",
            "Save the Redwoods",
            "savetheredwoods",
        ),
    ),
    # DC discovery wave 1 Pack 1 Tier A (10 Dec 2026).
    _p(
        "Peace & governance",
        "Evidence & learning",
        sdgs=(16, 9),
        evidence=(
            "csis.org / job-boards.greenhouse.io/centerforstrategicandinternationalstudiesinc: "
            "Center for Strategic and International Studies — DC policy research "
            "think tank on security, geopolitics and international affairs"
        ),
        source_id="7634e7f1-573f-4d49-959e-69a82b7de3e8",
        names=(
            "Center for Strategic and International Studies",
            "CSIS",
        ),
    ),
    _p(
        "Health",
        sdgs=(3,),
        evidence=(
            "apha.org / job-boards.greenhouse.io/americanpublichealthassociation: "
            "American Public Health Association — US public-health professional "
            "membership and advocacy organisation"
        ),
        source_id="36f19210-7989-46ac-9581-014d8f7baa07",
        names=(
            "American Public Health Association",
            "APHA",
        ),
    ),
    _p(
        "Evidence & learning",
        "Peace & governance",
        sdgs=(16,),
        evidence=(
            "npr.org / job-boards.greenhouse.io/nationalpublicradioinc: National "
            "Public Radio — nonprofit public media organisation"
        ),
        source_id="94445d7b-ad91-4653-9152-e80519f7bf03",
        names=("National Public Radio", "NPR"),
    ),
    _p(
        "Peace & governance",
        "Protection",
        sdgs=(16,),
        evidence=(
            "democracyforward.org / job-boards.greenhouse.io/democracyforward: "
            "Democracy Forward Foundation — nonprofit legal advocacy for "
            "democratic norms and accountable government"
        ),
        source_id="f8d10492-ecdc-48f1-8b12-1a1f37b42238",
        names=("Democracy Forward Foundation", "Democracy Forward"),
    ),
    _p(
        "Education",
        "Economic opportunity",
        sdgs=(4, 8, 10),
        evidence=(
            "aspira.org / job-boards.greenhouse.io/aspira: Aspira Association — "
            "Latino education and youth leadership nonprofit"
        ),
        source_id="e32fc5c8-f822-407c-a959-9987c501504c",
        names=("Aspira Association", "ASPIRA"),
    ),
    _p(
        "Peace & governance",
        "Education",
        sdgs=(16, 4),
        evidence=(
            "ourpublicservice.org / job-boards.greenhouse.io/partnershipforpublicservice: "
            "Partnership for Public Service — nonprofit strengthening the US "
            "federal civil service"
        ),
        source_id="e8239e37-6748-4d9d-a84e-73c1ec1095d4",
        names=("Partnership for Public Service",),
    ),
    _p(
        "Health",
        "Economic opportunity",
        "Humanitarian",
        sdgs=(1, 3, 8),
        evidence=(
            "one.org / job-boards.greenhouse.io/onecampaign: ONE Campaign — "
            "advocacy nonprofit for extreme poverty and preventable disease "
            "in Africa"
        ),
        source_id="2ca39c00-cdcb-4d59-a66a-e21adf9d5be4",
        names=("ONE Campaign", "The ONE Campaign", "ONE"),
    ),
    _p(
        "Climate & nature",
        "Peace & governance",
        sdgs=(13, 11),
        evidence=(
            "floodcoalition.org / job-boards.greenhouse.io/americanfloodcoalition: "
            "American Flood Coalition — nonprofit advancing bipartisan flood "
            "and sea-level rise policy"
        ),
        source_id="2df38c60-0a7f-400b-9c2c-95c953d504e2",
        names=("American Flood Coalition",),
    ),
    _p(
        "Health",
        "Protection",
        sdgs=(3, 5),
        evidence=(
            "reproductivefreedomforall.org / job-boards.greenhouse.io/reproductivefreedomforall: "
            "Reproductive Freedom for All Foundation — reproductive rights "
            "advocacy nonprofit"
        ),
        source_id="0caa37aa-faef-4110-9fb9-75f1edc76add",
        names=(
            "Reproductive Freedom for All Foundation",
            "Reproductive Freedom for All",
        ),
    ),
    _p(
        "Climate & nature",
        "Food & agriculture",
        sdgs=(14, 13),
        evidence=(
            "globalfishingwatch.org / job-boards.greenhouse.io/globalfishingwatch: "
            "Global Fishing Watch — nonprofit using data and technology for "
            "ocean transparency and sustainable fisheries"
        ),
        source_id="ae61f185-aebe-4c90-8a81-65aaaa51c2d1",
        names=("Global Fishing Watch",),
    ),
    _p(
        "Peace & governance",
        "Evidence & learning",
        sdgs=(16,),
        evidence=(
            "justvision.org / apply.workable.com/justvision: Just Vision — "
            "nonprofit storytelling and journalism on Palestinian-Israeli "
            "grassroots movements"
        ),
        source_id="e2aa94f5-959e-4baa-998f-34d06771a6c5",
        names=("Just Vision",),
    ),
    # JazzHR W-40 Wave A — Last Mile Health (10 Dec 2026).
    _p(
        "Health",
        "Humanitarian",
        sdgs=(3,),
        evidence=(
            "lastmilehealth.org / lastmilehealth.applytojob.com/apply: Last Mile "
            "Health — INGO training and supporting community health workers to "
            "deliver primary care in remote communities"
        ),
        source_id="9597270c-f038-4623-9fea-91828bc6ec2d",
        names=("Last Mile Health",),
    ),
    # Breezy W-40 Wave A — MAP International (10 Dec 2026).
    _p(
        "Health",
        "Humanitarian",
        sdgs=(3,),
        evidence=(
            "map.org / map-international.breezy.hr: MAP International — "
            "health and relief organisation providing medicines and supplies"
        ),
        source_id="4884a3d3-5c20-46ff-b956-58d4665aa3aa",
        names=("MAP International", "Map International"),
    ),
    # DC Pack 2 BambooHR W-40 (10 Dec 2026). Together for Girls held: probe admitted 0.
    _p(
        "Humanitarian",
        "Protection",
        "Peace & governance",
        sdgs=(16,),
        evidence=(
            "refugeesinternational.org / refugeesinternational.bamboohr.com/careers: "
            "Refugees International — advocacy nonprofit for displaced people, "
            "humanitarian protection, and refugee policy"
        ),
        source_id="195baa20-3dfe-4079-859e-608056689dab",
        names=("Refugees International",),
    ),
    _p(
        "Climate & nature",
        sdgs=(13,),
        evidence=(
            "350.org / 350.bamboohr.com/careers: 350.org — international climate "
            "campaign nonprofit organising to end fossil fuels"
        ),
        source_id="d8755076-0868-430a-a73c-4fd60b8b15c9",
        names=("350.org", "350 ORG"),
    ),
    _p(
        "Peace & governance",
        "Protection",
        sdgs=(16,),
        evidence=(
            "luminategroup.com / luminate.bamboohr.com/careers: Luminate Foundation — "
            "foundation funding independent media, civic space, and accountable "
            "institutions"
        ),
        source_id="5fb342ca-932e-45e5-bfa3-80ff0df51ee7",
        names=("Luminate Foundation", "Luminate Foundation Inc.", "Luminate"),
    ),
    # Taleo W-40 Wave A — Vital Strategies (11 Dec 2026).
    _p(
        "Health",
        "Climate & nature",
        sdgs=(3,),
        evidence=(
            "vitalstrategies.org / phg.tbe.taleo.net Vital Strategies listing: "
            "global public health organisation working with governments on "
            "preventable death, injury, and environmental health threats"
        ),
        source_id="4334fdea-e38f-4a9d-b581-aebacec72bb6",
        names=("Vital Strategies", "Vital Strategies Inc"),
    ),
    # Oracle W-40 Wave A — AGRA (11 Dec 2026).
    _p(
        "Food & agriculture",
        "Climate & nature",
        sdgs=(2, 13),
        evidence=(
            "agra.org / ekjd.fa.em2.oraclecloud.com AGRA listing: Alliance for a "
            "Green Revolution in Africa, working on smallholder agriculture, "
            "food systems, and climate-resilient farming"
        ),
        source_id="3b053969-f4a4-4399-9d77-c07c883b58f7",
        names=(
            "AGRA",
            "Alliance for a Green Revolution for Africa",
            "Alliance for a Green Revolution in Africa",
        ),
    ),
    # Cornerstone W-40 Wave A — Project Hope (12 Dec 2026).
    _p(
        "Health",
        "Humanitarian",
        sdgs=(3,),
        evidence=(
            "projecthope.org / projecthope.csod.com Project Hope listing: global "
            "health and humanitarian organisation training health workers and "
            "responding to crises, with nutrition and primary care programmes"
        ),
        source_id="a1fac576-ea65-4367-b239-912b8b684a7e",
        names=("Project Hope", "Project HOPE", "HOPE"),
    ),
    # Cornerstone W-40 Wave B — Première Urgence Internationale and World Bank Group (12 Dec 2026).
    _p(
        "Humanitarian",
        "Health",
        "WASH & water",
        sdgs=(2, 3, 6),
        evidence=(
            "premiere-urgence.org / premiere-urgence.csod.com Première Urgence "
            "Internationale listing: French humanitarian NGO providing emergency "
            "relief to people affected by conflict and disaster, with health, "
            "food security, water and sanitation, and shelter programmes"
        ),
        source_id="296528f3-197e-4f9a-b77b-22f957fc649f",
        names=(
            "Première Urgence Internationale",
            "Premiere Urgence Internationale",
            "Première Urgence",
        ),
    ),
    _p(
        "Economic opportunity",
        "Climate & nature",
        sdgs=(1, 8, 13),
        evidence=(
            "worldbank.org / worldbankgroup.csod.com World Bank Group listing: "
            "multilateral development finance institution working to end extreme "
            "poverty and boost shared prosperity, with large climate and "
            "economic-development lending and advisory work"
        ),
        confidence="medium",
        source_id="21857921-0e93-40bf-a128-48c2371bb546",
        names=("World Bank Group", "The World Bank Group", "World Bank"),
    ),
)


def _build_indexes(
    profiles: tuple[OrgFocusProfile, ...],
) -> tuple[dict[str, OrgFocusProfile], dict[str, OrgFocusProfile]]:
    by_id: dict[str, OrgFocusProfile] = {}
    by_name: dict[str, OrgFocusProfile] = {}
    for profile in profiles:
        if profile.source_id:
            key = profile.source_id.casefold()
            if key in by_id:
                raise ValueError(f"duplicate source_id in org focus library: {key}")
            by_id[key] = profile
        for name in profile.names:
            nkey = normalise_org_key(name)
            if not nkey:
                continue
            # First wins; aliases must not collide across orgs.
            existing = by_name.get(nkey)
            if existing is not None and existing is not profile:
                raise ValueError(f"duplicate org name key {nkey!r}")
            by_name[nkey] = profile
    return by_id, by_name


_BY_SOURCE_ID, _BY_NAME = _build_indexes(_PROFILES)

# Known live source IDs at library build time (Package 2).
LIVE_SOURCE_IDS: frozenset[str] = frozenset(
    p.source_id for p in _PROFILES if p.source_id
)


def lookup_org_focus(
    *,
    source_id: Optional[str] = None,
    org_name: Optional[str] = None,
) -> Optional[OrgFocusProfile]:
    """Resolve an org profile. Prefer source_id; fall back to normalised name."""
    if source_id:
        hit = _BY_SOURCE_ID.get(str(source_id).casefold())
        if hit is not None:
            return hit
    if org_name:
        hit = _BY_NAME.get(normalise_org_key(org_name))
        if hit is not None:
            return hit
    return None


def org_browse_sectors(profile: OrgFocusProfile) -> list[str]:
    """Browse labels for a profile, capped at 3, in curated profile order.

    Do not re-sort by the public browse list: primary chips take the first two
    after merge, so profile order is the mandate priority.
    """
    seen: set[str] = set()
    out: list[str] = []
    for token in profile.org_sectors:
        browse = normalise_sector_token(token)
        if not browse or browse in seen:
            continue
        seen.add(browse)
        out.append(browse)
        if len(out) >= 3:
            break
    return out


def all_profiles() -> tuple[OrgFocusProfile, ...]:
    return _PROFILES
