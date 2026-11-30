#!/usr/bin/env python3
"""Compare the checkout, Compose configuration and running local research stack.

Only aggregate public research observations and build/configuration metadata
are emitted. Source permission declarations do not establish entitlement.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from local_research_acceptance import advanced_engine_acceptance, multi_strategy_acceptance

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = re.compile(r'^(?:ATLAS_[A-Z0-9_]+_(?:ENABLED|ALLOWED|CONFIRMED|RPM|RPD)|ATLAS_AI_(?:PROVIDER_ORDER|INCLUDED_ONLY)|MARKET_DATA_(?:USAGE_RIGHTS|ENTITLEMENT)_CONFIRMED)$')


def run(args):
    completed = subprocess.run(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    if completed.returncode:
        raise RuntimeError("COMMAND_FAILED")
    return completed.stdout.decode().strip()


def public_settings(values):
    return {k: str(v) for k, v in values.items() if SETTINGS.fullmatch(k)}


def fingerprint(fields):
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def report(compose_file):
    compose = ["docker", "compose", "-f", str(compose_file)]
    configured = json.loads(run([*compose, "config", "--format", "json"]))["services"]
    services = {}
    for service in ("postgres", "redis", "backend", "intelligence", "frontend"):
        cid = run([*compose, "ps", "-q", service])
        if not cid:
            services[service] = {"state": "MISSING"}
            continue
        state, image, health = run(["docker", "inspect", "--format",
            '{{.State.Status}} {{.Image}} {{if .State.Health}}{{.State.Health.Status}}{{else}}unspecified{{end}}', cid]).split()
        services[service] = {"state": state, "image": image, "health": health}

    code = """
import hashlib, json, os, pathlib, urllib.request
with urllib.request.urlopen('http://127.0.0.1:8000/api/v1/intelligence/research/overview',timeout=45) as response:
    overview = json.load(response)
path = pathlib.Path('/app/app')
hashes = {str(f.relative_to(path)):hashlib.sha256(f.read_bytes()).hexdigest() for f in path.rglob('*.py')}
print(json.dumps([overview, hashes, {k:v for k,v in os.environ.items() if FILTER.fullmatch(k)}]))
"""
    code = "import re\nFILTER = re.compile(" + repr(SETTINGS.pattern) + ")\n" + code
    overview, live_hashes, settings = json.loads(run([*compose, "exec", "-T", "intelligence", "python", "-c", code]))
    source = ROOT / "intelligence/app"
    local_hashes = {str(f.relative_to(source)): hashlib.sha256(f.read_bytes()).hexdigest() for f in source.rglob("*.py")}
    differences = sorted(k for k in live_hashes.keys() | local_hashes.keys() if live_hashes.get(k) != local_hashes.get(k))
    desired = public_settings(configured["intelligence"]["environment"])
    policy_drift = sorted(k for k in desired.keys() | settings.keys() if desired.get(k) != settings.get(k))
    migrations = run([*compose, "exec", "-T", "postgres", "sh", "-c",
        """psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c 'SELECT version,type FROM flyway_schema_history WHERE success AND version IS NOT NULL ORDER BY installed_rank'"""]).splitlines()
    baselines = [row.split("|")[0] for row in migrations if row.endswith("|BASELINE")]
    installed_sql = {row.split("|")[0] for row in migrations if row.endswith("|SQL")}
    migration_root = ROOT / "backend/trading-core/src/main/resources/db/migration"
    wanted = {p.name[1:].split("__")[0].replace("_", ".") for p in migration_root.glob("V*__*.sql")}
    research = advanced_engine_acceptance(overview, {})
    # This endpoint has no owner portfolio. Never convert absent owner evidence into a failure or a pass.
    research.pop("owner_stress_status")
    research.pop("status")
    research["blockers"] = [b for b in research["blockers"] if b != "OWNER_STRESS_SCENARIO_REQUIRED"]
    return {"revision":run(["git", "rev-parse", "HEAD"]), "working_tree_modified":bool(run(["git","status","--porcelain"])),
        "services":services, "intelligence_mismatched_files":differences,
        "research_config_sha256":fingerprint(settings), "research_config_mismatches":policy_drift,
        "migrations":{"installed":len(installed_sql), "baseline":baselines, "missing":sorted(wanted-installed_sql),
                      "unexpected":sorted(installed_sql-wanted)},
        "research_date":overview.get("research_date"), "sections":{s["section"]:s.get("status") for s in overview.get("sections",[])},
        "scan_status":overview.get("investment_analyst",{}).get("scan_status"), "public_acceptance":research,
        "multi_strategy":multi_strategy_acceptance(overview), "private_owner_acceptance":"UNVERIFIED"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose-file", default="docker-compose.yml")
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.compose_file), indent=2))
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired):
        raise SystemExit("Runtime audit unavailable. Check Compose, service health, database and research endpoint.")
