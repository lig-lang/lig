def step(n):
    return n + 1


i = 0
s = 0
while i < 50000:
    s = s + step(i)
    i = i + 1
print(s)
