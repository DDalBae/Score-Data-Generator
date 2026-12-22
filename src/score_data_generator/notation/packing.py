"""Portable ordered pressure packing; estimates only, never geometry authority."""
def balanced_token_lines(tokens, pressures, line_count):
    """Ordered dynamic programming, <=6 tokens/line, no discarded source bars.

    Tie-breaking prefers the lexicographically first partition. The finite
    squared-load objective puts fewer bars on lines with many distinct columns.
    It also lets page boundaries follow pressure rather than fixed bar counts.
    """
    count = len(tokens)
    if not 1 <= line_count <= count <= 128 or count > 6 * line_count:
        raise ValueError("POLYPHONIC_PRINTABLE_LINE_BUDGET")
    weights = [sum(pressures[n] for n in token) for token in tokens]
    prefix = [0]
    for weight in weights:
        prefix.append(prefix[-1] + weight)
    states = {0: (0, ())}
    for lines in range(1, line_count + 1):
        # Every remaining line consumes 1..6 whole tokens. Prefixes that
        # cannot finish never enter the next layer, even on long documents.
        remaining = line_count - lines
        current = {}
        for end in range(max(lines, count - 6 * remaining), min(count - remaining, 6 * lines) + 1):
            choices = []
            for size in range(1, min(6, end) + 1):
                prior = states.get(end - size)
                if prior is not None:
                    load = prefix[end] - prefix[end - size]
                    choices.append((prior[0] + load * load, prior[1] + (size,)))
            if choices:
                current[end] = min(choices)
        states = current
    sizes = states[count][1]
    offset, result = 0, []
    for size in sizes:
        result.append(tuple(n for token in tokens[offset:offset + size] for n in token))
        offset += size
    return tuple(result)
