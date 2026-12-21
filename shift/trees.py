"""Small supervised categorical models. A split is a named Boolean feature."""

from collections import Counter


def predict(tree, features):
    while isinstance(tree, list):
        tree = tree[1 + int(bool(features[tree[0]]))]
    return tree


def fit(rows, features):
    """CART with Gini impurity, deterministic tie-breaking, no dependencies."""

    def cost(group):
        counts = Counter(y for _, y in group)
        return len(group) - sum(n * n for n in counts.values()) / max(1, len(group))

    def train(group, names):
        counts = Counter(y for _, y in group)
        leaf = counts.most_common(1)[0][0]
        if len(counts) == 1 or not names:
            return leaf
        options = []
        for i, feature in enumerate(names):
            left, right = [], []
            for row in group:
                (right if row[0][feature] else left).append(row)
            if left and right:
                options.append((cost(left) + cost(right), i, left, right))
        if not options:
            return leaf
        _, i, left, right = min(options)
        rest = names[:i] + names[i + 1 :]
        l, r = train(left, rest), train(right, rest)
        return l if l == r else [names[i], l, r]

    return train(rows, list(features))
