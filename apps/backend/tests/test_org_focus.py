"""Organisation focus library: lookup, caps, and live-source coverage."""
from __future__ import annotations

from core.browse_sectors import BROWSE_SECTORS, browse_of_fine, normalise_sector_token
from core.org_focus import (
    LIVE_SOURCE_IDS,
    all_profiles,
    lookup_org_focus,
    normalise_org_key,
    org_browse_sectors,
)
from core.sector_classifier import CANONICAL_IMPACT_DOMAINS

# Live source IDs: prior 66 through plain14, plus CA-100 Batch 1 (+18),
# Batch 2 partial (+2), §13.4 Step 1 (+2), HTML wave canaries (+3), Sandberg (+1),
# BambooHR CA six + discovery waves 1–3 Tier A (+4/+7/+6) + Earthjustice (+1)
# + wave 4 Tier A (+3) + Agency Fund (+1) + Save the Redwoods (+1) = 121;
# + DC Pack 1 Tier A (+11) = 132; + JazzHR Last Mile Health (+1) = 133;
# + Breezy MAP International (+1) = 134; + DC Pack 2 BambooHR (+3) = 137;
# + Taleo Vital Strategies (+1) = 138; + Oracle AGRA (+1) = 139.
# Together for Girls held after probe admitted 0.
EXPECTED_LIVE_SOURCE_IDS = frozenset(
    {
        "a2a7dcea-2353-4434-8bf8-3b5bacd562bd",  # British Council
        "424b4446-1929-4abd-b433-d1f432a90b6b",  # British Red Cross
        "be57b823-e7b4-49c4-8ca7-a985e676c4ad",  # CDP
        "4dd687dc-9e36-4a83-8b72-5fde37bd31af",  # CZI
        "e9b86c44-5ed2-4a61-9065-c9f901e44bfc",  # CWS
        "e78f8a6a-d4e0-4279-b1e2-af19d50cd46d",  # CIMMYT
        "206267ce-57b3-44bc-acd0-048411207cb1",  # Clinton Foundation
        "f64f096f-e297-47db-8c6d-b4399a170b5e",  # CEB
        "038bf486-c057-4d46-8970-7b02748a55d6",  # Enveritas
        "f8a45a26-aaa6-480f-8f4d-17a14eceb433",  # EBRD
        "7a4f7997-b35f-4955-97dc-867f5dc34679",  # Evidence Action
        "c7c6f46f-4aa0-449f-a5bc-363d21b77d9d",  # GiveDirectly
        "7593b7e8-6f75-4d96-a3f1-9253b1b7bb9a",  # GiveWell
        "f4d73850-d8bb-4be9-b57c-4616f3af64a8",  # HRW
        "cdfe04d1-7de6-48af-bd08-51667a85b6bd",  # ICRC
        "2377f432-5b46-4728-802a-cd0367b52385",  # IMPACT
        "36620934-af59-4a8b-9663-874f1072712b",  # IITA
        "8a9babaa-b251-4e38-8929-445a47d58ffe",  # IsDB
        "f7ceb529-3a35-45e8-8958-c6753c4deefb",  # MSF USA
        "f9c7b2f3-388e-4fd3-a5ea-601f3453b340",  # Nature Conservancy
        "16c0b349-0c8e-44d4-85c8-d69df1726fb3",  # Omidyar
        "066d1ffa-f6bf-4499-b987-ae3399585cb8",  # One Acre Fund
        "8c331b1e-7ce0-4bfe-95a6-58772857fbf4",  # Oxfam GB
        "f6a5a300-dac3-4377-a952-66cbbcb7b543",  # Plan International
        "ca8b42eb-c84d-42b0-ac34-687b68e18fc8",  # Plan Canada
        "aec476c0-caca-4fb6-ace5-6406de421e92",  # Resolve to Save Lives
        "f3e90402-b0a4-4c73-8fa8-e75c05aa17c8",  # SOS
        "761cb33c-871e-49df-b809-4bf8ab5c1388",  # Street Child
        "45def3de-16cf-40d5-98d1-18b5d21b3387",  # Technopolis
        "0de1dc80-27b3-4cc9-9dec-182062b4746e",  # Halo Trust
        "02d2399f-0f50-4b62-a67a-8793f373fccd",  # Trócaire
        "9a421c9b-04f3-4928-9890-797cfdf8efd5",  # UNICEF
        "9fb94e5b-cd64-4425-8ba4-c08494897051",  # United Nations
        "9ac64e0b-2301-486c-adb2-2e574fb0c0ef",  # VillageReach
        "c04b8ac0-db05-4826-bd2e-2defcd5bdf2b",  # WaterAid
        "f6aeae20-fab8-4719-9cd1-8bb056891322",  # Winrock
        "471d373e-b57e-4f6a-86ca-1f1c46e58e11",  # World Central Kitchen
        "751a3e33-1426-49da-9e69-aaa1d5347f3c",  # World Relief
        "6f6fcfe8-fdff-4407-a905-d522e660903e",  # WRI
        "ea96cef8-d2fa-4ff7-80b5-4fed10da8953",  # WorldFish
        "47d26484-5ef6-459a-a9b2-913e090e8049",  # ACTED
        "198e6312-cbcc-4d89-a6cd-4b325e14e56f",  # Fondazione AVSI
        "8abb2d91-f6be-4cb1-afd5-df9b90d1a30b",  # World Vision Australia
        "64c4be70-c3c5-4520-a428-c41e4ce34b99",  # Helvetas
        "e3289d0b-51c4-48ba-83e9-cfdd698ecbcb",  # Médecins du Monde
        "63aa4748-1823-481c-b334-62ea3589367d",  # MicroSave Consulting
        "d183476b-f932-4419-ab07-0e97bf2c1115",  # Medair
        "071b6651-0a95-46aa-bce1-cd5c52f65648",  # Prosper Global
        "d132ba58-4fab-4ea2-b064-d2f2c5306128",  # East-West Center
        "b13cc73b-8a44-4543-9774-4545be15cabc",  # CIVIC
        "620c845d-dc8e-495f-8756-4f8e08cf08d6",  # ICCT
        "1d770eec-745a-4d48-98a3-5b8e2f4e3389",  # Acumen Fund
        "0ea4afde-863e-4455-a6b8-92959bd01a75",  # Educate!
        "04649f3e-3c1f-4138-b759-66185e953981",  # ICARDA
        "ecf1abcd-988d-4d70-9bd4-338b4129365f",  # Water.org
        "8e16e68d-fa28-4483-ac4b-a402788b8782",  # Cascade Climate
        "2d8db7f0-39a2-462c-9ee5-dc7fa03e3074",  # Disability Rights Fund
        "1a085795-b1bb-41b8-b0fe-e556b83599df",  # Ekō (SumOfUs)
        "f8e07850-5c04-47d2-b704-b76b84451748",  # C4ADS
        "a6d18b9d-f2a9-488a-9984-0a4f67df17c1",  # iDE Global
        "8471c4ee-859b-4480-a74c-967152f97fce",  # Cuso International
        "282aba63-ec12-43b3-8647-19994bfb6ce3",  # Destiny Rescue
        "61454c52-29a2-4c63-b53f-94ef900edf89",  # Mozilla Foundation
        "36636ad8-6cac-4007-9696-dfa8002679cd",  # Pacific Environment
        "40ea5457-d738-4eba-b100-ef4d2313ec6a",  # ICBA
        "b4c81316-1421-428b-9176-bd8076d60869",  # Amazima Ministries
        # CA-100 Batch 1
        "f4c9b31a-6953-4d72-9092-22506c4603d1",  # MidPen Housing
        "ab706699-85e5-47c9-a26f-696052c51d39",  # Blue Star Families
        "b72c9ed0-8051-48dd-a9c9-ae59d38ae70d",  # AbilityPath
        "ae3eb2ca-99df-44be-a97d-eb3ca1d19338",  # Recidiviz
        "e79fc7f6-f8b4-4fff-b6af-32ede0b82e0d",  # Westcoast Childrens Clinic
        "aeaa499e-9df0-4c83-b1a5-81463ca7272a",  # Granum Foundation
        "ed39dc1e-c6f4-4b68-8977-039844486d6d",  # Mercy for Animals
        "a7e8b829-fcc8-429b-bed0-9679d87ec280",  # Pacific Legal Foundation
        "e60df37c-deeb-40b0-8fd8-03c9b24fe6af",  # Imagine Worldwide
        "858a7753-d588-4260-a349-cd5b6708f6e8",  # Thorn
        "a22bcd70-9994-43c5-b926-e00a0f707f1c",  # Mission Bit
        "306e8e09-685b-4bfc-8a1d-f2ddaa7ae691",  # Tipping Point Community
        "d5b5279e-ab5b-4513-8d57-e1eae25a7f55",  # Harriett Buhai Center
        "392da2f4-4836-4f5b-af5d-388751bac139",  # Unitary Fund
        "0870f96e-9f45-4172-9e97-a2891d9f0d41",  # News Revenue Hub
        "6361a2f1-0c1e-4247-a521-951483cb2ac5",  # Access Services
        "e0222953-24c0-4281-bcce-6a824ecf80d7",  # Center for Elders Independence
        "1a5d2b45-9891-47b8-ab8a-e001b3ba5774",  # Donor Network West
        # CA-100 Batch 2 partial
        "6fb16b15-8dc0-4870-8b68-e3f84f4e7279",  # 1-StopAsia Fund
        "885bfa5f-6740-47ea-b339-afeca9f09f23",  # Trust for Public Land
        # CA-100 §13.4 Step 1
        "6c48cae2-7553-4298-a62f-7d40b7c55713",  # Kiva
        "2d851ffc-c058-4105-9220-6682c5951ff7",  # NRDC
        # CA-100 §13.4 HTML wave canaries
        "79897ade-90e6-473a-b792-54f71816da51",  # IIBA
        "c0c9167c-904b-41a8-9ef7-1d836012bcb9",  # Muso
        "081589a7-6ae9-4d71-8f85-7ec4441c3ab6",  # Heal the Bay
        "241b4687-a4f2-4f7a-b91b-b530fdd4d5d2",  # Sandberg / SGBFF
        # CA-100 §13.4 BambooHR CA expand
        "c1e7be5d-8980-4b10-8a38-829e6c215acf",  # Human Appeal
        "4c9c7e76-93e4-4414-adb0-2cd6fce2c7f0",  # Global Fund for Women
        "9ca54181-6097-413f-8e99-001d010b9d54",  # Edify
        "c4dbaaa6-9951-4269-aa49-d2e203e352b9",  # YLabs
        "6d6db948-0aca-49a2-8de8-3099b15edc1a",  # Textile Exchange
        "9a75771a-d1dd-48bd-a2b3-3daeb67ba45e",  # Global Energy Monitor
        # CA discovery wave 1 Tier A
        "53c3109e-9227-4434-8fa6-8ce4b8d60e63",  # Mission Graduates
        "8eec6b07-34db-4662-a81d-0cfb05716b66",  # UpStart Bay Area
        "bb3c19a7-1c7a-4d15-b318-62ed3c6cc0db",  # Tilting Futures
        "8b61f560-6418-4173-89d3-72064743db93",  # Greenbelt Alliance
        # CA discovery wave 2 Tier A
        "9ad9a572-915f-4365-9c64-8c583d9aaf9a",  # California Academy of Sciences
        "3cc169dd-9162-4c8d-9fce-db4bdd1ee961",  # GLIDE Foundation
        "8c6a3c33-d9f5-4eb0-ae26-3d0c86a2952c",  # Hively
        "50dfd065-e6f1-41c1-aa00-fc486bb6b2ad",  # Climate Cabinet
        "1b97e2fb-9eca-4a7f-9218-0249b7e05779",  # Habitat for Humanity Greater SF
        "63bff0ec-bc04-40fb-ba81-a28caeb06dc1",  # Common Future
        "b6f7789f-4ce3-451b-81ee-5b3db708ba74",  # AI Alignment Foundation
        # CA discovery wave 3 Tier A
        "a408ce71-d138-4f51-b8ec-98cc1352adeb",  # People Assisting the Homeless
        "8c3b3d13-bd80-477a-ab2d-347d104191ee",  # Lucas Museum of Narrative Art
        "6b001667-0510-4415-90b2-7bb516d6c542",  # Code for America Labs
        "eeb7277f-96aa-48d4-a2a4-2314b5c5e4ba",  # SFMOMA
        "c0acad0b-2cce-4941-9eb1-ed14ad15391c",  # ACLU Foundation of Northern California
        "28b2f7a7-1a70-4bb5-97f1-d3e2c8508c92",  # California Association of Food Banks
        "b822e608-f335-4085-864e-41a84f8df674",  # Earthjustice
        "fed5fdb9-b4f9-4a71-9335-6beb27642c9a",  # Larkin Street Youth Services
        "2fa4a4da-3bda-4bfc-b429-13142377bbf1",  # Esalen Institute
        "1ed79b80-e3fe-4055-a9b7-acbfb1680a43",  # METR
        "037a592f-fd74-43f6-9a63-8e7f3a018508",  # The Agency Fund
        "bda3661b-434f-42ec-9a87-26a69ecbfe5c",  # Save the Redwoods League
        # DC discovery wave 1 Pack 1
        "7634e7f1-573f-4d49-959e-69a82b7de3e8",  # CSIS
        "36f19210-7989-46ac-9581-014d8f7baa07",  # APHA
        "94445d7b-ad91-4653-9152-e80519f7bf03",  # NPR
        "f8d10492-ecdc-48f1-8b12-1a1f37b42238",  # Democracy Forward
        "e32fc5c8-f822-407c-a959-9987c501504c",  # Aspira
        "e8239e37-6748-4d9d-a84e-73c1ec1095d4",  # Partnership for Public Service
        "2ca39c00-cdcb-4d59-a66a-e21adf9d5be4",  # ONE Campaign
        "2df38c60-0a7f-400b-9c2c-95c953d504e2",  # American Flood Coalition
        "0caa37aa-faef-4110-9fb9-75f1edc76add",  # Reproductive Freedom for All
        "ae61f185-aebe-4c90-8a81-65aaaa51c2d1",  # Global Fishing Watch
        "e2aa94f5-959e-4baa-998f-34d06771a6c5",  # Just Vision
        # JazzHR W-40 Wave A
        "9597270c-f038-4623-9fea-91828bc6ec2d",  # Last Mile Health
        # Breezy W-40 Wave A
        "4884a3d3-5c20-46ff-b956-58d4665aa3aa",  # MAP International
        # DC Pack 2 BambooHR
        "195baa20-3dfe-4079-859e-608056689dab",  # Refugees International
        "d8755076-0868-430a-a73c-4fd60b8b15c9",  # 350.org
        "5fb342ca-932e-45e5-bfa3-80ff0df51ee7",  # Luminate Foundation
        # Taleo W-40 Wave A
        "4334fdea-e38f-4a9d-b581-aebacec72bb6",  # Vital Strategies
        # Oracle W-40 Wave A
        "3b053969-f4a4-4399-9d77-c07c883b58f7",  # AGRA
        # Cornerstone W-40 Wave A
        "a1fac576-ea65-4367-b239-912b8b684a7e",  # Project Hope
        # Cornerstone W-40 Wave B
        "296528f3-197e-4f9a-b77b-22f957fc649f",  # Première Urgence Internationale
        "21857921-0e93-40bf-a128-48c2371bb546",  # World Bank Group
    }
)


def test_live_source_ids_are_fully_profiled():
    assert LIVE_SOURCE_IDS == EXPECTED_LIVE_SOURCE_IDS
    assert len(all_profiles()) == len(EXPECTED_LIVE_SOURCE_IDS)


def test_lookup_prefers_source_id_over_name():
    wateraid = lookup_org_focus(source_id="c04b8ac0-db05-4826-bd2e-2defcd5bdf2b")
    assert wateraid is not None
    assert "WASH & water" in org_browse_sectors(wateraid)

    by_name = lookup_org_focus(org_name="WaterAid")
    assert by_name is wateraid

    # Wrong name still resolves when source_id matches.
    hit = lookup_org_focus(
        source_id="c04b8ac0-db05-4826-bd2e-2defcd5bdf2b",
        org_name="Completely Different Org",
    )
    assert hit is wateraid


def test_lookup_falls_back_to_normalised_name():
    assert lookup_org_focus(org_name="the wateraid") is not None
    assert lookup_org_focus(org_name="British Council") is not None
    assert lookup_org_focus(org_name="Unknown Employer XYZ") is None


def test_normalise_org_key_strips_noise():
    assert normalise_org_key("The WaterAid") == normalise_org_key("wateraid")
    assert "inc" not in normalise_org_key("Plan International Canada Inc.")


def test_profile_caps_and_browse_tokens():
    for profile in all_profiles():
        assert 1 <= len(profile.org_sectors) <= 3
        assert len(profile.org_sdgs) <= 3
        assert profile.confidence in ("high", "medium")
        assert profile.evidence.strip()
        for token in profile.org_sectors:
            assert normalise_sector_token(token) is not None
        browsed = org_browse_sectors(profile)
        assert 1 <= len(browsed) <= 3
        assert set(browsed) <= set(BROWSE_SECTORS)


def test_british_council_is_education_only_no_invented_humanitarian_sdgs():
    bc = lookup_org_focus(source_id="a2a7dcea-2353-4434-8bf8-3b5bacd562bd")
    assert bc is not None
    assert org_browse_sectors(bc) == ["Education"]
    assert bc.org_sdgs == (4,)


def test_org_browse_keeps_profile_mandate_order():
    wateraid = lookup_org_focus(source_id="c04b8ac0-db05-4826-bd2e-2defcd5bdf2b")
    assert org_browse_sectors(wateraid)[:2] == ["WASH & water", "Health"]
    isdb = lookup_org_focus(source_id="8a9babaa-b251-4e38-8929-445a47d58ffe")
    assert org_browse_sectors(isdb)[0] == "Economic opportunity"


def test_browse_map_covers_all_fine_domains():
    assert set(CANONICAL_IMPACT_DOMAINS)
    for domain in CANONICAL_IMPACT_DOMAINS:
        assert browse_of_fine(domain) in BROWSE_SECTORS
