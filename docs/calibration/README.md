# Sanitized historical flat-wall evidence

FLAT_WALL_210_SANITIZED.csv contains all210 controlled measurements: calibration30/50/71/100cm and independent validation40/60/90cm,30 rows each. Only source directory identifiers and acquisition timestamps were removed; echo durations, measured distances, statuses and errors were not altered or filtered. PER_TEST_METRICS.csv preserves original metrics. CALIBRATION_METADATA.json records the frozen coefficient and limits.

The coefficient +2.274955cm was frozen before independent validation and applied offline there; firmware now applies it once to valid measurements. No refitting was performed during packaging. Independent corrected MAE0.332672cm. Six decimal places are serialization precision, not physical resolution. Flat-wall results do not establish accuracy on water, beyond tested positions30..100cm, under temperature variation or after changed mounting.

Calibration data is not household water-consumption training data. Failed/earlier alignment experiments are retained privately; this is the seven controlled-test dataset, not a claim that all historical experiments passed.
