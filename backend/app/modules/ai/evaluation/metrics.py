"""Small offline evaluation helper. Reports per-language exact label accuracy."""
def language_accuracy(pairs):
    counts = {}
    for expected, predicted in pairs:
        correct, total = counts.get(expected, (0, 0))
        counts[expected] = (correct + int(expected == predicted), total + 1)
    return {language: {"correct": correct, "total": total, "accuracy": correct / total}
            for language, (correct, total) in counts.items()}
