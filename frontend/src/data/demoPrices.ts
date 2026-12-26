import type { PricePoint } from '../types/api';

// Illustrative weekly closes, ending at the prices in demo.json. No live data.
const weekly: Record<string, number[]> = {
  AAPL: [
    157, 161, 160, 165, 163, 161, 156, 158, 159, 155, 151, 154, 158, 163, 161, 164, 165, 169, 167,
    162, 157, 158, 163, 166, 168, 166, 171, 175, 173, 177, 180, 178, 176, 177, 174, 175, 180, 182,
    185, 181, 184, 183, 187, 193, 188, 182, 185, 191, 194, 193, 196, 195, 200,
  ],
  MSFT: [
    381, 383, 388, 390, 392, 399, 395, 391, 395, 394, 388, 385, 387, 379, 375, 373, 375, 381, 386,
    390, 395, 394, 396, 400, 402, 397, 403, 405, 402, 400, 397, 399, 402, 406, 407, 406, 411, 416,
    413, 409, 401, 399, 405, 411, 418, 422, 424, 419, 416, 423, 429, 425, 420,
  ],
};

export function demoPrices(ticker: string): PricePoint[] {
  return (weekly[ticker] ?? []).map((close, i) => ({
    date: new Date(Date.UTC(2025, 0, 8 + i * 7)).toISOString().slice(0, 10),
    close,
  }));
}
