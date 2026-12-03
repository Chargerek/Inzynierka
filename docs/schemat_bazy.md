# Schemat bazy

`patient_id` i `doctor_id` wskazują na profile, nie na tabelę `users`.
`appointments.patient_id` może być NULL — wizyta gościa bez konta (umówiona
przez recepcję telefonicznie).

```mermaid
erDiagram
    users ||--o| patient_profiles : ma
    users ||--o| doctor_profiles : ma
    doctor_profiles ||--o{ working_hours : pracuje
    doctor_profiles ||--o{ doctor_time_off : urlopuje
    patient_profiles ||--o{ appointments : umawia
    doctor_profiles ||--o{ appointments : przyjmuje
    services ||--o{ appointments : dotyczy
    patient_profiles ||--o{ medical_reports : posiada
    doctor_profiles ||--o{ medical_reports : tworzy
    medical_reports ||--o{ report_photos : ma
    medical_reports ||--o{ skin_findings : zawiera
    patient_profiles ||--o{ skin_findings : dokumentuje
    appointments ||--o{ skin_findings : podczas
    skin_findings ||--o{ finding_photos : ma

    users {
        int id PK
        string email UK
        string password_hash
        enum role "patient / dermatologist / admin / receptionist"
        string first_name
        string last_name
        string phone
        enum sex "male / female, NULL"
        timestamptz consent_at
        bool must_change_password
        string password_reset_token_hash "SHA-256 tokenu, NULL"
        timestamptz password_reset_expires_at
        timestamptz created_at
    }
    patient_profiles {
        int id PK
        int user_id FK
        date birth_date
    }
    doctor_profiles {
        int id PK
        int user_id FK
        string specialization
        text bio
    }
    working_hours {
        int id PK
        int doctor_id FK
        int weekday "0=pon … 6=niedz"
        time start_time "czas lokalny gabinetu"
        time end_time
    }
    doctor_time_off {
        int id PK
        int doctor_id FK
        date start_date
        date end_date
        string reason
    }
    services {
        int id PK
        string name
        int duration_minutes
        numeric price
    }
    appointments {
        int id PK
        int patient_id FK "NULL = gość bez konta"
        int doctor_id FK
        int service_id FK
        timestamptz start_at
        timestamptz end_at
        enum status "pending / confirmed / cancelled / completed"
        text notes
        timestamptz reminder_sent_at "NULL = nie wysłano"
        string guest_name "imię i nazwisko gościa"
        enum attendance "present / absent, NULL = nie odhaczono"
    }
    medical_reports {
        int id PK
        int patient_id FK
        int doctor_id FK "NULL = raport admina"
        enum body_figure "male / female"
        text notes
        timestamptz created_at
        timestamptz updated_at
    }
    report_photos {
        int id PK
        int report_id FK
        string path
        string mime
        timestamptz created_at
    }
    skin_findings {
        int id PK
        int patient_id FK
        int report_id FK "ON DELETE CASCADE"
        int appointment_id FK "opcjonalnie"
        enum side "front / back"
        jsonb geometry "marker / area / part"
        string color
        string finding_type
        text description
        timestamptz created_at
    }
    finding_photos {
        int id PK
        int finding_id FK
        string path
        string mime
    }
```

Indeksy: unikalny `users.email`, `appointments (doctor_id, start_at)`,
`medical_reports (patient_id, created_at)`, indeksy FK `skin_findings.report_id`
i `report_photos.report_id`.
