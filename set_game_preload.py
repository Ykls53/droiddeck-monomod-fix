#!/usr/bin/env python3
"""Persist a per-game LD_PRELOAD for a DroidDeck Steam game (survives App cold start).

DroidDeck's launcher (the Android App) keeps per-game environment variables in its
own private settings file:

    <filesDir>/game-environment.json     (on device: /data/user/0/com.droiddeck.launcher/files/game-environment.json)

On every session start the App's GameEnvironmentStore.publish() reads that file,
merges the defaults and writes the result into the guest as
``~/.config/droiddeck/game-environment.json``. When a game is launched,
``/usr/local/bin/droiddeck-fex`` (python) runs its ``game_environment()`` ->
``droiddeck-game-env``'s ``apply_config()``, which injects
``games[<SteamAppId>][<KEY>] = <value>`` into the game process environment.

Writing this file from inside the guest therefore gives a *persistent* per-game
injection: the App republishes it after a full App restart, after a session
restart, and the staged /usr/local/bin scripts that DroidDeck re-stages on cold
start are not touched at all.

Caveat: apply_config replaces a key wholesale, so the LD_PRELOAD value must also
carry the session's own preload entries (libddsession.so / libfakeinput.so /
libddnatv-hook.so). By default they are copied from this process's LD_PRELOAD,
so run this script from inside the running session (``droiddeckctl guest -- ...``).

Usage (inside the DroidDeck guest, as root):
    python3 set_game_preload.py --appid 2868840
    python3 set_game_preload.py --appid 2868840 --lib /root/sts2hide/libsts2hide.so
    python3 set_game_preload.py --appid 2868840 --show
    python3 set_game_preload.py --appid 2868840 --remove

After changing the file, restart the Steam session once so the App publishes it:
    droiddeckctl stop && droiddeckctl start steam --wait
"""
import argparse
import json
import os
import sys

PACKAGE = "com.droiddeck.launcher"
CANDIDATES = [
    "/data/user/0/%s/files/game-environment.json" % PACKAGE,
    "/data/data/%s/files/game-environment.json" % PACKAGE,
]
DEFAULT_LIB = "/root/sts2hide/libsts2hide.so"


def split_paths(value):
    return [p for p in (value or "").split(":") if p]


def dedup(parts):
    seen = set()
    out = []
    for part in parts:
        if part not in seen:
            seen.add(part)
            out.append(part)
    return out


def find_target(explicit):
    if explicit:
        return explicit
    for path in CANDIDATES:
        if os.path.isdir(os.path.dirname(path)):
            return path
    sys.exit("cannot find %s files dir (run inside the DroidDeck guest)" % PACKAGE)


def parse_appids(values):
    appids = []
    for value in values:
        for item in value.split(","):
            item = item.strip()
            if not item:
                continue
            if not item.isdigit() or not (1 <= int(item) <= 4294967295):
                sys.exit("invalid appid: %r" % item)
            if item not in appids:
                appids.append(item)
    if not appids:
        sys.exit("at least one --appid is required")
    return appids


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--appid", action="append", default=[], help="Steam appid (repeatable or comma separated)")
    parser.add_argument("--lib", action="append", default=[], help="preload library path to add (repeatable; default %s)" % DEFAULT_LIB)
    parser.add_argument("--base", default="auto", help="'auto' = copy LD_PRELOAD from this process, 'none' = no base, or a literal colon list")
    parser.add_argument("--remove", action="store_true", help="remove the given --lib entries instead of adding them")
    parser.add_argument("--show", action="store_true", help="only print the stored configuration")
    parser.add_argument("--file", default=None, help="override the App settings file path")
    args = parser.parse_args()

    appids = parse_appids(args.appid) if args.appid else []
    libs = args.lib or [DEFAULT_LIB]
    target = find_target(args.file)

    data = {"version": 1, "shared": {}, "games": {}}
    if os.path.exists(target):
        try:
            with open(target, encoding="utf-8") as source:
                data = json.load(source)
        except Exception as error:
            sys.exit("cannot parse %s: %s" % (target, error))
        if data.get("version") != 1:
            sys.exit("unsupported version in %s: %r" % (target, data.get("version")))
    data.setdefault("shared", {})
    games = data.setdefault("games", {})

    if args.show:
        print(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
        return

    if not appids:
        sys.exit("at least one --appid is required")

    if args.base == "auto":
        base_parts = split_paths(os.environ.get("LD_PRELOAD", ""))
    elif args.base == "none":
        base_parts = []
    else:
        base_parts = split_paths(args.base)

    for appid in appids:
        entry = dict(games.get(appid, {}))
        current = split_paths(entry.get("LD_PRELOAD", ""))
        if args.remove:
            parts = [p for p in current if p not in libs]
        else:
            parts = dedup(base_parts + current + libs)
        if parts:
            entry["LD_PRELOAD"] = ":".join(parts)
        else:
            entry.pop("LD_PRELOAD", None)
        if entry:
            games[appid] = entry
        else:
            games.pop(appid, None)
        print("%s appid %s LD_PRELOAD=%s" % ("removed from" if args.remove else "set", appid, entry.get("LD_PRELOAD", "<unset>")))

    tmp = target + ".new"
    with open(tmp, "w", encoding="utf-8") as out:
        json.dump(data, out, separators=(",", ":"), ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    print("wrote %s" % target)
    print("restart the session once so DroidDeck publishes it: droiddeckctl stop && droiddeckctl start steam --wait")


if __name__ == "__main__":
    main()