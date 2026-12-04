# Documentation index

## Current operator guides

- [Local development](LOCAL_DEVELOPMENT.md): dependencies, isolated database safety, builds.
- [Device deployment](DEVICE_DEPLOYMENT.md): provisioning, ownership, geometry.
- [Deployment readiness](DEPLOYMENT_READINESS.md): frontend and HTTPS backend gates.
- [Supervised flashing](SUPERVISED_FLASHING.md): independent device handoff.
- [Wiring](WIRING_V1.md), [CSV V2](CSV_SCHEMA_V2.md), [measurement contract](MEASUREMENT_CONTRACT_V1.md).
- [Firmware audit](FIRMWARE_PREDEPLOY_AUDIT.md).
- [UI cycle review](UI_CYCLE_REVIEW_2026-12-04.md).

## Historical evidence and provenance

- `calibration/`: preserved 210 flat-wall measurements, not water-consumption data.
- [Source provenance](SOURCE_PROVENANCE.md), [historical import](HISTORICAL_IMPORT.md).
- `../verification/`: sanitized verification outcomes; test scope and commit matter.

Firmware remains at repository root; the application is under `software/`, blank deployment templates under `deployment/`. No historical firmware, evidence or team source was moved or deleted for this cleanup. Private runtime sessions, screenshots containing account information, databases, dependencies and secrets stay outside the repository.
