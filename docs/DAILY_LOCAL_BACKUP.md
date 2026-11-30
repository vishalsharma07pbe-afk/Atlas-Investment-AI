# Daily local backup

The existing backup/verification tools remain authoritative. The opt-in runner
checks the IST date, refuses non-private destinations, serializes its own
invocations, and uses the existing quiesced backup script only when there is
no verified local backup for today. It never removes old backups or performs
a restore. A failed/corrupt backup does not count as completion.

Run from the ATLAS checkout, with the normal local Compose stack running:

```sh
mkdir -p backups
chmod 700 backups
python3 scripts/daily-local-backup.py --enable-local-backup
```

To automate, configure your own launchd job or equivalent scheduler to run
the command daily at an off-market maintenance time, using the absolute
checkout path and a PATH that includes Docker and Python. The runner may
briefly stop intelligence; schedule outside research/market hours.
No launchd job is installed automatically. Manual backup commands must not
run concurrently with this scheduler. A sleeping Mac or stopped Docker
can prevent a backup; inspect exit status and local logs. Retention and
encryption are owner-managed. A verified archive is not an isolated restore
test, nor a copy in a separate failure domain. The separate host TradingView
queue, if enabled, is not included in the Compose volume backup.
