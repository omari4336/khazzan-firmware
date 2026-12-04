# Independent field-device provisioning

## Current reachability

The verified active test API binds **127.0.0.1:8000**, frontend **127.0.0.1:5175**, PostgreSQL **127.0.0.1:55432**. This is a bounded synthetic Phase3 session, not the production backend. ESP32 cannot reach laptop loopback. Two active Wi-Fi interfaces were observed (192.168.8.3 and192.168.8.18); neither has been selected/verified from the ESP32. No public HTTPS endpoint exists in the inspected evidence. Firewall was not changed. Do not point real devices at the synthetic test database.

Approve a persistent real-data API session and select the actual interface through router/operator verification. Prefer a valid HTTPS hostname/certificate and limited approved LAN access. Keep PostgreSQL loopback. No tunnel/public exposure/firewall change is performed here. The optional firmware `allow_http_lan=true` transmits credentials unencrypted to a literal private IPv4 address; it is **off** and requires an explicitly trusted/approved LAN test.

## Accounts and ownership

1. Each intended owner registers their actual account. Administrator verifies the owner; no hardcoded user IDs/emails.
2. Admin creates the owner's household and measured TankGroup through `/api/v1/admin/users/{owner_id}/households` and `/api/v1/admin/households/{household_id}/tank-groups`.
3. **Khaled**: review `deployment/khaled.geometry.json`. Values are operator-reported, capacity computed from πr²h. Confirm usable height, gap, cross-section, connected tank count and blind zone before relying on water percentage. The software geometry test is not a sensor-range test. Expected corrected distances160/660/1160/1660/2160 mm yield100/75/50/25/0% and1798.404714/1348.803536/899.202357/449.601179/0 L. None proves the sensor can measure160 mm.
4. **Malik**: Admin can reserve UID `KHAZZAN-MALIK-V1` with `POST /api/v1/admin/inventory` body `{"device_uid":"KHAZZAN-MALIK-V1","owner_user_id":ACTUAL_OWNER_ID}`. No TankGroup is fabricated. Inventory reports `PENDING_CONFIGURATION`; activation fails closed until geometry is bound. Do not send a null/zero fake tank geometry.
5. Khaled provisioning body: `{"device_uid":"KHAZZAN-KHALED-V1","tank_group_id":ACTUAL_KHALED_GROUP_ID}`. These proposed UIDs are distinct; check actual inventory collisions before issuing them.
6. Provisioning generates **independent random device tokens and activation codes**; only hashes persist server-side. They appear once in a no-store response. Preserve privately; not Git/chat/screenshots. No real device credentials were created by this release sprint.
7. For Malik later: measure height,length,width,gap and count; calculate rectangular volume in liters as h×l×w/1,000,000 (mm). Admin creates the correct owner's group and uses `PATCH /api/v1/admin/inventory/{uid}/geometry` with its ID. The server checks owner and refuses rebinding/claimed devices. No firmware rebuild or GitHub update is needed.
8. Activation codes expire after7 days. An Admin may explicitly reissue an unused device's code at `POST /api/v1/admin/inventory/{uid}/activation-code`; old code becomes invalid, device token is unchanged. Activated devices cannot be reissued.
9. Owner signs in and activates at `/activate` using UID/code; backend atomically locks inventory and enforces intended ownership and one-time claim. Client role visibility is not authorization.

## SD setup — one card per device

Copy that device's sanitized `deployment/*.khazzan_network.example.json` to SD root as **khazzan_network.json**. Fill privately: real2.4GHz ssid/password, verified reachable API origin (no `/api/v1`), exact UID and that device's token. Keep300000 ms, `allow_http_lan=false`. For HTTPS also provide the verified CA PEM at `/khazzan_ca.pem`. RTC supplies UTC from the already-set Amman calendar; never adjust RTC automatically.

Missing/invalid network configuration never blocks RTC/SD acquisition. First sample is immediate, then300 seconds. New CSV files without a validated network identity are permanently marked `UNBOUND_LOCAL_ONLY`; later configuration does **not** silently upload those files. Use [explicit historical import](HISTORICAL_IMPORT.md) after reviewing device/source ownership.

Do not replace tokens between cards, rewrite `.route`/`.cur`, erase SD or flash hardware during software release preparation. Before a supervised future upload: safe USB/power confirmation, explicit `khazzan_data_collection` environment, correct COM port and unchanged wiring. Neither device has been newly flashed in this sprint.

## First real end-to-end acceptance

Require one genuine water-surface row with valid echo+RTC, CSV_WRITE_OK and row readback, followed by verified HTTPS API acknowledgement accepted1 or identical replay duplicate1. Confirm matching UID/time/distance persisted and rendered under the right owner, and no cross-owner access. Separately validate water accuracy, full/empty geometry and mounting. Unknown battery/RSSI/RTC/SD telemetry in the API remains unknown; last_seen only proves API contact.
