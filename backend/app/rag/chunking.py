def chunk_text(
    text: str, *, chunk_size: int = 1000, overlap: int = 150
) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between zero and chunk_size - 1.")

    normalized = " ".join(text.split())
    if not normalized:
        return []

    chunks: list[str] = []
    stride = chunk_size - overlap
    start = 0
    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        if end < len(normalized) and overlap:
            boundary = normalized.rfind(" ", start + stride, end)
            if boundary > start + stride:
                end = boundary

        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(normalized):
            break
        start += stride

    return chunks
