import type { ShieldAnalysisResponse, ReplacementFile } from '@/types/shield';

function base64ToBytes(encoded: string): number[] {
  const binary = atob(encoded);
  const bytes = new Array<number>(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export function extractReplacementFile(
  result: ShieldAnalysisResponse,
  fallbackFileName: string,
  fallbackMediaType: string,
): ReplacementFile | null {
  const outputs = result.outputs ?? [];
  for (const output of outputs) {
    for (const artifact of output.artifacts ?? []) {
      if (artifact.kind === 'inline_base64' && artifact.inline_base64) {
        try {
          return {
            fileName: artifact.filename || fallbackFileName,
            mediaType: artifact.media_type || fallbackMediaType,
            bytes: base64ToBytes(artifact.inline_base64),
          };
        } catch {
          continue;
        }
      }
    }
  }
  return null;
}
