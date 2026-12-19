// One encrypted local draft per origin. Its key exists only for this login.
const storageKey = "jansetu.field.draft.v2";
const encoder = new TextEncoder();
const bytes = (s) => Uint8Array.from(atob(s), (ch) => ch.charCodeAt(0));
const encode = (buffer) => btoa(String.fromCharCode(...new Uint8Array(buffer)));
let epoch = 0;
let key;
let pending = Promise.resolve();

export function removeLegacy() {
  try {
    sessionStorage.removeItem("session");
  } catch {}
  try {
    localStorage.removeItem("jansetu.field.draft.v1");
  } catch {}
}

export function discard() {
  epoch++;
  try {
    localStorage.removeItem(storageKey);
  } catch {}
}

export function lock() {
  key = null;
  discard();
}

export async function unlock(raw) {
  epoch++;
  key = null;
  if (!raw) {
    discard();
    return;
  }
  try {
    key = await crypto.subtle.importKey("raw", bytes(raw), "AES-GCM", false, [
      "encrypt",
      "decrypt",
    ]);
  } catch {
    // A blocked Web Crypto API must never trigger a plaintext fallback.
    discard();
  }
}

export function save(draft) {
  const version = ++epoch;
  pending = (async () => {
    if (!key) return false;
    try {
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const encrypted = await crypto.subtle.encrypt(
        { name: "AES-GCM", iv },
        key,
        encoder.encode(JSON.stringify(draft)),
      );
      if (version === epoch)
        localStorage.setItem(
          storageKey,
          JSON.stringify({ iv: encode(iv), data: encode(encrypted) }),
        );
      return true;
    } catch {
      if (version === epoch) discard();
      return false;
    }
  })();
  return pending;
}

export async function recover() {
  await pending;
  if (!key) return { safe: false };
  try {
    const record = localStorage.getItem(storageKey);
    if (!record) return { safe: true };
    if (record.length > 32000) throw new Error();
    const { iv, data } = JSON.parse(record);
    const decrypted = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: bytes(iv) },
      key,
      bytes(data),
    );
    return {
      safe: true,
      draft: JSON.parse(new TextDecoder().decode(decrypted)),
    };
  } catch {
    discard();
    return { safe: false };
  }
}
