"""Command line: python -m khazzan_sim <command> ...

  generate   random virtual households -> dataset folder
  scenario   one hand-written household (JSON) -> e.g. replay a controlled leak test
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from .config import LINK_PROFILES, SensorConfig, household_from_dict
from .generate import FORMATS, generate_dataset, write_household


def main(argv=None):
    p = argparse.ArgumentParser(prog="khazzan_sim", description="Khazzan water-tank simulator")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="generate a random virtual dataset")
    g.add_argument("--out", default="data/sim")
    g.add_argument("--households", type=int, default=20)
    g.add_argument("--days", type=int, default=60)
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--start", default="2026-11-01")
    g.add_argument("--interval", type=int, default=5, help="sensor sample interval (minutes)")
    g.add_argument("--links", default="wifi,lte", help="comma list of: " + ",".join(LINK_PROFILES))
    g.add_argument("--id-prefix", default="hh", help="household ID prefix, e.g. tr / te (default hh)")
    g.add_argument("--format", choices=FORMATS, default="csv", help="output file format (default csv)")

    s = sub.add_parser("scenario", help="simulate one household from a JSON file")
    s.add_argument("config")
    s.add_argument("--out", default="data/scenarios")
    s.add_argument("--format", choices=FORMATS, default="csv", help="output file format (default csv)")

    a = p.parse_args(argv)
    if a.cmd == "generate":
        idx = generate_dataset(a.out, a.households, a.days, a.seed, a.start, a.interval,
                               tuple(x.strip() for x in a.links.split(",")), a.id_prefix, a.format)
        print(f"\nWrote {len(idx)} households to {a.out}")
        print(idx[["household_id", "people", "capacity_l", "use_l_per_person_day",
                   "n_leaks", "pct_time_empty"]].to_string(index=False))
    else:
        cfg = json.loads(Path(a.config).read_text())
        hh = household_from_dict(cfg["household"])
        sensor = SensorConfig(**cfg.get("sensor", {}))
        links = [LINK_PROFILES[n] for n in cfg.get("links", ["wifi"])]
        row = write_household(Path(a.out), hh, datetime.fromisoformat(cfg.get("start", "2026-11-01")),
                              cfg.get("days", 14), cfg.get("seed", 1), sensor, links, a.format)
        print(json.dumps(row, indent=2))


if __name__ == "__main__":
    main()
