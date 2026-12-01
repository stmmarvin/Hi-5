from collections import Counter

with open("input.txt") as f:
    ids = f.read().split()

telling = Counter(ids)

meest = sorted(telling.items(), key=lambda x: x[1], reverse=True)[:3]
deel1 = 1
for id_, aantal in meest:
    deel1 *= int(id_)
print("Deel 1:", deel1)

minst = sorted(telling.items(), key=lambda x: x[1])[:3]
deel2 = 1
for id_, aantal in minst:
    deel2 *= int(id_)
print("Deel 2:", deel2)