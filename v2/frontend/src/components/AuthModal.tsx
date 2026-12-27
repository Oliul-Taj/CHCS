import React, { useEffect, useState } from "react";
import { ShieldCheck, Lock, X, UserCheck } from "lucide-react";
import { apiFetch, AuthUser, getErrorMessage, saveSession } from "../lib/api";
import { LoginResponse, SandboxAccount, SandboxAccountsResponse } from "../types/api";

interface Props {
  open: boolean;
  onClose: () => void;
  onAuthenticated: (user: AuthUser) => void;
  initialRoleHint?: string;
}

export const AuthModal: React.FC<Props> = ({ open, onClose, onAuthenticated }) => {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [sandboxAccounts, setSandboxAccounts] = useState<SandboxAccount[]>([]);
  const [sandboxHint, setSandboxHint] = useState("");

  useEffect(() => {
    if (!open) return;
    apiFetch<SandboxAccountsResponse>("/auth/sandbox-accounts")
      .then((res) => {
        setSandboxAccounts(res.accounts || []);
        setSandboxHint(res.password_hint || "");
      })
      .catch(() => {
        setSandboxAccounts([]);
        setSandboxHint("");
      });
  }, [open]);

  if (!open) return null;

  const submitLogin = async (
    e: React.FormEvent,
    overrideEmail?: string,
    overridePassword?: string
  ) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const body: Record<string, string> = {
        email: overrideEmail ?? email,
        password: overridePassword ?? password,
      };
      if (totpCode.trim()) {
        body.totp_code = totpCode.trim();
      }
      const data = await apiFetch<LoginResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify(body),
      });
      saveSession(data.access_token, data.refresh_token, data.user);
      onAuthenticated(data.user);
      onClose();
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Authentication failed"));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-md p-4">
      <div className="glass-panel w-full max-w-lg rounded-2xl p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-slate-400 hover:text-white transition"
          aria-label="Close"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center gap-3 mb-5">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/20 border border-cyan-400/30 flex items-center justify-center text-cyan-300">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <h2 className="font-display text-lg font-bold text-white">CHCS v2 Authenticated Access</h2>
            <p className="text-xs text-slate-400">JWT + bcrypt + 5-Role RBAC</p>
          </div>
        </div>

        <form onSubmit={submitLogin} className="space-y-3">
          <div>
            <label className="block text-xs text-slate-300 mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@chcs.bd"
              className="w-full rounded-xl bg-slate-900/90 border border-slate-700 focus:border-cyan-400 px-3.5 py-2.5 text-sm text-white outline-none"
              required
            />
          </div>
          <div>
            <label className="block text-xs text-slate-300 mb-1">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-xl bg-slate-900/90 border border-slate-700 focus:border-cyan-400 px-3.5 py-2.5 text-sm text-white outline-none"
              required
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">MFA TOTP Code (if enabled)</label>
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={totpCode}
              onChange={(e) => setTotpCode(e.target.value)}
              placeholder="Optional 6-digit code"
              className="w-full rounded-xl bg-slate-900/90 border border-slate-800 focus:border-cyan-400 px-3.5 py-2 text-xs text-white font-mono outline-none"
            />
          </div>
          {error && (
            <p className="text-xs text-rose-400 bg-rose-500/10 border border-rose-500/30 rounded-lg p-2">
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={loading}
            className="w-full flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-emerald-500 hover:from-cyan-400 hover:to-emerald-400 text-slate-950 font-semibold py-2.5 text-sm transition disabled:opacity-50"
          >
            <Lock className="w-4 h-4" />
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>

        {sandboxAccounts.length > 0 && (
          <div className="mt-5 pt-4 border-t border-slate-800">
            <p className="text-[11px] uppercase tracking-wider text-slate-400 mb-2.5 flex items-center gap-1.5">
              <UserCheck className="w-3.5 h-3.5 text-emerald-400" />
              Local Dev Sandbox Quick Sign-In
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {sandboxAccounts.map((acc) => (
                <button
                  key={acc.role}
                  type="button"
                  onClick={(e) => {
                    setEmail(acc.email);
                    setPassword(sandboxHint);
                    submitLogin(e, acc.email, sandboxHint);
                  }}
                  className="text-left rounded-xl bg-slate-900/75 hover:bg-cyan-500/15 border border-slate-800 hover:border-cyan-400/40 px-3 py-2 transition"
                >
                  <div className="text-xs font-semibold text-white">{acc.name}</div>
                  <div className="text-[10px] text-cyan-300/90 font-mono">
                    {acc.role} • {acc.email}
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
