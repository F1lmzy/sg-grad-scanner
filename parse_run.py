"""Summarise an engine result JSON: mid_dumps, probes, final status.

Usage: python3 parse_run.py <result.json> [max_fields]
"""
import json
import sys


def main():
    path = sys.argv[1]
    cap = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    s = open(path).read()
    dec = json.JSONDecoder()
    i = 0
    n = 0
    while True:
        j = s.find("{", i)
        if j < 0:
            break
        try:
            v, e = dec.raw_decode(s, j)
        except Exception:
            i = j + 1
            continue
        ev = v.get("event")
        if ev == "mid_dump":
            n += 1
            print(f"--- dump #{n}: {len(v.get('fields', []))} fields")
            for f in v.get("fields", [])[:cap]:
                print(
                    "    ",
                    repr(f.get("label"))[:46],
                    "|",
                    f["tag"],
                    f["type"],
                    "| req",
                    f.get("req"),
                    "| val",
                    repr(f.get("val"))[:22],
                    "| near",
                    f.get("near"),
                    "| checked",
                    f.get("checked"),
                    "| opts",
                    (f.get("options") or [])[:4],
                )
        elif ev in ("probe", "probe_error"):
            print("PROBE", v.get("target"), "::", (v.get("error") or "")[:80]
                  or ("panel=" + str(v.get("panel_options"))[:180]))
            for x in (v.get("elements") or [])[:10]:
                print("      el:", x["t"], x.get("aid"), repr(x.get("txt"))[:24])
        elif v.get("pick_option") is not None:
            print("PICK:", v.get("pick_option"), "picked", v.get("picked"),
                  "verified", v.get("verified"), "strategy", v.get("strategy"),
                  "state", repr(v.get("selection_state"))[:60])
        elif ev == "controls":
            print(f"--- controls ({len(v.get('controls', []))}):")
            for c in v.get("controls", []):
                if c.get("text"):
                    near = c.get("near") or {}
                    print("    ", repr(c["text"])[:34], "| aid", c.get("aid"), "| href", c.get("href"),
                          "| disabled", c.get("disabled"), "| near", near.get("sel"))
        elif v.get("status"):
            print("FINAL:", v.get("status"), "| errors:", v.get("errors"))
            if v.get("error"):
                print("   error:", str(v["error"])[:300])
        i = e
    print(f"(parsed {n} mid_dump events)")


if __name__ == "__main__":
    main()
