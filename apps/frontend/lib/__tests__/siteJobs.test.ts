import {
  DEADLINE_LABELS,
  daysUntil,
  formatDate,
  isoFromLocation,
  isOpen,
  isRemoteModality,
  localDay,
  matchesDeadline,
  normaliseJobs,
  recommendedOrder,
  sortByDeadline,
  utcDay,
  WORK_STYLE_REMOTE_LABEL,
  type DeadlineFilter,
  type RawJob,
} from '../site/jobs';
import { EMPTY_FACTS } from '../site/facts';

const TODAY = Date.UTC(2026, 9, 23);

function raw(id: string, extra: Partial<RawJob> = {}): RawJob {
  return {
    id,
    title: `Job ${id}`,
    org: 'UNICEF',
    location: 'Nairobi, Kenya',
    country_iso: null,
    deadline: null,
    apply_url: `https://jobs.example.org/${id}`,
    last_seen_at: '2026-10-22T10:00:00+00:00',
    ...extra,
  };
}

describe('days', () => {
  it('reads the server day in UTC', () => {
    expect(utcDay(Date.UTC(2026, 9, 23, 23, 59))).toBe(TODAY);
    expect(utcDay(Date.UTC(2026, 9, 23, 0, 0))).toBe(TODAY);
  });

  it("reads the visitor's day on their own clock", () => {
    const now = new Date(2026, 9, 23, 0, 30);
    expect(localDay(now.getTime())).toBe(TODAY);
    expect(localDay(new Date(2026, 9, 22, 23, 59).getTime())).toBe(Date.UTC(2026, 9, 22));
  });

  it('counts days left from the given day, not the clock', () => {
    expect(daysUntil('2026-10-23', TODAY)).toBe(0);
    expect(daysUntil('2026-10-24', TODAY)).toBe(1);
    expect(daysUntil('2026-10-22', TODAY)).toBe(-1);
    expect(daysUntil(null, TODAY)).toBeNull();
    expect(daysUntil('not a date', TODAY)).toBeNull();
  });

  it('hides a job once its deadline has passed, and keeps jobs without one', () => {
    const jobs = normaliseJobs([raw('past', { deadline: '2026-10-22' }), raw('today', { deadline: '2026-10-23' }), raw('none')], TODAY, utcDay);
    expect(jobs.filter(isOpen).map((j) => j.id)).toEqual(['today', 'none']);
    const nextDay = normaliseJobs([raw('today', { deadline: '2026-10-23' })], TODAY + 86_400_000, utcDay);
    expect(nextDay.filter(isOpen)).toHaveLength(0);
  });

  it('counts calendar days since the job was last seen', () => {
    const [old] = normaliseJobs([raw('a', { last_seen_at: '2026-09-01T08:00:00+00:00' })], TODAY, utcDay);
    expect(old.seenDaysAgo).toBe(52);
    const [late] = normaliseJobs([raw('b', { last_seen_at: '2026-10-22T23:30:00+00:00' })], TODAY, utcDay);
    expect(late.seenDaysAgo).toBe(1);
    const [same] = normaliseJobs([raw('c', { last_seen_at: '2026-10-23T00:10:00+00:00' })], TODAY, utcDay);
    expect(same.seenDaysAgo).toBe(0);
  });

  it('writes a date as given and a moment on the local clock', () => {
    expect(formatDate('2026-10-23')).toBe('23 Oct 2026');
    const moment = new Date(2026, 9, 23, 0, 25);
    expect(formatDate(moment.toISOString())).toBe('23 Oct 2026');
    expect(formatDate(null)).toBe('');
    expect(formatDate('garbage')).toBe('');
  });
});

describe('locations', () => {
  it('reads the country from the location when there is no code', () => {
    const [job] = normaliseJobs([raw('a', { location: 'Juba, South Sudan' })], TODAY, utcDay);
    expect(job.iso).toBe('SS');
    expect(job.country).toBe('South Sudan');
    expect(job.place).toBe('Juba, South Sudan');
  });

  it('finds the country in any part, from the right', () => {
    expect(isoFromLocation('Afghanistan, various sites')).toBe('AF');
    expect(isoFromLocation('Yangon, Bahan Township, Myanmar')).toBe('MM');
    expect(isoFromLocation('Dar es Salaam, United Republic of Tanzania')).toBe('TZ');
  });

  it('does not place a region, a global role, multi-country lists, or an excluded country', () => {
    expect(isoFromLocation('West Africa, various contexts')).toBeNull();
    expect(isoFromLocation('To be deployed globally')).toBeNull();
    expect(isoFromLocation('within the Caribbean Multi-Country Office (excluding Kingston, Jamaica)')).toBeNull();
    expect(isoFromLocation('Somalia / Nairobi, Kenya')).toBeNull();
    expect(isoFromLocation('Dakar, Senegal; Nairobi, Kenya; Addis Ababa, Ethiopia')).toBeNull();
    expect(isoFromLocation('Frankfurt; Berlin; Austria')).toBeNull();
    expect(isoFromLocation('United States + International (Remote)')).toBeNull();
    expect(isoFromLocation(null)).toBeNull();
  });

  it('strips non-exclusion parentheticals, qualifiers, inverted UN names, and Georgia US client-side', () => {
    expect(isoFromLocation('United States (Remote)')).toBe('US');
    expect(isoFromLocation('United States (Remote / Hybrid)')).toBe('US');
    expect(isoFromLocation('Kenya (Remote / Hybrid)')).toBe('KE');
    expect(isoFromLocation('Kenya (Nairobi, Mombasa)')).toBe('KE');
    expect(isoFromLocation('Belgium (Policy Consulting)')).toBe('BE');
    expect(isoFromLocation('US Remote')).toBe('US');
    expect(isoFromLocation('CDP Worldwide-Japan')).toBe('JP');
    expect(isoFromLocation('Congo, Democratic Republic of the')).toBe('CD');
    expect(isoFromLocation('Congo, Republic of the')).toBe('CG');
    expect(isoFromLocation('Congo, Former Zaire')).toBeNull();
    expect(isoFromLocation('Atlanta, Georgia')).toBe('US');
    expect(isoFromLocation('Atlanta, Georgia, United States')).toBe('US');
    expect(isoFromLocation('Georgia (USA)')).toBe('US');
    expect(isoFromLocation('Tbilisi, Georgia')).toBe('GE');
    expect(isoFromLocation('Nairobi, Kenya (or Kampala, Uganda)')).toBeNull();
    expect(isoFromLocation('Kenya-Uganda')).toBeNull();
  });

  it('appends the country to place when location_raw omits it, without duplicating it', () => {
    const [oyo, austin, ny, already, blankPlaced, drcInverted, cdpJapan] = normaliseJobs(
      [
        raw('1', { location: 'Oyo', country_iso: 'NG' }),
        raw('2', { location: 'Austin, TX', country_iso: 'US' }),
        raw('3', { location: 'New York, New York', country_iso: 'US' }),
        raw('4', { location: 'Juba, South Sudan', country_iso: 'SS' }),
        raw('5', { location: null, country_iso: 'IT', is_remote: true }),
        raw('6', { location: 'Congo, Democratic Republic of the', country_iso: 'CD' }),
        raw('7', { location: 'CDP Worldwide-Japan', country_iso: 'JP' }),
      ],
      TODAY,
      utcDay,
    );
    expect(oyo.place).toBe('Oyo, Nigeria');
    expect(austin.place).toBe('Austin, TX, United States');
    expect(ny.place).toBe('New York, United States');
    expect(already.place).toBe('Juba, South Sudan');
    expect(blankPlaced.place).toBe('Italy');
    expect(blankPlaced.locationScope).toBe('country');
    expect(drcInverted.place).toBe('Congo, Democratic Republic of the');
    expect(cdpJapan.place).toBe('CDP Worldwide-Japan');
  });

  it('treats place without a country as other_places or unlisted; remote wording is not a place bucket', () => {
    const [remote, multi, parenMulti, semiMulti, roster, venue, placed, onlineTitle, sensingTitle, junk] =
      normaliseJobs(
        [
          raw('1', { location: 'Remote', is_remote: true }),
          raw('2', { location: 'Somalia / Nairobi, Kenya' }),
          raw('3', { location: 'Nairobi, Kenya (or Kampala, Uganda)' }),
          raw('4', { location: 'Frankfurt; Berlin; Austria' }),
          raw('5', {
            location: null,
            title: 'Global Roster: Child Protection Consultants, Remote-based',
            is_remote: true,
          }),
          raw('6', { location: 'Clinton Presidential Center' }),
          raw('7', { location: 'South Africa', country_iso: 'ZA' }),
          raw('8', { location: null, title: 'Online Communications Specialist' }),
          raw('9', { location: null, title: 'Remote Sensing Specialist' }),
          raw('10', { location: 'OTHER' }),
        ],
        TODAY,
        utcDay,
      );
    expect(remote.locationScope).toBe('unlisted');
    expect(isRemoteModality(remote)).toBe(true);
    expect(multi.locationScope).toBe('global_roster');
    expect(parenMulti.locationScope).toBe('global_roster');
    expect(semiMulti.locationScope).toBe('global_roster');
    expect(roster.locationScope).toBe('global_roster');
    expect(isRemoteModality(roster)).toBe(true);
    expect(venue.locationScope).toBe('other_places');
    expect(placed.locationScope).toBe('country');
    expect(onlineTitle.locationScope).toBe('unlisted');
    expect(sensingTitle.locationScope).toBe('unlisted');
    expect(junk.locationScope).toBe('unlisted');
  });

  it('uses one Remote modality signal that can coexist with a duty-station country', () => {
    const [withCountry, remoteOnly, factsOnly] = normaliseJobs(
      [
        raw('1', {
          location: 'Ghana',
          country_iso: 'GH',
          is_remote: false,
          facts: { ...EMPTY_FACTS, remote: true },
        }),
        raw('2', { location: 'Remote', is_remote: true, facts: { ...EMPTY_FACTS, remote: true } }),
        raw('3', {
          location: 'Kinshasa, DRC',
          country_iso: 'CD',
          title: 'Consultant, Remote with travel',
          facts: { ...EMPTY_FACTS, remote: true },
        }),
      ],
      TODAY,
      utcDay,
    );
    expect(withCountry.locationScope).toBe('country');
    expect(isRemoteModality(withCountry)).toBe(true);
    expect(remoteOnly.locationScope).toBe('unlisted');
    expect(isRemoteModality(remoteOnly)).toBe(true);
    expect(factsOnly.locationScope).toBe('country');
    expect(isRemoteModality(factsOnly)).toBe(true);
    expect(WORK_STYLE_REMOTE_LABEL).toContain('home-based');
  });

  it('resolves office prefixes and ISO-3 Other cities, and treats flexible European strings as global_roster', () => {
    expect(isoFromLocation('FO Syria')).toBe('SY');
    expect(isoFromLocation('FO West Bank')).toBe('PS');
    expect(isoFromLocation('FO Jordan')).toBe('JO');
    expect(isoFromLocation('LEB - Other cities')).toBe('LB');
    expect(isoFromLocation('ARG - Other cities')).toBe('AR');
    expect(isoFromLocation('PAR - Other cities')).toBe('PY');
    expect(isoFromLocation('HQ Amman')).toBeNull(); // city-only; backend stores country_iso
    expect(isoFromLocation('SANTIAGO')).toBeNull();
    expect(isoFromLocation('ABYEI')).toBeNull();
    expect(isoFromLocation('OTHER')).toBeNull();

    const [fo, european, flexible, other] = normaliseJobs(
      [
        raw('1', { location: 'FO Syria' }),
        raw('2', {
          location:
            "Any European country, subject to One Acre Fund's ability to employ in the proposed location",
        }),
        raw('3', { location: 'Flexible, Countries of Operations' }),
        raw('4', { location: 'OTHER' }),
      ],
      TODAY,
      utcDay,
    );
    expect(fo.iso).toBe('SY');
    expect(fo.locationScope).toBe('country');
    expect(european.locationScope).toBe('global_roster');
    expect(flexible.locationScope).toBe('global_roster');
    expect(other.locationScope).toBe('unlisted');
  });

  it('resolves ATS ISO2-city and bare non-colliding ISO2, and leaves ambiguous places unplaced', () => {
    expect(isoFromLocation('ET-Gode')).toBe('ET');
    expect(isoFromLocation('GQ-Bata')).toBe('GQ');
    expect(isoFromLocation('GW-Bissau')).toBe('GW');
    expect(isoFromLocation('ET')).toBe('ET');
    expect(isoFromLocation('SA')).toBe('SA');
    // Trailing SA is not whole-location bare ISO2; Jeddah resolves via stored iso / backend.
    expect(isoFromLocation('Jeddah HQ, SA')).toBeNull();
    expect(isoFromLocation('Pristina, GB')).toBeNull(); // city+code; client has no place table
    expect(isoFromLocation('US-VA-Harrisonburg')).toBe('US');
    expect(isoFromLocation('US-DE-Berlin')).toBe('US');
    // City+state without a US- prefix still needs the backend place table.
    expect(isoFromLocation('Redwood City, CA (Hybrid)')).toBeNull();
    expect(isoFromLocation('AL')).toBeNull();
    expect(isoFromLocation('CA')).toBeNull();
    expect(isoFromLocation('GA')).toBeNull();
    expect(isoFromLocation('FO')).toBeNull();
    expect(isoFromLocation('NA')).toBeNull();
    expect(isoFromLocation('ST-LOUIS')).toBeNull(); // all-caps Saint form; not Title-Case ISO2-City
    expect(isoFromLocation('AD-DAMAZIN')).toBeNull();
    expect(isoFromLocation('Georgia Office')).toBeNull();
    expect(isoFromLocation('Nairobi Office')).toBeNull();
    expect(isoFromLocation('FO-Amman')).toBeNull(); // prefix stripped to city-only
    expect(isoFromLocation('ET-Gode, Nairobi')).toBeNull();
    expect(isoFromLocation('ET-Gode (Nairobi)')).toBeNull();
    expect(isoFromLocation('SANTIAGO')).toBeNull();
    expect(isoFromLocation('VALENCIA')).toBeNull();
    expect(isoFromLocation('ABYEI')).toBeNull();
    expect(isoFromLocation('KINGSTON')).toBeNull();
    expect(isoFromLocation('Jerusalem')).toBeNull();
    expect(isoFromLocation('East Jerusalem')).toBeNull();
    expect(isoFromLocation('La Paz')).toBeNull();
    expect(isoFromLocation('2 Locations')).toBeNull();
    expect(isoFromLocation('PHNOM-PENH')).toBeNull(); // hyphenated city; not ISO2-City
    expect(isoFromLocation('FO-Syria')).toBe('SY');
  });
});

describe('Recommended order', () => {
  it('puts the soonest deadline first, mixes organisations, and puts jobs unseen for 30 days last', () => {
    const jobs = normaliseJobs(
      [
        raw('u1', { deadline: '2026-10-24' }),
        raw('u2', { deadline: '2026-10-25' }),
        raw('u3', { deadline: '2026-10-26' }),
        raw('o1', { org: 'Oxfam GB', deadline: '2026-11-20' }),
        raw('old', { deadline: '2026-10-23', last_seen_at: '2026-09-01T08:00:00+00:00' }),
        raw('open', { deadline: null, listed_on: '2026-10-01' }),
      ],
      TODAY,
      utcDay,
    );
    expect(recommendedOrder(jobs).map((j) => j.id)).toEqual(['u1', 'u2', 'o1', 'u3', 'open', 'old']);
  });

  it('sorts undated vacancies newest first and puts undated roster-like jobs after them', () => {
    const jobs = normaliseJobs(
      [
        raw('dated', { deadline: '2026-11-01', org: 'A' }),
        raw('vac-old', { listed_on: '2026-08-01', org: 'B', title: 'Finance Officer' }),
        raw('vac-new', { listed_on: '2026-10-20', org: 'C', title: 'Health Officer' }),
        raw('roster', {
          listed_on: '2026-10-22',
          org: 'D',
          title: 'Talent Pool',
          roster_like: true,
        }),
      ],
      TODAY,
      utcDay,
    );
    expect(recommendedOrder(jobs).map((j) => j.id)).toEqual([
      'dated',
      'vac-new',
      'vac-old',
      'roster',
    ]);
  });

  it('breaks listed_on ties by job id', () => {
    const jobs = normaliseJobs(
      [
        raw('bbb', { listed_on: '2026-10-01', org: 'A' }),
        raw('aaa', { listed_on: '2026-10-01', org: 'B' }),
      ],
      TODAY,
      utcDay,
    );
    expect(recommendedOrder(jobs).map((j) => j.id)).toEqual(['aaa', 'bbb']);
  });

  it('applies the two-in-a-row organisation limit inside each undated group', () => {
    const jobs = normaliseJobs(
      [
        raw('v1', { listed_on: '2026-10-20', org: 'Same' }),
        raw('v2', { listed_on: '2026-10-19', org: 'Same' }),
        raw('v3', { listed_on: '2026-10-18', org: 'Same' }),
        raw('v-other', { listed_on: '2026-01-01', org: 'Other' }),
        raw('r1', { listed_on: '2026-10-20', org: 'Same', roster_like: true, title: 'Talent Pool A' }),
        raw('r2', { listed_on: '2026-10-19', org: 'Same', roster_like: true, title: 'Talent Pool B' }),
        raw('r3', { listed_on: '2026-10-18', org: 'Same', roster_like: true, title: 'Talent Pool C' }),
        raw('r-other', {
          listed_on: '2026-01-01',
          org: 'Other',
          roster_like: true,
          title: 'General Application',
        }),
      ],
      TODAY,
      utcDay,
    );
    expect(recommendedOrder(jobs).map((j) => j.id)).toEqual([
      'v1',
      'v2',
      'v-other',
      'v3',
      'r1',
      'r2',
      'r-other',
      'r3',
    ]);
  });

  it('leaves Soonest deadline alphabetical for undated jobs', () => {
    const jobs = normaliseJobs(
      [
        raw('z', { title: 'Zebra', listed_on: '2026-10-22' }),
        raw('a', { title: 'Alpha', listed_on: '2026-01-01' }),
        raw('d', { title: 'Dated', deadline: '2026-10-24' }),
      ],
      TODAY,
      utcDay,
    );
    expect(sortByDeadline(jobs).map((j) => j.id)).toEqual(['d', 'a', 'z']);
  });

  it('agrees with the backend Recommended order fixture', () => {
    const FRESH = '2026-12-30T08:00:00+00:00';
    const STALE = '2026-11-20T08:00:00+00:00';
    const today = Date.UTC(2026, 11, 31);
    const jobs = normaliseJobs(
      [
        raw('d-soon', {
          title: 'Soon',
          org: 'Org A',
          deadline: '2027-01-05',
          last_seen_at: FRESH,
          listed_on: '2026-06-01',
        }),
        raw('d-later', {
          title: 'Later',
          org: 'Org B',
          deadline: '2027-02-01',
          last_seen_at: FRESH,
          listed_on: '2026-12-01',
        }),
        raw('u-new', {
          title: 'Vacancy New',
          org: 'Org A',
          last_seen_at: FRESH,
          listed_on: '2026-12-20',
        }),
        raw('u-old', {
          title: 'Vacancy Old',
          org: 'Org B',
          last_seen_at: FRESH,
          listed_on: '2026-10-01',
        }),
        raw('u-roster', {
          title: 'Talent Pool',
          org: 'Org C',
          last_seen_at: FRESH,
          listed_on: '2026-12-25',
          roster_like: true,
        }),
        raw('stale-dated', {
          title: 'Stale Dated',
          org: 'Org A',
          deadline: '2027-01-02',
          last_seen_at: STALE,
          listed_on: '2026-01-01',
        }),
        raw('stale-vac', {
          title: 'Stale Vacancy',
          org: 'Org B',
          last_seen_at: STALE,
          listed_on: '2026-12-28',
        }),
      ],
      today,
      utcDay,
    );
    expect(recommendedOrder(jobs).map((j) => j.id)).toEqual([
      'd-soon',
      'd-later',
      'u-new',
      'u-old',
      'u-roster',
      'stale-dated',
      'stale-vac',
    ]);
  });
});

describe('Deadline filter buckets', () => {
  it('partitions fixed, rolling, and blank deadlines into non-overlapping buckets', () => {
    const jobs = normaliseJobs(
      [
        raw('soon', { deadline: '2026-10-28' }),
        raw('month', { deadline: '2026-11-10' }),
        raw('later', { deadline: '2026-12-15' }),
        raw('rolling', { deadline: null, facts: { ...EMPTY_FACTS, rolling: true } }),
        raw('fixed-also-rolling', { deadline: '2026-10-28', facts: { ...EMPTY_FACTS, rolling: true } }),
        raw('none', { deadline: null, facts: { ...EMPTY_FACTS, rolling: false } }),
        raw('none-no-facts', { deadline: null }),
      ],
      TODAY,
      utcDay,
    );

    const keys = Object.keys(DEADLINE_LABELS) as DeadlineFilter[];
    expect(keys).toEqual(['soon', 'month', 'later', 'rolling', 'none']);

    // Every job matches exactly one bucket (non-overlapping invariant)
    for (const job of jobs) {
      const matched = keys.filter((k) => matchesDeadline(job, k));
      expect(matched).toHaveLength(1);
    }

    expect(jobs.filter((j) => matchesDeadline(j, 'rolling')).map((j) => j.id)).toEqual(['rolling']);
    expect(jobs.filter((j) => matchesDeadline(j, 'none')).map((j) => j.id)).toEqual(['none', 'none-no-facts']);
    expect(jobs.filter((j) => matchesDeadline(j, 'soon')).map((j) => j.id)).toEqual(['soon', 'fixed-also-rolling']);
  });
});
