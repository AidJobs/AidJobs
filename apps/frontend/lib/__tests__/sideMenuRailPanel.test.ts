import { placeRailPanel } from '@/components/site/SideMenu';

function rect(partial: Partial<DOMRect> & Pick<DOMRect, 'top' | 'bottom' | 'left' | 'right'>): DOMRect {
  const width = partial.width ?? partial.right - partial.left;
  const height = partial.height ?? partial.bottom - partial.top;
  return {
    x: partial.left,
    y: partial.top,
    top: partial.top,
    bottom: partial.bottom,
    left: partial.left,
    right: partial.right,
    width,
    height,
    toJSON() {
      return this;
    },
  };
}

describe('placeRailPanel', () => {
  it('keeps the panel inside the window for a bottom-rail icon', () => {
    const anchor = rect({ top: 700, bottom: 732, left: 8, right: 56 });
    const pos = placeRailPanel(anchor, 400);
    expect(pos.top).toBeGreaterThanOrEqual(8);
    expect(pos.top + pos.maxHeight).toBeLessThanOrEqual(window.innerHeight - 8);
    expect(pos.maxHeight).toBeGreaterThanOrEqual(120);
  });

  it('opens to the right of the rail by default', () => {
    const anchor = rect({ top: 120, bottom: 152, left: 8, right: 56 });
    const pos = placeRailPanel(anchor, 200);
    expect(pos.left).toBe(66);
  });
});
