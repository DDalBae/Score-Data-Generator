"""Portable ordered pressure packing; estimates only, never geometry authority."""
def balanced_token_lines(tokens, pressures, line_count, *, overflow=None):
    """Ordered dynamic programming, <=6 tokens/line, no discarded source bars.

    Tie-breaking prefers the lexicographically first partition. The finite
    squared-load objective puts fewer bars on lines with many distinct columns.
    It also lets page boundaries follow pressure rather than fixed bar counts.
    An optional (priority measures, preferred load, maximum load) ranks
    crowded priority lines by squared excess first. The maximum comes
    from an existing feasible partition. All tokens stay indivisible.
    """
    count = len(tokens)
    if not 1 <= line_count <= count <= 128 or count > 6 * line_count:
        raise ValueError("POLYPHONIC_PRINTABLE_LINE_BUDGET")
    weights = [sum(pressures[n] for n in token) for token in tokens]
    prefix = [0]
    for weight in weights:
        prefix.append(prefix[-1] + weight)
    priority = [0]
    if overflow is not None:
        required, preferred, maximum = overflow
        if not 0 < preferred <= maximum:
            raise ValueError("PACKING_INVALID_LOAD")
        for token in tokens:
            priority.append(priority[-1] + int(not required.isdisjoint(token)))
    states = {0: (0, 0, ())}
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
                    excess = 0
                    if overflow is not None:
                        if load > maximum:
                            continue
                        if priority[end] != priority[end - size]:
                            excess = max(0, load - preferred)
                    choices.append((prior[0] + excess * excess,
                                    prior[1] + load * load, prior[2] + (size,)))
            if choices:
                current[end] = min(choices)
        states = current
    if count not in states:
        raise ValueError("PACKING_NO_FEASIBLE_LINE_LOAD")
    sizes = states[count][2]
    offset, result = 0, []
    for size in sizes:
        result.append(tuple(n for token in tokens[offset:offset + size] for n in token))
        offset += size
    return tuple(result)
