"""K35. Reconcile gateway-initiated traffic over an entire bounded Chrome interval.

Socket snapshots alone miss a connection that opened and closed between
observations. Count active opens and datagrams in the same Linux network
namespace. Each successful, pinned Docker health check consumes exactly one
loopback TCP open. No other outbound connection is needed for the workspace.
"""

import json
import re
from dataclasses import dataclass
from datetime import datetime
from time import monotonic, sleep

from scripts.validation.project import docker

# Only aggregate kernel counters and the network namespace inode leave the gateway.
READ = r"""
const fs = require("node:fs")
const lines = fs.readFileSync("/proc/net/snmp", "ascii").trim().split("\n")
const counters = {}
for (let i = 0; i < lines.length; i += 2) {
  const [group, ...names] = lines[i].trim().split(/\s+/)
  const [prefix, ...values] = lines[i+1].trim().split(/\s+/)
  if (prefix !== group || names.length !== values.length) process.exit(1)
  names.forEach((name, j) => {counters[group+name] = Number(values[j])})
}
for (const line of fs.readFileSync("/proc/net/snmp6", "ascii").trim().split("\n")) {
  const [name, value] = line.trim().split(/\s+/)
  counters[name] = Number(value)
}
const names = ["Tcp:ActiveOpens", "Tcp:PassiveOpens", "Tcp:AttemptFails",
  "Udp:OutDatagrams", "UdpLite:OutDatagrams", "Icmp:OutMsgs",
  "Udp6OutDatagrams", "UdpLite6OutDatagrams", "Icmp6OutMsgs",
  "Ip:OutNoRoutes", "Ip6OutNoRoutes"]
process.stdout.write(JSON.stringify([Date.now(), fs.statSync("/proc/self/ns/net").ino,
  ...names.map(name => counters[name])]))
"""
# Project no command output or environment from the Docker health inventory.
FORMAT = (
    "{{json .Config.Healthcheck.Test}} {{json .Config.Healthcheck.Interval}} {{.State.Health.Status}} {{.RestartCount}} "
    "{{.State.StartedAt}} {{range .State.Health.Log}}{{json .Start}}/{{json .End}}/{{.ExitCode}}|{{end}}"
)


def require(ok):
    if not ok:
        raise ValueError("Incomplete gateway egress evidence")


@dataclass(frozen=True, slots=True)
class Window:
    gateway: str
    started: str
    health: tuple[str, ...]
    namespace: int
    counters: tuple[int, ...]


def compare(start, end):
    require(
        start.gateway == end.gateway
        and start.namespace == end.namespace
        and start.started == end.started
        and 1 <= len(start.health) <= 5
        and 1 <= len(end.health) <= 5
        and start.health[-1] in end.health
    )
    overlap = end.health.index(start.health[-1]) + 1
    require(start.health[-overlap:] == end.health[:overlap])
    checks = len(end.health) - overlap
    delta = tuple(b - a for a, b in zip(start.counters, end.counters, strict=True))
    require(
        len(delta) == 11 and delta[0] == checks and delta[1] > checks and all(n == 0 for n in delta[2:])
    )
    return checks, delta[1] - checks


PROBE = [
    "CMD",
    "node",
    "-e",
    (
        "require('http').get({host:'127.0.0.1',port:3080,path:'/healthz',headers:"
        "{host:'127.0.0.1:'+process.env.KESTREL_WEB_PORT}},r=>process.exit("
        "r.statusCode===200?0:1)).on('error',()=>process.exit(1))"
    ),
]


def ledger(ref):
    raw = docker("inspect", "--format", FORMAT, ref, timeout=8).stdout.decode("ascii")
    require(0 < len(raw) < 4096)
    command, index = json.JSONDecoder().raw_decode(raw)
    require(command == PROBE)
    interval, status, restarts, started, rows = raw[index:].split()
    history = tuple(rows.removesuffix("|").split("|"))
    require(
        interval == "10000000000"
        and status == "healthy"
        and restarts == "0"
        and len(set(history)) == len(history)
        and 1 <= len(history) <= 5
        and all(re.fullmatch(r'"[0-9:T.Z+-]+"/"[0-9:T.Z+-]+"/0', x) for x in history)
    )
    return started, history


def snapshot(ref):
    require(re.fullmatch("[0-9a-f]{64}", ref))
    # Take the boundary away from the next Docker check. The two ledgers
    # bracket one measurement. Node and Docker use the same engine clock.
    deadline = monotonic() + 12
    while monotonic() < deadline:
        started, history = ledger(ref)
        last_end = datetime.fromisoformat(json.loads(history[-1].split("/")[1]))
        require(last_end.tzinfo is not None)
        raw = docker("exec", ref, "node", "-e", READ, timeout=8).stdout
        require(0 < len(raw) < 512)
        data = json.loads(raw)
        require(
            type(data) is list
            and len(data) == 13
            and all(type(i) is int and 0 <= i < 2**53 for i in data)
            and data[1] > 0
        )
        age = data[0] / 1000 - last_end.timestamp()
        if 0 <= age < 8 and ledger(ref) == (started, history):
            return Window(ref, started, history, data[1], tuple(data[2:]))
        sleep(0.35)
    raise ValueError("No stable health interval")
