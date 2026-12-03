def escape(value):
    special = {32: "\\ ", 92: "\\\\", 10: "\\n", 13: "\\r", 9: "\\t"}
    units = value.encode("utf-16-be")
    escaped = []
    for index in range(0, len(units), 2):
        code = int.from_bytes(units[index : index + 2], "big")
        if code in special:
            escaped.append(special[code])
        elif 32 <= code < 127:
            escaped.append(chr(code))
        else:
            escaped.append(f"\\u{code:04x}")
    return "".join(escaped)


def encode_properties(values):
    return "".join(
        key + "=" + escape(value) + "\n" for key, value in values.items()
    ).encode("ascii")
