/** @jest-environment jsdom */
import { afterEach, describe, expect, it } from '@jest/globals';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import Flag from '@/components/site/Flag';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let host: HTMLDivElement;
let root: Root;

afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe('Flag', () => {
  it('renders a lazy img for a known ISO', () => {
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => {
      root.render(<Flag iso="NG" title="Nigeria" />);
    });
    const img = host.querySelector('img.aj-flag');
    expect(img).not.toBeNull();
    expect(img?.getAttribute('src')).toBe('/flags/NG.svg');
    expect(img?.getAttribute('alt')).toBe('Nigeria');
    expect(img?.getAttribute('loading')).toBe('lazy');
    expect(img?.getAttribute('decoding')).toBe('async');
  });

  it('renders nothing for an unknown ISO', () => {
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => {
      root.render(<Flag iso="ZZ" title="Nowhere" />);
    });
    expect(host.querySelector('img')).toBeNull();
  });

  it('renders nothing when iso is null', () => {
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => {
      root.render(<Flag iso={null} />);
    });
    expect(host.querySelector('img')).toBeNull();
  });
});