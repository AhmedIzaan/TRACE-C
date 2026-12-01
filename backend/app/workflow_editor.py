"""Validation and presentation of editable permit workflows."""

import re

from . import custom_checks, jsonlogic, tasks, workflow, workflow_notify


def catalog():
    titles = {node["agent"]: node.get("title", node["agent"]) for key in workflow.template_keys()
              for node in workflow.template(key)["nodes"] if node["type"] == "agent"}
    return [{"id": key, "title": titles.get(key, key.replace("_", " ").capitalize()),
             "discipline": agent.discipline, "version": agent.version}
            for key, agent in sorted(workflow.agents.REGISTRY.items())]


def queues_for(session):
    return tasks.known_queues() | tasks.queue_members(session).keys()


def problems(graph, starter_key, queues=None, fields=()):
    """Check the editable subset before saving or publishing, with paths into the graph."""
    def error(path, message):
        return {"path": "/".join(filter(None, ("settings/workflow/graph", path))), "message": message}

    if starter_key not in workflow.EDITABLE_TEMPLATES:
        return [error("", "Choose one of the commercial starter workflows to edit its connections.")]
    starter = workflow.template(starter_key)
    if (not isinstance(graph, dict) or set(graph) != {"key", "name", "description", "nodes", "edges"}
            or any(graph[key] != starter[key] for key in ("key", "name", "description"))):
        return [error("", "The workflow needs its starter key, name, description, steps and connections.")]

    nodes, edges = graph["nodes"], graph["edges"]
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= workflow.MAX_NODES:
        return [error("nodes", f"Use between 1 and {workflow.MAX_NODES} steps.")]
    if not isinstance(edges, list) or len(edges) > workflow.MAX_NODES * (workflow.MAX_NODES - 1) // 2:
        return [error("edges", "Use a list of connections within the workflow step limit.")]

    errors, by_id, agent_ids = [], {}, set()
    queues = tasks.known_queues() if queues is None else queues
    human = {node["id"]: node for node in starter["nodes"] if node["type"] == "human"}
    for index, node in enumerate(nodes):
        path = f"nodes/{index}"
        if not isinstance(node, dict) or not isinstance(node.get("id"), str) or not re.fullmatch(r"[a-z0-9_]{1,60}", node["id"]):
            errors.append(error(path, "A step needs an ID of 1 to 60 lower-case letters, digits or underscores."))
            continue
        step_id, kind = node["id"], node.get("type")
        if step_id in by_id:
            errors.append(error(path + "/id", f"Step {step_id!r} appears twice."))
        by_id[step_id] = node
        if not isinstance(node.get("title"), str) or not 1 <= len(node["title"].strip()) <= 120:
            errors.append(error(path + "/title", "A step needs a title of 1 to 120 characters."))
        if kind == "agent" and set(node) == {"id", "type", "title", "agent"}:
            agent = node["agent"]
            if not isinstance(agent, str) or agent not in workflow.agents.REGISTRY or agent in agent_ids:
                errors.append(error(path + "/agent", "Choose a registered check and use it once per workflow."))
            else:
                agent_ids.add(agent)
        elif kind == "custom" and set(node) == {"id", "type", "title", "instruction", "reads"}:
            if not custom_checks.valid(node):
                errors.append(error(path, "Enter a custom check instruction of 1 to 2000 characters and select approved data."))
        elif kind == "notify" and set(node) == {"id", "type", "title", "target", "queue", "subject", "message"}:
            if node.get("target") == "queue" and node.get("queue") not in queues:
                errors.append(error(path + "/queue", "Select an existing review queue."))
            elif not workflow_notify.valid(node, queues):
                errors.append(error(path, "Enter a notification target, subject (1 to 200 characters), and message (1 to 2000 characters)."))
        elif kind == "human" and set(node) == {"id", "type", "title", "queue"}:
            if step_id not in human or node["title"] != human[step_id]["title"]:
                errors.append(error(path, "Keep the human review steps from the starter workflow."))
            if not isinstance(node["queue"], str) or node["queue"] not in queues:
                errors.append(error(path + "/queue", "Select an existing review queue."))
        elif kind == "condition" and set(node) == {"id", "type", "title", "rule"}:
            rule_errors = jsonlogic.check(node["rule"])
            errors.extend(error(path + "/rule", message) for message in rule_errors)
            if not rule_errors:
                errors.extend(error(path + "/rule", f"The condition reads {name!r}, which is not a field of the form.")
                              for name in sorted(jsonlogic.var_names(node["rule"]) - set(fields)))
        else:
            errors.append(error(path, "Use a registered check, custom AI check, notification, human review step, or condition."))
    if errors:
        return errors
    if not human.keys() <= {step_id for step_id, node in by_id.items() if node["type"] == "human"}:
        return [error("nodes", "Keep every human review step from the starter workflow.")]

    fixed = {(edge["from"], edge["to"]) for edge in starter["edges"] if edge["from"] in human}
    lead_steps = {target for _, target in fixed}
    pairs, gated = set(), set()
    for index, edge in enumerate(edges):
        path = f"edges/{index}"
        if (not isinstance(edge, dict) or set(edge) != {"from", "to"}
                or any(not isinstance(value, str) or value not in by_id for value in edge.values())):
            errors.append(error(path, "Connect two steps in the workflow."))
            continue
        pair = edge["from"], edge["to"]
        source, target = pair
        if source == target or pair in pairs:
            errors.append(error(path, "Each connection must be unique and go to a different step."))
        elif by_id[target]["type"] == "condition":
            errors.append(error(path, "A condition reads the form at the start of the workflow and cannot have an incoming connection."))
        elif by_id[source]["type"] == "condition":
            if by_id[target]["type"] not in ("agent", "custom", "notify"):
                errors.append(error(path, "A condition can only control automatic checks, custom AI checks, or notifications."))
            elif target in gated:
                errors.append(error(path, "A step can have only one condition."))
            gated.add(target)
        elif pair not in fixed and (source in human or target in lead_steps):
            errors.append(error(path, "Connect checks to other checks or to a reviewer. Keep the lead's review dependencies."))
        pairs.add(pair)
    if errors:
        return errors
    if not fixed <= pairs:
        errors.append(error("edges", "Keep each reviewer connected to the lead's review."))
    if workflow.validate(graph):
        errors.append(error("edges", "The connections form a loop. Remove a connection to break the loop."))
    sources = {source for source, _ in pairs}
    errors.extend(error(f"nodes/{index}", f"Connect {node['title']} to a check or reviewer.")
                  for index, node in enumerate(nodes) if node["type"] in ("agent", "custom") and node["id"] not in sources)
    errors.extend(error(f"nodes/{index}", "Connect the condition to an automatic check, custom AI check, or notification.")
                  for index, node in enumerate(nodes) if node["type"] == "condition" and node["id"] not in sources)
    return errors
