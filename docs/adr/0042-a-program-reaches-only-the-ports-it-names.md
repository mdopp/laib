# ADR 0042 — A program reaches only the ports of the box it names

Applies when a template's container asks another program of the box over
`host.containers.internal`; when you write `reaches:` or change a URL among
the values; when `laib diag` reports `reach`; when you think of a container's
network.

- **Status:** Accepted, 2026-12-22. Every built-in service off the host network
  reports; none refuses yet.
- **Deciders:** the owner (mdopp), 2026-12-22: „Wir müssen die Angriffswinkel
  klein und den Blast Radius begrenzt halten“.
- **Builds on:** ADR 0007 (loopback), ADR 0012 (Laib's door), #1166 (the host
  network's exceptions), #445 (one firewall: `table inet laib`).

## Context

A rootless container reaches every port of the box that does not listen on
loopback alone: `lan: false` keeps the LAN out, not the box's own programs. So
a program taken over could try LLDAP, Laib's door, Home Assistant and the
vault, and only each one's login stood in the way. nftables could not tell the
programs apart: rootless containers have no address the host sees, pasta opens
their connections as the user, from the box's own address.

## Decision

1. **An address per service, set outside the container.** Laib writes
   `Network=pasta:--ipv4-only,--outbound,<address>` into the service's pod or
   containers. pasta binds each connection to it on the host; nothing inside
   can change it, `NET_ADMIN` included. The addresses are from 198.18.0.0/16
   (benchmarks, RFC 2544), by the service name's hash, so they stay.
2. **nftables holds the gate**, in Laib's table, on every packet, so a
   connection older than the ruleset is held too. The box's programs keep
   seeing its LAN address. Never loopback: Laib's page and the update lock
   trust that, which is why pasta's own port forwarding (`-T`) is not the way.
3. **The list is what the template says already:** every
   `host.containers.internal:<port>` in its units and values, Caddy's 443 where
   it maps a name to `host-gateway`, and `reaches:` for a use neither shows. A
   changed URL moves the list with it. `reaches:`, even empty, puts the service
   behind the gate; without the key it is as before. A test fails when a
   template's script names a port the list lacks.
4. **First it reports.** A port asked for and not named stays open and becomes
   the finding `reach`, with the service and the port. `box.yml laib.enforce:
   [<service>]` refuses it, at once, not by a timeout; it changes the firewall
   only, no service restarts, and it goes back the same way.
5. **The route is part of the firewall.** pasta falls back to the box's own
   address when it cannot bind the one it was given: past the gate. So
   `laib-reach.service` sets the route before any container starts, and
   without it the firewall counts as missing (red; converge brings it back).

## What it does not do

- The LAN and the internet stay reachable from every container.
- A held service has no IPv6 of its own: with it, it would need a second
  address, and the box's IPv6 addresses a second gate.
- Containers on the host network are outside it (`templates/hostnet.yml`), and
  so is scan's `scan-mqtt`, the one bridge container of a host-network service,
  and so are the short-lived ones a `.service` runs beside a program (`podman run`).
- Between the start of the containers and Laib's own, a reboot has no ruleset
  yet; the same holds for the LAN's drop (#37).

## Evidence

`scripts/vm/reach.sh` in the vm-install run (Fedora CoreOS, SELinux enforcing,
podman and pasta as the box has them): a named port answers and another is
refused with real connections, after a reboot; a container with `NET_ADMIN`
that gives up the box's address, or takes one of the gate's, is refused too.
