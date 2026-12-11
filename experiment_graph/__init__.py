"""The experiment lifecycle on agentgraph (vendored in graph/), with every gate as code.

    coordinator -> proposer -> human approval -> implementer -> job -> verifier -> finisher

See ``graph.build`` for the nodes and edges, ``gates`` for what each wrapper
enforces, ``registry`` for the record of successful experiments, and
``reflect`` for the after-action proposal.
"""
