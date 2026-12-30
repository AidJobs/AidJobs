"""Deterministic synthetic catalogue shaped like production (shape.py).

The catalogue is a sequence of blocks. Each block holds PROD_OPEN jobs spread over
PROD_SOURCES employers with production's size distribution, so growth means more employers
(25,000 jobs is about 1,300 employers, in line with the plan's 1,000+). Job i depends only on
the seed and i, never on the total asked for, so a smaller catalogue is a prefix of a larger one.
"""
from __future__ import annotations

import bisect
import hashlib
import itertools
import random
import re
import sys
import uuid
from pathlib import Path

import shape
import vocab

DEFAULT_SEED = 20261230
BLOCK = shape.PROD_OPEN

_SYL_A = ("ka lo mi ren sa tu vel dor an bel cor fen gal har jun lin mar nor pel quin ros tal "
          "ver wil zan ash bri cal den eld fal gra hol ist kel lum mon nev or pra riv sel tor "
          "ulm val wen yar").split()
_SYL_B = ["a", "e", "i", "o", "u", "en", "ar", "is", "on", "al", "ur", "eth", "ow", "ia"]
_SYL_C = ["ton", "mere", "vale", "ford", "wick", "dale", "mont", "ria", "ndo", "ssa", "pur",
          "abad", "grad", "ville", "stad", "burg", "ano", "eko", "uma", "iri", "esh", "ova",
          "ley", "by", "ham", "port", "stead", "more", "wyn", "dex", "lis", "ra"]

# Phrases the real detectors read. Weights were tuned so the derived facts land near
# production's mix (shape.FACTS); the harness reports the mix it produced.
_MODALITY = [
    ("This is a fully remote position.", 417),
    ("This is a hybrid role with two days a week in the office.", 240),
    ("This position is fully remote or hybrid depending on location.", 67),
    ("This is a home-based or hybrid role.", 20),
    ("This is a home-based role with occasional travel.", 17),
    ("This is a fully remote, home-based position.", 9),
]
_CONTRACT_PHRASE = [
    ("Contract type: Fixed-term", 9), ("Contract type: Consultancy", 11),
    ("Contract type: Internship", 5.5), ("Contract type: Temporary", 3),
    ("Contract type: Fellowship", 2), ("", 69.5),
]
_SECTOR_SDG = {"Health": 3, "Education": 4, "Protection": 16, "WASH & water": 6,
               "Food & agriculture": 2, "Climate & nature": 13, "Humanitarian": 17,
               "Peace & governance": 16, "Economic opportunity": 8, "Evidence & learning": 17}
_ORG_SECTORS = [("Humanitarian", 1100), ("Peace & governance", 850), ("Education", 450),
                ("Economic opportunity", 600), ("Protection", 420), ("Health", 220),
                ("Food & agriculture", 400), ("Climate & nature", 480),
                ("Evidence & learning", 60), ("WASH & water", 40)]
_GRADES = ["P-2", "P-3", "P-3", "P-3", "P-4", "P-4", "P-5", "NO-B", "NO-C", "NO-C", "G-5",
           "G-6", "G-7", "NO-A"]
_SHORT = "log gap bid kit fee map hub lab run set mix key way use end aim".split()
_GLUE = ["of the", "in the", "to the", "and the", "for the", "with a", "on the", "by the",
         "as a", "at the", "from our", "to our", "in our", "with our"]


def _fresh(s):
    """A distinct str object with the same value."""
    if s is None:
        return None
    return (s + "\0")[:-1] if len(s) > 1 else s


def _rng(*parts) -> random.Random:
    h = hashlib.blake2b("/".join(map(str, parts)).encode(), digest_size=8).digest()
    return random.Random(int.from_bytes(h, "big"))


def _uuid(*parts) -> str:
    h = hashlib.blake2b("/".join(map(str, parts)).encode(), digest_size=16).digest()
    return str(uuid.UUID(bytes=h, version=4))


class Weighted:
    def __init__(self, pairs):
        self.items = [k for k, _ in pairs]
        self.cum = list(itertools.accumulate(w for _, w in pairs))

    def at(self, u: float):
        return self.items[min(bisect.bisect(self.cum, u * self.cum[-1]), len(self.items) - 1)]

    def pick(self, r: random.Random):
        return self.at(r.random())


def quantile(table, u: float) -> float:
    for (a, x), (b, y) in zip(table, table[1:]):
        if u <= b:
            return x if b == a else x + (y - x) * (u - a) / (b - a)
    return table[-1][1]


def _quota(pairs, n):
    """Exactly n items in the proportions of pairs (largest remainder)."""
    total = sum(w for _, w in pairs)
    raw = [(k, w * n / total) for k, w in pairs]
    counts = {k: int(v) for k, v in raw}
    left = n - sum(counts.values())
    for k, _ in sorted(raw, key=lambda kv: (-(kv[1] - int(kv[1])), kv[0]))[:left]:
        counts[k] += 1
    return counts


def _country_names():
    backend = str(Path(__file__).resolve().parents[2] / "apps" / "backend")
    if backend not in sys.path:
        sys.path.append(backend)
    from contracts.countries import COUNTRY_NAMES
    return COUNTRY_NAMES


_STATES = Weighted(shape.US_STATES)
_NO_COUNTRY = Weighted(shape.NO_COUNTRY_KINDS)
_LANG = Weighted(shape.LANGUAGES)
_CONTRACT_COL = Weighted(shape.CONTRACT_TYPES)
_ROLES = Weighted(vocab.ROLES)
_SECTOR_T = Weighted([(tuple(p), w) for w, p in vocab.SECTOR_TITLES])
_SUPPORT_T = Weighted([(tuple(p), w) for w, p in vocab.SUPPORT_TITLES])
_MOD = Weighted(_MODALITY)
_CON = Weighted(_CONTRACT_PHRASE)
_BROWSE = Weighted(_ORG_SECTORS)
_WORDS = [a + b + c for a in _SYL_A for b in _SYL_B for c in _SYL_C]


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "x"


class Catalogue:
    def __init__(self, seed: int = DEFAULT_SEED):
        self.seed = seed
        self._blocks = {}
        self._names = _country_names()
        r = _rng(seed, "vocab")
        words = list(_WORDS)
        r.shuffle(words)
        # One unique made-up word per employer; the rest is the long tail of rare words.
        self._org_words = [w.capitalize() for w in words[:4000]]
        self.tail = [w.capitalize() for w in words[4000:]]
        self.tail_lower = words[4000:]
        self.subjects = list(vocab.SUBJECTS)
        r.shuffle(self.subjects)
        self.subj_cum = list(itertools.accumulate(1 / (i + 8) ** 0.8
                                                  for i in range(len(self.subjects))))
        self.tail_cum = list(itertools.accumulate(1 / (i + 60) ** 0.6
                                                  for i in range(len(self.tail))))

    # --- layout ------------------------------------------------------------------------------

    def _block(self, b: int):
        if b in self._blocks:
            return self._blocks[b]
        r = _rng(self.seed, "block", b)
        sizes = list(shape.SOURCE_SIZES)
        other = _quota([(k, v) for k, v in shape.ORG_TYPE_SOURCES if k != "un"], len(sizes) - 2)
        rest = [k for k, n in other.items() for _ in range(n)]
        r.shuffle(rest)
        types = ["un", "un"] + rest

        # Deadlines cluster by employer: the UN employers always, a few others mostly.
        want = round(shape.DEADLINE_SHARE * BLOCK)
        dated = [0] * len(sizes)
        dated[0], dated[1] = sizes[0], sizes[1]
        want -= dated[0] + dated[1]
        order = [i for i in range(2, len(sizes)) if types[i] != "foundation"]
        r.shuffle(order)
        for i in order:
            if want <= 0:
                break
            dated[i] = min(want, max(1, round(sizes[i] * r.choice((0.5, 0.9, 1.0, 1.0)))))
            want -= dated[i]

        ein_left = round(shape.EIN_SHARE * BLOCK)
        has_ein = [False] * len(sizes)
        order = list(range(2, len(sizes)))
        r.shuffle(order)
        for i in order:
            if sizes[i] <= ein_left:
                has_ein[i] = True
                ein_left -= sizes[i]

        # Countries: production's exact mix, dealt so that employers cluster.
        left = _quota(shape.COUNTRIES, BLOCK)
        countries = [[] for _ in sizes]

        def deal(i, c, n):
            n = min(n, left[c], sizes[i] - len(countries[i]))
            left[c] -= n
            countries[i].extend([c] * n)

        for i in (0, 1):
            deal(i, "US", round(sizes[i] * 0.18))
            deal(i, "", round(sizes[i] * 0.12))
        order = list(range(2, len(sizes)))
        r.shuffle(order)
        for i in order:
            pool = [(c, n) for c, n in left.items() if n > 0]
            if has_ein[i] and left["US"] > 0 and r.random() < 0.6:
                home = "US"
            else:
                home = Weighted(pool).pick(r)
            deal(i, home, max(1, round(sizes[i] * r.choice((0.3, 0.45, 0.65, 0.8, 1.0, 1.0)))))
        # Fill the rest in runs of one country, so a mid-sized employer has a handful.
        for i in order + [0, 1]:
            while len(countries[i]) < sizes[i]:
                pool = [(c, n) for c, n in left.items() if n > 0]
                c = Weighted(pool).pick(r)
                deal(i, c, 1 if i < 2 else r.choice((1, 2, 2, 3, 4)))

        sources = []
        for i, size in enumerate(sizes):
            sr = _rng(self.seed, "source", b, i)
            name = self._org_name(sr, b, i, types[i])
            sectors = []
            k = sr.choice((2, 2, 3, 3, 3, 1)) if i > 1 else 3
            if i == 0:
                sectors = ["Humanitarian", "Peace & governance", "Protection"]
            elif i == 1:
                sectors = ["Humanitarian", "Peace & governance", "Economic opportunity"]
            while len(sectors) < k:
                s = _BROWSE.pick(sr)
                if s not in sectors:
                    sectors.append(s)
            sources.append({
                "id": _uuid(self.seed, "src", b, i),
                "org_id": _uuid(self.seed, "org", b, i),
                "org_name": name,
                "slug": f"{_slug(name)}-{b}-{i}",
                "host": f"{_slug(name)[:14].strip('-')}.example",
                "org_type": types[i] or None,
                "ein": f"{10 + b % 90:02d}-{i:03d}{b:04d}" if has_ein[i] else None,
                "size": size,
                "sectors": tuple(sectors),
                "sdgs": tuple(dict.fromkeys(_SECTOR_SDG[s] for s in sectors)),
                "seen_days": round(quantile(shape.SEEN_DAYS, sr.random()), 3),
                "boilerplate": "\n".join(self._sentence(sr, None) for _ in range(4)),
                "jargon": [sr.choice(self.tail) for _ in range(12)],
            })

        # Stratified draws, so shares hold at every size.
        def strat(n):
            v = [(j + r.random()) / n for j in range(n)]
            r.shuffle(v)
            return v

        n = BLOCK
        u_desc, u_remote, u_title, u_days = strat(n), strat(n), strat(n), strat(n)
        u_url, u_contract = strat(n), strat(n)
        slots = []
        for i, size in enumerate(sizes):
            flags = [True] * dated[i] + [False] * (size - dated[i])
            r.shuffle(flags)
            r.shuffle(countries[i])
            slots.extend((i, countries[i][j], flags[j]) for j in range(size))
        r.shuffle(slots)
        plan = [(s, c, d, u_desc[j], u_remote[j] < shape.REMOTE_SHARE, u_title[j], u_days[j],
                 u_url[j], u_contract[j])
                for j, (s, c, d) in enumerate(slots)]
        self._blocks[b] = (sources, plan)
        return self._blocks[b]

    def _org_name(self, r, b, i, kind):
        w = self._org_words[(b * len(shape.SOURCE_SIZES) + i) % len(self._org_words)]
        if b * len(shape.SOURCE_SIZES) + i >= len(self._org_words):
            w = f"{w} {b}"
        form = r.random()
        a, c = r.choice(vocab.ORG_A), r.choice(vocab.ORG_B)
        if kind == "un":
            return f"{w} {a} Agency"
        if kind == "foundation":
            name = f"{w} {a} Foundation" if form < 0.4 else f"{w} Foundation"
        elif form < 0.12:
            name = w
        elif form < 0.45:
            name = f"{w} {c}"
        elif form < 0.75:
            name = f"{a} {w} {c}"
        elif form < 0.85:
            name = f"{w} International"
        else:
            name = f"{c} for {a} {r.choice(vocab.SUBJECTS).split()[0]} {w}"
        if r.random() < 0.02:
            name = name.replace("e", "\u00e9", 1)
        return name

    def sources(self, n: int):
        used = set(self.source_of_each(n))
        out = []
        for b in range((n + BLOCK - 1) // BLOCK):
            out.extend(s for s in self._block(b)[0] if s["id"] in used)
        return out

    def source_of_each(self, n: int):
        for i in range(n):
            sources, plan = self._block(i // BLOCK)
            yield sources[plan[i % BLOCK][0]]["id"]

    def _source_at(self, i):
        sources, plan = self._block(i // BLOCK)
        return sources[plan[i % BLOCK][0]]["id"]

    # --- text --------------------------------------------------------------------------------

    def _subject(self, r):
        return self.subjects[bisect.bisect(self.subj_cum, r.random() * self.subj_cum[-1])]

    def _rare_i(self, r):
        return min(bisect.bisect(self.tail_cum, r.random() * self.tail_cum[-1]),
                   len(self.tail) - 1)

    def _rare(self, r):
        return self.tail[self._rare_i(r)]

    def _sentence(self, r, src, topic=None):
        c = r.choice
        V, A, N, P, G = vocab.VERBS, vocab.ADJECTIVES, vocab.NOUNS, vocab.PHRASES, _GLUE
        form = r.random()
        if form < 0.22:
            s = f"{c(V).capitalize()} the {c(A)} {c(N)} {c(G)} {c(N)} {c(P)}."
        elif form < 0.36:
            s = (f"{c(V).capitalize()} {c(A)} {c(N)}s for {r.randint(3, 900)} {c(N)}s, so that "
                 f"the {c(N)}s {c(V)} the {c(N)}.")
        elif form < 0.48:
            s = f"The {c(N)} will {c(V)} {c(A)} {c(N)} {c(G)} {c(N)} and {c(V)} it."
        elif form < 0.58:
            s = f"{r.randint(2, 15)} years of {c(A)} work in {c(N)} {c(G)} {c(N)}."
        elif form < 0.72:
            s = f"{c(V).capitalize()} {c(N)}, {c(N)} and {c(N)}."
        elif form < 0.80:
            s = f"{c(V).capitalize()} the {c(_SHORT)} {c(G)} {c(N)} to {c(V)} a {c(A)} {c(_SHORT)}."
        elif form < 0.92:
            who = c(src["jargon"]) if src else self._rare(r)
            s = f"Our {c(N)} in {self._rare(r)} works with {who} to {c(V)} the {c(N)}."
        else:
            s = (f"{c(V).capitalize()} {c(A)} {c(N)} {c(P)}: {c(N)}, {c(N)} and other "
                 f"{c(N)}-related {c(N)}s as assigned by the {c(N)}.")
        if topic and r.random() < 0.08:
            s = s[:-1] + f" on {topic.lower()}."
        if r.random() < 0.75:
            s = s[:-1] + f" ({self.tail_lower[self._rare_i(r)]} {self.tail_lower[self._rare_i(r)]})."
        return s

    def _title(self, r, src, target, place):
        kind = r.random()
        topic = None
        if kind < 0.31:
            core = r.choice(_SUPPORT_T.pick(r)).format(r=r.choice(vocab.SUPPORT_ROLES),
                                                       s=self._subject(r))
        elif kind < 0.71:
            topic = r.choice(_SECTOR_T.pick(r))
            core = f"{topic} {_ROLES.pick(r)}"
        else:
            core = f"{self._subject(r)} {_ROLES.pick(r)}"
            if r.random() < 0.35:
                core = f"{self._rare(r)} {core}"
        un = src["org_type"] == "un"
        roll = r.random()
        grade_p = 0.22 if un else 0.015
        if roll < grade_p:
            core = f"{core}, {r.choice(_GRADES)}"
        elif roll < grade_p + 0.08:
            core = f"Senior {core}"
        elif roll < grade_p + 0.165:
            core = (f"{r.choice(('Director of', 'Head of', 'Deputy Director,'))} {core}"
                    if r.random() < 0.6 else f"{core} Director")
        elif roll < grade_p + 0.205:
            core = f"{core} Consultant" if not un else f"National Consultant, {core}"
        elif roll < grade_p + 0.24:
            core = f"{core} Intern"
        title = core
        seps = (", ", " - ", ", ", " | ", ": ")
        while len(title) < target - 6:
            pick = r.random()
            if pick < 0.45:
                extra = self._rare(r)
            elif pick < 0.65:
                extra = f"{self._subject(r)} {r.choice(vocab.QUALIFIERS)}"
            elif pick < 0.82:
                extra = f"{r.choice(vocab.QUALIFIERS)} {self._rare(r)}"
            elif pick < 0.94 and place:
                extra = place
            else:
                extra = f"{self._subject(r)} and {self._subject(r)}"
            title += r.choice(seps) + extra
            if len(title) > 240:
                break
        if r.random() < shape.TITLE_NONASCII:
            title = title.replace(" - ", " \u2013 ") if " - " in title else title + " \u2013 " + r.choice(
                ("Charg\u00e9", "Coordinaci\u00f3n", "R\u00e9gion"))
        return title, topic

    def _description(self, r, src, length, topic, remote, dated):
        head = []
        con = _CON.pick(r)
        if con:
            head.append(con)
        if remote:
            head.append(_MOD.pick(r))
        if r.random() < 0.05:
            head.append(f"The assignment is for {r.choice((3, 6, 9, 11, 12, 18, 24))} months.")
        roll = r.random()
        if roll < 0.025:
            head.append("This post is open to nationals only.")
        elif roll < 0.03:
            head.append("This post is open to international applicants.")
        if not dated:
            roll = r.random()
            if roll < 0.03:
                head.append("Applications will be reviewed on a rolling basis.")
            elif roll < 0.1:
                head.append("We keep a rolling forecast of needs for the coming quarter.")
        wide = r.random() < shape.DESC_WIDE_SHARE
        if wide:
            head.append("The team\u2019s work is described below.")
        if length > 1500 and r.random() < 0.5:
            head += ["About us", src["boilerplate"]]
        head.append(r.choice(("Key responsibilities", "Responsibilities", "The role",
                              "Job description", "What you will do", "Position summary")))
        if topic:
            head.append(f"This role leads our {topic.lower()} work.")
            head.append(f"Experience delivering {topic.lower()} programmes is required.")
            if r.random() < 0.6:
                second = r.choice(_SECTOR_T.pick(r)).lower()
                head.append(f"Lead {second} programmes and deliver {second} activities.")
                head.append(f"Experience in {second} and {second} programming.")
        parts = list(head)
        size = sum(len(p) + 1 for p in parts)
        footer = []
        if length > 3000 and r.random() < 0.5:
            footer = ["How to apply", "Send your application through the careers page.",
                      "Equal opportunities", src["boilerplate"]]
        budget = length - sum(len(p) + 1 for p in footer)
        count = 0
        while size < budget:
            line = self._sentence(r, src, topic)
            if r.random() < 0.12:
                line += " " + self._sentence(r, src, topic)
            if wide and r.random() < 0.3:
                line = "\u2022 " + line
            parts.append(line)
            size += len(line) + 1
            count += 1
            if count % 14 == 0:
                h = r.choice(("Qualifications", "Requirements", "Experience", "Competencies",
                              "What we offer", "Working relationships", "Deliverables"))
                parts.append(h)
                size += len(h) + 1
        body = "\n".join(parts)[:max(budget, 0)]
        text = "\n".join([body] + footer) if footer else body
        return text[:length]

    def _location(self, r, iso):
        if not iso:
            kind = _NO_COUNTRY.pick(r)
            if kind == "blank":
                return None, None
            loc = r.choice(vocab.NO_COUNTRY[kind])
            if kind == "other" and r.random() < 0.35:
                loc = f"{self.tail[r.randrange(400)]} regional office"
            return loc, None
        if iso == "US":
            st = _STATES.pick(r)
            if st:
                cities = vocab.US_CITIES.get(st) or [self.tail[ord(st[0]) * 7 + ord(st[1])]]
                city = r.choice(cities) if r.random() < 0.85 else self.tail[r.randrange(300)]
                roll = r.random()
                if roll < 0.6:
                    return f"{city}, {st}", st
                if roll < 0.85:
                    return f"{city}, {st}, United States", st
                return f"{city}, {st} (hybrid, {r.randint(2, 4)} days on site)", st
            roll = r.random()
            if roll < 0.4:
                return "United States", None
            if roll < 0.7:
                return r.choice(("Remote, United States", "Remote - US", "Anywhere in the US")), None
            picks = r.sample(sorted(vocab.US_CITIES), r.choice((2, 2, 3, 5)))
            return "; ".join(f"{vocab.US_CITIES[p][0]}, {p}" for p in picks), None
        name = self._names.get(iso) or ("European Union" if iso == "EU" else iso)
        cities = vocab.CITIES.get(iso)
        if cities is None:
            k = (ord(iso[0]) * 31 + ord(iso[1])) * 3
            cities = self.tail[k:k + 3]
        roll = r.random()
        if roll < 0.3:
            return name, None
        if roll < 0.88:
            return f"{r.choice(cities)}, {name}", None
        if roll < 0.95:
            return f"{self.tail[r.randrange(500)]}, {name}", None
        return (f"{r.choice(cities)}, {name}; {self._rare(r)}, {name}; "
                f"{r.choice(cities)} field office, {name}"), None

    # --- jobs --------------------------------------------------------------------------------

    def job(self, i: int, variant: int = 0, with_text: bool = True) -> dict:
        """Job i. A variant is another job of the same employer (used for inserts)."""
        sources, plan = self._block(i // BLOCK)
        s, iso, dated, u_desc, remote, u_title, u_days, u_url, u_contract = plan[i % BLOCK]
        src = sources[s]
        r = _rng(self.seed, "job", i, variant)
        if variant:
            u_desc, u_title, u_days, u_url, u_contract = (r.random() for _ in range(5))
        loc, state = self._location(r, iso)
        place = loc.split(",")[0] if loc and iso else None
        title, topic = self._title(r, src, quantile(shape.TITLE_QUANTILES, u_title) - 5, place)
        jid = _uuid(self.seed, "job", i, variant)
        base = f"https://{src['host']}/{jid[:13]}"
        want = int(quantile(shape.URL_QUANTILES, u_url))
        url = base if want <= len(base) else (base + "/" + (_slug(title) + "-") * 12)[:want]
        contract = _CONTRACT_COL.at(u_contract) or None
        lang = _LANG.pick(r)
        desc = None
        if with_text and u_desc >= shape.DESC_EMPTY:
            length = int(quantile(shape.DESC_QUANTILES,
                                  (u_desc - shape.DESC_EMPTY) / (1 - shape.DESC_EMPTY)))
            desc = self._description(r, src, length, topic, remote, dated)
        return {
            "id": jid,
            "source_id": src["id"],
            "organisation_id": src["org_id"],
            "org_name": _fresh(src["org_name"]),
            "title": _fresh(title),
            "location_raw": _fresh(loc),
            "country_iso": iso or None,
            "us_state": state,
            "is_remote": remote,
            "deadline_days": int(quantile(shape.DEADLINE_DAYS, u_days)) if dated else None,
            "apply_url": url,
            "seen_days": src["seen_days"],
            "description": desc,
            "contract_type": contract,
            "advert_language": lang,
        }

    def jobs(self, n: int, start: int = 0, with_text: bool = True):
        for i in range(start, n):
            yield self.job(i, with_text=with_text)

    def _slots_by_source(self, n):
        key = ("slots", n)
        if key not in self._blocks:
            by = {}
            for i, sid in enumerate(self.source_of_each(n)):
                by.setdefault(sid, []).append(i)
            self._blocks[key] = by
        return self._blocks[key]

    def change_batch(self, n: int, k: int, size: int, reseen: int = 0, avoid=()) -> dict:
        """The k-th change batch of `size` jobs, as crawls would leave it.

        Changes cluster on employers drawn in proportion to their size, at most about 8 a
        crawl. A quarter of the batch is replaced (one insert per expiry), the rest updated.
        `reseen` further jobs of the same employers get a new last_seen_at. Slots in `avoid`
        are left alone, so several batches can be applied one after another."""
        r = _rng(self.seed, "batch", n, k, size)
        by = self._slots_by_source(n)
        swaps = max(1, size // 4) if size >= 2 else 0
        updates = size - 2 * swaps
        used = updates + swaps
        if used + len(avoid) > n // 2:
            raise ValueError("change batch too large for this catalogue")
        chosen, seen, touched = [], set(avoid), []
        per_crawl = max(1, min(used, 8))
        while len(chosen) < used:
            sid = self._source_at(r.randrange(n))
            pool = [i for i in by[sid] if i not in seen]
            take = r.sample(pool, min(len(pool), per_crawl, used - len(chosen)))
            if take:
                chosen += take
                seen.update(take)
                if sid not in touched:
                    touched.append(sid)
        upd = []
        for i in chosen[:updates]:
            j = self.job(i, with_text=False)
            upd.append({"id": j["id"], "old_title": j["title"],
                        "title": j["title"] + f" (revised {k + 1})"})
        expire = [self.job(i, with_text=False)["id"] for i in chosen[updates:]]
        insert = [self.job(i, variant=k + 1) for i in chosen[updates:]]
        rest = [i for sid in touched for i in by[sid] if i not in seen]
        again = r.sample(rest, min(reseen, len(rest)))
        return {"update": upd, "expire": expire, "insert": insert, "sources": touched,
                "slots": chosen,
                "reseen": [_uuid(self.seed, "job", i, 0) for i in again]}
