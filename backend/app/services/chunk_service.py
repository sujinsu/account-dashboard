import re

TARGET_CHUNK_MIN_CHARS = 3500
TARGET_CHUNK_MAX_CHARS = 4500
CHUNK_OVERLAP_CHARS = 300


def _split_long_section(text: str, max_chars: int) -> list[str]:
    parts: list[str] = []
    cursor = 0
    while cursor < len(text):
        end = min(cursor + max_chars, len(text))
        if end < len(text):
            soft_break = text.rfind(" ", cursor + max_chars - 400, end)
            if soft_break > cursor + max_chars // 2:
                end = soft_break
        part = text[cursor:end].strip()
        if part:
            parts.append(part)
        cursor = end
    return parts


def _split_paragraphs(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n+", text) if part.strip()]
    if not paragraphs:
        return _split_long_section(text, TARGET_CHUNK_MAX_CHARS)

    normalized: list[str] = []
    for paragraph in paragraphs:
        if len(paragraph) <= TARGET_CHUNK_MAX_CHARS:
            normalized.append(paragraph)
            continue
        normalized.extend(_split_long_section(paragraph, TARGET_CHUNK_MAX_CHARS))
    return normalized


def chunk_text(text: str) -> list[str]:
    normalized_text = text.replace("\r\n", "\n").strip()
    if not normalized_text:
        return []

    paragraphs = _split_paragraphs(normalized_text)
    if not paragraphs:
        return []

    base_chunks: list[str] = []
    current = paragraphs[0]

    for paragraph in paragraphs[1:]:
        candidate = f"{current}\n\n{paragraph}"
        if len(candidate) <= TARGET_CHUNK_MAX_CHARS:
            current = candidate
            continue

        if len(current) < TARGET_CHUNK_MIN_CHARS and len(candidate) <= TARGET_CHUNK_MAX_CHARS + 600:
            current = candidate
            continue

        base_chunks.append(current)
        current = paragraph

    if current:
        base_chunks.append(current)

    chunks: list[str] = []
    for index, chunk in enumerate(base_chunks):
        if index == 0:
            chunks.append(chunk)
            continue
        overlap = base_chunks[index - 1][-CHUNK_OVERLAP_CHARS:].strip()
        if overlap:
            chunks.append(f"{overlap}\n{chunk}")
        else:
            chunks.append(chunk)

    return chunks
