import type { AppointmentStatus, AttendanceStatus } from "@/lib/types";

export const APPOINTMENT_STATUS_LABELS: Record<AppointmentStatus, string> = {
  pending: "Oczekująca",
  confirmed: "Potwierdzona",
  cancelled: "Odwołana",
  completed: "Zrealizowana",
};

export const APPOINTMENT_STATUS_CLASSES: Record<AppointmentStatus, string> = {
  pending: "bg-amber-100 text-amber-800",
  confirmed: "bg-violet-100 text-violet-800",
  cancelled: "bg-red-100 text-red-700",
  completed: "bg-zinc-100 text-zinc-600",
};

export const ATTENDANCE_LABELS: Record<AttendanceStatus, string> = {
  present: "Obecny",
  absent: "Nieobecny",
};

export const ATTENDANCE_CLASSES: Record<AttendanceStatus, string> = {
  present: "bg-emerald-100 text-emerald-800",
  absent: "bg-orange-100 text-orange-800",
};
