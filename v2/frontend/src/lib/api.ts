import { AuthUser, RefreshResponse } from "../types/api";

export type { AuthUser };

const API_BASE = "/api/v1";
const TOKEN_KEY = "chcs_v2_access_token";
const REFRESH_KEY = "chcs_v2_refresh_token";
const USER_KEY = "chcs_v2_user";

export const SESSION_EXPIRED_EVENT = "chcs:session-expired";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getErrorMessage(err: unknown, fallback = "Request failed"): string {
  if (err instanceof Error) return err.message;
  return fallback;
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_KEY);
}

export function getSavedUser(): AuthUser | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function saveSession(accessToken: string, refreshToken: string, user: AuthUser): void {
  localStorage.setItem(TOKEN_KEY, accessToken);
  localStorage.setItem(REFRESH_KEY, refreshToken);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(USER_KEY);
}

let inFlightRefresh: Promise<string | null> | null = null;

async function attemptTokenRefresh(): Promise<string | null> {
  const refresh = getRefreshToken();
  if (!refresh) return null;

  if (!inFlightRefresh) {
    inFlightRefresh = (async () => {
      try {
        const res = await fetch(API_BASE + "/auth/refresh", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refresh }),
        });
        if (!res.ok) {
          clearSession();
          window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
          return null;
        }
        const data = (await res.json()) as RefreshResponse;
        localStorage.setItem(TOKEN_KEY, data.access_token);
        localStorage.setItem(REFRESH_KEY, data.refresh_token);
        return data.access_token;
      } catch {
        clearSession();
        window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
        return null;
      } finally {
        inFlightRefresh = null;
      }
    })();
  }
  return inFlightRefresh;
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {},
  _retried = false
): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = headers["Content-Type"] || "application/json";
  }
  if (token) {
    headers["Authorization"] = "Bearer " + token;
  }

  const res = await fetch(API_BASE + path, {
    ...options,
    headers,
  });

  if (
    res.status === 401 &&
    !_retried &&
    !path.startsWith("/auth/login") &&
    !path.startsWith("/auth/refresh") &&
    getRefreshToken()
  ) {
    const refreshed = await attemptTokenRefresh();
    if (refreshed) {
      return apiFetch<T>(path, options, true);
    }
  }

  if (!res.ok) {
    let message = "Request failed (" + res.status + ")";
    try {
      const err = (await res.json()) as { detail?: string | { message?: string } };
      if (typeof err.detail === "string") message = err.detail;
      else if (err.detail && typeof err.detail === "object" && err.detail.message) {
        message = err.detail.message;
      } else if (err.detail !== undefined) {
        message = JSON.stringify(err.detail);
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(message, res.status);
  }
  return (await res.json()) as T;
}
