/** Client retention/input guards. Native commands still own scope and authority. */
const credentialPattern = /(?:sk-(?:or-v1-|proj-)?[a-z0-9_-]{16,}|bearer\s+[a-z0-9_.-]{20,}|AIza[a-z0-9_-]{35})/i;

export function assertCredentialFreeText(value: string) {
  if (credentialPattern.test(value)) throw new Error("Keep credentials out of campaign text and discovery settings.");
}

export function serializeIntakeCommand(command: unknown): string {
  const serialized=JSON.stringify(command,(_key,value) => {
    if (typeof value === "string") assertCredentialFreeText(value);
    return value;
  });
  if (typeof serialized !== "string") throw new Error("Use a valid campaign command.");
  assertCredentialFreeText(serialized);
  return serialized;
}

export function readRetainedIntakeCommand<T>(storage: Storage,key: string): T | null {
  try {
    const raw=storage.getItem(key);
    if (!raw) return null;
    const command=JSON.parse(raw);
    serializeIntakeCommand(command);
    return command as T;
  } catch {
    // Older clients may have retained rejected credential-shaped input.
    try {storage.removeItem(key);} catch { /* Unavailable storage grants no command. */ }
    return null;
  }
}

export function hasSuppliedVideoSources(request: string): boolean {
  if (/https?:\/\/|\bUC[A-Za-z0-9_-]{22}\b/.test(request)) return true;
  // Python's Unicode \w includes letters, numbers and underscore, unlike JS \w.
  if (/(?<![\p{L}\p{N}_/])@[\p{L}\p{N}_.-]+/u.test(request)) return true;
  // The native parser admits standalone raw video IDs containing a digit,
  // avoiding ordinary eleven-letter words such as "appropriate".
  return request.split(/\s+/).some(token => /^[A-Za-z0-9_-]{11}$/.test(token) && /[0-9]/.test(token));
}
