"use client";

import { useEffect, useState } from "react";

import { useAuthorizedFetch } from "@/features/auth/auth-context";
import { ApiError } from "@/lib/api";
import { formatDate, toLocalDateString } from "@/lib/format";
import type { Doctor, TimeOff } from "@/lib/types";

/** Urlopy lekarza — w tych dniach system nie pokazuje pacjentom wolnych terminów. */
export function TimeOffManager({
  doctor,
  listHeading = "Twoje urlopy",
}: {
  doctor: Doctor | null;
  listHeading?: string;
}) {
  const authorizedFetch = useAuthorizedFetch();
  const [entries, setEntries] = useState<TimeOff[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [startDate, setStartDate] = useState(() =>
    toLocalDateString(new Date()),
  );
  const [endDate, setEndDate] = useState(() => toLocalDateString(new Date()));
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const doctorId = doctor?.id ?? null;

  useEffect(() => {
    if (doctorId === null) {
      return;
    }
    let active = true;
    authorizedFetch<TimeOff[]>(`/doctors/${doctorId}/time-off`)
      .then((data) => {
        if (active) {
          setEntries(data);
          setError(null);
        }
      })
      .catch(() => {
        if (active) {
          setError("Nie udało się pobrać urlopów.");
        }
      });
    return () => {
      active = false;
    };
  }, [doctorId, authorizedFetch]);

  if (doctor === null) {
    return (
      <p className="text-sm text-zinc-500">Ładowanie profilu lekarza…</p>
    );
  }

  const reload = () => {
    authorizedFetch<TimeOff[]>(`/doctors/${doctor.id}/time-off`)
      .then((data) => {
        setEntries(data);
        setError(null);
      })
      .catch(() => setError("Nie udało się pobrać urlopów."));
  };

  const handleAdd = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const payload: Record<string, string> = {
        start_date: startDate,
        end_date: endDate,
      };
      if (reason.trim()) payload.reason = reason.trim();
      await authorizedFetch<TimeOff>(`/doctors/${doctor.id}/time-off`, {
        method: "POST",
        body: payload,
      });
      setReason("");
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Nie udało się dodać urlopu.",
      );
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (entry: TimeOff) => {
    const confirmed = window.confirm(
      `Usunąć urlop ${formatDate(entry.start_date)} – ${formatDate(entry.end_date)}? Pacjenci znów zobaczą te terminy jako wolne.`,
    );
    if (!confirmed) {
      return;
    }
    setDeletingId(entry.id);
    setError(null);
    try {
      await authorizedFetch(`/doctors/${doctor.id}/time-off/${entry.id}`, {
        method: "DELETE",
      });
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Nie udało się usunąć urlopu.",
      );
    } finally {
      setDeletingId(null);
    }
  };

  const inputClass =
    "mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 text-sm focus:border-violet-500 focus:outline-none focus:ring-1 focus:ring-violet-500";

  return (
    <div className="flex flex-col gap-8">
      <form
        onSubmit={handleAdd}
        className="rounded-lg border border-zinc-200 bg-white p-6"
      >
        <h2 className="text-lg font-semibold text-zinc-900">Dodaj urlop</h2>
        <p className="mt-1 text-sm text-zinc-500">
          W dniach urlopu pacjenci nie zobaczą wolnych terminów w rezerwacji,
          a recepcja nie umówi wtedy wizyty.
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          <label className="block text-sm font-medium text-zinc-700">
            Od dnia
            <input
              type="date"
              required
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
              className={inputClass}
            />
          </label>
          <label className="block text-sm font-medium text-zinc-700">
            Do dnia (włącznie)
            <input
              type="date"
              required
              value={endDate}
              min={startDate}
              onChange={(event) => setEndDate(event.target.value)}
              className={inputClass}
            />
          </label>
          <label className="block text-sm font-medium text-zinc-700">
            Powód (opcjonalnie)
            <input
              type="text"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="np. urlop wypoczynkowy"
              className={inputClass}
            />
          </label>
        </div>
        <button
          type="submit"
          disabled={saving}
          className="mt-4 rounded-md bg-violet-600 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-violet-500 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {saving ? "Zapisywanie…" : "Dodaj urlop"}
        </button>
      </form>

      {error ? (
        <p className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      <div>
        <h2 className="text-lg font-semibold text-zinc-900">{listHeading}</h2>
        {entries === null ? (
          <p className="mt-4 text-sm text-zinc-500">Ładowanie urlopów…</p>
        ) : entries.length === 0 ? (
          <p className="mt-4 text-sm text-zinc-500">
            Brak zaplanowanych urlopów.
          </p>
        ) : (
          <ul className="mt-4 flex flex-col gap-2">
            {entries.map((entry) => (
              <li
                key={entry.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-200 bg-white px-4 py-3"
              >
                <div>
                  <p className="text-sm font-medium capitalize text-zinc-900">
                    {formatDate(entry.start_date)}
                    {entry.start_date !== entry.end_date
                      ? ` – ${formatDate(entry.end_date)}`
                      : ""}
                  </p>
                  {entry.reason ? (
                    <p className="text-xs text-zinc-500">{entry.reason}</p>
                  ) : null}
                </div>
                <button
                  type="button"
                  onClick={() => handleDelete(entry)}
                  disabled={deletingId === entry.id}
                  className="rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-700 transition-colors hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {deletingId === entry.id ? "Usuwanie…" : "Usuń"}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
