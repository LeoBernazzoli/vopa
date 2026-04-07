"""
Cycle detection for ontology relations.

Detects cycles in prerequisiteOf and partOf relations to ensure graph integrity.
"""

from dataclasses import dataclass
from typing import Dict, List, Set, Tuple


@dataclass
class CycleValidationResult:
    """Result of cycle validation."""

    has_cycles: bool
    cycles: List[List[str]]  # Each cycle is a list of entity IDs forming a loop
    relation_type: str  # e.g., "prerequisiteOf" or "partOf"

    def __str__(self) -> str:
        if not self.has_cycles:
            return f"No cycles detected in {self.relation_type}"
        cycle_strs = [" -> ".join(cycle + [cycle[0]]) for cycle in self.cycles]
        return f"{len(self.cycles)} cycle(s) in {self.relation_type}: {'; '.join(cycle_strs)}"


class CycleValidator:
    """
    Validates that prerequisiteOf and partOf relations form a DAG (no cycles).

    Uses depth-first search to detect cycles in directed graphs.
    """

    def __init__(self):
        pass

    def validate_prerequisite_cycles(
        self,
        relations: List[Tuple[str, str]]
    ) -> CycleValidationResult:
        """
        Detect cycles in prerequisiteOf relations.

        Args:
            relations: List of (source_id, target_id) tuples representing
                      "source prerequisiteOf target" (i.e., target requires source)

        Returns:
            CycleValidationResult with cycle information
        """
        return self._detect_cycles(relations, "prerequisiteOf")

    def validate_part_of_cycles(
        self,
        relations: List[Tuple[str, str]]
    ) -> CycleValidationResult:
        """
        Detect cycles in partOf relations.

        Args:
            relations: List of (source_id, target_id) tuples representing
                      "source partOf target" (i.e., source is contained in target)

        Returns:
            CycleValidationResult with cycle information
        """
        return self._detect_cycles(relations, "partOf")

    def _detect_cycles(
        self,
        relations: List[Tuple[str, str]],
        relation_type: str
    ) -> CycleValidationResult:
        """
        Detect cycles using DFS with three states: WHITE (unvisited), GRAY (visiting), BLACK (done).

        Args:
            relations: List of (source, target) edges
            relation_type: Name of the relation for reporting

        Returns:
            CycleValidationResult
        """
        # Build adjacency list
        graph: Dict[str, List[str]] = {}
        all_nodes: Set[str] = set()

        for source, target in relations:
            all_nodes.add(source)
            all_nodes.add(target)
            if source not in graph:
                graph[source] = []
            graph[source].append(target)

        # Track node states
        WHITE = 0  # Unvisited
        GRAY = 1   # Currently visiting (in DFS stack)
        BLACK = 2  # Finished visiting

        state: Dict[str, int] = {node: WHITE for node in all_nodes}
        parent: Dict[str, str] = {}
        cycles: List[List[str]] = []

        def dfs(node: str, path: List[str]) -> None:
            """DFS to detect cycles."""
            state[node] = GRAY
            path.append(node)

            for neighbor in graph.get(node, []):
                if state[neighbor] == WHITE:
                    parent[neighbor] = node
                    dfs(neighbor, path)
                elif state[neighbor] == GRAY:
                    # Back edge found - cycle detected
                    # Extract cycle from path
                    cycle_start = path.index(neighbor)
                    cycle = path[cycle_start:] + [neighbor]
                    cycles.append(cycle)

            path.pop()
            state[node] = BLACK

        # Run DFS from all unvisited nodes
        for node in all_nodes:
            if state[node] == WHITE:
                dfs(node, [])

        # Remove duplicate cycles (same cycle detected from different starting points)
        unique_cycles = []
        seen_cycle_sets = []
        for cycle in cycles:
            cycle_set = set(cycle[:-1])  # Exclude duplicate of first node at end
            if cycle_set not in seen_cycle_sets:
                seen_cycle_sets.append(cycle_set)
                unique_cycles.append(cycle[:-1])  # Store without duplicate

        return CycleValidationResult(
            has_cycles=len(unique_cycles) > 0,
            cycles=unique_cycles,
            relation_type=relation_type
        )
