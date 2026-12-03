# Inżynierka

System do obsługi gabinetu dermatologicznego: pacjenci rezerwują wizyty online,
a lekarz dokumentuje zmiany skórne na interaktywnej mapie ciała (ze zdjęciami
i porównywaniem raportów między wizytami). Obsługuje cztery role — pacjent,
dermatolog, recepcja i administrator — oraz powiadomienia e-mail o rezerwacji,
odwołaniu i przypomnieniu 24 h przed wizytą. Całość uruchamia się jedną
komendą `docker compose up --build`, z gotowymi kontami demo.

## Jak to działa

- **Frontend** (`apps/web` — Next.js, TypeScript, Tailwind): interfejs w
  przeglądarce na http://localhost:3000, komunikuje się z API przez REST/JSON.
- **Backend** (`apps/api` — FastAPI, Python): REST API na
  http://localhost:8000 — logika rezerwacji i kartoteki, autoryzacja JWT
  z kontrolą ról, wysyłka e-maili.
- **Baza danych** — PostgreSQL 16; migracje (Alembic) i dane demo wstawiane
  automatycznie przy starcie. **Mailpit** przechwytuje e-maile w trybie dev.

## Wymagania

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows)

## Uruchomienie (główna ścieżka)

```powershell
copy .env.example .env
docker compose up --build
```

Po starcie:

| Adres | Co to jest |
|-------|------------|
| http://localhost:3000 | Frontend (Next.js) |
| http://localhost:8000/health | REST API — healthcheck |
| http://localhost:8000/docs | Swagger (dokumentacja REST) |
| http://localhost:8025 | Mailpit — podgląd wysyłanych e-maili (dev) |
| localhost:5432 | PostgreSQL (tylko lokalnie / dla narzędzi) |

Powiadomienia e-mail (rezerwacja, odwołanie, przypomnienie 24 h) trafiają do
Mailpita — żadna wiadomość nie opuszcza komputera. Przypomnienia uruchamia się
ręcznie: `POST /appointments/run-reminders` (rola lekarz/admin, patrz Swagger).

`/health` zwraca `database: ok` dopiero gdy API połączy się z Postgresem.  
Przy starcie kontenera `api` Alembic wykonuje migracje, a potem skrypt seed wstawia konta demo (tylko gdy bazy jeszcze nie ma).

| Konto | E-mail | Hasło |
|-------|--------|-------|
| Administrator | admin@gabinet.pl | Demo123! |
| Dermatolog | lekarz@gabinet.pl | Demo123! |
| Pacjent | jan.nowak@gabinet.pl | Demo123! |
| Pacjentka | maria.wisniewska@gabinet.pl | Demo123! |
| Recepcja | recepcja@gabinet.pl | Demo123! |

Ręcznie (np. po nowej migracji):

```powershell
docker compose exec api alembic upgrade head
```

Zatrzymanie:

```powershell
docker compose down
```

## Prywatność i bezpieczeństwo

Skrót zasad (role, zgoda przy rejestracji, limity i weryfikacja uploadów, bcrypt):
[docs/prywatnosc.md](docs/prywatnosc.md).


