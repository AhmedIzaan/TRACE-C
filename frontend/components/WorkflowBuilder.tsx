"use client";

import { queueName } from "@/lib/format";
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Connection, type Node, type NodeProps } from "@xyflow/react";
import { useState } from "react";
import { Add, ArrowRight, Checkmark, Close, Compare, Task, TrashCan, UserAvatar } from "@/components/icons";
import { Checkbox, LoadError, Notice, Skeleton, Tag } from "@/components/ui";
import { api, type ConfigProblem, type WorkflowChoice, type WorkflowEdge, type WorkflowGraph, type WorkflowNode } from "@/lib/api";
import type { FieldSpec } from "@/lib/forms";
import { useApi } from "@/lib/useApi";
import WorkflowConditionRule, { defaultConditionValue } from "./WorkflowConditionRule";
import "@xyflow/react/dist/style.css";
import styles from "./workflow-builder.module.css";

type CanvasStep = Node<{ step: WorkflowNode; invalid: boolean }, "step">;
const edgeId = (edge: WorkflowEdge) => `${edge.from}-${edge.to}`;
const kindLabels = {agent: "Automatic check", human: "Human review", condition: "Condition", custom: "Custom AI check"};
const kindIcons = {agent: Task, human: UserAvatar, condition: Compare, custom: Task};
const kindLabel = (step: WorkflowNode) => kindLabels[step.type];
const displayQueue = (queue: string) => queueName(queue);
const cap = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function StepCard({ data, selected, isConnectable }: NodeProps<CanvasStep>) {
  const { step, invalid } = data;
  const Icon = kindIcons[step.type];
  return <div className={styles.step} data-kind={step.type} data-selected={selected} data-invalid={invalid}>
    {step.type !== "condition" && <Handle type="target" position={Position.Left} isConnectable={isConnectable} />}
    <span className={styles.kind}><Icon aria-hidden />{kindLabel(step)}</span>
    <strong>{step.title}</strong>
    {step.type === "human" && <small>{displayQueue(step.queue)} queue</small>}
    <Handle type="source" position={Position.Right} isConnectable={isConnectable && step.type !== "human"} />
  </div>;
}

const nodeTypes = { step: StepCard };

function positions(graph: WorkflowGraph) {
  const remaining = new Set(graph.nodes.map((node) => node.id));
  const predecessors = new Map(graph.nodes.map((node) => [node.id, new Set<string>()]));
  graph.edges.forEach(({ from, to }) => predecessors.get(to)?.add(from));
  const positions = new Map<string, { x: number; y: number }>();
  let x = 0;
  while (remaining.size) {
    const ready = [...remaining].filter((id) => ![...predecessors.get(id)!].some((from) => remaining.has(from)));
    // An unfinished draft can contain a loop. Keep its steps visible while it is repaired.
    const rank = ready.length ? ready : [...remaining];
    rank.forEach((id, i) => {
      positions.set(id, { x, y: (i - (rank.length - 1) / 2) * 80 });
      remaining.delete(id);
    });
    x += 278;
  }
  return positions;
}

export default function WorkflowBuilder({ permitKey, choice, formFields, disabled, onChange, problems }: {
  permitKey: string;
  choice: WorkflowChoice;
  formFields: Record<string, FieldSpec>;
  disabled: boolean;
  onChange: (choice: WorkflowChoice) => void;
  problems: ConfigProblem[];
}) {
  const [initial] = useState(() => choice.graph ? { template: choice.template } : choice);
  const preview = useApi(`workflow-preview:${permitKey}:${JSON.stringify(initial)}`, () => api.workflowPreview(permitKey, initial));
  const [selectedId, setSelectedId] = useState<string>();
  const [palette, setPalette] = useState(false);
  const [inspector, setInspector] = useState(false);
  const [targetId, setTargetId] = useState("");
  const [notice, setNotice] = useState("");
  if (preview.error && !preview.data) return <LoadError what="the workflow" message={preview.error} onRetry={preview.reload} />;
  if (!preview.data) return <Skeleton h={450} />;

  const graph = choice.graph ?? {
    ...preview.data.graph,
    nodes: preview.data.graph.nodes.map((node) => node.type === "human" && choice.queues?.[node.id]
      ? { ...node, queue: choice.queues[node.id] } : node),
  };
  const canEdit = !disabled && preview.data.editable;
  const { catalog, queues } = preview.data;
  const byId = new Map(graph.nodes.map((node) => [node.id, node]));
  const selected = byId.get(selectedId ?? "") ?? graph.nodes[0];
  const agent = selected.type === "agent" ? catalog.find((item) => item.id === selected.agent) : undefined;
  const connections = graph.edges.filter(({ from, to }) => from === selected.id || to === selected.id);
  const protectedTargets = new Set(graph.edges.filter(({ from }) => byId.get(from)?.type === "human").map(({ to }) => to));
  const gatedTargets = new Set(graph.edges.filter(({ from }) => byId.get(from)?.type === "condition").map(({ to }) => to));
  const conditionFields = Object.entries(formFields).filter(([, spec]) => ["boolean", "string", "number", "integer"].includes(spec.type));
  const firstField = conditionFields.find(([, spec]) => spec.type === "boolean") ?? conditionFields[0];
  const graphPath = "settings/workflow/graph";
  const invalidNodes = new Set(problems.map(({ path }) => path.match(/^settings\/workflow\/graph\/nodes\/(\d+)/)?.[1]));
  const invalidEdges = new Set(problems.map(({ path }) => path.match(/^settings\/workflow\/graph\/edges\/(\d+)/)?.[1]));
  const invalidConnections = problems.some(({ path }) => path === `${graphPath}/edges`);
  const layout = positions(graph);
  const label = (id: string) => byId.get(id)?.title ?? id;
  const replace = (next: Partial<Pick<WorkflowGraph, "nodes" | "edges">>) => onChange({ template: graph.key, graph: { ...graph, ...next } });
  const select = (id: string) => { setSelectedId(id); setTargetId(""); setPalette(false); setInspector(true); };
  function canConnect(from: string, to: string) {
    if (!canEdit || from === to || graph.edges.some((edge) => edge.from === from && edge.to === to)) return false;
    const source = byId.get(from)?.type;
    const target = byId.get(to)?.type;
    if (source === "condition") return (target === "agent" || target === "custom") && !gatedTargets.has(to);
    return (source === "agent" || source === "custom") && (target === "agent" || target === "custom" || target === "human") && !protectedTargets.has(to);
  }

  function connect(from: string, to: string) {
    if (!canConnect(from, to)) return;
    replace({ edges: [...graph.edges, { from, to }] });
    setTargetId("");
    setNotice(`${label(from)} connected to ${label(to)}.`);
  }

  function addCheck(item: typeof catalog[number]) {
    const id = item.id;
    replace({ nodes: [...graph.nodes, { id, title: item.title, type: "agent", agent: item.id }] });
    setPalette(false);
    select(id);
    setNotice(`${item.title} added. Connect it to another step.`);
  }

  function addCustom() {
    const id = `custom_${crypto.randomUUID().replaceAll("-", "")}`;
    replace({ nodes: [...graph.nodes, { id, type: "custom", title: "Custom AI check", instruction: "", reads: ["facts"] }] });
    select(id);
    setNotice("Custom AI check added. Set its instruction and connect it to another step.");
  }

  function addCondition() {
    if (!firstField) return;
    let number = 1;
    while (byId.has(`condition_${number}`) || catalog.some((item) => item.id === `condition_${number}`)) number++;
    const id = `condition_${number}`;
    const [key, field] = firstField;
    replace({ nodes: [...graph.nodes, { id, type: "condition", title: `Condition ${number}`, rule: { "==": [{ var: key }, defaultConditionValue(field)] } }] });
    select(id);
    setNotice(`Condition ${number} added. Choose a form answer and connect an automatic check.`);
  }

  function changeQueue(queue: string) {
    if (choice.graph) {
      replace({ nodes: graph.nodes.map((node) => node.type === "human" && node.id === selected.id ? { ...node, queue } : node) });
    } else {
      onChange({ ...choice, queues: { ...choice.queues, [selected.id]: queue } });
    }
  }

  return <section className={styles.builder} aria-label="Workflow canvas editor">
    {!preview.data.editable && <Notice tone="blue" title="Starter preview">Change house workflow settings in the Review workflow tab.</Notice>}
    <div className={styles.toolbar}>
      <div><h2>{graph.name}</h2><p className="helper">{graph.nodes.length} steps · {graph.edges.length} connections</p></div>
      <div className={styles.tools}>
        <button className={`btn btn--tertiary btn--sm ${styles.paletteToggle}`} aria-expanded={palette} onClick={() => { setPalette(!palette); setInspector(false); }}>Check library</button>
        <button className={`btn btn--tertiary btn--sm ${styles.inspectorToggle}`} aria-expanded={inspector} onClick={() => { setInspector(!inspector); setPalette(false); }}>Step details</button>
      </div>
    </div>
    <span className="sr-only" role="status">{notice}</span>
    <div className={styles.workspace}>
      <aside className={styles.palette} data-open={palette} aria-label="Check library">
        <div className={styles.panelHead}><h3>Check library</h3><button className={`btn btn--ghost btn--sm ${styles.paletteToggle}`} aria-label="Close check library" onClick={() => setPalette(false)}><Close aria-hidden /></button></div>
        <ul>
          {preview.data.editable && <li><button className={styles.libraryItem} disabled={!canEdit || !firstField || graph.nodes.length >= 100} onClick={addCondition}>
            <Compare aria-hidden /><span>Add condition<small>Use a form answer</small></span><Add aria-hidden />
          </button></li>}
          {preview.data.editable && <li><button className={styles.libraryItem} disabled={!canEdit || graph.nodes.length >= 100} onClick={addCustom}>
            <Task aria-hidden /><span>Add custom AI check<small>Review extracted data</small></span><Add aria-hidden />
          </button></li>}
          {catalog.map((item) => {
          const used = graph.nodes.some((node) => node.type === "agent" && node.agent === item.id);
          return <li key={item.id}><button className={styles.libraryItem} disabled={!canEdit || used || byId.has(item.id)} onClick={() => addCheck(item)}>
            <Task aria-hidden /><span>{item.title}<small>{cap(item.discipline)}</small></span>{used ? <Checkmark aria-label="Added" /> : <Add aria-hidden />}
          </button></li>;
        })}</ul>
      </aside>
      <div className={styles.canvas}>
        <ReactFlow<CanvasStep>
          aria-label="Workflow dependency graph"
          nodes={graph.nodes.map((step, index) => ({ id: step.id, type: "step", data: { step, invalid: invalidNodes.has(String(index)) }, position: layout.get(step.id)!, selected: step.id === selected.id, ariaLabel: `${step.title}, ${kindLabel(step)}` }))}
          edges={graph.edges.map((edge, index) => {
            const invalid = invalidConnections || invalidEdges.has(String(index));
            const color = invalid ? "var(--red-ink)" : "var(--ink-helper)";
            const conditional = byId.get(edge.from)?.type === "condition";
            return { id: edgeId(edge), source: edge.from, target: edge.to, type: "smoothstep", markerEnd: { type: MarkerType.ArrowClosed, color }, style: { stroke: color, strokeWidth: 1.5 },
              ...(conditional ? { label: "If matched", labelShowBg: true } : {}),
              ariaLabel: conditional ? `${label(edge.to)} runs if ${label(edge.from)} matches` : `${label(edge.from)} before ${label(edge.to)}` };
          })}
          nodeTypes={nodeTypes}
          nodesDraggable={false}
          nodesConnectable={canEdit}
          edgesReconnectable={false}
          deleteKeyCode={null}
          onNodeClick={(_, node) => select(node.id)}
          isValidConnection={({ source, target }) => canConnect(source, target)}
          onConnect={({ source, target }: Connection) => connect(source, target)}
          onPaneClick={() => setPalette(false)}
          fitView
          fitViewOptions={{ padding: 0.12, maxZoom: 1 }}
          minZoom={0.25}
          maxZoom={1.5}
        >
          <Background gap={18} size={1} color="var(--hairline)" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <aside className={styles.inspector} data-open={inspector} aria-label="Step details">
        <div className={styles.panelHead}><h3>Step details</h3><button className={`btn btn--ghost btn--sm ${styles.inspectorToggle}`} aria-label="Close step details" onClick={() => setInspector(false)}><Close aria-hidden /></button></div>
        <label className="field"><span className="field__label">Selected step</span><select className="select" value={selected.id} onChange={(event) => select(event.target.value)}>
          {graph.nodes.map((node) => <option key={node.id} value={node.id}>{node.title}</option>)}
        </select></label>
        <div><Tag tone={selected.type === "human" ? "green" : "blue"}>{kindLabel(selected)}</Tag><p className={`helper ${styles.stepId}`}>{selected.id}</p></div>
        {agent && <p className="helper">{agent.discipline} · check v{agent.version}</p>}
        {selected.type === "human" && <label className="field"><span className="field__label">Review queue</span><select className="select" value={selected.queue} disabled={!canEdit} onChange={(event) => changeQueue(event.target.value)}>
          {(!queues.includes(selected.queue) ? [...queues, selected.queue] : queues).map((queue) => <option key={queue} value={queue}>{displayQueue(queue)}</option>)}
        </select></label>}
        {selected.type === "custom" && <>
          <label className="field"><span className="field__label">Check name</span>
            <input className="input" value={selected.title} maxLength={120} disabled={!canEdit}
              onChange={(event) => replace({ nodes: graph.nodes.map((node) => node.id === selected.id ? { ...selected, title: event.target.value } : node) })} />
          </label>
          <label className="field"><span className="field__label">Review instruction</span>
            <textarea className="textarea" rows={4} value={selected.instruction} maxLength={2000} disabled={!canEdit}
              onChange={(event) => replace({ nodes: graph.nodes.map((node) => node.id === selected.id ? { ...selected, instruction: event.target.value } : node) })} />
          </label>
          <div className="field" role="group" aria-labelledby="custom-reads-label">
            <span id="custom-reads-label" className="field__label">Data the check can read</span>
            <div className={styles.readChecks}>
              {Object.entries({ sheets: "Sheet metadata", facts: "Extracted facts", references: "Drawing references" }).map(([key, title]) =>
                <Checkbox key={key} label={title} checked={selected.reads.includes(key)} disabled={!canEdit}
                  onChange={() => {
                    if (!canEdit) return;
                    const checked = !selected.reads.includes(key);
                    const reads = checked ? [...selected.reads, key] : selected.reads.filter((read) => read !== key);
                    replace({ nodes: graph.nodes.map((node) => node.id === selected.id ? { ...selected, reads } : node) });
                  }} />)}
            </div>
          </div>
        </>}
        {selected.type === "condition" && <>
          <label className="field"><span className="field__label">Condition name</span>
            <input className="input" value={selected.title} maxLength={120} disabled={!canEdit}
              onChange={(event) => replace({ nodes: graph.nodes.map((node) => node.id === selected.id ? { ...selected, title: event.target.value } : node) })} />
          </label>
          <WorkflowConditionRule fields={conditionFields} rule={selected.rule} disabled={!canEdit}
            onChange={(rule) => replace({ nodes: graph.nodes.map((node) => node.id === selected.id ? { ...selected, rule } : node) })} />
        </>}
        <div className={styles.dependencies}>
          <h4>Dependencies</h4>
          {connections.length === 0 && <p className="helper">No connections.</p>}
          <ul>{connections.map((edge) => <li key={edgeId(edge)}><span>{byId.get(edge.from)?.type === "condition"
            ? (edge.to === selected.id ? `If ${label(edge.from)} matches` : `Controls ${label(edge.to)}`)
            : (edge.to === selected.id ? "After " + label(edge.from) : "Before " + label(edge.to))}</span>
            {canEdit && byId.get(edge.from)?.type !== "human" && <button className="btn btn--ghost btn--sm" aria-label={`Remove connection from ${label(edge.from)} to ${label(edge.to)}`} onClick={() => replace({ edges: graph.edges.filter((item) => edgeId(item) !== edgeId(edge)) })}><Close aria-hidden /></button>}
          </li>)}</ul>
        </div>
        {canEdit && selected.type !== "human" && <>
          <label className="field"><span className="field__label">{selected.type === "condition" ? "Control check" : "Connect before"}</span><select className="select" value={targetId} onChange={(event) => setTargetId(event.target.value)}>
            <option value="">Select a step</option>
            {graph.nodes.filter((node) => canConnect(selected.id, node.id))
              .map((node) => <option key={node.id} value={node.id}>{node.title}</option>)}
          </select></label>
          <button className="btn btn--tertiary btn--sm" disabled={!targetId} onClick={() => connect(selected.id, targetId)}>Connect <ArrowRight aria-hidden /></button>
          <button className="btn btn--ghost btn--sm" onClick={() => {
            replace({ nodes: graph.nodes.filter(({ id }) => id !== selected.id), edges: graph.edges.filter(({ from, to }) => from !== selected.id && to !== selected.id) });
            setTargetId("");
            setNotice(`${selected.title} removed.`);
          }}><TrashCan aria-hidden /> {selected.type === "condition" ? "Remove condition" : "Remove check"}</button>
        </>}
      </aside>
    </div>
  </section>;
}
