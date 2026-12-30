const LONG_SIDE = 2400;

/**
 * Even out the light and grain in a photo of paper, so faded print and shadows can still be read.
 * Each dot is compared with the paper around it instead of with one fixed shade, and has to stand out
 * by more than the photo's own grain.
 */
export function evenOut(rgba: Uint8ClampedArray, width: number, height: number): void {
  const grey = new Float32Array(width * height);
  for (let i = 0; i < grey.length; i++) grey[i] = rgba[i * 4] * 0.3 + rgba[i * 4 + 1] * 0.59 + rgba[i * 4 + 2] * 0.11;
  const smooth = average(grey, width, height, 2);
  const paper = average(smooth, width, height, Math.max(12, Math.round(Math.min(width, height) / 50)));
  let grain = 0;
  for (let i = 0; i < grey.length; i++) grain += Math.abs(grey[i] - smooth[i]);
  grain /= grey.length;
  const shades = new Float32Array(grey.length);
  for (let i = 0; i < grey.length; i++) {
    shades[i] = Math.max(0, Math.min(1, 1 - (paper[i] - smooth[i] - Math.max(grain, paper[i] * 0.05)) / (paper[i] * 0.18 + 1))) * 255;
  }
  // Letters are made of strokes, so a dark dot with little dark around it is only dust.
  const around = average(shades, width, height, 4);
  for (let i = 0; i < grey.length; i++) {
    rgba[i * 4] = rgba[i * 4 + 1] = rgba[i * 4 + 2] = around[i] > 200 ? 255 : shades[i];
  }
}

/** The average of the square around each dot. Running sums keep it quick at any size. */
function average(from: Float32Array, width: number, height: number, reach: number): Float32Array {
  const sums = new Float64Array((width + 1) * (height + 1));
  for (let y = 0; y < height; y++) {
    let row = 0;
    for (let x = 0; x < width; x++) {
      row += from[y * width + x];
      sums[(y + 1) * (width + 1) + x + 1] = sums[y * (width + 1) + x + 1] + row;
    }
  }
  const out = new Float32Array(from.length);
  for (let y = 0; y < height; y++) {
    const top = Math.max(0, y - reach) * (width + 1), low = Math.min(height, y + reach + 1);
    for (let x = 0; x < width; x++) {
      const left = Math.max(0, x - reach), right = Math.min(width, x + reach + 1), bottom = low * (width + 1);
      out[y * width + x] = (sums[bottom + right] - sums[top + right] - sums[bottom + left] + sums[top + left]) / ((right - left) * (low - Math.max(0, y - reach)));
    }
  }
  return out;
}

/** The angle, in degrees, that makes the lines of text level: ink then gathers in the fewest rows. */
export function findTilt(rgba: Uint8ClampedArray, width: number, height: number): number {
  const ink: [number, number][] = [];
  for (let y = 0; y < height; y += 3) for (let x = 0; x < width; x += 3) if (rgba[(y * width + x) * 4] < 110) ink.push([x - width / 2, y]);
  let best = 0, most = 0;
  for (let degrees = -10; degrees <= 10; degrees += 0.5) {
    const slope = Math.tan(degrees * Math.PI / 180), rows = new Float64Array(height + width);
    for (const [x, y] of ink) rows[Math.round((y - x * slope) / 3) + Math.round(width / 6)]++;
    let score = 0;
    for (let i = 1; i < rows.length; i++) score += (rows[i] - rows[i - 1]) ** 2;
    if (score > most * 1.02) { most = score; best = degrees; }
  }
  return best;
}

/** A copy of the photo that is easier to read, at a size the text reader copes well with. */
export async function readablePhoto(file: Blob): Promise<HTMLCanvasElement> {
  const photo = await createImageBitmap(file);
  const scale = Math.min(2, LONG_SIDE / Math.max(photo.width, photo.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(photo.width * scale); canvas.height = Math.round(photo.height * scale);
  const context = canvas.getContext('2d', { willReadFrequently: true })!;
  context.drawImage(photo, 0, 0, canvas.width, canvas.height);
  photo.close();
  const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
  evenOut(pixels.data, canvas.width, canvas.height);
  context.putImageData(pixels, 0, 0);
  const tilt = findTilt(pixels.data, canvas.width, canvas.height);
  if (!tilt) return canvas;
  const level = document.createElement('canvas');
  level.width = canvas.width; level.height = canvas.height;
  const turned = level.getContext('2d')!;
  turned.fillStyle = '#fff'; turned.fillRect(0, 0, level.width, level.height);
  turned.translate(level.width / 2, level.height / 2);
  turned.rotate(-tilt * Math.PI / 180);
  turned.drawImage(canvas, -level.width / 2, -level.height / 2);
  return level;
}

export type Word = { text: string; confidence: number; left: number; right: number; top: number; bottom: number };

/**
 * Put the words back into the rows a person would see. The reader often treats the prices as a separate
 * column, and a photo is rarely straight, so rows are found by position after allowing for the tilt.
 */
export function rowsOfText(found: Word[], tilt: number, sure = 45): string {
  const words = found.filter(word => word.confidence >= sure && /[\p{L}\p{N}]/u.test(word.text));
  if (!words.length) return '';
  const heights = words.map(word => word.bottom - word.top).sort((a, b) => a - b);
  const usual = heights[Math.floor(heights.length / 2)];
  const middle = (word: Word) => (word.top + word.bottom) / 2 - tilt * (word.left + word.right) / 2;
  const rows: { at: number; words: Word[] }[] = [];
  for (const word of words.filter(word => word.bottom - word.top < usual * 3).sort((a, b) => middle(a) - middle(b))) {
    const row = rows.at(-1);
    if (row && middle(word) - row.at < usual * 0.6) {
      row.words.push(word);
      row.at += (middle(word) - row.at) / row.words.length;
    } else rows.push({ at: middle(word), words: [word] });
  }
  return rows.map(row => row.words.sort((a, b) => a.left - b.left).map(word => word.text).join(' ')).join('\n');
}

/** How far lines drop for each dot across, taken from the longest ones. */
export function tiltOf(lines: { x0: number; y0: number; x1: number; y1: number }[]): number {
  const longest = [...lines].sort((a, b) => (b.x1 - b.x0) - (a.x1 - a.x0)).slice(0, 7);
  const slopes = longest.map(line => (line.y1 - line.y0) / Math.max(1, line.x1 - line.x0)).sort((a, b) => a - b);
  return slopes[Math.floor(slopes.length / 2)] ?? 0;
}

type Reading = { text: string; confidence: number; blocks?: { paragraphs: { lines: { confidence: number; baseline: { x0: number; y0: number; x1: number; y1: number }; words: { text: string; confidence: number; bbox: { x0: number; y0: number; x1: number; y1: number } }[] }[] }[] }[] | null };
type Reader = { recognize: (image: Blob | HTMLCanvasElement, options?: object, output?: object) => Promise<{ data: Reading }>; setParameters: (values: object) => Promise<unknown> };

const pricedLines = (text: string) => text.split('\n').filter(line => /\p{L}{3}.*\s\d+[.,]\d{2}\W*$/u.test(line)).length;

/**
 * Read a photo as it is, then cleaned up, and keep the better result. Clean-up rescues faded and shadowed
 * receipts but can blur a sharp one, so neither is right every time.
 */
export async function readPhoto(reader: Reader, file: Blob): Promise<string> {
  const plain = (await reader.recognize(file)).data;
  try {
    const photo = await readablePhoto(file);
    await reader.setParameters({ tessedit_pageseg_mode: '4' });
    const cleaned = (await reader.recognize(photo, {}, { text: true, blocks: true })).data;
    const lines = (cleaned.blocks ?? []).flatMap(block => block.paragraphs.flatMap(paragraph => paragraph.lines));
    const words = lines.flatMap(line => line.words.map(({ text, confidence, bbox }) => ({ text, confidence, left: bbox.x0, right: bbox.x1, top: bbox.y0, bottom: bbox.y1 })));
    const rows = rowsOfText(words, tiltOf(lines.filter(line => line.words.length > 1 && line.confidence > 50).map(line => line.baseline)));
    const gain = pricedLines(rows) - pricedLines(plain.text);
    return gain > 0 || (gain === 0 && cleaned.confidence > plain.confidence + 5) ? rows : plain.text;
  } catch {
    return plain.text;
  }
}
