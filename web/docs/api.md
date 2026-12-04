# Khazzan device API (ESP32 firmware contract)

The device uploads sensor readings in batches over HTTPS (or HTTP on the local network during development).
Everything else (users, dashboards, chat) uses the user API documented at `http://<server>:8000/docs`.

## Endpoint

```
POST /api/v1/devices/readings
Content-Type: application/json
X-Device-Token: <device token>
```

The device token is shown **once** when the device is registered (web app → Setup → Add device, or
`POST /api/v1/tank-groups/{id}/devices`). The server keeps only its SHA-256 hash. "New token" in Setup issues a
new one and the old one stops working.

## Request body

```json
{
  "device_uid": "KHZ-0001",
  "readings": [
    {"ts": "2026-11-11T14:05:00Z", "distance_mm": 712.0, "rssi": -63, "battery_mv": 3987},
    {"ts": "2026-11-11T14:10:00Z", "distance_mm": 715.5, "rssi": -64, "battery_mv": 3986}
  ]
}
```

| Field | Type | Rules |
|---|---|---|
| `device_uid` | string, 1–64 chars | The ID the device was registered with. |
| `readings` | array, **0–500 items** | More than 500 → the whole request is rejected (HTTP 422). Send oldest first. |
| `ts` | ISO 8601 string | When the reading was **taken** (not sent). Use UTC (`Z`); a time without offset is read as UTC. Get the time from NTP. More than 10 minutes in the future → that reading is rejected. |
| `distance_mm` | number | JSN-SR04T distance from the sensor face to the water surface. Must be 0–5000 mm, otherwise that reading is rejected. Send `null` (or skip the reading) when there is no echo. |
| `rssi` | integer or null | Wi-Fi signal (dBm) at the time of the reading. |
| `battery_mv` | integer or null | Battery voltage in millivolts. |

The server converts each reading with the tank-group setup:
`level_mm = sensor_gap_mm + height_mm − distance_mm` (clipped to 0…height_mm) and
`volume_l = level_mm × total_capacity_l / height_mm`.

## Responses

`200 OK` (the device is authenticated):

```json
{"accepted": 498, "duplicates": 2, "rejected": 0, "errors": []}
```

- `accepted`: new readings stored.
- `duplicates`: readings already stored for this device and timestamp (the primary key is
  `(device_id, ts)`), so **re-sending a batch is always safe**.
- `rejected` + `errors` (`[{"index": 3, "reason": "distance_mm outside 0-5000"}]`, first 20): readings that
  failed validation. They will never be accepted, so the device should drop them, not retry.

| Status | Meaning | What the firmware should do |
|---|---|---|
| 200 | Batch processed | Delete the sent readings from the local buffer (accepted, duplicate and rejected alike). |
| 401 | Unknown `device_uid`, missing or wrong `X-Device-Token` | Keep the buffer, stop uploading, show an error LED; the token must be re-entered. |
| 422 | Malformed JSON or more than 500 readings | Fix the batch (split it); do not resend unchanged. |
| 5xx / timeout / no network | Server or link problem | Keep the buffer and retry later with back-off (e.g. 30 s, 1 min, 2 min … max 15 min). |

## Recommended firmware behaviour

- Measure every **5 minutes** (the ML features assume 5-minute data; faster is fine, the server bins to 5 min).
- Take 5–7 pings per measurement and send the **median**, so one bad echo does not reach the server.
- Keep readings in a ring buffer (flash / RTC memory) while offline (**store-and-forward**) and upload them in
  batches of up to 500 when the link returns; the server records `received_at` so upload delay can be studied.
- Upload once per measurement when online; it is fine to batch (e.g. every 15 min) to save power.
- The server marks a device **offline after 60 minutes** without an upload and raises `low_battery` below
  3400 mV.

## Example: curl

```bash
curl -X POST http://localhost:8000/api/v1/devices/readings \
  -H "Content-Type: application/json" \
  -H "X-Device-Token: PASTE_TOKEN_HERE" \
  -d '{"device_uid":"KHZ-0001","readings":[{"ts":"2026-11-11T14:05:00Z","distance_mm":712,"rssi":-63,"battery_mv":3987}]}'
```

## Example: ESP32 (Arduino, HTTPClient + ArduinoJson)

```cpp
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

const char* SERVER = "http://192.168.1.10:8000/api/v1/devices/readings";
const char* DEVICE_UID = "KHZ-0001";
const char* DEVICE_TOKEN = "PASTE_TOKEN_HERE";   // keep out of git (e.g. secrets.h)

struct Reading { time_t ts; float distanceMm; int rssi; int batteryMv; };

// returns true if the server processed the batch (status 200): the readings can be removed
bool uploadBatch(const Reading* r, size_t n) {
  JsonDocument doc;
  doc["device_uid"] = DEVICE_UID;
  JsonArray arr = doc["readings"].to<JsonArray>();
  char iso[25];
  for (size_t i = 0; i < n; i++) {
    strftime(iso, sizeof(iso), "%Y-%m-%dT%H:%M:%SZ", gmtime(&r[i].ts));
    JsonObject o = arr.add<JsonObject>();
    o["ts"] = iso;
    o["distance_mm"] = r[i].distanceMm;
    o["rssi"] = r[i].rssi;
    o["battery_mv"] = r[i].batteryMv;
  }
  String body;
  serializeJson(doc, body);

  HTTPClient http;
  http.begin(SERVER);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Token", DEVICE_TOKEN);
  http.setTimeout(15000);
  int code = http.POST(body);
  http.end();
  return code == 200;     // 401/422: see the table above; other codes: retry later
}
```

Call `configTime(0, 0, "pool.ntp.org")` after connecting to Wi-Fi so `time()` is real UTC before the first
reading is stored.
