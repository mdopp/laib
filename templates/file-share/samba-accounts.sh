#!/bin/sh
# file-share's Samba accounts (#296): a runit service beside smbd in the samba
# container (the unit's Exec installs it). One account per name in
# $DIR/members, the LLDAP users in family or admins (samba-members.py writes
# it); a name that leaves the list loses its account. The shared account
# ($SHARE_USER) is never touched: the fallback, as ServiceBay kept its own.
#
# The password is the person's own. Homes writes "set <name> <base64>" (or an
# admin's "clear <name>") into the FIFO $DIR/passwords; it is read here and
# handed to smbpasswd on stdin: on no argv (#214), in no log, in no file.
# Until a person sets one they have no account. $DIR/status is what Homes
# shows: "<name> <when the password was set, epoch; 0: none>" per member.
#
# A paired phone has an account of its own, geraet-<its id in Homes>, with a
# password Homes made and nobody types: "device <login> <id> <base64>" makes or
# renews it, "forget <id>" ends it. $DIR/devices is whose it is ("<id>
# <login>"). It opens its person's files and the common ones, never the
# Werkstatt's, and is an account of this Samba alone. It goes with its person,
# and when $DIR/devices does not name it; Homes ends one whose phone is removed
# or lapsed. Whoever loses an account loses the open connections with it.
#
# Who sees what (smb.conf's part that depends on the people) is written here
# too, into $BOX, once before smbd starts ("samba-accounts.sh shares") and
# again when it changes:
#   gemeinsam     the members and the shared account; every person's name is
#                 hidden at any depth, so a folder named like a login, or its
#                 .stversions copy, is neither listed nor reached
#   person-<u>    „Meine Dateien“ (personen/<u>), „Meine Fotos“ (photos/<u>)
#                 and „Mein bisheriger Ordner“ (a top-level folder named like
#                 the login), for <u> only; all their deleted files wait in
#                 „Meine Dateien“, Papierkorb
#   werkstatt     the LLDAP admins (#666), never the shared account or a phone
# Whoever ever had a folder in personen/ stays hidden after leaving.
#
# The passdb (smbpasswd, ServiceBay's on a migrated box) lives in
# samba-private and survives; the POSIX account smbd maps a login to does not,
# the container's /etc/passwd is new on every start: made again here, from the
# passdb file itself, since pdbedit stops listing at the first entry without
# one ("smbpasswd database is corrupt!").
D=${ACCOUNTS_DIR:-/samba-accounts}
PASSDB=${PASSDB:-/var/lib/samba/private/smbpasswd}
TICK=${TICK:-30}
TREE=${TREE:-/tree}                # the whole tree; the common share's own mount lacks the private folders
BOX=${BOX:-/etc/samba/box}

name() { case $1 in "" | [!a-z0-9]* | *[!a-z0-9._-]*) return 1 ;; esac; [ ${#1} -le 32 ]; }
member() { [ -f "$D/members" ] && grep -qxF -- "$1" "$D/members"; }
accounts() { [ -f "$PASSDB" ] && cut -d: -f1,2 "$PASSDB"; }
# the POSIX account under the passdb's uid: pdbedit skips an entry whose uid differs
posix() {
	id -u "$1" >/dev/null 2>&1 && return
	[ -n "$2" ] && adduser -D -H -u "$2" -s /bin/false "$1" >/dev/null 2>&1 && return
	adduser -D -H -s /bin/false "$1" >/dev/null 2>&1 || return
	# the passdb's uid is taken (by the shared account): the entry follows the new one
	[ -n "$2" ] && sed -i "s/^$(echo "$1" | sed 's/\./\\./g'):$2:/$1:$(id -u "$1"):/" "$PASSDB"
}
gone() {
	pdbedit -x -u "$1" >/dev/null 2>&1 && echo "samba: account removed: $1 ($2)"
	# after the account, so the device cannot come back: smbd has one process per connection
	smbstatus -p 2>/dev/null | awk -v u="$1" '$2 == u { print $1 }' | xargs -r kill 2>/dev/null
	deluser "$1" >/dev/null 2>&1
}

phone() { case $1 in *[!0-9a-f]*) return 1 ;; esac; [ ${#1} = 12 ]; }
devices() { cat "$D/devices" 2>/dev/null; }
# owner <account>: the login a phone's account belongs to
owner() { devices | awk -v a="$1" '"geraet-" $1 == a { print $2; exit }'; }
# note <id> [<login>]: whose the phone is, or nobody's any more
note() {
	{ devices | grep -v "^$1 "; [ -z "$2" ] || echo "$1 $2"; } >"$D/devices.tmp"
	mv "$D/devices.tmp" "$D/devices"
}
# with <login>…: these and their phones' accounts, a line
with() { for u in "$@"; do echo "$u"; devices | awk -v u="$u" '$2 == u { print "geraet-" $1 }'; done | xargs; }

# who has a password since when; the hashes pdbedit prints go no further than this pipe
status() {
	[ -f "$D/members" ] || return 0
	pdbedit -L -w 2>/dev/null | cut -d: -f1,6 | sed 's/:LCT-/ /' >"$D/lct.tmp"
	while read -r u; do
		lct=$(awk -v u="$u" '$1 == u { print $2; exit }' "$D/lct.tmp")
		case $lct in "" | *[!0-9A-Fa-f]*) lct=0 ;; esac
		echo "$u $((0x$lct))"
	done <"$D/members" >"$D/status.tmp"
	rm -f "$D/lct.tmp"
	mv "$D/status.tmp" "$D/status"
}

people() { [ -f "$D/$1" ] && while read -r u; do name "$u" && [ "$u" != "$SHARE_USER" ] && [ "${u#geraet-}" = "$u" ] && echo "$u"; done <"$D/$1"; }
# own <share> <folder of the tree> <account> [<way from there to the login's bin>]
own() {
	printf '[%s]\n\tpath = %s\n\tvalid users = %s\n\tforce user = root\n\tforce group = root\n' "$1" "$TREE/$2" "$3"
	[ -z "$4" ] || printf '\trecycle:repository = %s\n' "$4"
}
# person <login> <account>: the person's own shares for their account, or their phone's
person() {
	mkdir -p "$TREE/personen/$1"
	own "Meine Dateien" "personen/$1" "$2"
	[ -d "$TREE/photos/$1" ] && own "Meine Fotos" "photos/$1" "$2" "../../personen/$1/Papierkorb/Fotos"
	old=$(ls "$TREE" | grep -ixF -- "$1" | head -n 1)
	[ -n "$old" ] && [ -d "$TREE/$old" ] && [ ! -L "$TREE/$old" ] &&
		own "Mein bisheriger Ordner" "$old" "$2" "../personen/$1/Papierkorb/Bisheriger Ordner"
}

# smb.conf's part for the people here; a list that is empty or missing opens nothing
shares() {
	rm -rf "$BOX.new" && mkdir -p "$BOX.new" "$BOX"
	all=$(people members | xargs)
	for u in $all; do for a in $(with "$u"); do person "$u" "$a" >"$BOX.new/person-$a"; done; done
	hidden=$({ people members; ls "$TREE/personen"; } | tr A-Z a-z | sort -u | while read -r u; do name "$u" && printf '%s/' "$u"; done)
	[ -z "$all" ] || printf 'available = yes\nvalid users = %s\nveto files = /personen/.stversions/%s\n' "$(with $all) $SHARE_USER" "$hidden" >"$BOX.new/gemeinsam"
	adm=$(people admins | while read -r u; do member "$u" && echo "$u"; done | xargs)
	[ -z "$adm" ] || printf 'available = yes\nvalid users = %s\n' "$adm" >"$BOX.new/werkstatt"
	diff -r "$BOX" "$BOX.new" >/dev/null && return
	close=
	[ "$(grep veto "$BOX/gemeinsam" 2>/dev/null)" = "$(grep veto "$BOX.new/gemeinsam" 2>/dev/null)" ] || close="Gemeinsam data"
	cmp -s "$BOX/werkstatt" "$BOX.new/werkstatt" || close="$close werkstatt"
	rm -rf "$BOX" && mv "$BOX.new" "$BOX"
	echo "samba: shares for: ${all:-nobody}; werkstatt for: ${adm:-nobody}"
	# an open connection keeps what it hid and whom it let in: such a share is closed, the device opens it
	# again by the new rules. One more account or phone interrupts nobody
	smbcontrol smbd reload-config 2>/dev/null && for s in $close; do smbcontrol smbd close-share "$s"; done
}

# without a member list (LLDAP never answered yet) nobody is removed
reconcile() {
	for e in $(accounts); do
		name "${e%%:*}" && posix "${e%%:*}" "${e#*:}"
	done
	for e in $(accounts); do
		u=${e%%:*}
		[ "$u" = "$SHARE_USER" ] && continue
		who=$u
		[ "${u#geraet-}" = "$u" ] || who=$(owner "$u")
		if [ -f "$D/members" ] && ! member "$who"; then gone "$u" "not in family or admins"; fi
	done
	devices | while read -r i u; do accounts | grep -q "^geraet-$i:" || note "$i"; done
	shares
	status
}

# password <account> <base64>
password() {
	posix "$1"
	pw=$(printf %s "$2" | base64 -d 2>/dev/null)
	[ -n "$pw" ] && printf '%s\n%s\n' "$pw" "$pw" | smbpasswd -s -a "$1" >/dev/null 2>&1 && smbpasswd -e "$1" >/dev/null 2>&1
	set=$?
	pw=
	return $set
}

request() {
	case $1 in
	set)
		if ! name "$2" || ! member "$2" || [ "${2#geraet-}" != "$2" ]; then
			echo "samba: password refused: $2 is not in family or admins"
			return
		fi
		if password "$2" "$3"; then echo "samba: password set: $2"; else echo "samba: password for $2 not set"; fi
		;;
	device)
		if ! member "$2" || ! phone "$3"; then
			echo "samba: phone refused for $2"
			return
		fi
		if password "geraet-$3" "$4"; then note "$3" "$2" && echo "samba: phone $3 of $2"; else echo "samba: phone $3 of $2 not set"; fi
		;;
	forget) if phone "$2"; then gone "geraet-$2" "phone removed"; note "$2"; fi ;;
	clear) name "$2" && gone "$2" "reset" ;;
	*) echo "samba: unknown request ${1:-(empty)}" ;;
	esac
	shares
	status
}

mkdir -p "$D"
[ "$1" != shares ] || { shares; exit 0; }
touch "$D/devices"   # Homes offers a phone its account where this is
[ -p "$D/passwords" ] || { rm -f "$D/passwords" && mkfifo -m 600 "$D/passwords"; }
reconcile
echo "samba: accounts in step with $D/members, passwords from $D/passwords"
# read-write: the FIFO always has a reader and a writer, so read never sees an end
exec 3<>"$D/passwords"
last=$(date +%s)
while :; do
	if read -r -t "$TICK" op who arg pw64 <&3; then
		request "$op" "$who" "$arg" "$pw64"
		arg= pw64=
	fi
	now=$(date +%s)
	if [ $((now - last)) -ge "$TICK" ]; then
		reconcile
		last=$now
	fi
done
