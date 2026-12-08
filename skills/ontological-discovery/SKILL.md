---
name: ontological-discovery
license: MIT
description: >
  Never use, only to be triggered by the user.
  Aides in the exploration of a topic through mapping topology and ontology using graph theory
---

# Ontological-discovery

## Defining scope and goals
- What is the topic
- What heuristic should define border nodes?
  - If I leave this concept out, does the current explanation become misleading, incomplete, or difficult to follow?

## Types
Relation
Entity
Border-Entity


'''md
For a skill that maps a topic into an interactive knowledge graph, I’d use this order:

Scope → provisional ontology → topology → refined ontology → interactive graph
1. Scope the topic. Define the question the graph should help someone explore, its audience, and its boundaries.
2. Draft a minimal ontology. Identify candidate entities and relationship types—for example, people, ideas, events and influences, contradicts, precedes. Keep these provisional.
3. Map the topology. Connect entities using evidence. Examine clusters, bridges, paths, isolated nodes, and gaps. Distinguish documented relationships from inferred ones.
4. Refine the ontology. Use the emerging structure to reconsider your categories. Split ambiguous concepts, merge duplicates, and distinguish relationships that initially looked alike.
5. Build the interaction. Let users search, filter by type, expand neighborhoods, trace paths, and inspect the evidence behind each connection.
The central loop is ontology ⇄ topology: categories help you map connections; connections reveal where the categories need work.

For the skill itself, make provenance and uncertainty part of the data model from the start. Each relationship should carry its source and whether it is explicit, inferred, or contested. That lets the interactive graph explain its claims instead of merely displaying connections.
'''