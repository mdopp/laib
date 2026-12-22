#!/bin/sh
# smbd's root preexec, at every connection to a share: which device still uses
# the shared account, and which speaks only SMB2 and so cannot encrypt. One
# empty file per device address, its mtime the last connection; no name of a
# person, no file, no folder. file-share-check.py says it on the Box page.
#   samba-seen.sh <account> <device address> <dialect: SMB2_10, SMB3_11 …>
S=${ACCOUNTS_DIR:-/samba-accounts}/seen
mkdir -p "$S/shared" "$S/smb2"
[ -e "$S/since" ] || touch "$S/since"
[ "$1" = "$SHARE_USER" ] && touch "$S/shared/$2"
case $3 in SMB3*) ;; *) touch "$S/smb2/$2" ;; esac
exit 0   # a count never keeps anybody out
