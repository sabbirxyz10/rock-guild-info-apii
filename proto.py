from typing import Any, Dict, Optional, Tuple

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

AES_KEY = b"4>!?DMF*4U+:T$.4"
AES_IV = b"tru1*eN!tIC.b}j~"


def encrypt_block(raw: bytes) -> bytes:
    return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(raw, AES.block_size))


def decrypt_block(enc: bytes) -> Optional[bytes]:
    if len(enc) < AES.block_size or len(enc) % AES.block_size != 0:
        return None
    try:
        return unpad(AES.new(AES_KEY, AES.MODE_CBC, AES_IV).decrypt(enc), AES.block_size)
    except Exception:
        return None


def write_varint(num: int) -> bytes:
    out = bytearray()
    while True:
        part = num & 0x7F
        num >>= 7
        if num:
            part |= 0x80
        out.append(part)
        if not num:
            break
    return bytes(out)


def read_varint(data: bytes, cursor: int) -> Tuple[Optional[int], int]:
    result = 0
    shift = 0
    while cursor < len(data):
        byte = data[cursor]
        cursor += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, cursor
        shift += 7
        if shift > 64:
            return None, cursor
    return None, cursor


def field_varint(field_id: int, value: int) -> bytes:
    return write_varint((field_id << 3) | 0) + write_varint(value)


def field_str(field_id: int, value: str) -> bytes:
    encoded = value.encode("utf-8")
    return write_varint((field_id << 3) | 2) + write_varint(len(encoded)) + encoded


def field_bytes(field_id: int, value: bytes) -> bytes:
    return write_varint((field_id << 3) | 2) + write_varint(len(value)) + value


def read_fields(data: bytes) -> Dict[int, Any]:
    items: Dict[int, Any] = {}
    cursor = 0
    size = len(data)
    while cursor < size:
        tag, cursor = read_varint(data, cursor)
        if tag is None:
            break
        wtype = tag & 0x07
        fid = tag >> 3
        if fid == 0 or fid > 500:
            break
        if wtype == 0:
            val, cursor = read_varint(data, cursor)
            if val is None:
                break
            items[fid] = val
        elif wtype == 2:
            length, cursor = read_varint(data, cursor)
            if length is None or length < 0 or cursor + length > size:
                break
            items[fid] = data[cursor:cursor + length]
            cursor += length
        elif wtype == 1:
            cursor += 8
        elif wtype == 5:
            cursor += 4
        else:
            break
    return items


def parse_deep(data: bytes, depth: int = 0) -> Dict[int, Any]:
    fields: Dict[int, Any] = {}
    cursor = 0
    size = len(data)
    while cursor < size:
        tag, cursor = read_varint(data, cursor)
        if tag is None:
            break
        wtype = tag & 0x07
        fid = tag >> 3
        if fid == 0 or fid > 500:
            break
        if wtype == 0:
            val, cursor = read_varint(data, cursor)
            if val is None:
                break
            _add(fields, fid, val)
        elif wtype == 2:
            length, cursor = read_varint(data, cursor)
            if length is None or cursor + length > size:
                break
            chunk = data[cursor:cursor + length]
            cursor += length
            value: Any = None
            if depth < 6 and chunk:
                sub = parse_deep(chunk, depth + 1)
                if sub:
                    value = sub
            if value is None:
                if b"\x00" in chunk:
                    value = chunk.hex()
                else:
                    try:
                        value = chunk.decode("utf-8")
                    except Exception:
                        value = chunk.decode("utf-8", errors="ignore")
            _add(fields, fid, value)
        elif wtype == 1:
            cursor += 8
        elif wtype == 5:
            cursor += 4
        else:
            break
    return fields


def _add(fields: Dict[int, Any], fid: int, value: Any) -> None:
    if fid in fields:
        if not isinstance(fields[fid], list):
            fields[fid] = [fields[fid]]
        fields[fid].append(value)
    else:
        fields[fid] = value


def raw_string(body: bytes, top_fid: int, sub_fid: int) -> str:
    try:
        top = read_fields(body).get(top_fid)
        if not isinstance(top, (bytes, bytearray)):
            return ""
        sub = read_fields(bytes(top)).get(sub_fid)
        if isinstance(sub, (bytes, bytearray)):
            return bytes(sub).decode("utf-8", "ignore").strip()
    except Exception:
        pass
    return ""
