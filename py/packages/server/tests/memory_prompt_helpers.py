import json


def recalled_texts(echoed_prompt: str) -> list[str]:
    texts = []
    for block in echoed_prompt.split("\n<untrusted-memory>\n")[1:]:
        payload, end, _ = block.partition("\n</untrusted-memory>")
        assert end, "missing memory block terminator"
        texts.extend(record["text"] for record in json.loads(payload))
    return texts
