"""K22 component budgets and rendered text limits. No weight loading or generation."""
from pathlib import Path

from .fixture import MAX_BODY, PROFILE, Rejected, encode

PAD = "<|endoftext|>"


def check_stops(tokenizer):
    """A hidden padding stop and the chat terminator have different roles."""
    pair = (tokenizer.pad_token_id, tokenizer.eos_token_id)
    if (tokenizer.pad_token != PAD or tokenizer.eos_token != "<|im_end|>"
            or not all(type(i) is int and i >= 0 and i in tokenizer.all_special_ids for i in pair)
            or pair[0] == pair[1] or tokenizer.encode(PAD, add_special_tokens=False) != [pair[0]]):
        raise ValueError("tokenizer_stops")
    return pair


def load_local(folder):
    """No inference engine import. The calling process must supply verified local tokenizer files."""
    from transformers import AutoTokenizer

    folder = Path(folder)
    tokenizer = AutoTokenizer.from_pretrained(str(folder), local_files_only=True, trust_remote_code=False)
    template = (folder / "chat_template.jinja").read_text(encoding="utf8")
    check_stops(tokenizer)
    if tokenizer.chat_template != template or tokenizer.model_max_length < PROFILE["max_sequence"]:
        raise ValueError("tokenizer_profile")
    return tokenizer


def check_text(tokenizer, value):
    if (not isinstance(value, str) or len(value) > MAX_BODY or "\x00" in value
            or any(token and token in value for token in tokenizer.all_special_tokens)):
        raise Rejected("invalid_fields")
    try:
        if len(value.encode("utf8")) > MAX_BODY:
            raise Rejected("input_budget")
    except UnicodeEncodeError:
        raise Rejected("invalid_fields") from None


def section_size(tokenizer, section, data):
    if section not in PROFILE["allocations"]:
        raise Rejected("invalid_fields")
    text = encode(data).decode("utf8")
    check_text(tokenizer, text)
    count = len(tokenizer.encode(text, add_special_tokens=False, truncation=False))
    if count > PROFILE["allocations"][section]:
        raise Rejected("input_budget")
    return count


def enforce_count(measured, output):
    if type(output) is not int or not 1 <= output <= PROFILE["output_cap"]:
        raise Rejected("output_budget")
    if (type(measured) is not int or not 1 <= measured <= PROFILE["input_cap"]
            or measured + output > PROFILE["max_sequence"]):
        raise Rejected("input_budget")


def rendered(tokenizer, system, user, output):
    """Return exact template token IDs. Never accept a caller estimate or truncate evidence."""
    check_text(tokenizer, system)
    check_text(tokenizer, user)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if len(encode(messages)) > MAX_BODY:
        raise Rejected("input_budget")
    ids = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=False,
                                        enable_thinking=False, add_generation_prompt=True, truncation=False)
    if not isinstance(ids, list) or any(type(value) is not int or value < 0 for value in ids):
        raise Rejected("unavailable", 503)
    enforce_count(len(ids), output)
    return ids


def check_decoding(tokenizer, text, token_ids):
    """Bind visible text to this generation, allowing a single terminal Qwen EOS."""
    ids = list(token_ids)
    if not 1 <= len(ids) <= PROFILE["output_cap"] or any(type(i) is not int or i < 0 for i in ids):
        raise Rejected("output_budget")
    if ids[-1] == tokenizer.eos_token_id:
        ids.pop()
    if not ids or not set(tokenizer.all_special_ids).isdisjoint(ids):
        raise Rejected("invalid_fields")
    # BPE can encode the same text in more than one way. Decode the actual sequence.
    pieces = tokenizer.convert_ids_to_tokens(ids, skip_special_tokens=False)
    if (len(pieces) != len(ids) or any(type(p) is not str or not p for p in pieces)
            or tokenizer.decode(ids, skip_special_tokens=False, clean_up_tokenization_spaces=False) != text):
        raise Rejected("invalid_fields")


def check_completion(tokenizer, text, output, generated):
    check_text(tokenizer, text)
    encoded = tokenizer.encode(text, add_special_tokens=False, truncation=False)
    # The engine may include a terminal stop token. Both counts must fit.
    if (type(output) is not int or not 1 <= output <= PROFILE["output_cap"]
            or type(generated) is not int or not 1 <= generated <= output
            or not 1 <= len(encoded) <= output):
        raise Rejected("output_budget")
    return len(encoded)
