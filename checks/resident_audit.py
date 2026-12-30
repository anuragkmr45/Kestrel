"""Read an anonymous resident journal as a stream. Never open a deployment or replay a request."""

from collections import Counter
from dataclasses import dataclass, field

from checks.interactive_journey import checked_rows
from checks.ordered import require
from src.kestrel.http.contract import decode, encode


def natural(value, lo=0, hi=None):
    return type(value) is int and lo <= value and (hi is None or value <= hi)


def fields(row, names):
    require(set(row) == set(names.split()))


@dataclass
class Journal:
    """Keep only two browser receipts, the current stage and aggregate counters."""

    epoch: int = 0
    ready: bool = False
    start: int = 0
    end: int = 0
    attached: bool = False
    active_epoch: int = 0
    last_time: int = 0
    stage: str = "context"
    sample: tuple = ()
    rejecting: bool = False
    completed: int = 0
    proof: list = field(default_factory=list)
    browser: list = field(default_factory=list)
    outcomes: Counter = field(default_factory=Counter)
    tokens: Counter = field(default_factory=Counter)
    observed: tuple = (0, 0, 0)
    held: str = ""
    reason: str = ""
    until: int = 0
    gaps: int = 0
    last_sample: int = 0
    snapshots: int = 0

    def accept(self, raw):
        require(type(raw) is bytes and raw.endswith(b"\n") and len(raw) <= 1801)
        entry = decode(raw[:-1], 1800)
        require(type(entry) is dict and encode(entry, 1800) == raw[:-1])
        event, moment = entry.pop("event", None), entry.pop("at", None)
        require(natural(moment, self.last_time) and type(event) is str)
        self.last_time = moment
        require(not self.reason and not self.held or event == "resource")
        if event == "browser":
            require(
                not self.start and len(self.browser) < len(self.proof) <= 2 and self.stage == "context"
            )
            require(checked_rows(self.browser + [entry]) == self.proof)
            self.browser.append(entry)
            return
        if event == "armed":
            fields(entry, "start end")
            start, end = entry["start"], entry["end"]
            require(
                natural(start, 1)
                and natural(end)
                and end - start == 21600
                and start - 10 <= moment <= start + 10
            )
            require(self.epoch == 2 and self.ready and not self.start and self.valid_proof())
            self.start, self.end = start, end
            return
        if event == "local":
            fields(entry, "phase")
            require(
                self.attached and self.stage == "context" and entry["phase"] in ("failed", "cancelled")
            )
            self.outcomes["local_" + entry["phase"]] += 1
            return
        epoch = entry.pop("epoch", None)
        require(natural(epoch, 1))
        if event == "issuing":
            fields(entry, "")
            require(
                epoch == self.epoch + 1 and self.stage == "context" and (self.ready or not self.epoch)
            )
            require(
                epoch == 1
                or epoch == 2
                and len(self.browser) == 1
                or self.attached
                and moment < self.end
            )
            self.epoch, self.ready = epoch, False
            return
        if event == "resource":
            fields(entry, "health dispatches successes free disk swap")
            counts = tuple(entry[k] for k in ("health", "dispatches", "successes"))
            require(
                epoch in (self.epoch, self.epoch - 1)
                and all(natural(n, b) for n, b in zip(counts, self.observed, strict=True))
            )
            require(
                counts[2] <= counts[1] <= counts[0] <= self.completed + 1 and counts[0] - counts[2] <= 1
            )
            require(natural(entry["free"], 0, 100) and natural(entry["disk"]) and natural(entry["swap"]))
            if self.last_sample and moment - self.last_sample > 75:
                self.gaps += 1
            self.last_sample = moment
            self.snapshots += 1
            self.observed = counts
            return
        require(epoch == self.epoch)
        if event == "online":
            fields(entry, "remaining")
            require(not self.ready and natural(entry["remaining"], 1, 900))
            require(not self.end or moment + entry["remaining"] <= self.end + 1)
            self.until = entry["remaining"] + moment
            self.ready = True
            return
        require(self.ready)
        if event in ("attached", "renewed", "exchange") and entry.get("stage") != "held":
            require(moment <= self.until + 1)
        if event == "attached":
            fields(entry, "")
            require(not self.attached and epoch == 2 and self.start and self.start <= moment < self.end)
            self.attached = True
            self.active_epoch = epoch
            return
        if event == "exchange":
            require(
                self.attached
                and self.active_epoch == epoch
                and moment < self.end
                or not self.start
                and self.completed < 2
                and epoch == self.completed + 1
            )
            self.exchange(entry)
            return
        require(
            self.attached
            and self.stage == "context"
            and natural(entry.get("delivered"))
            and entry["delivered"] == self.completed - 2
        )
        if event == "renewed":
            fields(entry, "delivered")
            require(self.active_epoch + 1 == epoch and moment < self.end)
            self.active_epoch = epoch
            return
        fields(entry, "delivered reason")
        require(
            event == "finished"
            and epoch == self.active_epoch
            and entry["reason"] in ("expired", "withdrawn")
        )
        require(entry["reason"] != "expired" or moment >= self.end - 8)
        require(entry["reason"] != "expired" or self.until + 1 >= self.end - 8)
        self.reason = entry["reason"]

    def valid_proof(self):
        return (
            len(self.browser) == 2
            and self.browser[1]["filter"]
            and all(
                r["phase"] == "answered" and all(r[k] for k in ("correct", "source", "sql", "table"))
                for r in self.browser
            )
        )

    def exchange(self, row):
        pos = row.pop("position", None)
        stage = row.pop("stage", None)
        require(natural(pos, 1) and pos == self.completed + 1)
        if stage == "held":
            fields(row, "boundary kind")
            require(row["boundary"] == self.stage and type(row["kind"]) is str)
            self.held = self.stage
            return
        require(
            stage
            == {
                "context": "probe",
                "probe": "inference",
                "inference": "application",
                "application": "complete",
            }[self.stage]
        )
        if stage == "probe":
            fields(row, "tables columns metrics prior")
            require(
                natural(row["tables"], 0, 6)
                and natural(row["columns"], 0, 32)
                and natural(row["metrics"], 0, 8)
                and type(row["prior"]) is bool
            )
            require(pos > 2 or row["prior"] == (pos == 2))
        elif stage == "inference":
            fields(row, "")
        elif stage == "application":
            self.rejecting = row.get("intent") == "rejected"
            if self.rejecting:
                require(pos > 2 and self.attached)
                fields(row, "input output latency intent")
            else:
                fields(
                    row,
                    "input output latency intent follow measure_change predicates groups relationships edit",
                )
            require(
                natural(row["input"], 1, 6144)
                and natural(row["output"], 1, 2048)
                and natural(row["latency"], 0, 120000)
            )
            if not self.rejecting:
                require(all(type(row[k]) is bool for k in ("follow", "measure_change")))
                require(
                    natural(row["predicates"], 0, 6)
                    and natural(row["groups"], 0, 4)
                    and natural(row["relationships"], 0, 8)
                )
                require(all(type(row[k]) is str for k in ("intent", "edit")))
            self.sample = tuple(row[k] for k in ("input", "output", "latency"))
        else:
            fields(row, "phase local_clarification")
            phase = row["phase"]
            require(
                phase in (("rejected",) if self.rejecting else ("answered", "unsupported", "clarify"))
                and type(row["local_clarification"]) is bool
            )
            require(phase == "clarify" or not row["local_clarification"])
            if pos <= 2:
                self.proof.append((phase, *self.sample))
            else:
                self.outcomes[phase] += 1
                self.tokens.update(dict(zip(("input", "output", "total_ms"), self.sample, strict=True)))
            self.sample = ()
            self.rejecting = False
            self.completed += 1
            stage = "context"
        self.stage = stage

    def summary(self):
        """Application deliveries are distinct from measured GPU dispatch and answer correctness."""
        return {
            "proof_settled": len(self.proof),
            "browser_observed": len(self.browser),
            "browser_matches": sum(row["correct"] for row in self.browser),
            "proof_valid": self.valid_proof(),
            "start": self.start,
            "end": self.end,
            "attached": self.attached,
            "active_epoch": self.active_epoch,
            "personal_settled": max(0, self.completed - 2),
            "personal_phases": dict(self.outcomes),
            "personal_measurements": dict(self.tokens),
            "resource_samples": self.snapshots,
            "resource_gaps": self.gaps,
            "incomplete_boundary": self.held or (self.stage if self.stage != "context" else None),
            "termination": self.reason or "unconfirmed",
        }


def review(events):
    journal = Journal()
    for raw in events:
        journal.accept(raw)
    return journal.summary()
