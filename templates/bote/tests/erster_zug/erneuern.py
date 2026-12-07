#!/usr/bin/env python3
"""Renew tools.json, the fixture of tests/test_erster_zug.py: the tools each MCP server of the Bote serves,
from Hermes' own schema cache on the box. Run it on the Werkstatt:

  laib look bote --container systemd-bote-hermes -- cat /opt/data/cache/mcp_schema_cache.json \\
    | jq -r .output | templates/bote/tests/erster_zug/erneuern.py > templates/bote/tests/erster_zug/tools.json

The household's own words never reach the repo: an enum of HA's to-do lists (their names) becomes
placeholders of the same count, and a tool whose schema still carries one fails here instead."""
import json, sys

SERVERS = ("laib", "frage", "haushalt", "ha", "automat")
# enums whose values are the household's, not the software's: (server, property)
FAMILY_ENUMS = {("ha", "todo_list")}


def scrub(server, schema):
    for prop, spec in (schema.get("properties") or {}).items():
        if (server, prop) in FAMILY_ENUMS and isinstance(spec, dict) and "enum" in spec:
            spec["enum"] = ["liste-%d" % (i + 1) for i in range(len(spec["enum"]))]
    return schema


def main():
    cache = json.load(sys.stdin)
    out = {}
    for s in SERVERS:
        out[s] = [{"name": t["name"], "description": t.get("description") or "", "inputSchema": scrub(s, t.get("inputSchema") or {})}
                  for t in (cache.get(s) or {}).get("tools", [])]
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1, sort_keys=True)
    print()


if __name__ == "__main__":
    main()
