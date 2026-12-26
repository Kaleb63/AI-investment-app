import { describe, expect, it } from 'vitest';
import { demoPrices } from '../../data/demoPrices';
import { inRange } from './StockPriceChart';

describe('stock price chart', () => {
  it('uses calendar months, including leap days, anchored to the latest close', () => {
    const prices = ['2024-02-28', '2024-02-29', '2024-03-01', '2024-03-31'].map((date) => ({
      date,
      close: 100,
    }));
    expect(inRange(prices, 1)).toEqual(prices.slice(1));
    expect(inRange(prices, 3)).toEqual(prices);
    expect(inRange([], 12)).toEqual([]);
  });

  it('keeps the simulated series consistent across ranges without inventing other stocks', () => {
    const apple = demoPrices('AAPL');
    expect([1, 3, 6, 12].map((months) => inRange(apple, months).length)).toEqual([5, 14, 27, 53]);
    expect(apple.at(-1)?.close).toBe(200);
    expect(demoPrices('MSFT').at(-1)?.close).toBe(420);
    expect(demoPrices('NVDA')).toEqual([]);
  });
});
