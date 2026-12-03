export type UserRole = "patient" | "dermatologist" | "admin" | "receptionist";

export type Sex = "male" | "female";

export type User = {
  id: number;
  email: string;
  role: UserRole;
  first_name: string;
  last_name: string;
  phone: string | null;
  sex: Sex | null;
  must_change_password: boolean;
};

export type TokenResponse = {
  access_token: string;
  token_type: string;
};

export type Service = {
  id: number;
  name: string;
  duration_minutes: number;
  price: string;
};

export type RegisterPayload = {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
  phone?: string | null;
  sex: Sex;
  consent_accepted: boolean;
};

export type LoginPayload = {
  email: string;
  password: string;
};

export type Doctor = {
  id: number;
  user_id: number;
  first_name: string;
  last_name: string;
  specialization: string;
  bio: string | null;
};

export type WorkingHours = {
  id: number;
  weekday: number;
  start_time: string;
  end_time: string;
};

export type WorkingHoursEntry = {
  weekday: number;
  start_time: string;
  end_time: string;
};

export type TimeSlot = {
  start: string;
  end: string;
};

export type Availability = {
  doctor_id: number;
  date: string;
  slots: TimeSlot[];
};

export type AppointmentStatus =
  | "pending"
  | "confirmed"
  | "cancelled"
  | "completed";

export type AttendanceStatus = "present" | "absent";

export type TimeOff = {
  id: number;
  doctor_id: number;
  start_date: string;
  end_date: string;
  reason: string | null;
};

export type PatientSummary = {
  id: number;
  first_name: string;
  last_name: string;
};

export type ReminderRunResult = {
  candidates: number;
  sent: number;
};

export type Appointment = {
  id: number;
  start_at: string;
  end_at: string;
  status: AppointmentStatus;
  notes: string | null;
  service: Service;
  doctor: Doctor | null;
  patient: PatientSummary | null;
  /** Wizyta telefoniczna bez konta — nazwisko spisane przez recepcję */
  guest_name: string | null;
  /** Obecność odhaczona przez recepcję (null = jeszcze nie odhaczono) */
  attendance: AttendanceStatus | null;
};

export type ReceptionPatient = {
  id: number;
  first_name: string;
  last_name: string;
  email: string;
  phone: string | null;
};

export type AdminCreateUserPayload = {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
  phone?: string | null;
  role: UserRole;
  sex?: Sex | null;
  specialization?: string;
  bio?: string | null;
  must_change_password?: boolean;
};

export type AdminPatient = {
  id: number;
  user_id: number;
  first_name: string;
  last_name: string;
  email: string;
  phone: string | null;
  sex: Sex | null;
  birth_date: string | null;
  created_at: string;
  appointments_count: number;
  reports_count: number;
};

export type AdminUser = {
  id: number;
  email: string;
  role: UserRole;
  first_name: string;
  last_name: string;
  phone: string | null;
  sex: Sex | null;
  created_at: string;
};

export type AdminUpdateUserPayload = {
  first_name?: string;
  last_name?: string;
  email?: string;
  phone?: string | null;
  sex?: Sex;
  new_password?: string;
  must_change_password?: boolean;
};

export type AdminUpdateDoctorPayload = {
  specialization?: string;
  bio?: string | null;
};

export type AdminUpdatePatientPayload = {
  first_name?: string;
  last_name?: string;
  phone?: string | null;
  sex?: Sex;
  birth_date?: string;
};

export type BodySide = "front" | "back";

export type BodyFigure = "male" | "female";

export type AreaStroke = {
  points: number[];
  radius: number;
};

export type FindingGeometry =
  | {
      kind: "marker";
      x: number;
      y: number;
    }
  | {
      kind: "area";
      strokes: AreaStroke[];
    }
  | {
      kind: "part";
      part: string;
    };

export type FindingPhoto = {
  id: number;
  mime: string;
};

export type SkinFinding = {
  id: number;
  patient_id: number;
  report_id: number | null;
  appointment_id: number | null;
  side: BodySide;
  geometry: FindingGeometry;
  color: string;
  finding_type: string;
  description: string;
  created_at: string;
  photos: FindingPhoto[];
};

export type DoctorPatient = {
  id: number;
  first_name: string;
  last_name: string;
  sex: Sex | null;
  reports_count: number;
  last_report_at: string | null;
};

export type ReportPhoto = {
  id: number;
  mime: string;
};

export type ReportSummary = {
  id: number;
  patient: PatientSummary;
  doctor_name: string | null;
  body_figure: BodyFigure;
  notes: string;
  findings_count: number;
  photos_count: number;
  created_at: string;
  updated_at: string;
};

export type MedicalReport = ReportSummary & {
  findings: SkinFinding[];
  photos: ReportPhoto[];
};
