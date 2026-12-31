/** Checksum validators to keep local DLP false positives ultra-low. */

export function isValidLuhn(raw: string): boolean {
  const digits = raw.replace(/\D/g, '');
  if (digits.length < 13 || digits.length > 19) return false;
  let sum = 0;
  let shouldDouble = false;
  for (let i = digits.length - 1; i >= 0; i -= 1) {
    let digit = digits.charCodeAt(i) - 48;
    if (digit < 0 || digit > 9) return false;
    if (shouldDouble) {
      digit *= 2;
      if (digit > 9) digit -= 9;
    }
    sum += digit;
    shouldDouble = !shouldDouble;
  }
  return sum % 10 === 0;
}

export function isValidIban(raw: string): boolean {
  const cleaned = raw.replace(/\s+/g, '').toUpperCase();
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$/.test(cleaned)) return false;
  const rearranged = cleaned.slice(4) + cleaned.slice(0, 4);
  let remainder = 0;
  for (let i = 0; i < rearranged.length; i += 1) {
    const code = rearranged.charCodeAt(i);
    if (code >= 48 && code <= 57) {
      remainder = (remainder * 10 + (code - 48)) % 97;
    } else if (code >= 65 && code <= 90) {
      const value = code - 55;
      remainder = (remainder * 100 + value) % 97;
    } else {
      return false;
    }
  }
  return remainder === 1;
}

export function isValidFrenchNir(raw: string): boolean {
  const cleaned = raw.replace(/\s+/g, '').toUpperCase();
  if (!/^[12]\d{2}(0[1-9]|1[0-2]|20|3[1-9]|4[0-2]|[5-9]\d)(\d{2}|2[AB])\d{6}\d{2}$/.test(cleaned)) {
    return false;
  }
  const baseStr = cleaned.slice(0, 13).replace('2A', '19').replace('2B', '18');
  const key = Number.parseInt(cleaned.slice(13, 15), 10);
  if (!Number.isFinite(key) || key < 1 || key > 97) return false;
  const baseNum = BigInt(baseStr);
  const expected = 97 - Number(baseNum % 97n);
  return key === expected;
}
