import { foldToken, lightStem, matchesTextQuery } from '../site/textMatch';

describe('textMatch', () => {
  it('rejects wash inside washington', () => {
    expect(matchesTextQuery('Senior Adviser Washington DC United States', 'wash')).toBe(false);
  });

  it('accepts wash as a whole word', () => {
    expect(matchesTextQuery('WASH Specialist Nairobi Kenya', 'wash')).toBe(true);
  });

  it('rejects uk inside ukraine', () => {
    expect(matchesTextQuery('Associate Programme Officer United Nations Ukraine KYIV', 'uk')).toBe(false);
  });

  it('rejects usa inside jerusalem / lusaka / usage', () => {
    expect(matchesTextQuery('Officer East Jerusalem State of Palestine', 'usa')).toBe(false);
    expect(matchesTextQuery('Health Specialist Lusaka Zambia', 'usa')).toBe(false);
    expect(matchesTextQuery('machines à usage intensif', 'usa')).toBe(false);
  });

  it('accepts usa in New York, USA', () => {
    expect(matchesTextQuery('Consultant New York, USA UNICEF', 'usa')).toBe(true);
  });

  it('folds programme / program', () => {
    expect(matchesTextQuery('Programme Manager UNICEF', 'program')).toBe(true);
    expect(matchesTextQuery('Program Manager UNICEF', 'programme')).toBe(true);
  });

  it('light-stems partnership / Partnerships', () => {
    expect(matchesTextQuery('Partnerships Officer UNICEF', 'partnership')).toBe(true);
    expect(lightStem('Partnerships')).toBe('partnership');
  });

  it('matches home-based as a hyphenated token', () => {
    expect(matchesTextQuery('Consultant Italy Remote / Home-based', 'home-based')).toBe(true);
  });

  it('foldToken maps organisation spellings', () => {
    expect(foldToken('organization')).toBe('organisation');
    expect(foldToken('programme')).toBe('program');
  });

  it('ignores punctuation-only query tokens (Climate & Resilience)', () => {
    expect(matchesTextQuery('Climate Resilience Specialist Brazil', 'Climate & Resilience')).toBe(true);
  });

  it('does not map civilization to organisation', () => {
    expect(foldToken('civilization')).toBe('civilization');
    expect(matchesTextQuery('organisation UNICEF', 'civilization')).toBe(false);
  });

  it('stems Monitoring to monitor', () => {
    expect(matchesTextQuery('Monitoring Officer UNICEF', 'monitor')).toBe(true);
  });
});
