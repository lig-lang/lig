a = list(range(128))
b = list(range(1, 129))
turn = 0
total = 0
while turn < 600:
    for i in list(range(128)):
        total = total + a[i] * b[i]
    turn = turn + 1
print(total)
