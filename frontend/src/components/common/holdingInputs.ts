import { tickerPattern } from '../../utils/format';

/** Use the user's calendar date. UTC midnight can fall on the previous local day. */
export function localDay(now = new Date()) {
  const twoDigits = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${twoDigits(now.getMonth() + 1)}-${twoDigits(now.getDate())}`;
}

/** Validate bytes before preview. The local API parses both CSV formats. */
export async function readCsv(source: File | string) {
  const file = typeof source === 'string' ? new Blob([source]) : source;
  if (!file.size) throw new Error('Choose a CSV file or type your holdings.');
  if (file.size > 1_048_576) throw new Error('Choose a CSV of 1 MB or less.');
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    throw new Error('Save the CSV with UTF-8 encoding and try again.');
  }
}

/** Accept one ASCII stock symbol and a positive decimal. Preserve fractional shares exactly. */
export function validateDraft(symbol: string, quantity: string) {
  const raw = symbol.trim();
  const ticker = raw.toUpperCase();
  if (!tickerPattern.test(ticker) || !/^[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)*$/.test(raw))
    throw new Error('Enter one stock ticker, such as AAPL or BRK.B.');
  const shares = quantity.trim();
  if (!/^(?:\d{1,12}(?:\.\d{1,12})?|\.\d{1,12})$/.test(shares) || !/[1-9]/.test(shares))
    throw new Error('Enter a positive number of shares, such as 2 or 0.25.');
  return { ticker, shares };
}
