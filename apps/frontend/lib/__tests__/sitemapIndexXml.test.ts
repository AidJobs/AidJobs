import { sitemapIndexXml } from '../site/sitemapIndexXml';

describe('sitemapIndexXml', () => {
  it('lists child sitemap locs for each id', () => {
    const xml = sitemapIndexXml([{ id: 0 }, { id: 1 }], 'https://www.aidjobs.co');
    expect(xml).toContain('<?xml version="1.0" encoding="UTF-8"?>');
    expect(xml).toContain('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">');
    expect(xml).toContain('<loc>https://www.aidjobs.co/sitemap/0.xml</loc>');
    expect(xml).toContain('<loc>https://www.aidjobs.co/sitemap/1.xml</loc>');
    expect(xml).toContain('</sitemapindex>');
  });

  it('strips a trailing slash on the base URL', () => {
    const xml = sitemapIndexXml([{ id: 0 }], 'https://www.aidjobs.co/');
    expect(xml).toContain('<loc>https://www.aidjobs.co/sitemap/0.xml</loc>');
    expect(xml).not.toContain('https://www.aidjobs.co//sitemap/');
  });
});
