export function isExtensionContextInvalidatedError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error ?? '');
  return (
    message.includes('Extension context invalidated') ||
    message.includes('Could not establish connection') ||
    message.includes('Receiving end does not exist')
  );
}

export async function sendRuntimeMessage<T = unknown>(message: Record<string, unknown>): Promise<T> {
  return (await browser.runtime.sendMessage(message)) as T;
}
