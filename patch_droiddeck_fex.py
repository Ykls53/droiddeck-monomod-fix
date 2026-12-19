#!/usr/bin/env python3
"""Patch DroidDeck's /usr/local/bin/droiddeck-fex so that the selected Steam
appids launch with LD_PRELOAD=<libsts2hide.so>.

Run this INSIDE the DroidDeck guest (e.g. `droiddeckctl guest -- python3
/root/sts2hide/patch_droiddeck_fex.py --appid 2868840`).

Idempotent: a second run prints ALREADY_PATCHED and changes nothing.
The original droiddeck-fex is backed up once (never overwritten).

NOTE (not persistent): on a DroidDeck App cold start, SessionFiles.stage()
re-stages /usr/local/bin/* from /usr/local/.droiddeck-staged and reverts this
patch. For a fix that survives an App restart use set_game_preload.py instead.
"""
import argparse
import os
import shutil
import sys

ANCHOR = '        env = game_env["apply_config"](env, config, str(app), fixes)\n'
MARK = 'libsts2hide.so'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--appid",
        action="append",
        default=[],
        help="Steam appid to patch; repeat or comma-separate. Default: 2868840 (Slay the Spire 2).",
    )
    ap.add_argument("--lib", default="/root/sts2hide/libsts2hide.so",
                    help="Guest path of the LD_PRELOAD shim (default: %(default)s)")
    ap.add_argument("--file", default="/usr/local/bin/droiddeck-fex",
                    help="Target launcher script (default: %(default)s)")
    ap.add_argument("--backup", default="/root/sts2hide-backup/droiddeck-fex.bak",
                    help="Backup path for the pristine script (default: %(default)s)")
    args = ap.parse_args()

    appids = []
    for item in (args.appid or ["2868840"]):
        for part in item.split(","):
            part = part.strip()
            if part and part not in appids:
                appids.append(part)
    if not appids:
        appids = ["2868840"]

    with open(args.file, "r", encoding="utf-8") as f:
        s = f.read()

    if MARK in s:
        print("ALREADY_PATCHED")
        return 0

    if ANCHOR not in s:
        print("ANCHOR_MISSING: inspect %s around game_environment()" % args.file, file=sys.stderr)
        return 1

    if not os.path.exists(args.backup):
        os.makedirs(os.path.dirname(args.backup), exist_ok=True)
        shutil.copy2(args.file, args.backup)
        print("BACKUP_CREATED " + args.backup)
    else:
        print("BACKUP_EXISTS " + args.backup)

    tuple_src = ", ".join('"%s"' % a for a in appids)
    ins = ANCHOR + (
        '        if str(app) in (%s,):\n'
        '            _hide = "%s"\n'
        '            _prev = [x for x in (env.get("LD_PRELOAD") or "").split(":") if x]\n'
        '            if _hide not in _prev:\n'
        '                _prev.append(_hide)\n'
        '                env["LD_PRELOAD"] = ":".join(_prev)\n'
    ) % (tuple_src, args.lib)

    s = s.replace(ANCHOR, ins, 1)
    tmp = args.file + ".patchtmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(s)
    shutil.copymode(args.file, tmp)
    os.replace(tmp, args.file)
    print("PATCHED appids=" + ",".join(appids))
    return 0


if __name__ == "__main__":
    sys.exit(main())