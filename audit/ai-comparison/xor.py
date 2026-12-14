from math import exp
from sys import argv


def sigmoid(x):
    if x >= 0:
        return 1 / (1 + exp(-x))
    e = exp(x)
    return e / (1 + e)


def dot(left, right):
    total = 0.0
    for a, b in zip(left, right):
        total = total + a * b
    return total


def hidden_layer(x, weights, bias):
    return [sigmoid(dot(row, x) + b) for row, b in zip(weights, bias)]


samples = [[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]]
labels = [0.0, 1.0, 1.0, 0.0]
hidden_weights = [[0.5, 0.5], [-0.5, -0.5]]
hidden_bias = [0.0, 0.0]
output_weights = [0.8, 0.8]
output_bias = 0.0
rate = 0.8
epochs = int(argv[1]) if len(argv) > 1 else 3000

for _ in range(epochs):
    for x, label in zip(samples, labels):
        hidden = hidden_layer(x, hidden_weights, hidden_bias)
        prediction = sigmoid(dot(hidden, output_weights) + output_bias)
        error = prediction - label
        for j in range(len(hidden)):
            # Backpropagate using the output weight before its update.
            delta = error * output_weights[j] * hidden[j] * (1 - hidden[j])
            for k in range(len(x)):
                hidden_weights[j][k] = hidden_weights[j][k] - rate * delta * x[k]
            hidden_bias[j] = hidden_bias[j] - rate * delta
            output_weights[j] = output_weights[j] - rate * error * hidden[j]
        output_bias = output_bias - rate * error

for x in samples:
    hidden = hidden_layer(x, hidden_weights, hidden_bias)
    prediction = sigmoid(dot(hidden, output_weights) + output_bias)
    print(f"{prediction:.9f}")
