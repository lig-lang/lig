import csv
import math
import sys
from pathlib import Path


CLASSES = {"Iris-setosa": 0, "Iris-versicolor": 1, "Iris-virginica": 2}


def shuffle(values, seed):
    result = list(values)
    space = 2147483646
    state = seed % space + 1
    for i in range(len(result) - 1, 0, -1):
        size = i + 1
        limit = space - space % size
        state = state * 48271 % 2147483647
        while state - 1 >= limit:
            state = state * 48271 % 2147483647
        j = (state - 1) % size
        result[i], result[j] = result[j], result[i]
    return result


def split_rows(path):
    test_indices = [set(shuffle(range(50), 42 + k)[:10]) for k in range(3)]
    seen = [0, 0, 0]
    train, test = [], []
    with path.open(newline="", encoding="utf-8") as data:
        for row in csv.reader(data):
            features = [1.0, *map(float, row[:4])]
            label = CLASSES[row[4]]
            group = test if seen[label] in test_indices[label] else train
            group.append((features, label))
            seen[label] += 1
    return train, test


def normalize(train, test):
    for j in range(1, 5):
        center = sum(features[j] for features, _ in train) / len(train)
        variance = sum((features[j] - center) ** 2 for features, _ in train) / len(train)
        scale = math.sqrt(variance)
        for features, _ in train + test:
            features[j] = (features[j] - center) / scale


def matvec(matrix, vector):
    return [sum(a * b for a, b in zip(row, vector)) for row in matrix]


def softmax(scores):
    peak = max(scores)
    weights = [math.exp(score - peak) for score in scores]
    normalizer = sum(weights)
    return [weight / normalizer for weight in weights]


def crossentropy(scores, label):
    peak = max(scores)
    normalizer = sum(math.exp(score - peak) for score in scores)
    return peak - scores[label] + math.log(normalizer)


def fit(train):
    weights = [[0.0] * 5 for _ in range(3)]
    for _ in range(120):
        gradient = [[0.0] * 5 for _ in range(3)]
        for features, label in train:
            probabilities = softmax(matvec(weights, features))
            for k in range(3):
                residual = probabilities[k] - (k == label)
                for j in range(5):
                    gradient[k][j] += residual * features[j]
        for k in range(3):
            for j in range(5):
                weights[k][j] -= 0.15 * gradient[k][j] / len(train)
    return weights


def main(path):
    train, test = split_rows(path)
    normalize(train, test)
    weights = fit(train)
    correct = 0
    loss = 0.0
    confusion = [[0] * 3 for _ in range(3)]
    for features, label in test:
        scores = matvec(weights, features)
        prediction = scores.index(max(scores))
        loss += crossentropy(scores, label)
        confusion[label][prediction] += 1
        correct += prediction == label

    print(f"train: {len(train)}")
    print(f"test correct: {correct} / {len(test)}")
    print(f"test crossentropy: {loss / len(test):.6f}")
    print("confusion:")
    for row in confusion:
        print(row)


if __name__ == "__main__":
    default = Path(__file__).with_name("iris.csv")
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
