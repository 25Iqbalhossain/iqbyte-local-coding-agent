# C:/Users/25ikb/OneDrive/Desktop/Local-coding-agent/examples/graph_algorithms.py

import os


class Graph:
    def __init__(self, directed=False):
        self.graph = {}
        self.directed = directed

    def add_vertex(self, vertex):
        if vertex not in self.graph:
            self.graph[vertex] = []

    def add_edge(self, u, v, weight=1):
        if u in self.graph and v in self.graph:
            self.graph[u].append((v, weight))
            if not self.directed:
                self.graph[v].append((u, weight))

    def bfs(self, start_vertex):
        visited = set()
        queue = [start_vertex]
        while queue:
            vertex = queue.pop(0)
            if vertex not in visited:
                print(vertex, end=" ")
                visited.add(vertex)
                for neighbor, _ in self.graph[vertex]:
                    if neighbor not in visited:
                        queue.append(neighbor)

    def dfs(self, start_vertex):
        visited = set()
        stack = [start_vertex]
        while stack:
            vertex = stack.pop()
            if vertex not in visited:
                print(vertex, end=" ")
                visited.add(vertex)
                for neighbor, _ in self.graph[vertex]:
                    if neighbor not in visited:
                        stack.append(neighbor)


# Example usage
if __name__ == "__main__":
    # Create the directory if necessary
    os.makedirs("examples", exist_ok=True)

    # Create a graph
    graph = Graph(directed=False)

    # Add vertices
    graph.add_vertex("A")
    graph.add_vertex("B")
    graph.add_vertex("C")
    graph.add_vertex("D")

    # Add edges
    graph.add_edge("A", "B")
    graph.add_edge("A", "C")
    graph.add_edge("B", "D")
    graph.add_edge("C", "D")

    # Run BFS
    print("BFS traversal starting from A:")
    graph.bfs("A")

    # Run DFS
    print("\nDFS traversal starting from A:")
    graph.dfs("A")
