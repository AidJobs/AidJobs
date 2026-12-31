/**
 * @jest-environment node
 *
 * T1-08: four public contract goldens + fail-on-drop.
 * Sync checklist (manual until T4-03): search-card ↔ project_card;
 * public-job ↔ public_job_payload + _PUBLIC_FIELDS; landing-catalog-item ↔ catalog_public_view;
 * landing-job-card ↔ _LIST_FIELDS (includes us_state; FE mapLandingJob does not map it).
 */
import fs from 'fs';
import path from 'path';
import { mapCatalogItem, mapLandingJob } from '../site/landings';
import { mapJob } from '../site/loadPublicJob';
import { toRawJob } from '../site/toRawJob';

const fixturesDir = path.join(__dirname, 'fixtures', 'public');

function readGolden(name: string): Record<string, unknown> {
  return JSON.parse(fs.readFileSync(path.join(fixturesDir, name), 'utf8')) as Record<string, unknown>;
}

function sabotageOrgName(item: Record<string, unknown>): Record<string, unknown> {
  const copy = { ...item };
  const value = copy.org_name;
  delete copy.org_name;
  copy.orgName = value;
  return copy;
}

describe('public contract goldens (T1-08)', () => {
  const searchCard = readGolden('search-card.json');
  const publicJob = readGolden('public-job.json');
  const catalogItem = readGolden('landing-catalog-item.json');
  const landingJob = readGolden('landing-job-card.json');

  it('maps search-card golden without dropping required fields', () => {
    const mapped = toRawJob(searchCard);
    expect(mapped).not.toBeNull();
    expect(mapped!.id).toBe(searchCard.id);
    expect(mapped!.title).toBeTruthy();
    expect(mapped!.org).toBe(searchCard.org_name);
    expect(mapped!.apply_url).toBe(searchCard.apply_url);
    expect(mapped!.ein_verified).toBe(true);
    expect(mapped!.listed_on).toBe(searchCard.listed_on);
    expect(mapped!.roster_like).toBe(searchCard.roster_like);
  });

  it('maps public-job golden without dropping required fields', () => {
    const mapped = mapJob(publicJob);
    expect(mapped).not.toBeNull();
    expect(mapped!.id).toBe(publicJob.id);
    expect(mapped!.title).toBeTruthy();
    expect(mapped!.org).toBe(publicJob.org_name);
    expect(mapped!.apply_url).toBe(publicJob.apply_url);
    expect(mapped!.date_posted).toBe('2026-11-01');
    expect(mapped!.valid_through).toBe('2027-06-01');
    expect(mapped!.working_end_at).toBeNull();
    expect(mapped!.listed_on).toBe(publicJob.listed_on);
    expect(mapped!.roster_like).toBe(publicJob.roster_like);
  });

  it('maps landing-catalog-item golden without dropping required fields', () => {
    const mapped = mapCatalogItem(catalogItem);
    expect(mapped).not.toBeNull();
    expect(mapped!.kind).toBe('country');
    expect(mapped!.slug).toBe('us');
    expect(mapped!.label).toBeTruthy();
    expect(mapped!.count).toBeGreaterThanOrEqual(1);
    expect(mapped!.path).toBe('/country/us');
  });

  it('maps landing-job-card golden without dropping required fields', () => {
    const mapped = mapLandingJob(landingJob);
    expect(mapped).not.toBeNull();
    expect(mapped!.id).toBe(landingJob.id);
    expect(mapped!.title).toBeTruthy();
    expect(mapped!.org).toBe(landingJob.org_name);
    expect(mapped!.apply_url).toBe(landingJob.apply_url);
  });

  it('list mapping keeps N golden cards (no silent drop)', () => {
    const cards = [searchCard, { ...searchCard, id: '33333333-3333-4333-8333-333333333333' }];
    const mapped = cards.map((c) => toRawJob(c)).filter(Boolean);
    expect(mapped).toHaveLength(cards.length);
  });

  it('sabotage: renaming org_name → orgName drops search cards (fail-on-drop)', () => {
    expect(toRawJob(sabotageOrgName(searchCard))).toBeNull();
    const cards = [searchCard, sabotageOrgName({ ...searchCard, id: '44444444-4444-4444-8444-444444444444' })];
    const mapped = cards.map((c) => toRawJob(c)).filter(Boolean);
    expect(mapped).toHaveLength(1);
    expect(mapped.length).not.toBe(cards.length);
  });

  it('sabotage: renaming org_name drops public job and landing job', () => {
    expect(mapJob(sabotageOrgName(publicJob))).toBeNull();
    expect(mapLandingJob(sabotageOrgName(landingJob))).toBeNull();
  });
});
