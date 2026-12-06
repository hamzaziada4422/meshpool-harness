Tools behind docs/dev/office-audit-dec-2026.md: count how many times a job starts LibreOffice.

- `shim/soffice` logs each launch and runs the real LibreOffice (`MH_REAL_SOFFICE`, default the Ubuntu path).
- `mon.sh` samples `soffice.bin` processes every 0.1 s (distinct PIDs, peak at once, ancestry in `procs.new`).
- `measure.sh NAME RESIDENT -- command` runs one command with both and prints the counts; `count.py RUN_DIR` groups
  launches by the Python process that caused them.
- `scenarios.sh [RESIDENT...]` runs the audit's deck and workbook jobs; `mcp_client.py` drives the office MCP server
  over stdio as an outside harness does.

Linux only. Results land in `./office-launch-runs/<name>/` (status.json has the runtime's counters for the job).
