def bfs(graph, start_node):
    visited = set()
    queue = [start_node]

    while queue:
        node = queue.pop(0)
        if node not in visited:
            visited.add(node)
            print(node)

            for neighbor in graph[node]:
                if neighbor not in visited:
                    queue.append(neighbor)


def dfs(graph, start_node, visited=None):
    if visited is None:
        visited = set()

    if start_node not in visited:
        visited.add(start_node)
        print(start_node)

        for neighbor in graph[start_node]:
            dfs(graph, neighbor, visited)

# Example usage:
graph = {
    'A': ['B', 'C'],
    'B': ['D', 'E'],
    'C': ['F'],
    'D': [],
    'E': ['F'],
    'F': []
}

print("BFS traversal:")
bfs(graph, 'A')

print("DFS traversal:")
dfs(graph, 'A')