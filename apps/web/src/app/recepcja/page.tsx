"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { useAuthorizedFetch } from "@/features/auth/auth-context";
import { RoleGuard } from "@/features/auth/role-guard";
import {
  APPOINTMENT_STATUS_CLASSES,
  APPOINTMENT_STATUS_LABELS,
  ATTENDANCE_CLASSES,
  ATTENDANCE_LABELS,
} from "@/features/appointments/appointment-status";
import { ApiError, apiFetch } from "@/lib/api";
import { addDays, formatTime, toLocalDateString } from "@/lib/format";
import type {
  Appointment,
  AttendanceStatus,
  Availability,
  Doctor,
  ReceptionPatient,
  ReminderRunResult,
  Service,
} from "@/lib/types";

export default function ReceptionPage() {
  return (
    <RoleGuard roles={["receptionist", "admin"]}>
      <ReceptionPanel />
    </RoleGuard>
  );
}

function ReceptionPanel() {
  const [date, setDate] = useState(() => toLocalDateString(new Date()));
  const [reloadSignal, setReloadSignal] = useState(0);

  const shiftDay = (days: number) => {
    setDate((current) =>
      toLocalDateString(addDays(new Date(`${current}T00:00:00`), days)),
    );
  };

  const dayLabel = date
    ? new Date(`${date}T00:00:00`).toLocaleDateString("pl-PL", {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "";

  return (
    <div className="flex flex-1 flex-col">
      <section className="bg-white">
        <div className="mx-auto flex w-full max-w-5xl flex-col items-center gap-4 px-4 py-16 text-center">
          <h1 className="text-4xl font-semibold tracking-tight text-zinc-900">
            Panel recepcji
          </h1>
          <p className="max-w-xl text-base leading-7 text-zinc-600">
            Plan wizyt i wolne terminy na wybrany dzień.
          </p>
          <div className="mt-2 flex flex-wrap items-center justify-center gap-2">
            <button
              type="button"
              onClick={() => shiftDay(-1)}
              className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm font-medium text-zinc-700 transition-colors hover:bg-zinc-100"
            >
              ← Poprzedni
            </button>
            <input
              type="date"
              value={date}
              onChange={(event) => setDate(event.target.value)}
              className="rounded-md border border-zinc-300 px-3 py-2 text-sm text-zinc-900 focus:border-violet-500 focus:outline-none focus:ring-1 focus:ring-violet-500"
            />
            <button
              type="button"
              onClick={() => shiftDay(1)}
              className="rounded-md border border-zinc-300 bg-white px-3 py-2 text-sm font-medium text-zinc-700 transition-colors hover:bg-zinc-100"
            >
              Następny →
            </button>
            <button
              type="button"
              onClick={() => setDate(toLocalDateString(new Date()))}
              className="rounded-md border border-violet-300 bg-violet-50 px-3 py-2 text-sm font-medium text-violet-800 transition-colors hover:bg-violet-100"
            >
              Dziś
            </button>
          </div>
          <ReminderButton />
        </div>
      </section>

      <section className="mx-auto flex w-full max-w-5xl flex-col gap-12 px-4 py-16">
        {date ? (
          <>
            <DaySchedule
              key={`${date}|${reloadSignal}`}
              date={date}
              dayLabel={dayLabel}
            />
            <ReceptionBooking
              date={date}
              onBooked={() => setReloadSignal((key) => key + 1)}
            />
            <AvailabilityPreview date={date} reloadSignal={reloadSignal} />
          </>
        ) : (
          <p className="text-sm text-zinc-500">Wybierz dzień z kalendarza.</p>
        )}
      </section>
    </div>
  );
}

/* ---------------------------- Przypomnienia ----------------------------- */

function ReminderButton() {
  const authorizedFetch = useAuthorizedFetch();
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runReminders = async () => {
    setSending(true);
    setResult(null);
    setError(null);
    try {
      const response = await authorizedFetch<ReminderRunResult>(
        "/appointments/run-reminders",
        { method: "POST" },
      );
      setResult(
        response.sent > 0
          ? `Wysłano ${response.sent} przypomnień (wizyt w najbliższej dobie: ${response.candidates}).`
          : response.candidates > 0
            ? "Wszystkie przypomnienia na najbliższą dobę zostały już wysłane."
            : "Brak wizyt w najbliższej dobie — nie ma czego przypominać.",
      );
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Nie udało się wysłać przypomnień.",
      );
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="flex flex-col items-center gap-2">
      <button
        type="button"
        onClick={runReminders}
        disabled={sending}
        className="rounded-md bg-violet-600 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-violet-500 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {sending ? "Wysyłanie…" : "Wyślij przypomnienia e-mail"}
      </button>
      <p className="text-xs text-zinc-500">
        Przypomnienia trafiają do pacjentów z wizytą w najbliższej dobie.
      </p>
      {result ? (
        <p className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-700">
          {result}
        </p>
      ) : null}
      {error ? (
        <p className="rounded-md border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}
    </div>
  );
}

/* ------------------------------ Plan dnia ------------------------------ */

function DaySchedule({ date, dayLabel }: { date: string; dayLabel: string }) {
  const authorizedFetch = useAuthorizedFetch();
  const [appointments, setAppointments] = useState<Appointment[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancellingId, setCancellingId] = useState<number | null>(null);
  const [attendanceId, setAttendanceId] = useState<number | null>(null);

  const loadAppointments = useCallback(() => {
    const from = new Date(`${date}T00:00:00`).toISOString();
    const to = new Date(`${date}T23:59:59.999`).toISOString();
    authorizedFetch<Appointment[]>(
      `/doctor/appointments?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`,
    )
      .then((data) => {
        setAppointments(data);
        setError(null);
      })
      .catch((err: unknown) => {
        setError(
          err instanceof ApiError
            ? err.message
            : "Nie udało się pobrać planu dnia.",
        );
      });
  }, [date, authorizedFetch]);

  useEffect(() => {
    loadAppointments();
  }, [loadAppointments]);

  const handleCancel = async (appointment: Appointment) => {
    const patientName = appointment.patient
      ? `${appointment.patient.first_name} ${appointment.patient.last_name}`
      : "pacjenta";
    const confirmed = window.confirm(
      `Czy na pewno odwołać wizytę ${patientName} o ${formatTime(appointment.start_at)}? Pacjent dostanie e-mail z odwołaniem.`,
    );
    if (!confirmed) {
      return;
    }
    setCancellingId(appointment.id);
    setError(null);
    try {
      await authorizedFetch(`/appointments/${appointment.id}/cancel`, {
        method: "POST",
      });
      loadAppointments();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Nie udało się odwołać wizyty.",
      );
    } finally {
      setCancellingId(null);
    }
  };

  const handleAttendance = async (
    appointment: Appointment,
    attendance: AttendanceStatus,
  ) => {
    setAttendanceId(appointment.id);
    setError(null);
    try {
      await authorizedFetch(
        `/reception/appointments/${appointment.id}/attendance`,
        {
          method: "PATCH",
          // ponowne kliknięcie tego samego statusu cofa odhaczenie
          body: {
            attendance:
              appointment.attendance === attendance ? null : attendance,
          },
        },
      );
      loadAppointments();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Nie udało się odhaczyć obecności.",
      );
    } finally {
      setAttendanceId(null);
    }
  };

  return (
    <div>
      <h2 className="text-lg font-semibold capitalize text-zinc-900">
        Wizyty — {dayLabel}
      </h2>
      {error ? (
        <p className="mt-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {appointments === null ? (
        <p className="mt-4 text-sm text-zinc-500">Ładowanie wizyt…</p>
      ) : appointments.length === 0 ? (
        <p className="mt-4 text-sm text-zinc-500">Brak wizyt w tym dniu.</p>
      ) : (
        <ul className="mt-4 flex flex-col gap-2">
          {appointments.map((appointment) => (
            <li
              key={appointment.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-200 bg-white px-4 py-3"
            >
              <div className="flex items-center gap-4">
                <p className="w-28 text-sm font-semibold text-zinc-900">
                  {formatTime(appointment.start_at)}–
                  {formatTime(appointment.end_at)}
                </p>
                <div>
                  <p className="text-sm font-medium text-zinc-900">
                    {appointment.patient
                      ? `${appointment.patient.first_name} ${appointment.patient.last_name}`
                      : appointment.guest_name
                        ? `${appointment.guest_name} (bez konta)`
                        : "—"}
                    <span className="ml-2 font-normal text-zinc-500">
                      {appointment.service.name}
                    </span>
                  </p>
                  <p className="text-xs text-zinc-500">
                    {appointment.doctor
                      ? `dr ${appointment.doctor.first_name} ${appointment.doctor.last_name}`
                      : ""}
                    {appointment.notes ? ` · ${appointment.notes}` : ""}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-3">
                {appointment.status !== "cancelled" ? (
                  <div
                    className="flex items-center gap-1"
                    title="Kliknij ponownie, aby cofnąć odhaczenie"
                  >
                    {(["present", "absent"] as AttendanceStatus[]).map(
                      (value) => (
                        <button
                          key={value}
                          type="button"
                          onClick={() => handleAttendance(appointment, value)}
                          disabled={attendanceId === appointment.id}
                          className={`rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                            appointment.attendance === value
                              ? `${ATTENDANCE_CLASSES[value]} border-transparent`
                              : "border-zinc-300 bg-white text-zinc-600 hover:bg-zinc-100"
                          }`}
                        >
                          {ATTENDANCE_LABELS[value]}
                        </button>
                      ),
                    )}
                  </div>
                ) : null}
                {appointment.status === "pending" ||
                appointment.status === "confirmed" ? (
                  <button
                    type="button"
                    onClick={() => handleCancel(appointment)}
                    disabled={cancellingId === appointment.id}
                    className="rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-700 transition-colors hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {cancellingId === appointment.id
                      ? "Odwoływanie…"
                      : "Odwołaj"}
                  </button>
                ) : null}
                <span
                  className={`rounded-full px-2 py-0.5 text-xs font-medium ${APPOINTMENT_STATUS_CLASSES[appointment.status]}`}
                >
                  {APPOINTMENT_STATUS_LABELS[appointment.status]}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ------------------------ Umawianie wizyt (telefon) ---------------------- */

type BookingMode = "existing" | "new" | "guest";

const BOOKING_MODE_LABELS: Record<BookingMode, string> = {
  existing: "Pacjent z bazy",
  new: "Nowy pacjent (konto)",
  guest: "Bez konta",
};

function ReceptionBooking({
  date,
  onBooked,
}: {
  date: string;
  onBooked: () => void;
}) {
  const authorizedFetch = useAuthorizedFetch();
  const [doctors, setDoctors] = useState<Doctor[] | null>(null);
  const [services, setServices] = useState<Service[] | null>(null);
  const [patients, setPatients] = useState<ReceptionPatient[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [doctorId, setDoctorId] = useState<number | null>(null);
  const [serviceId, setServiceId] = useState<number | null>(null);
  const [selectedSlot, setSelectedSlot] = useState<{
    key: string;
    start: string;
  } | null>(null);
  const [loaded, setLoaded] = useState<{ key: string; data: Availability } | null>(
    null,
  );
  const [slotsError, setSlotsError] = useState<string | null>(null);

  const [mode, setMode] = useState<BookingMode>("existing");
  const [patientQuery, setPatientQuery] = useState("");
  const [patientId, setPatientId] = useState<number | null>(null);
  const [guestName, setGuestName] = useState("");
  const [newFirstName, setNewFirstName] = useState("");
  const [newLastName, setNewLastName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newPassword, setNewPassword] = useState("Gabinet123!");
  const [showPassword, setShowPassword] = useState(false);
  const [mustChangePassword, setMustChangePassword] = useState(true);
  const [notes, setNotes] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const inputClass =
    "mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 text-sm focus:border-violet-500 focus:outline-none focus:ring-1 focus:ring-violet-500";

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<Doctor[]>("/doctors"),
      apiFetch<Service[]>("/services"),
      authorizedFetch<ReceptionPatient[]>("/reception/patients"),
    ])
      .then(([doctorList, serviceList, patientList]) => {
        if (!active) return;
        setDoctors(doctorList);
        setServices(serviceList);
        setPatients(patientList);
        setDoctorId((current) => current ?? doctorList[0]?.id ?? null);
        setServiceId((current) => current ?? serviceList[0]?.id ?? null);
      })
      .catch(() => {
        if (active) {
          setLoadError("Nie udało się pobrać danych do umawiania wizyt.");
        }
      });
    return () => {
      active = false;
    };
  }, [authorizedFetch]);

  const [localReload, setLocalReload] = useState(0);
  const slotsKey =
    doctorId !== null && serviceId !== null
      ? `${doctorId}|${serviceId}|${date}|${localReload}`
      : null;

  useEffect(() => {
    if (slotsKey === null) {
      return;
    }
    let active = true;
    apiFetch<Availability>(
      `/availability?doctor_id=${doctorId}&service_id=${serviceId}&date=${date}`,
    )
      .then((data) => {
        if (active) {
          setLoaded({ key: slotsKey, data });
          setSlotsError(null);
        }
      })
      .catch(() => {
        if (active) {
          setSlotsError("Nie udało się pobrać wolnych terminów.");
        }
      });
    return () => {
      active = false;
    };
  }, [slotsKey, doctorId, serviceId, date]);

  const loadingSlots = slotsKey !== null && loaded?.key !== slotsKey;
  const slots =
    slotsKey !== null && loaded?.key === slotsKey ? loaded.data.slots : [];
  const slot = selectedSlot?.key === slotsKey ? selectedSlot.start : null;

  const filteredPatients = useMemo(() => {
    const query = patientQuery.trim().toLowerCase();
    const list = patients ?? [];
    if (!query) return list;
    return list.filter((patient) =>
      `${patient.first_name} ${patient.last_name} ${patient.email}`
        .toLowerCase()
        .includes(query),
    );
  }, [patients, patientQuery]);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setMessage(null);

    if (!slot) {
      setError("Wybierz godzinę wizyty z listy wolnych terminów.");
      return;
    }

    let resolvedPatientId: number | null = null;
    let displayName = "";
    setSubmitting(true);
    try {
      if (mode === "existing") {
        if (patientId === null) {
          setError("Wybierz pacjenta z listy.");
          setSubmitting(false);
          return;
        }
        resolvedPatientId = patientId;
        const patient = patients?.find((item) => item.id === patientId);
        displayName = patient
          ? `${patient.first_name} ${patient.last_name}`
          : "pacjenta";
      } else if (mode === "new") {
        if (!newFirstName.trim() || !newLastName.trim() || !newEmail.trim()) {
          setError("Uzupełnij imię, nazwisko i e-mail nowego pacjenta.");
          setSubmitting(false);
          return;
        }
        const payload: Record<string, unknown> = {
          email: newEmail.trim(),
          password: newPassword,
          first_name: newFirstName.trim(),
          last_name: newLastName.trim(),
          must_change_password: mustChangePassword,
        };
        if (newPhone.trim()) payload.phone = newPhone.trim();
        const created = await authorizedFetch<ReceptionPatient>(
          "/reception/patients",
          { method: "POST", body: payload },
        );
        resolvedPatientId = created.id;
        displayName = `${created.first_name} ${created.last_name}`;
        setPatients((current) => [...(current ?? []), created]);
      } else {
        if (!guestName.trim()) {
          setError("Podaj imię i nazwisko gościa.");
          setSubmitting(false);
          return;
        }
        displayName = guestName.trim();
      }

      const body: Record<string, unknown> = {
        doctor_id: doctorId,
        service_id: serviceId,
        start_at: slot,
      };
      if (resolvedPatientId !== null) body.patient_id = resolvedPatientId;
      if (mode === "guest") body.guest_name = guestName.trim();
      if (notes.trim()) body.notes = notes.trim();

      await authorizedFetch<Appointment>("/reception/appointments", {
        method: "POST",
        body,
      });

      const time = formatTime(slot);
      setMessage(
        mode === "new"
          ? `Umówiono wizytę dla ${displayName} na ${time}. Konto utworzone — przekaż pacjentowi dane logowania (e-mail i hasło).` +
              (mustChangePassword
                ? " Przy pierwszym logowaniu pacjent ustawi własne hasło."
                : "")
          : `Umówiono wizytę dla ${displayName} na ${time}.`,
      );
      setSelectedSlot(null);
      setPatientId(null);
      setPatientQuery("");
      setGuestName("");
      setNewFirstName("");
      setNewLastName("");
      setNewEmail("");
      setNewPhone("");
      setNotes("");
      setLocalReload((key) => key + 1);
      onBooked();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Nie udało się umówić wizyty.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (loadError) {
    return (
      <p className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
        {loadError}
      </p>
    );
  }

  if (doctors === null || services === null || patients === null) {
    return <p className="text-sm text-zinc-500">Ładowanie formularza…</p>;
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-lg border border-zinc-200 bg-white p-6"
    >
      <h2 className="text-lg font-semibold text-zinc-900">
        Umów wizytę (telefonicznie)
      </h2>
      <p className="mt-1 text-sm text-zinc-500">
        Wybierz lekarza i godzinę, a potem pacjenta z bazy, nowe konto albo
        wizytę bez konta.
      </p>

      <div className="mt-4">
        <p className="text-sm font-medium text-zinc-700">Lekarz</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {doctors.map((doctor) => (
            <button
              key={doctor.id}
              type="button"
              onClick={() => setDoctorId(doctor.id)}
              className={`rounded-full border px-4 py-2 text-sm font-medium transition-colors ${
                doctorId === doctor.id
                  ? "border-violet-600 bg-violet-600 text-white"
                  : "border-zinc-300 bg-white text-zinc-700 hover:bg-zinc-100"
              }`}
            >
              {doctor.first_name} {doctor.last_name}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-medium text-zinc-700">
          Usługa
          <select
            value={serviceId ?? ""}
            onChange={(event) => setServiceId(Number(event.target.value))}
            className={inputClass}
          >
            {services.map((service) => (
              <option key={service.id} value={service.id}>
                {service.name} ({service.duration_minutes} min)
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm font-medium text-zinc-700">
          Notatka (opcjonalnie)
          <input
            type="text"
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            placeholder="np. prosi o przypomnienie telefoniczne"
            className={inputClass}
          />
        </label>
      </div>

      <div className="mt-4">
        <p className="text-sm font-medium text-zinc-700">Godzina</p>
        {loadingSlots ? (
          <p className="mt-2 text-sm text-zinc-500">Szukanie wolnych terminów…</p>
        ) : slotsError ? (
          <p className="mt-2 rounded-md border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">
            {slotsError}
          </p>
        ) : slots.length === 0 ? (
          <p className="mt-2 text-sm text-zinc-500">
            Brak wolnych terminów tego dnia.
          </p>
        ) : (
          <div className="mt-2 flex flex-wrap gap-2">
            {slots.map((item) => (
              <button
                key={item.start}
                type="button"
                onClick={() =>
                  setSelectedSlot({ key: slotsKey ?? "", start: item.start })
                }
                className={`rounded-md border px-3 py-1.5 text-sm font-medium transition-colors ${
                  slot === item.start
                    ? "border-violet-600 bg-violet-600 text-white"
                    : "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
                }`}
              >
                {formatTime(item.start)}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="mt-4">
        <p className="text-sm font-medium text-zinc-700">Pacjent</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {(Object.keys(BOOKING_MODE_LABELS) as BookingMode[]).map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setMode(item)}
              className={`rounded-full border px-4 py-2 text-sm font-medium transition-colors ${
                mode === item
                  ? "border-violet-600 bg-violet-600 text-white"
                  : "border-zinc-300 bg-white text-zinc-700 hover:bg-zinc-100"
              }`}
            >
              {BOOKING_MODE_LABELS[item]}
            </button>
          ))}
        </div>

        {mode === "existing" ? (
          <div className="mt-3">
            <input
              type="text"
              value={patientQuery}
              onChange={(event) => setPatientQuery(event.target.value)}
              placeholder="Szukaj po nazwisku lub e-mailu…"
              className={inputClass}
            />
            <div className="mt-2 max-h-48 overflow-y-auto rounded-md border border-zinc-200">
              {filteredPatients.length === 0 ? (
                <p className="px-3 py-2 text-sm text-zinc-500">
                  Brak pasujących pacjentów.
                </p>
              ) : (
                filteredPatients.map((patient) => (
                  <button
                    key={patient.id}
                    type="button"
                    onClick={() => setPatientId(patient.id)}
                    className={`flex w-full items-center justify-between px-3 py-2 text-left text-sm transition-colors ${
                      patientId === patient.id
                        ? "bg-violet-50 text-violet-900"
                        : "text-zinc-700 hover:bg-zinc-50"
                    }`}
                  >
                    <span className="font-medium">
                      {patient.first_name} {patient.last_name}
                    </span>
                    <span className="text-xs text-zinc-500">
                      {patient.email}
                      {patient.phone ? ` · ${patient.phone}` : ""}
                    </span>
                  </button>
                ))
              )}
            </div>
            {patientId !== null ? (
              <PatientEditForm
                key={patientId}
                patient={patients.find((item) => item.id === patientId) ?? null}
                onSaved={(saved) =>
                  setPatients((current) =>
                    (current ?? []).map((item) =>
                      item.id === saved.id ? saved : item,
                    ),
                  )
                }
              />
            ) : null}
          </div>
        ) : mode === "new" ? (
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-medium text-zinc-700">
              Imię
              <input
                type="text"
                required
                value={newFirstName}
                onChange={(event) => setNewFirstName(event.target.value)}
                className={inputClass}
              />
            </label>
            <label className="block text-sm font-medium text-zinc-700">
              Nazwisko
              <input
                type="text"
                required
                value={newLastName}
                onChange={(event) => setNewLastName(event.target.value)}
                className={inputClass}
              />
            </label>
            <label className="block text-sm font-medium text-zinc-700">
              E-mail
              <input
                type="email"
                required
                value={newEmail}
                onChange={(event) => setNewEmail(event.target.value)}
                className={inputClass}
              />
            </label>
            <label className="block text-sm font-medium text-zinc-700">
              Telefon (opcjonalnie)
              <input
                type="tel"
                value={newPhone}
                onChange={(event) => setNewPhone(event.target.value)}
                className={inputClass}
              />
            </label>
            <label className="block text-sm font-medium text-zinc-700 sm:col-span-2">
              Hasło do konta (przekaż pacjentowi)
              <span className="relative block">
                <input
                  type={showPassword ? "text" : "password"}
                  required
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  className={`${inputClass} pr-16`}
                  aria-describedby="reception-new-password-hint"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((current) => !current)}
                  className="absolute inset-y-0 right-0 my-1 mr-1 rounded px-2 text-xs font-medium text-zinc-600 hover:bg-zinc-100"
                >
                  {showPassword ? "Ukryj" : "Pokaż"}
                </button>
              </span>
              <span
                id="reception-new-password-hint"
                className="mt-1 block text-xs font-normal text-zinc-500"
              >
                Min. 8 znaków, w tym litera i cyfra. Konto będzie gotowe, gdyby
                pacjent kiedyś chciał zobaczyć swoje wizyty i historię.
              </span>
            </label>
            <label className="flex items-start gap-2 text-sm font-medium text-zinc-700 sm:col-span-2">
              <input
                type="checkbox"
                checked={mustChangePassword}
                onChange={(event) =>
                  setMustChangePassword(event.target.checked)
                }
                className="mt-1 h-4 w-4 rounded border-zinc-300 accent-violet-600"
              />
              <span>
                Wymagaj ustawienia własnego hasła przy pierwszym logowaniu
                <span className="block text-xs font-normal text-zinc-500">
                  Pacjent zaloguje się hasłem startowym i od razu ustawi własne
                  — bezpieczniej niż trwałe hasło podane przez telefon.
                </span>
              </span>
            </label>
          </div>
        ) : (
          <div className="mt-3">
            <label className="block text-sm font-medium text-zinc-700">
              Imię i nazwisko gościa
              <input
                type="text"
                required
                value={guestName}
                onChange={(event) => setGuestName(event.target.value)}
                placeholder="np. Genowefa Brzęczyszczykiewicz"
                className={inputClass}
              />
              <span className="mt-1 block text-xs font-normal text-zinc-500">
                Wizyta bez konta — kartotekę można założyć, gdy gość zjawi się
                w gabinecie.
              </span>
            </label>
          </div>
        )}
      </div>

      {error ? (
        <p className="mt-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {message ? (
        <p className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          {message}
        </p>
      ) : null}

      <button
        type="submit"
        disabled={submitting}
        className="mt-4 rounded-md bg-violet-600 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-violet-500 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {submitting ? "Umawianie…" : "Umów wizytę"}
      </button>
    </form>
  );
}

/* ------------------------ Poprawka danych pacjenta ----------------------- */

function PatientEditForm({
  patient,
  onSaved,
}: {
  patient: ReceptionPatient | null;
  onSaved: (patient: ReceptionPatient) => void;
}) {
  const authorizedFetch = useAuthorizedFetch();
  const [editing, setEditing] = useState(false);
  const [firstName, setFirstName] = useState(patient?.first_name ?? "");
  const [lastName, setLastName] = useState(patient?.last_name ?? "");
  const [phone, setPhone] = useState(patient?.phone ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);

  if (patient === null) {
    return null;
  }

  const inputClass =
    "mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 text-sm focus:border-violet-500 focus:outline-none focus:ring-1 focus:ring-violet-500";

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    setSavedMessage(null);
    try {
      const payload: Record<string, string> = {
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        // puste pole = wyczyszczenie telefonu (API zamienia "" na null)
        phone: phone.trim(),
      };
      const saved = await authorizedFetch<ReceptionPatient>(
        `/reception/patients/${patient.id}`,
        { method: "PATCH", body: payload },
      );
      onSaved(saved);
      setEditing(false);
      setSavedMessage("Zapisano poprawki danych pacjenta.");
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Nie udało się zapisać poprawek.",
      );
    } finally {
      setSaving(false);
    }
  };

  if (!editing) {
    return (
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => {
            setEditing(true);
            setSavedMessage(null);
          }}
          className="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-100"
        >
          Edytuj dane pacjenta
        </button>
        {savedMessage ? (
          <p className="text-xs text-emerald-700">{savedMessage}</p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="mt-3 rounded-md border border-zinc-200 bg-zinc-50 p-4">
      <p className="text-sm font-medium text-zinc-700">
        Poprawka danych — literówka w nazwisku, nowy telefon itd.
      </p>
      <div className="mt-3 grid gap-4 sm:grid-cols-3">
        <label className="block text-sm font-medium text-zinc-700">
          Imię
          <input
            type="text"
            required
            value={firstName}
            onChange={(event) => setFirstName(event.target.value)}
            className={inputClass}
          />
        </label>
        <label className="block text-sm font-medium text-zinc-700">
          Nazwisko
          <input
            type="text"
            required
            value={lastName}
            onChange={(event) => setLastName(event.target.value)}
            className={inputClass}
          />
        </label>
        <label className="block text-sm font-medium text-zinc-700">
          Telefon
          <input
            type="tel"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            className={inputClass}
          />
        </label>
      </div>
      {error ? (
        <p className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          onClick={handleSave}
          disabled={saving || !firstName.trim() || !lastName.trim()}
          className="rounded-md bg-violet-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-violet-500 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {saving ? "Zapisywanie…" : "Zapisz poprawki"}
        </button>
        <button
          type="button"
          onClick={() => {
            setEditing(false);
            setError(null);
            setFirstName(patient.first_name);
            setLastName(patient.last_name);
            setPhone(patient.phone ?? "");
          }}
          className="rounded-md border border-zinc-300 bg-white px-4 py-2 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-100"
        >
          Anuluj
        </button>
      </div>
    </div>
  );
}

/* ---------------------------- Wolne terminy ----------------------------- */

function AvailabilityPreview({
  date,
  reloadSignal,
}: {
  date: string;
  reloadSignal: number;
}) {
  const [doctors, setDoctors] = useState<Doctor[] | null>(null);
  const [services, setServices] = useState<Service[] | null>(null);
  const [doctorId, setDoctorId] = useState<number | null>(null);
  const [serviceId, setServiceId] = useState<number | null>(null);
  const [loaded, setLoaded] = useState<{ key: string; data: Availability } | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<Doctor[]>("/doctors"),
      apiFetch<Service[]>("/services"),
    ])
      .then(([doctorList, serviceList]) => {
        if (!active) return;
        setDoctors(doctorList);
        setServices(serviceList);
        setDoctorId((current) => current ?? doctorList[0]?.id ?? null);
        setServiceId((current) => current ?? serviceList[0]?.id ?? null);
      })
      .catch(() => {
        if (active) {
          setError("Nie udało się pobrać lekarzy lub usług.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const slotsKey =
    doctorId !== null && serviceId !== null
      ? `${doctorId}|${serviceId}|${date}|${reloadSignal}`
      : null;

  useEffect(() => {
    if (slotsKey === null) {
      return;
    }
    let active = true;
    apiFetch<Availability>(
      `/availability?doctor_id=${doctorId}&service_id=${serviceId}&date=${date}`,
    )
      .then((data) => {
        if (active) {
          setLoaded({ key: slotsKey, data });
          setError(null);
        }
      })
      .catch(() => {
        if (active) {
          setError("Nie udało się pobrać wolnych terminów.");
        }
      });
    return () => {
      active = false;
    };
  }, [slotsKey, doctorId, serviceId, date]);

  const loadingSlots = slotsKey !== null && loaded?.key !== slotsKey;
  const availability =
    slotsKey !== null && loaded?.key === slotsKey ? loaded.data : null;

  const selectedService = useMemo(
    () => services?.find((service) => service.id === serviceId) ?? null,
    [services, serviceId],
  );

  if (error) {
    return (
      <p className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
        {error}
      </p>
    );
  }

  if (doctors === null || services === null) {
    return <p className="text-sm text-zinc-500">Ładowanie dostępności…</p>;
  }

  if (doctors.length === 0) {
    return <p className="text-sm text-zinc-500">Brak lekarzy w gabinecie.</p>;
  }

  return (
    <div>
      <h2 className="text-lg font-semibold text-zinc-900">Wolne terminy</h2>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {doctors.map((doctor) => (
          <button
            key={doctor.id}
            type="button"
            onClick={() => setDoctorId(doctor.id)}
            className={`rounded-full border px-4 py-2 text-sm font-medium transition-colors ${
              doctorId === doctor.id
                ? "border-violet-600 bg-violet-600 text-white"
                : "border-zinc-300 bg-white text-zinc-700 hover:bg-zinc-100"
            }`}
          >
            {doctor.first_name} {doctor.last_name}
          </button>
        ))}
        <select
          value={serviceId ?? ""}
          onChange={(event) => setServiceId(Number(event.target.value))}
          className="rounded-md border border-zinc-300 px-3 py-2 text-sm text-zinc-900 focus:border-violet-500 focus:outline-none focus:ring-1 focus:ring-violet-500"
        >
          {services.map((service) => (
            <option key={service.id} value={service.id}>
              {service.name} ({service.duration_minutes} min)
            </option>
          ))}
        </select>
      </div>

      {loadingSlots ? (
        <p className="mt-4 text-sm text-zinc-500">Szukanie wolnych terminów…</p>
      ) : availability === null ? null : availability.slots.length === 0 ? (
        <p className="mt-4 text-sm text-zinc-500">
          Brak wolnych terminów tego dnia
          {selectedService ? ` dla usługi „${selectedService.name}”` : ""}.
        </p>
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          {availability.slots.map((slot) => (
            <span
              key={slot.start}
              className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-sm font-medium text-emerald-800"
            >
              {formatTime(slot.start)}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
