# tas binaire min pour Dijkstra, fait a la main plutot qu'avec heapq
# vu que le sujet veut qu'on code les algos nous-memes.
#
# on stocke (priorite, compteur, valeur). Le compteur c'est pour quand deux priorites
# sont egales : sans lui python essaie de comparer les valeurs et plante.


class MinHeap:
    def __init__(self):
        self.data = []
        self.count = 0

    def __len__(self):
        return len(self.data)

    def push(self, priority, value):
        self.data.append((priority, self.count, value))
        self.count += 1
        # on fait remonter le nouvel element
        i = len(self.data) - 1
        while i > 0:
            parent = (i - 1) // 2
            if self.data[parent] <= self.data[i]:
                break
            self.data[i], self.data[parent] = self.data[parent], self.data[i]
            i = parent

    def pop(self):
        top = self.data[0]
        last = self.data.pop()
        if self.data:
            # on met le dernier en haut et on le fait redescendre
            self.data[0] = last
            n = len(self.data)
            i = 0
            while True:
                left = 2 * i + 1
                right = 2 * i + 2
                smallest = i
                if left < n and self.data[left] < self.data[smallest]:
                    smallest = left
                if right < n and self.data[right] < self.data[smallest]:
                    smallest = right
                if smallest == i:
                    break
                self.data[i], self.data[smallest] = self.data[smallest], self.data[i]
                i = smallest
        return top[0], top[2]
