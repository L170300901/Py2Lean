def target(values):
    total = 0
    for j in range(len(values) - 1):
        total += values[j] * 4
    return total
