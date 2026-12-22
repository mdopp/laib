#!/usr/bin/env python3
"""Empties the network drive's bins (smb.conf, vfs_recycle): the common one,
Papierkorb/, and each person's, personen/<login>/Papierkorb/. A file goes 30
days after it came into the bin, and earlier, the longest waiting first, while
less than 5 % of the disk is free. Its age is not its date (recycle keeps
that): it is counted from the first run that saw it there, or its ctime, which
a rename sets, if that is later. Only a bin's own files are touched: no link is
followed, neither to a bin nor in one. It prints numbers, never a name.

Environment: SHARE_DIR, SEEN (the ledger, "<inode>": first seen).
"""
import json, os, time

SHARE = os.environ.get("SHARE_DIR", "/share")
SEEN = os.environ.get("SEEN", "/seen/papierkorb.json")
DAYS, FREE = 30, float(os.environ.get("MIN_FREE", "0.05"))
BIN = "Papierkorb"


def folder(parent, name):
    """a folder opened below another; None when it is not there or a link"""
    try:
        return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    except OSError:
        return None


def bins():
    share = os.open(SHARE, os.O_RDONLY | os.O_DIRECTORY)
    people = folder(share, "personen")
    homes = [folder(people, n) for n in os.listdir(people)] if people is not None else []
    return [b for b in (folder(h, BIN) for h in [share, *homes] if h is not None) if b is not None]


def files(found, before, now):
    """(the open folder a file lies in, its name, its inode, since when it waits, its size)"""
    for b in found:
        for _, _, names, fd in os.fwalk(".", topdown=False, dir_fd=b):
            for name in names:
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                yield fd, name, str(st.st_ino), max(before.get(str(st.st_ino), now), st.st_ctime), st.st_size


def main():
    now, found = time.time(), bins()
    try:
        with open(SEEN) as f:
            before = json.load(f)
    except (FileNotFoundError, ValueError):
        before = {}
    waiting = sorted((since, size) for _, _, _, since, size in files(found, before, now))
    until, disk = now - DAYS * 86400, os.statvfs(SHARE)
    short = FREE * disk.f_blocks * disk.f_frsize - disk.f_bavail * disk.f_frsize
    for since, size in waiting:   # those over 30 days make room too
        if short <= 0:
            break
        until, short = max(until, since), short - size
    kept, gone = {}, 0
    for fd, name, inode, since, _ in files(found, before, now):
        if since <= until:
            os.unlink(name, dir_fd=fd)
            gone += 1
        else:
            kept[inode] = before.get(inode, now)
    for b in found:
        for _, dirs, _, fd in os.fwalk(".", topdown=False, dir_fd=b):
            for d in dirs:
                try:
                    os.rmdir(d, dir_fd=fd)
                except OSError:
                    pass   # not empty, or a link
    with open(SEEN + ".tmp", "w") as f:
        json.dump(kept, f)
    os.replace(SEEN + ".tmp", SEEN)
    print(f"Papierkorb: {gone} Dateien endgültig gelöscht, {len(kept)} warten")


if __name__ == "__main__":
    main()
