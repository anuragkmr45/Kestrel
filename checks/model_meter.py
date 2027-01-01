"""Measured token counts for exactly one MAC-K21-002 control.

The pinned CPU tokenizer and vLLM renderer were run on Windows. Only the
reviewed input bytes can use these counts. The resident still renders the
request independently and must report 400 input tokens. No text or expected
answer is supplied to the model by this meter.
"""

from hashlib import sha256

from src.kestrel.domain.proposal import Meter

_SECTIONS = {
    # win-k22-tokens-01. Local authorized sales evidence is also metered.
    "1e59e1cfeaae9cab7eaff9a001d1d490b63be7532fa4a604b4b65861408c0f41": 25,
    # win-day-path-01. The same metric also requires the business day.
    "707df90272375456914bd6a26bed4c9c20147be805e2d45139fbe39409f15b6f": 25,
    # win-turn-two-01. Local protected core, aliases with schema, prior topics.
    "7b38853aa68604da9841b08918a3794af7400b14381fbf939b8c62ae53695752": 164,
    "e10cae0cbe8cae5e8e590c488a594cf937d2d5abb160984f5299d828821d157a": 297,
    "2e6ec74245b5d454f32ee7ee65950d5770fb40d52573d767673dcefec54b2407": 11,
    # GPU-K21-013 and win-projection-engine-01. Projected core and recent input.
    "1e40e77b24431022604cadd47b02fe1d02311596b951960edda9a8ea168e23ca": 78,
    "23a777543840a3b5f4215613c494effcf902446abff29e3edb1389bee3e1c5c2": 27,
    # Compact returned JSON only, independent of engine-generated token totals.
    "22f42852eed6649577a48ab50dd6df72b874668c1e3882e293c1bce68bc5cefb": 65,
    "a3d462e8ef8a68476fdd7d2986fcd71295d6b9aa13733fd9f537b6e8015136e8": 65,
    "4666ad84fed28f35cb1e5273b5aa6f582befa0530d4a5360f4760f9fb9f643f1": 63,
    "b9d68285e469a70052feec79d53a3149d0fad8f5eeee03d6c1481f2acde00c18": 63,
}
_RENDERED = {
    # win-turn-two-01 used a separate decoder. MAC-K21-002 uses the full
    # server policy, decoder, cited summary, template and generation prefix.
    "4d95ad559856642920577f679c4d115d85a46533a37e5286735bbf2f3bff53d9": 224,
    "2e0abba8c631f6b039e249fa8df02b3d69fde236e5b7655c18af6353dc4b7bcb": 400,
}


def _measured(data: bytes, counts: dict[str, int]) -> int:
    if type(data) is bytes and 0 < len(data) <= 2048:
        value = counts.get(sha256(data).hexdigest())
        if value is not None:
            return value
    raise ValueError("unmeasured_qualification_input")


FROZEN = Meter(lambda raw: _measured(raw, _SECTIONS), lambda raw: _measured(raw, _RENDERED))
