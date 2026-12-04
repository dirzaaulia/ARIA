import { req } from "./http";

export interface PasskeyItem {
  id: string;
  label: string;
  created_at: string;
  last_used_at: string | null;
}

export interface AuthStatusResponse {
  authenticated: boolean;
  passkey_enabled: boolean;
  passkey_count: number;
}

function b64urlToBuf(val: string): ArrayBuffer {
  const pad = "=".repeat((4 - (val.length % 4)) % 4);
  const b64 = (val + pad).replace(/-/g, "+").replace(/_/g, "/");
  const bin = window.atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

function bufToB64url(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i] ?? 0);
  return window.btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function isWebAuthnSupported(): boolean {
  return typeof window !== "undefined" && typeof window.PublicKeyCredential !== "undefined" && Boolean(navigator.credentials);
}

export async function performPasskeyLogin(): Promise<{ authenticated: boolean; credential_id: string }> {
  const { challenge_id, options } = await req<{ challenge_id: string; options: Record<string, unknown> }>(
    "/api/auth/passkeys/login/options",
    { method: "POST" }
  );
  const allow = Array.isArray(options.allowCredentials)
    ? options.allowCredentials.map((c: Record<string, unknown>) => ({ ...c, id: b64urlToBuf(String(c.id)) }))
    : [];
  const pubOpts = {
    ...options,
    challenge: b64urlToBuf(String(options.challenge)),
    allowCredentials: allow,
  } as unknown as PublicKeyCredentialRequestOptions;

  const cred = (await navigator.credentials.get({ publicKey: pubOpts })) as PublicKeyCredential | null;
  if (!cred) throw new Error("Passkey sign-in was cancelled");
  const res = cred.response as AuthenticatorAssertionResponse;
  return req<{ authenticated: boolean; credential_id: string }>("/api/auth/passkeys/login/verify", {
    method: "POST",
    body: JSON.stringify({
      challenge_id,
      credential: {
        id: cred.id,
        rawId: bufToB64url(cred.rawId),
        type: cred.type,
        response: {
          clientDataJSON: bufToB64url(res.clientDataJSON),
          authenticatorData: bufToB64url(res.authenticatorData),
          signature: bufToB64url(res.signature),
          userHandle: res.userHandle ? bufToB64url(res.userHandle) : null,
        },
      },
    }),
  });
}

export async function performPasskeyRegister(label: string): Promise<PasskeyItem> {
  const { challenge_id, options } = await req<{ challenge_id: string; options: Record<string, unknown> }>(
    "/api/auth/passkeys/register/options",
    { method: "POST" }
  );
  const userObj = (options.user ?? {}) as Record<string, unknown>;
  const exclude = Array.isArray(options.excludeCredentials)
    ? options.excludeCredentials.map((c: Record<string, unknown>) => ({ ...c, id: b64urlToBuf(String(c.id)) }))
    : [];
  const pubOpts = {
    ...options,
    challenge: b64urlToBuf(String(options.challenge)),
    user: { ...userObj, id: b64urlToBuf(String(userObj.id)) },
    excludeCredentials: exclude,
  } as unknown as PublicKeyCredentialCreationOptions;

  const cred = (await navigator.credentials.create({ publicKey: pubOpts })) as PublicKeyCredential | null;
  if (!cred) throw new Error("Passkey registration was cancelled");
  const res = cred.response as AuthenticatorAttestationResponse;
  const transports = typeof res.getTransports === "function" ? res.getTransports() : [];
  return req<PasskeyItem>("/api/auth/passkeys/register/verify", {
    method: "POST",
    body: JSON.stringify({
      challenge_id,
      label: label.trim() || "Owner Device",
      credential: {
        id: cred.id,
        rawId: bufToB64url(cred.rawId),
        type: cred.type,
        response: {
          clientDataJSON: bufToB64url(res.clientDataJSON),
          attestationObject: bufToB64url(res.attestationObject),
          transports,
        },
      },
    }),
  });
}
