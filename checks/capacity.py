"""Size one homogeneous inference pool. Python 3.10+, standard library only."""

import argparse
import json
from decimal import Decimal
from fractions import Fraction
from math import ceil
from pathlib import Path


def quantity(record, key, *, minimum=0, maximum=None, integer=False):
    value = record[key]
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise ValueError(f"{key} requires a finite JSON number")
    if integer and not isinstance(value, int):
        raise ValueError(f"{key} requires an integer")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{key} outside permitted range")
    return Fraction(value)


def positive(record, key):
    value = quantity(record, key)
    if value == 0:
        raise ValueError(f"{key} must be positive")
    return value


def demand(scenario):
    peak_turns = (
        quantity(scenario, "active_users", minimum=1, integer=True)
        * quantity(scenario, "burst_multiplier", minimum=1)
        / positive(scenario, "mean_seconds_between_turns")
    )
    call_factor = quantity(scenario, "extra_call_factor", minimum=1)
    calls = input_tokens = output_tokens = total_share = Fraction(0)
    for route in scenario["turn_mix"]:
        share = quantity(route, "share", maximum=1)
        total_share += share
        rate = peak_turns * share * call_factor * quantity(route, "calls", integer=True)
        calls += rate
        input_tokens += rate * quantity(route, "input_tokens_per_call", integer=True)
        output_tokens += rate * quantity(route, "output_tokens_per_call", integer=True)
    if total_share != 1:
        raise ValueError("turn_mix shares must sum to 1")
    if min(calls, input_tokens, output_tokens) <= 0:
        raise ValueError("Include a nonzero inference workload for this pool")
    return peak_turns, calls, input_tokens, output_tokens


def state_gib(storage):
    free = quantity(storage, "disk_free_fraction", maximum=1)
    if free == 1:
        raise ValueError("disk_free_fraction must be less than 1")
    return (
        quantity(storage, "turns_per_day", minimum=1, integer=True)
        * positive(storage, "raw_kib_per_turn")
        * quantity(storage, "retention_days", minimum=1, integer=True)
        * quantity(storage, "table_index_factor", minimum=1)
        / (1 - free)
        / (1024 ** 2)
    )


def calculate(scenario):
    turns, calls, input_tokens, output_tokens = demand(scenario)
    load = positive(scenario, "target_load_fraction")
    if load > 1:
        raise ValueError("target_load_fraction must be <= 1")
    rate = positive(scenario, "qualified_calls_per_s_per_replica") * load
    placement = scenario["replicas_by_fault_domain"]
    if not isinstance(placement, dict) or not placement:
        raise ValueError("Specify at least one fault domain")
    replicas = {
        domain: int(quantity(placement, domain, minimum=1, integer=True))
        for domain in placement
    }
    total = sum(replicas.values())
    gpus = total * int(quantity(scenario, "gpus_per_replica", minimum=1, integer=True))
    # Count every resident parameter, including experts inactive on this token.
    weight_bytes = (
        positive(scenario, "parameters_billions")
        * 10 ** 9
        * positive(scenario, "bytes_per_parameter")
    )
    survivors = {key: (total - loss) * rate for key, loss in replicas.items()}
    worst = min(survivors.values())
    return {
        "scenario": scenario["scenario"],
        "peak_turns_s": float(turns),
        "peak_calls_s": float(calls),
        "input_tokens_s": float(input_tokens),
        "output_tokens_s": float(output_tokens),
        "planned_calls_s_per_replica": float(rate),
        "minimum_healthy_replicas": ceil(calls / rate),
        "installed_replicas": total,
        "installed_gpus": gpus,
        "gpu_boards_only_kw": float(gpus * positive(scenario, "gpu_board_watts") / 1000),
        "weight_payload_gib_per_replica": round(float(weight_bytes / 2 ** 30), 2),
        "state_disk_gib_per_copy": ceil(state_gib(scenario["state_storage"])),
        "nominal_capacity_calls_s": float(total * rate),
        "surviving_capacity_calls_s_by_lost_domain": {
            domain: float(capacity) for domain, capacity in survivors.items()
        },
        "worst_case_spare_calls_s": float(worst - calls),
        "nominal_rate_fits": total * rate >= calls,
        "single_domain_loss_rate_fits": worst >= calls,
    }


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def self_test():
    reference = Path(__file__).resolve().parents[1] / "examples" / "capacity.json"
    data = read(reference)
    result = calculate(data)
    expected = {
        "peak_calls_s": 4, "input_tokens_s": 23200, "output_tokens_s": 768,
        "minimum_healthy_replicas": 3, "single_domain_loss_rate_fits": True,
        "worst_case_spare_calls_s": 1.25, "state_disk_gib_per_copy": 236,
    }
    for key, value in expected.items():
        if result[key] != value:
            raise AssertionError(f"{key}: expected {value}, got {result[key]}")
    for domain_map in ({"a": 3, "b": 2}, {"a": 5}):
        rerun = calculate({**data, "replicas_by_fault_domain": domain_map})
        if rerun["single_domain_loss_rate_fits"] or not rerun["nominal_rate_fits"]:
            raise AssertionError("Unbalanced failure exposure went undetected")
    boundary = calculate({**data, "target_load_fraction": Decimal("0.8"),
                          "replicas_by_fault_domain": {"a": 2, "b": 2}})
    if boundary["minimum_healthy_replicas"] != 2 or not boundary["single_domain_loss_rate_fits"]:
        raise AssertionError("Exact capacity boundary failed")
    for change in ({"turn_mix": []}, {"active_users": True}, {"target_load_fraction": 0},
                   {"mean_seconds_between_turns": -1}, {"replicas_by_fault_domain": {}}):
        try:
            calculate({**data, **change})
        except ValueError:
            continue
        raise AssertionError(f"Invalid input accepted: {change}")
    print("Capacity example, domain losses, exact boundary and invalid inputs passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", nargs="?", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if args.scenario is None:
        parser.error("Provide a JSON scenario or --self-test")
    try:
        result = calculate(read(args.scenario))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (KeyError, ValueError, TypeError, OverflowError, OSError) as error:
        parser.error(str(error))
    return 0 if result["single_domain_loss_rate_fits"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
