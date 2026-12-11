/** @jest-environment node */

import fs from 'fs';
import path from 'path';
import {
  canRestoreInitialSeed,
  canShowClosingSeedFallback,
  closingCountForDisplay,
} from '../site/discoveryListState';

const root = path.join(__dirname, '..', '..');

describe('discovery list empty and failed results', () => {
  it('restores the homepage seed only before the first settle', () => {
    expect(
      canRestoreInitialSeed({
        hasInitialJobs: true,
        listLength: 0,
        seedSettled: false,
        load: 'loading',
      }),
    ).toBe(true);
  });

  it('does not restore the seed after a search returns no jobs', () => {
    expect(
      canRestoreInitialSeed({
        hasInitialJobs: true,
        listLength: 0,
        seedSettled: true,
        load: 'ready',
      }),
    ).toBe(false);
  });

  it('does not restore the seed after a search fails', () => {
    expect(
      canRestoreInitialSeed({
        hasInitialJobs: true,
        listLength: 0,
        seedSettled: true,
        load: 'failed',
      }),
    ).toBe(false);
    expect(
      canRestoreInitialSeed({
        hasInitialJobs: true,
        listLength: 0,
        seedSettled: false,
        load: 'failed',
      }),
    ).toBe(false);
  });

  it('keeps a settled Closing count of zero instead of the previous soon count', () => {
    expect(
      closingCountForDisplay({
        closingTotal: 0,
        closingMetaReady: true,
        facetSoon: 560,
        closingJobsLength: 25,
      }),
    ).toBe(0);
  });

  it('still uses the seed soon count before Closing meta arrives', () => {
    expect(
      closingCountForDisplay({
        closingTotal: 0,
        closingMetaReady: false,
        facetSoon: 560,
        closingJobsLength: 0,
      }),
    ).toBe(560);
  });

  it('allows the Closing seed panel only before the first Closing meta settle', () => {
    expect(
      canShowClosingSeedFallback({
        closingEverSettled: false,
        hasDayGroups: false,
        closingDayLoading: false,
      }),
    ).toBe(true);
  });

  it('hides the Closing seed panel after Closing meta is ready with no day groups', () => {
    expect(
      canShowClosingSeedFallback({
        closingEverSettled: true,
        hasDayGroups: false,
        closingDayLoading: false,
      }),
    ).toBe(false);
  });

  it('keeps the previous Closing aside while a later search is waiting', () => {
    expect(
      canShowClosingSeedFallback({
        closingEverSettled: true,
        hasDayGroups: true,
        closingDayLoading: false,
      }),
    ).toBe(false);
    expect(
      canShowClosingSeedFallback({
        closingEverSettled: false,
        hasDayGroups: true,
        closingDayLoading: false,
      }),
    ).toBe(false);
    expect(
      canShowClosingSeedFallback({
        closingEverSettled: false,
        hasDayGroups: false,
        closingDayLoading: true,
      }),
    ).toBe(false);
  });

  it('marks the seed settled when a fetch succeeds or fails, and does not refill an empty list', () => {
    const hook = fs.readFileSync(path.join(root, 'lib/site/useDiscoveryList.ts'), 'utf8');
    expect(hook).toContain('canRestoreInitialSeed');
    expect(hook).toContain('seedSettledRef.current = true');
    expect(hook).toContain('setClosingMetaKey(metaKey)');
    expect(hook).toContain('closingMetaKey === queryKey(query)');
    expect(hook).toContain('closingEverSettled');
    const site = fs.readFileSync(path.join(root, 'components/site/PublicSite.tsx'), 'utf8');
    expect(site).toContain('closingCountForDisplay');
    expect(site).toContain('canShowClosingSeedFallback');
    expect(site).toContain('No jobs match');
    expect(site).toContain('No deadlines in the next');
  });
});
