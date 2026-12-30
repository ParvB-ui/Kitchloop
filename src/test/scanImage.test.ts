import { describe, expect, it } from 'vitest';
import { evenOut, findTilt, readPhoto, rowsOfText, type Word } from '../scanImage';

const word = (text: string, left: number, top: number, confidence = 90): Word => ({ text, confidence, left, right: left + text.length * 10, top, bottom: top + 20 });
const page = (width: number, height: number, shade: (x: number, y: number) => number) => {
  const dots = new Uint8ClampedArray(width * height * 4);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) dots.fill(shade(x, y), (y * width + x) * 4, (y * width + x) * 4 + 4);
  return dots;
};

describe('reading receipt photos', () => {
  it('joins each price to its item, even on a tilted photo', () => {
    const found = [word('Milk', 0, 0), word('Eggs', 0, 30), word('84.00', 400, 50), word('56.00', 400, 20), word('~x', 200, 26, 5)];
    expect(rowsOfText(found, 0.05)).toBe('Milk 56.00\nEggs 84.00');
    expect(rowsOfText([], 0)).toBe('');
  });

  it('keeps faint print in a shadow and drops the shadow itself', () => {
    const stroke = (x: number, y: number) => y >= 90 && y < 98 && x > 20 && x < 180;
    const dots = page(200, 200, (x, y) => (x > 100 ? 110 : 230) * (stroke(x, y) ? 0.6 : 1));
    evenOut(dots, 200, 200);
    const at = (x: number, y: number) => dots[(y * 200 + x) * 4];
    expect([at(50, 94), at(160, 94)].every(shade => shade < 60)).toBe(true);
    expect([at(50, 30), at(160, 30), at(160, 170)]).toEqual([255, 255, 255]);
  });

  it('finds how far the lines lean', () => {
    const slope = Math.tan(3 * Math.PI / 180);
    const dots = page(300, 300, (x, y) => ((y - x * slope + 600) % 30 < 8 ? 0 : 255));
    expect(findTilt(dots, 300, 300)).toBeCloseTo(3, 0);
  });

  it('falls back to the plain reading when the photo cannot be cleaned', async () => {
    const reader = { recognize: async () => ({ data: { text: 'Milk 56.00', confidence: 80 } }), setParameters: async () => {} };
    expect(await readPhoto(reader, new Blob())).toBe('Milk 56.00');
  });
});
