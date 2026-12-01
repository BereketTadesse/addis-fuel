# Addis Fuel Tracker — Project Documentation

Nov 27, 2026 · @Estifanos

## Overview

Addis Fuel Tracker is a free, crowd-sourced web app that shows which fuel stations in Addis Ababa have benzine or nafta right now, so drivers stop wasting hours in queues or driving to empty stations. Drivers report a station's status in two taps; everyone else sees it on a color-coded map.

**The problem.** Fuel supply in Addis is uneven: one station has a long queue, another is empty, a third nearby has fuel and no line. Today people find out by driving around, phoning friends, or asking in Telegram groups. That information exists but is scattered and goes stale fast.

**Goals**

- Show the nearest stations and their current status within 5 seconds of opening the app.

- Let any driver report status in under 10 seconds.

- Keep information trustworthy: fresh, hard to spam, and clearly labeled with its age.

- Run entirely on free tools: OpenStreetMap, Leaflet, and Firebase's free Spark plan.

**Non-goals for Version 1**

- No fuel payments, booking, or queue tickets.

- No official data from stations or government; all status comes from users.

- No native Android or iOS app; a lightweight installable web app (PWA) instead.

## Users and core features

Version 1 serves one main user, the driver, plus you as the admin.

| User | What they need | How the app helps |
| --- | --- | --- |
| Private car driver | Find fuel nearby without a wasted trip | Map of nearby stations with live status |
| Taxi, ride-hail and minibus driver | Fuel fast, many times a week | List sorted by distance and status; quick reporting |
| Truck or delivery driver | Nafta (diesel) specifically | Separate status per fuel type |
| Admin (you) | Keep data clean | Admin page to approve stations and block spammers |

**Version 1 features**

| Feature | Description |
| --- | --- |
| Location and map | Asks for location, centers a Leaflet map on the user, shows stations within 5 km |
| Station markers | Green = has fuel, orange = long queue, red = empty, gray = no report in 4 hours |
| Station details | Name, brand, status per fuel type, age of last report, number of recent reports |
| Report status | Pick fuel type (benzine / nafta), then status (available / long queue / empty) |
| Confirm report | "Still true?" button to back up an existing report |
| Add missing station | Drop a pin, enter name and brand; stays pending until confirmed |
| List view | Nearby stations sorted by distance, filter by "has fuel" |
| Location fallback | If location is denied, pick a neighborhood (Bole, Piassa, Megenagna, CMC, etc.) |

## User flows

user flows · open, report, add a station

If location is blocked, the user picks a neighborhood instead. From the map, a report takes two taps, and a new station stays hidden until three users confirm it.

## System architecture

system architecture · phone, Firebase, map tiles, admin

Version 1 has no server code of its own: the browser computes statuses and writes reports, and Firestore Security Rules decide what is allowed. That keeps it on the free plan; Cloud Functions arrive only in Version 3.

## Firestore data model

The key design choice: opening the app costs about 2 database reads, not hundreds. All live statuses for the city sit in one summary document, and the station list is a static file on Firebase Hosting. This keeps the app inside the free plan's daily read limit even with thousands of daily users.

| Collection / file | What it holds | Who writes it | Read when |
| --- | --- | --- | --- |
| stations.json (Hosting file) | All approved stations: id, name, brand, lat, lng | You, when you refresh from OpenStreetMap | Every app open (cached by browser) |
| live/addis (one document) | Last 5 reports per station per fuel type | App, in the same write as each report | Every app open + refresh button |
| reports/{reportId} | Every individual report, for history and abuse checks | App | Admin page only |
| pendingStations/{id} | Stations users added, waiting for confirmation | App | When the user zooms into an area |
| users/{uid} | Rate-limit counters, trust score, banned flag | App (limited by rules) | During each report |

**Example `live/addis` document.** Each top-level key is a station id; s = status (a available, q long queue, e empty), t = time, u = user id. Short keys keep the document small: about 300 stations × 10 reports ≈ 60 KB, well under Firestore's 1 MB document limit.

{
  "osm_412558901": {
    "benzine": [
      {"s": "a", "t": "2026-11-27T08:41:00Z", "u": "k3Jd9..."},
      {"s": "q", "t": "2026-11-27T09:05:00Z", "u": "Pq81x..."}
    ],
    "nafta": [
      {"s": "e", "t": "2026-11-27T09:10:00Z", "u": "Pq81x..."}
    ]
  }
}

**Example `reports/{reportId}` document**

{
  "stationId": "osm_412558901",
  "fuel": "benzine",
  "status": "queue",
  "uid": "Pq81x...",
  "createdAt": "2026-11-27T09:05:00Z",
  "expireAt": "2026-11-29T09:05:00Z"
}

**Example `pendingStations/{id}` document**

{
  "name": "Gomeju Oil Bole",
  "brand": "Gomeju",
  "lat": 8.9961,
  "lng": 38.7860,
  "addedBy": "k3Jd9...",
  "confirmedBy": ["k3Jd9...", "Zt22m..."],
  "createdAt": "2026-11-27T07:30:00Z"
}

**Example `users/{uid}` document**

{
  "lastReportAt": "2026-11-27T09:05:00Z",
  "reportsToday": 4,
  "day": 20261127,
  "trust": 1.0,
  "banned": false
}

`day` is the UTC date as a number (yyyymmdd) because Security Rules can compute that from `request.time` (`year() * 10000 + month() * 100 + day()`) but cannot format a date string.

## Status logic

A station's status is a weighted vote of its reports from the last 4 hours, where newer reports count more. One fake or outdated report can't flip a station that several people recently confirmed.

**Report weight by age**

| Report age | Weight | Shown on map as |
| --- | --- | --- |
| 0–30 min | 1.0 | Full color |
| 30–90 min | 0.6 | Full color |
| 90–240 min | 0.3 | Faded color |
| Over 4 hours | 0 (ignored) | Gray, "no recent reports" |

In Version 2, each weight is also multiplied by the reporter's trust score (0 to 1).

**Deciding the status**

1. Take the station's reports for the chosen fuel type from the last 4 hours.

2. Add up the weights for each status: available, long queue, empty.

3. If one status has more than 60% of the total weight, show it.

4. Otherwise show the top status with a "reports conflict" warning.

5. Always show the age of the newest report, e.g. "updated 12 min ago".

The map colors markers by the fuel type the user selects (benzine by default, with a toggle for nafta).

function stationStatus(reports, now = Date.now()) {
  const weights = { a: 0, q: 0, e: 0 };
  for (const r of reports) {
    const ageMin = (now - new Date(r.t)) / 60000;
    const w = ageMin < 30 ? 1 : ageMin < 90 ? 0.6 : ageMin < 240 ? 0.3 : 0;
    weights[r.s] += w;
  }
  const total = weights.a + weights.q + weights.e;
  if (total === 0) return { status: "unknown" };
  const top = Object.keys(weights).sort((x, y) => weights[y] - weights[x])[0];
  return { status: top, conflict: weights[top] / total <= 0.6 };
}

## Security and anti-abuse

Every write goes through Firestore Security Rules, which run on Google's servers, so users can't bypass them by editing the web page. Version 1 uses six layers of protection; together they stop casual spam and keep the database small.

| Layer | What it stops | How (Version 1) |
| --- | --- | --- |
| Login | Anonymous floods, no way to ban | Firebase Anonymous Auth gives each device a user id silently |
| App Check | Scripts calling the database directly | Firebase App Check with the free reCAPTCHA v3 provider |
| Rate limits | One user spamming reports | 60-second cooldown between reports, max 30 per day, enforced in rules |
| Field validation | Junk or oversized data | Rules allow only known fields and values (benzine/nafta, available/queue/empty) |
| Pending stations | Fake stations | New stations hidden until 3 different users confirm or you approve; duplicates within 50 m blocked in the app |
| Auto cleanup | Database growing forever | Reports carry expireAt (48 h) for Firestore TTL deletion; the live document keeps only the last 5 reports per fuel |

**How a report is written.** The app sends one transaction with three parts: a new reports document, an update to the user's users document (cooldown and daily counter), and an update to that station's entry in live/addis. The rules check that all three happen together, so nobody can update the map without passing the rate limit. The transaction reads live/addis first (one extra read per report) so the station's entry is rebuilt from the current server copy and reports other drivers sent in the last few minutes are never overwritten.

**Security rules (starting point)**

rules_version = '2';
service cloud.firestore {
  match /databases/{db}/documents {

    function signedIn() { return request.auth != null; }
    function uid() { return request.auth.uid; }
    function isAdmin() { return signedIn() && exists(/databases/$(db)/documents/admins/$(uid())); }
    function userPath() { return /databases/$(db)/documents/users/$(uid()); }
    function notBanned() { return !exists(userPath()) || get(userPath()).data.get('banned', false) == false; }
    // True only when this write also updated the user's rate-limit document
    function passedRateLimit() { return getAfter(userPath()).data.lastReportAt == request.time; }
    // UTC calendar day as an integer, e.g. 20261128. The app writes the same value (src/lib/reports.ts dayKey).
    function today() { return request.time.year() * 10000 + request.time.month() * 100 + request.time.day(); }
    // Rough Addis Ababa box (same as the Overpass query, with a small margin)
    function inAddis(lat, lng) {
      return lat is number && lng is number && lat > 8.7 && lat < 9.2 && lng > 38.5 && lng < 39.05;
    }

    match /reports/{id} {
      allow read, update, delete: if isAdmin();
      allow create: if signedIn() && notBanned() && passedRateLimit()
        && request.resource.data.keys().hasOnly(['stationId','fuel','status','uid','createdAt','expireAt'])
        && request.resource.data.stationId is string && request.resource.data.stationId.size() <= 64
        && request.resource.data.uid == uid()
        && request.resource.data.fuel in ['benzine', 'nafta']
        && request.resource.data.status in ['available', 'queue', 'empty']
        && request.resource.data.createdAt == request.time
        && request.resource.data.expireAt is timestamp;
    }

    match /users/{userId} {
      allow read: if signedIn() && uid() == userId;
      // Admins may create a doc only to ban someone who never reported.
      allow create: if isAdmin() || (signedIn() && uid() == userId
        && request.resource.data.keys().hasOnly(['banned','trust','lastReportAt','day','reportsToday'])
        && request.resource.data.banned == false
        && request.resource.data.trust == 1.0
        && request.resource.data.lastReportAt == request.time
        && request.resource.data.day == today()
        && request.resource.data.reportsToday == 1);
      allow update: if isAdmin() || (signedIn() && uid() == userId
        && request.resource.data.diff(resource.data).affectedKeys().hasOnly(['lastReportAt','day','reportsToday'])
        && request.resource.data.lastReportAt == request.time
        && request.time > resource.data.lastReportAt + duration.value(60, 's')
        && request.resource.data.day == today()
        && ((resource.data.get('day', 0) == today()
              && request.resource.data.reportsToday == resource.data.reportsToday + 1
              && request.resource.data.reportsToday <= 30)
          || (resource.data.get('day', 0) != today()
              && request.resource.data.reportsToday == 1)));
    }

    match /live/{city} {
      allow read: if true;
      allow update: if isAdmin() || (signedIn() && notBanned() && passedRateLimit()
        && request.resource.data.diff(resource.data).affectedKeys().size() == 1);
    }

    match /pendingStations/{id} {
      allow read: if true;
      allow create: if signedIn() && notBanned()
        && request.resource.data.keys().hasOnly(['name','brand','lat','lng','addedBy','confirmedBy','createdAt'])
        && request.resource.data.addedBy == uid()
        && request.resource.data.confirmedBy == [uid()]
        && request.resource.data.name is string
        && request.resource.data.name.size() > 0 && request.resource.data.name.size() <= 60
        && request.resource.data.brand is string && request.resource.data.brand.size() <= 40
        && inAddis(request.resource.data.lat, request.resource.data.lng)
        && request.resource.data.createdAt == request.time;
      // Users may only append their own id once to confirmedBy (it exists) or flaggedBy (it's wrong).
      // Admins may approve (approved: true) or edit anything.
      allow update: if isAdmin() || (signedIn() && notBanned() && (
        (!(uid() in resource.data.confirmedBy)
          && request.resource.data.diff(resource.data).affectedKeys().hasOnly(['confirmedBy'])
          && request.resource.data.confirmedBy == resource.data.confirmedBy.concat([uid()]))
        || (!(uid() in resource.data.get('flaggedBy', []))
          && request.resource.data.diff(resource.data).affectedKeys().hasOnly(['flaggedBy'])
          && request.resource.data.flaggedBy == resource.data.get('flaggedBy', []).concat([uid()]))));
      allow delete: if isAdmin();
    }

    match /admins/{id} {
      // Created by hand in the Firebase console. Users may check only whether they are an admin.
      allow read: if signedIn() && uid() == id;
      allow write: if false;
    }
  }
}

Test these rules in the Firebase Emulator before going live; rules are easy to get subtly wrong.

**Known limitation of Version 1.** Rules can check that a user updates only one station in live/addis, but not exactly what they write inside it. A determined attacker could still overwrite one station's recent reports. The reports collection keeps an audit trail so you can spot and ban them; Version 3 removes the risk by letting only a Cloud Function write the live document.

## Free tier and cost analysis

The app runs free on Firebase's Spark plan (no credit card) up to roughly 2,000–3,000 daily users. The first limits you'll hit are data transfer, not reads or storage. The limits below are approximate from memory; confirm them on [Firebase pricing](https://firebase.google.com/pricing) before launch.

**Usage assumptions:** each user opens the app 2 times a day; 20% of users send 2 reports a day; the live/addis document is about 60 KB; the app files are about 200 KB and cached after the first visit.

| Resource | Spark free limit (approx.) | 1,000 daily users | 5,000 daily users |
| --- | --- | --- | --- |
| Firestore reads | 50,000 / day | ~6,000 | ~30,000 |
| Firestore writes | 20,000 / day | ~1,200 | ~6,000 |
| Firestore storage | 1 GiB | under 10 MB | under 50 MB |
| Firestore data out | 10 GiB / month | ~3.6 GB | ~18 GB (over) |
| Hosting transfer | 360 MB / day | ~100 MB | ~500 MB (over) |
| Cloud Functions | Not available on Spark | Not needed in V1 | Needed for V3 features |

**When to upgrade.** Move to the Blaze (pay-as-you-go) plan when you pass about 2,000 daily users or need Cloud Functions (Telegram login, push alerts, server-written statuses). Blaze still includes the same free amounts each month, so a small app often pays little or nothing, but it requires a card. Set a budget alert in Google Cloud so you're never surprised.

**Ways to stretch the free plan:** compress the live document further (send only stations with reports in the last 4 hours), cache app files with a service worker, and refresh the live document only when the user taps refresh or every 2 minutes, not continuously.

## Localization and performance for Addis

The app should feel local and work on slow, expensive mobile data: Amharic first, local fuel names, and a first load under 300 KB.

**Language.** Ship Amharic and English from Version 2, with Amharic as the default when the phone's language is Amharic. Keep all text in one translation file so adding Afaan Oromo later is easy. Have a native speaker check every label.

| Key | English | Amharic (verify with a native speaker) |
| --- | --- | --- |
| fuel.benzine | Benzine (petrol) | ቤንዚን |
| fuel.nafta | Nafta (diesel) | ናፍጣ |
| status.available | Has fuel | ነዳጅ አለ |
| status.queue | Long queue | ረጅም ሰልፍ |
| status.empty | Empty | ነዳጅ የለም |
| action.report | Report status | ሁኔታ ሪፖርት አድርግ |

**Performance on mobile data**

- Keep the whole app under 300 KB on first load; no images except small SVG icons.

- Use Leaflet (about 40 KB) and load Firebase modules only as needed.

- Cache map tiles, app files and stations.json with a service worker so repeat visits load instantly.

- Make it a PWA so users can add it to their home screen like an app.

- Show cached data first with "last updated" time, then refresh in the background.

**Map tiles.** The public OpenStreetMap tile server is fine for testing but has a usage policy against heavy app traffic. Before launch, switch to a free-tier tile provider or check the policy at [OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/).

## Roadmap

roadmap · 3 versions, 2 gates

Each version starts only when the gate before it is met. Versions 1 and 2 stay on the free Spark plan; Version 3 needs Blaze for Cloud Functions.

## Risks and open questions

The biggest risk is not technical: without enough early reporters, the map stays gray and people stop opening it. Launch with a small group of active drivers before going public.

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Too few reports at launch ("empty map") | High | Recruit 20–50 taxi and ride-hail drivers first; launch one area (e.g. Bole) before the whole city |
| Fake or malicious reports | Medium | Rate limits, weighted voting, audit trail, bans; server-written statuses in V3 |
| Missing stations in OpenStreetMap | Medium | "Add missing station" flow; you add known stations yourself before launch |
| Hitting free-tier limits | Medium | Budget alert; upgrade to Blaze around 2,000 daily users |
| Station owners disputing their status | Low | Clear "reported by users" label and report age on every station |
| Using the app while driving | High (safety) | One-tap reporting; show a "report only when stopped" note |

**Open questions**

- ☐ Which neighborhood to launch in first?

- ☐ Is anonymous login enough for launch, or add Google sign-in from day one?

- ☐ Who checks the Amharic text?

- ☐ Should the app show official fuel prices, and from what source?

- ☐ App name and domain (e.g. a free .web.app address from Firebase Hosting to start).

## Setup and deployment guide

You can go from zero to a live app in about a day by following these steps in order. Everything here uses the free Spark plan.

1. **Create the Firebase project.** Go to the Firebase console, add a project (e.g. addis-fuel), and skip Google Analytics if you want to keep it simple.

2. **Create the Firestore database.** Start in production mode and pick the region closest to Ethiopia from the list. The region can't be changed later.

3. **Turn on Anonymous sign-in.** In Authentication → Sign-in method, enable Anonymous.

4. **Register a web app.** In Project settings, add a Web app and copy the config object into your code.

5. **Set up App Check.** Create a reCAPTCHA v3 site key, register it in App Check, and turn on enforcement for Firestore once the app works.

6. **Install the Firebase CLI on your computer.**

npm install -g firebase-tools
firebase login
firebase init   # choose Firestore, Hosting, Emulators

7. **Download the stations from OpenStreetMap.** Run `npm run stations` (scripts/fetch-stations.mjs), which sends this query to the Overpass API and writes public/stations.json. The box covers roughly the Addis Ababa city area.

[out:json][timeout:60];
(
  node["amenity"="fuel"](8.83,38.65,9.10,38.91);
  way["amenity"="fuel"](8.83,38.65,9.10,38.91);
);
out center tags;

8. **Create the starting documents.** In the Firestore console, create live/addis as an empty document and admins/{your uid} (sign in once with the app to get your uid).

9. **Add the TTL policy.** In Firestore → TTL, add a policy on the reports collection using the expireAt field.

10. **Add the security rules.** Paste the rules from the Security section into firestore.rules and test them with firebase emulators:start.

11. **Deploy.**

firebase deploy

Your app is now live at https://addis-fuel.web.app (or your project's name).

12. **Set a budget alert.** When you move to the Blaze plan, set a budget alert in Google Cloud Billing right away so costs never surprise you.

## Glossary

| Term | Meaning |
| --- | --- |
| App Check | Firebase feature that blocks requests not coming from your real app |
| Batched write | Several database changes saved together: all succeed or none do |
| Benzine | Local name for petrol (gasoline) |
| Blaze plan | Firebase's pay-as-you-go plan; includes the free amounts plus Cloud Functions |
| Cloud Functions | Code that runs on Google's servers; needed for Telegram login and alerts |
| Firestore | Firebase's cloud database, where reports and statuses are stored |
| Leaflet | Free JavaScript library for showing maps |
| Nafta | Local name for diesel |
| Overpass API | Free service for searching OpenStreetMap data |
| PWA | Progressive Web App: a website users can install on their phone like an app |
| Security Rules | Firestore rules that decide who can read and write what |
| Spark plan | Firebase's free plan, no credit card needed |
| TTL | "Time to live": Firestore deletes documents automatically after a set date |


## Database Schema & ERD (Supabase PostgreSQL + PostGIS)

The backend uses 9 SQLAlchemy 2.0 models managed by Alembic in `Backend/app/models/` with PostGIS (`GEOGRAPHY(Point, 4326)`) and Supabase `auth.users` integration.

```mermaid
erDiagram
    "auth.users" ||--|| profiles : "id (FK)"
    profiles ||--o{ fuel_stations : "added_by / verified_by"
    profiles ||--o{ fuel_reports : "user_id"
    profiles ||--o{ station_confirmations : "user_id"
    profiles ||--o{ sync_logs : "triggered_by"
    profiles ||--o{ duplicate_candidates : "reviewed_by"
    fuel_stations ||--o{ station_fuels : "station_id"
    fuel_types ||--o{ station_fuels : "fuel_type_id"
    station_fuels ||--o{ fuel_reports : "station_fuel_id"
    fuel_stations ||--o{ station_confirmations : "station_id"
    fuel_stations ||--o{ station_osm_links : "station_id"
    fuel_stations ||--o{ duplicate_candidates : "existing_station_id / candidate_station_id"

    profiles {
        uuid id PK
        varchar display_name
        user_role_enum role
        float trust_score
        boolean is_banned
    }
    fuel_stations {
        uuid id PK
        varchar name
        varchar brand
        geography location
        station_source_enum source
        verification_status_enum verification_status
        boolean is_active
    }
    fuel_types {
        smallint id PK
        varchar name
        varchar code UK
        boolean is_active
    }
    station_fuels {
        uuid id PK
        uuid station_id FK
        smallint fuel_type_id FK
        fuel_availability_status_enum current_status
        queue_status_enum queue_status
        int queue_length
        int waiting_minutes
        float confidence_score
        boolean has_conflicting_reports
    }
    fuel_reports {
        uuid id PK
        uuid station_fuel_id FK
        uuid user_id FK
        report_availability_enum availability
        report_queue_status_enum queue_status
        int queue_length
        int waiting_minutes
        boolean is_valid
        timestamptz created_at
    }
    station_confirmations {
        uuid id PK
        uuid station_id FK
        uuid user_id FK
        confirmation_decision_enum decision
        float distance_meters
        float gps_accuracy_meters
    }
    station_osm_links {
        uuid id PK
        uuid station_id FK
        bigint osm_id
        osm_element_type_enum osm_type
        int osm_version
        jsonb osm_tags
    }
    sync_logs {
        uuid id PK
        sync_trigger_type_enum trigger_type
        sync_status_enum status
        int total_fetched
        int total_inserted
        int total_updated
        int total_skipped
        int duplicates_found
    }
    duplicate_candidates {
        uuid id PK
        uuid existing_station_id FK
        uuid candidate_station_id FK
        bigint osm_id
        osm_element_type_enum osm_type
        geography candidate_location
        float distance_meters
        duplicate_status_enum status
    }
```
