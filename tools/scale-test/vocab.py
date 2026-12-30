"""Hand-written word lists for the synthetic catalogue. Nothing here is copied from a job."""

VERBS = """lead manage support coordinate develop prepare deliver review oversee design
monitor facilitate maintain analyse assess plan implement draft build track engage
contribute ensure establish identify strengthen supervise represent advise organise
document evaluate negotiate mobilise mentor translate compile verify consolidate align
champion convene prioritise streamline administer conduct research produce liaise
collaborate communicate report guide coach recruit onboard resolve anticipate integrate
map measure present publish schedule secure steward troubleshoot update validate""".split()

ADJECTIVES = """strategic technical operational regional national local annual quarterly
monthly integrated inclusive effective timely accurate relevant sustainable participatory
collaborative innovative practical comprehensive consistent transparent accountable
equitable responsive adaptive cross-functional multidisciplinary high-quality evidence-based
results-oriented community-led long-term short-term multi-year internal external digital
written verbal institutional organisational thematic sectoral emerging complex diverse
dynamic independent rigorous proactive flexible measurable scalable robust credible
detailed clear concise strong excellent proven demonstrated advanced relevant""".split()

NOUNS = """programme project team partner stakeholder community strategy plan report budget
framework process system activity output outcome objective target indicator milestone
deliverable workplan proposal guideline procedure standard policy approach methodology
tool resource capacity knowledge information data analysis assessment survey study
review meeting workshop training session network alliance coalition forum platform
portfolio pipeline initiative campaign service product content material toolkit manual
handbook briefing presentation dashboard database record archive contract agreement
grant donor funding investment allocation expenditure forecast risk issue challenge
opportunity priority need gap lesson recommendation finding insight trend context
office branch unit division department committee board council secretariat headquarters
field mission visit trip assignment task duty responsibility mandate authority
government ministry agency municipality district province county village neighbourhood
household beneficiary participant member volunteer staff colleague counterpart supplier
vendor client audience donor grantee investor leader manager director coordinator
quality performance progress impact result change improvement growth access equity
inclusion participation ownership accountability integrity efficiency effectiveness
engagement outreach mobilisation awareness dialogue cooperation collaboration
coordination alignment compliance oversight stewardship sustainability resilience
innovation transformation reform transition recovery response preparedness prevention
mitigation protection assistance relief care wellbeing dignity rights voice choice
culture language history value principle ethic behaviour conduct practice experience
skill expertise competence qualification degree certificate background understanding
ability willingness commitment motivation judgement initiative creativity curiosity
empathy patience flexibility adaptability teamwork leadership communication writing
editing research design planning scheduling organisation negotiation facilitation""".split()

# Longer phrases that recur inside real adverts.
PHRASES = [
    "in close collaboration with", "in line with", "in accordance with", "on behalf of",
    "with a focus on", "as part of", "in support of", "under the supervision of",
    "across the organisation", "at country level", "where appropriate", "as required",
    "on a regular basis", "in a timely manner", "to a high standard", "over the coming year",
    "within agreed timelines", "through regular dialogue", "alongside colleagues",
    "for senior management", "among key stakeholders", "throughout the project cycle",
    "with minimal supervision", "in a multicultural setting", "under tight deadlines",
]

FUNCTION_WORDS = ["the", "and", "of", "to", "in", "for", "with", "on", "a", "by", "from",
                  "our", "their", "this", "that", "across", "within", "between", "through"]

# Generic title subjects: no sector or support-function trigger words.
SUBJECTS = """Programme|Project|Policy|Research|Strategy|Community|Outreach|Engagement|
Operations|Field|Country|Regional|Technical|Impact|Knowledge|Capacity Building|Membership|
Events|Volunteer|Case|Client|Data|Insights|Service Design|Innovation|Portfolio|Quality|
Planning|Training|Development|Public Affairs|Government Relations|Campaigns|Organising|
Services|Delivery|Implementation|Business Development|Market Systems|Enterprise|Housing|
Arts|Culture|Museums|Libraries|Archives|Exhibitions|Visitor Experience|Membership Growth|
Digital|Product|Content|Publishing|Brand|Storytelling|Design|User Research|Analytics|
Economics|Trade|Investment|Markets|Labour|Workforce|Careers|Alumni|Admissions|Scholars|
Civic Engagement|Democracy|Elections|Media|Journalism|Science|Technology|Infrastructure|
Transport|Mobility|Cities|Urban|Rural|Youth|Women|Families|Seniors|Veterans|Newcomers|
Neighbourhood|Faith|Philanthropic Services|Major Donors|Institutional Donors|Corporate|
Foundations|Trusts|Stewardship|Prospect Research|Donor Care|Annual Fund|Legacy Gifts|
Safeguarding|Risk|Integrity|Investigations|Audit Support|Information Management|
Knowledge Management|Change Management|Transformation|Performance|Results|Reporting|
Coordination|Liaison|Protocol|Executive Office|Board Relations|Secretariat|Front Office|
Area|Cluster|Sector|Thematic|Global|International|National|Zonal|District|Provincial|
Inclusion|Diversity|Equity|Access|Participation|Accountability|Feedback|Complaints|
Cash|Markets Access|Value Chains|Cooperatives|Savings Groups|Enterprise Development|
Animal Welfare|Wildlife|Oceans|Forests|Parks|Trails|Gardens|Heritage|Collections|
Curatorial|Exhibits|Interpretation|Public Programs|Audience|Ticketing|Facilities|
Workplace|Travel|Fleet|Assets|Records|Mailroom|Print|Production|Studio|Video|Audio|
Photography|Creative|Web|Platform|Systems|Engineering|Solutions|Architecture|
Quantitative|Qualitative|Statistics|Modelling|Forecasting|Geospatial|Survey|Census|
Social|Behavioural|Institutional|Regulatory|Legislative|Parliamentary|Judicial|
Consumer|Patient|Caregiver|Peer|Mentoring|Coaching|Tutoring|Afterschool|Summer|
Residential|Day|Crisis Line|Helpline|Intake|Referral|Navigation|Benefits|Reentry|
Reintegration|Resettlement|Integration|Reception|Protection|Wellness|Wellbeing""".replace(
    "\n", "").split("|")

ROLES = [("Manager", 14), ("Officer", 14), ("Coordinator", 11), ("Specialist", 11),
         ("Associate", 8), ("Analyst", 7), ("Assistant", 7), ("Advisor", 6), ("Adviser", 2),
         ("Lead", 5), ("Expert", 3), ("Executive", 2),
         ("Administrator", 2), ("Engineer", 2), ("Researcher", 3), ("Facilitator", 2),
         ("Supervisor", 3), ("Strategist", 2), ("Designer", 2), ("Trainer", 2),
         ("Advocate", 2), ("Organizer", 2), ("Organiser", 2), ("Navigator", 1),
         ("Caseworker", 2), ("Technician", 2), ("Economist", 1), ("Scientist", 1),
         ("Editor", 1), ("Producer", 1), ("Curator", 1), ("Mobiliser", 1), ("Liaison", 1),
         ("Partner", 2), ("Generalist", 1), ("Architect", 1), ("Developer", 2)]

# (weight, phrases) for titles that the classifier places in a sector.
SECTOR_TITLES = [
    (311, ["Education", "School Improvement", "Curriculum", "Early Childhood", "Teacher Training",
           "Teaching", "Learning Outcomes"]),
    (206, ["Humanitarian", "Emergency", "Humanitarian Response", "Emergency Response",
           "Crisis Response", "Humanitarian Affairs"]),
    (114, ["Public Health", "Primary Health Care", "Maternal Health", "Medical", "Nursing"]),
    (101, ["Disability Inclusion", "Disability Rights", "Inclusive Education"]),
    (64, ["MEAL", "MEL", "M&E", "Monitoring and Evaluation"]),
    (60, ["Agriculture", "Agronomy", "Livestock", "Agribusiness"]),
    (52, ["Climate", "Climate Change", "Environmental Policy"]),
    (51, ["Epidemiology", "Malaria", "HIV", "Immunization", "Tuberculosis"]),
    (45, ["Nutrition", "Nutrition and Food"]),
    (40, ["Peacebuilding", "Rule of Law", "Conflict Prevention", "Governance"]),
    (39, ["Human Rights"]),
    (34, ["Mental Health", "MHPSS", "Psychosocial Support"]),
    (31, ["WASH", "Sanitation", "Hygiene"]),
    (30, ["Refugee", "Displacement", "Migration"]),
    (19, ["Child Protection"]),
    (17, ["Conservation", "Forestry", "Natural Resource Management"]),
    (16, ["Anti-Corruption", "Transparency"]),
    (16, ["Livelihoods", "Economic Recovery", "Microfinance"]),
    (12, ["Social Protection", "Social Policy", "Cash Transfer"]),
    (11, ["Shelter", "CCCM"]),
    (7, ["Irrigation", "Watershed"]),
    (5, ["Digital Transformation"]),
    (4, ["Gender Equality"]),
    (4, ["Disaster Risk Reduction"]),
    (4, ["Climate Adaptation"]),
    (3, ["Renewable Energy"]),
]

# (weight, phrases) for support functions.
SUPPORT_TITLES = [
    (150, ["Finance {r}", "Accountant", "Finance {r}", "Budget {r}", "Treasury {r}"]),
    (130, ["Communications {r}", "Communication {r}", "Communications {r}", "Media Relations {r}"]),
    (60, ["Human Resources {r}", "HR {r}", "Talent Acquisition {r}", "Administrative Assistant",
          "Operations Manager", "Office Manager", "Recruitment {r}"]),
    (45, ["Fundraising {r}", "Philanthropy {r}", "Resource Mobilisation {r}"]),
    (65, ["Partnerships {r}", "Partnership {r}", "Donor Relations {r}", "External Relations {r}"]),
    (100, ["ICT {r}", "Software Engineer", "Information Technology {r}", "Systems Administrator"]),
    (69, ["Programme Manager", "Program Manager", "Project Manager"]),
    (55, ["Logistics {r}", "Procurement {r}", "Supply Chain {r}"]),
    (45, ["Legal {r}", "Legal Counsel", "Attorney", "Compliance Officer"]),
    (30, ["Talent Pool", "{s} Roster", "Expression of Interest"]),
    (30, ["Driver", "Receptionist", "Cook", "Retail Assistant"]),
    (8, ["Interpreter", "Translator"]),
    (6, ["Security Officer", "Safety Officer"]),
]
SUPPORT_ROLES = ["Officer", "Manager", "Coordinator", "Assistant", "Specialist", "Associate",
                 "Analyst", "Lead"]

QUALIFIERS = """East|West|North|South|Central|Coastal|Highlands|Lowlands|Delta|Valley|Basin|
Corridor|Metro|Greater|Upper|Lower|Northern|Southern|Eastern|Western|Sahel|Horn|Mekong|
Andes|Balkans|Caucasus|Great Lakes|Lake Chad|Indo-Pacific|Caribbean|Levant|Maghreb|
Phase II|Phase III|Cohort|Pilot|Scale-up|Bridge|Flagship|Joint|Multi-donor|Bilateral|
Multilateral|Trust Fund|Window|Facility|Hub|Lab|Academy|Institute|Centre|Center|Network|
Initiative|Alliance|Accelerator|Observatory|Scholars Programme|Campaign|Summit|Forum|
Week|Awards|Prize|Challenge Fund|Seed Fund|Resilience Fund|Recovery Plan|Masterplan""".replace(
    "\n", "").split("|")

ORG_A = """Open|Common|Shared|Bright|Green|Blue|Northern|Southern|Global|Civic|Fair|Just|
Kindred|Living|Rising|United|Allied|Forward|Future|Hopeful|Harbour|Harvest|Lantern|Meridian|
Mosaic|Compass|Anchor|Bridge|Cedar|Willow|River|Summit|Horizon|Beacon|Ember|Meadow|Prairie|
Coastal|Highland|Urban|Rural|Neighbourly|People's|Community|Family|Children's|Youth""".replace(
    "\n", "").split("|")
ORG_B = """Ground|Path|Roots|Voices|Hands|Futures|Horizons|Waters|Lands|Seeds|Wings|Steps|
Works|Action|Access|Impact|Partners|Collective|Commons|Circle|Society|Council|Trust|Fund|
Alliance|Network|Institute|Initiative|Centre|Center|Coalition|Project|Movement|Forum|
Exchange|Foundation|Relief|Aid|Care|Link|League|Union|Assembly|Guild|Lab""".replace(
    "\n", "").split("|")

CITIES = {
    "GB": ["London", "Manchester", "Oxford", "Edinburgh", "Bristol", "Birmingham"],
    "CH": ["Geneva", "Bern", "Zurich", "Lausanne"], "KE": ["Nairobi", "Mombasa", "Kisumu", "Kakuma"],
    "CD": ["Kinshasa", "Goma", "Bukavu", "Bunia"], "CA": ["Toronto", "Ottawa", "Montreal"],
    "ET": ["Addis Ababa", "Jijiga", "Mekelle"], "TH": ["Bangkok", "Chiang Mai", "Mae Sot"],
    "FR": ["Paris", "Lyon", "Marseille"], "MX": ["Mexico City", "Guadalajara", "Tapachula"],
    "DE": ["Berlin", "Bonn", "Frankfurt", "Hamburg"], "PS": ["Ramallah", "Gaza", "Jerusalem"],
    "NG": ["Abuja", "Lagos", "Maiduguri"], "CO": ["Bogota", "Cucuta", "Medellin"],
    "IN": ["New Delhi", "Mumbai", "Bengaluru"], "JO": ["Amman", "Irbid", "Mafraq"],
    "UG": ["Kampala", "Gulu", "Arua"], "BE": ["Brussels", "Antwerp"], "NL": ["The Hague", "Amsterdam"],
    "ES": ["Madrid", "Barcelona", "Valencia"], "HT": ["Port-au-Prince", "Cap-Haitien"],
    "EG": ["Cairo", "Alexandria"], "ZM": ["Lusaka", "Ndola"], "SN": ["Dakar", "Saint-Louis"],
    "UA": ["Kyiv", "Lviv", "Kharkiv"], "MZ": ["Maputo", "Pemba", "Beira"],
}
US_CITIES = {
    "CA": ["San Francisco", "Oakland", "Los Angeles", "Sacramento", "Berkeley", "San Diego"],
    "NY": ["New York", "Brooklyn", "Albany", "Buffalo"], "DC": ["Washington"],
    "PA": ["Philadelphia", "Pittsburgh"], "AR": ["Little Rock", "Bentonville"],
    "TX": ["Austin", "Houston", "Dallas"], "HI": ["Honolulu"], "MD": ["Baltimore", "Bethesda"],
    "IL": ["Chicago"], "FL": ["Miami", "Orlando"], "MO": ["St. Louis", "Kansas City"],
    "MN": ["Minneapolis"], "NC": ["Durham", "Raleigh"], "WA": ["Seattle"], "MI": ["Detroit"],
    "AZ": ["Phoenix"], "MA": ["Boston"], "GA": ["Atlanta"], "CO": ["Denver"],
}
NO_COUNTRY = {
    "other": ["East Africa", "West Africa", "Middle East", "Latin America", "Europe",
              "Multiple locations", "Various locations", "Global", "Worldwide", "Headquarters",
              "Field office", "South Asia", "Caribbean", "Duty station to be confirmed"],
    "remote": ["Remote", "Remote - Global", "Fully remote", "Remote (home based)"],
    "multi": ["Nairobi, Kenya; Kampala, Uganda", "London; Brussels", "Amman, Jordan; Beirut, Lebanon",
              "Dakar, Senegal; Bamako, Mali"],
}
