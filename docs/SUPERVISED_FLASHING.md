# Malik / Khaled supervised handoff — commands only, not executed

Both boards use the **same exact release firmware source**, environment `khazzan_data_collection`. Independent proposed identities: `KHAZZAN-MALIK-V1` and `KHAZZAN-KHALED-V1`; Admin must check uniqueness/provision them in the actual real-data backend. No real tokens are included. Do not use synthetic validation credentials.

## Per-card setup

1. Power off safely. Make a complete external backup of each SD card, including CSV/.route/.cur, and record SHA256. Never format/delete/rewrite backlog to repair delivery.
2. Malik: copy `deployment/malik.khazzan_network.example.json` to SD root as `khazzan_network.json`; Khaled: use `deployment/khaled.khazzan_network.example.json`. Keep the two private filled files separate and off Git/chat. Fields: ssid, wifi_password, backend_base_url, device_uid, device_token, sample_interval_ms300000, allow_http_lanfalse.
3. Fill actual2.4GHz Wi-Fi and actual publicly reachable HTTPS **origin only**, without `/api/v1`. Put its verified trusted CA PEM at `/khazzan_ca.pem`; hostname must match certificate. Do not invent a certificate or disable TLS. Blank network fields mean offline collection, not successful delivery. First boot CSV without valid network identity remains unbound local-only.
4. Malik stays PENDING_CONFIGURATION until height/length/width/gap/count measured and Admin binds the same owner's valid geometry; no computed percentage/volume before then. Khaled geometry is provisional, especially160mm full blind-zone concern. Do not activate physical devices using fake geometry.

## Supervised upload, one board at a time

An operator must identify the physical board, confirm **USB-only with external power disconnected**, safe wiring and correct COM port each time. Do not assume Khaled uses Malik's COM6. Never run erase-flash. Confirm RTC/SD backup and current source revision before proceeding. The firmware samples/triggers immediately at startup; arrange safe sensor placement first.

From a checkout containing the release commit, ordinary PowerShell:

```powershell
# Identify attached CH340 port; read-only enumeration, no firmware upload:
python -m platformio device list

# MALIK ONLY — COM6 must first be physically confirmed:
python -m platformio run -e khazzan_data_collection --target upload --upload-port COM6
python -m platformio device monitor --port COM6 --baud 115200
```

For KHALED, connect only Khaled's board, enumerate again, then set the operator-verified port (no guessed default):

```powershell
$KhaledPort = Read-Host 'Verified Khaled CH340 COM port, e.g. COMx'
if ($KhaledPort -notmatch '^COM[1-9][0-9]*$') { throw 'Invalid COM port' }
python -m platformio run -e khazzan_data_collection --target upload --upload-port $KhaledPort
python -m platformio device monitor --port $KhaledPort --baud 115200
```

PlatformIO upload normally checks/builds the target before flashing; it does not erase all flash/NVS by default. These commands are **future supervised instructions**, not approval to skip port/power/backup checks. Use an existing verified official PlatformIO installation, not an unverified/quarantined executable. Close each monitor with Ctrl+C before switching boards. Never change RTC time to repair TLS without explicit time-setting approval.

## Actual first-reading acceptance

Capture boot ID/reset reason, RTC_INIT_OK/OSF0/current Amman timestamp, SD_INIT_OK, READ sample1 raw+corrected echo/status and CSV_WRITE_OK/ROW_READBACK=PASS. Expect FIRST_READING_IMMEDIATE then300000ms. For network success additionally require NETWORK_CONFIG_OK, WIFI_STATE=CONNECTED, DELIVERY_ACK http200/accepted1 (or identical duplicate1)/rejected0, and matching UID/UTC timestamp/distance in owner dashboard. These are expected markers, not captured field results. If failure occurs preserve serial output and SD files; never replace timeout with a distance or clamp invalid geometry. No current sprint device flashing has occurred.
