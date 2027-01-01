"""Exercise two consecutive windows of the Windows host sampler with no model load."""
import asyncio
import json

from deploy.windows import metrics, model_service
from deploy.windows.gpu_kit import require


async def observe():
    guard = model_service.Watch()
    async with metrics.monitor(required=True, active=guard.withdraw) as peaks:
        async with peaks.interval() as first:
            await asyncio.sleep(4)
        async with peaks.interval() as second:
            await asyncio.sleep(6)
    # Adjacent intervals share a delta origin. Exclude a poll crossing either boundary.
    require(not guard.held and peaks.samples - first.samples - second.samples
            - first.crossing - second.crossing in (0, 1)
            and min(first.samples, second.samples) >= 2, "counter_hold")
    return dict(total=peaks.public(), initial=first.public(), second=second.public(),
                model_started=False, qualification=False)


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(observe()), sort_keys=True))
    except (OSError, ValueError, RuntimeError):
        raise SystemExit("Host sampling held. Review load, headroom and local counters.") from None
