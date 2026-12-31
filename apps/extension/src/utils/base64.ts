const CHUNK_SIZE = 8192;

export function bytesToBase64(bytes: Uint8Array): string {
  if (bytes.length === 0) return '';
  let binary = '';
  for (let i = 0; i < bytes.length; i += CHUNK_SIZE) {
    const chunk = bytes.subarray(i, Math.min(i + CHUNK_SIZE, bytes.length));
    binary += String.fromCharCode(...chunk);
  }
  return btoa(binary);
}

export function base64ToUint8Array(encoded: string): Uint8Array {
  if (!encoded) return new Uint8Array(0);
  const commaIdx = encoded.indexOf(',');
  const clean =
    encoded.startsWith('data:') && commaIdx >= 0 ? encoded.slice(commaIdx + 1) : encoded;
  const binary = atob(clean.replace(/\s+/g, ''));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}
