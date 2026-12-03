"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { useAuth, useAuthorizedFetch } from "@/features/auth/auth-context";
import { HOME_BY_ROLE, RoleGuard } from "@/features/auth/role-guard";
import { ApiError } from "@/lib/api";

export default function ChangePasswordPage() {
  return (
    <RoleGuard
      roles={["patient", "dermatologist", "admin", "receptionist"]}
      allowPasswordChange
    >
      <ChangePasswordForm />
    </RoleGuard>
  );
}

function ChangePasswordForm() {
  const { user, refreshUser } = useAuth();
  const authorizedFetch = useAuthorizedFetch();
  const router = useRouter();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [repeatPassword, setRepeatPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const forced = user?.must_change_password ?? false;

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    if (newPassword !== repeatPassword) {
      setError("Nowe hasła nie są takie same.");
      return;
    }

    setSubmitting(true);
    try {
      await authorizedFetch("/auth/change-password", {
        method: "POST",
        body: {
          current_password: currentPassword,
          new_password: newPassword,
        },
      });
      await refreshUser();
      if (user) {
        router.replace(HOME_BY_ROLE[user.role]);
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Nie udało się zmienić hasła. Spróbuj ponownie.",
      );
      setSubmitting(false);
    }
  };

  return (
    <div className="flex flex-1 flex-col">
      <section className="bg-white">
        <div className="mx-auto flex w-full max-w-5xl flex-col items-center gap-4 px-4 py-16 text-center">
          <h1 className="text-4xl font-semibold tracking-tight text-zinc-900">
            Zmiana hasła
          </h1>
          <p className="max-w-xl text-base leading-7 text-zinc-600">
            {forced
              ? "Konto założyła dla Ciebie recepcja — przed pierwszym użyciem ustaw własne hasło."
              : "Ustaw nowe hasło do swojego konta."}
          </p>
        </div>
      </section>

      <section className="flex justify-center px-4 py-16">
        <div className="w-full max-w-md rounded-lg border border-zinc-200 bg-white p-8">
          <form onSubmit={handleSubmit} className="flex flex-col gap-4">
            <label className="flex flex-col gap-1.5 text-sm font-medium text-zinc-700">
              Obecne hasło
              <input
                type="password"
                required
                autoComplete="current-password"
                value={currentPassword}
                onChange={(event) => setCurrentPassword(event.target.value)}
                className="rounded-md border border-zinc-300 bg-gray-100 px-3 py-2 text-zinc-900 outline-none focus:border-zinc-500 focus:ring-2 focus:ring-zinc-200"
                placeholder="Hasło od recepcji"
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-zinc-700">
              Nowe hasło
              <input
                type="password"
                required
                autoComplete="new-password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                className="rounded-md border border-zinc-300 bg-gray-100 px-3 py-2 text-zinc-900 outline-none focus:border-zinc-500 focus:ring-2 focus:ring-zinc-200"
                placeholder="••••••••"
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-zinc-700">
              Powtórz nowe hasło
              <input
                type="password"
                required
                autoComplete="new-password"
                value={repeatPassword}
                onChange={(event) => setRepeatPassword(event.target.value)}
                className="rounded-md border border-zinc-300 bg-gray-100 px-3 py-2 text-zinc-900 outline-none focus:border-zinc-500 focus:ring-2 focus:ring-zinc-200"
                placeholder="••••••••"
              />
              <span className="text-xs font-normal text-zinc-500">
                Min. 8 znaków, w tym litera i cyfra.
              </span>
            </label>

            {error ? (
              <p className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </p>
            ) : null}

            <button
              type="submit"
              disabled={submitting}
              className="rounded-md bg-violet-700 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-violet-600 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? "Zapisywanie…" : "Ustaw nowe hasło"}
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}
