import { useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import { Maximize2, Minimize2, RotateCcw, Tag, ZoomIn, ZoomOut } from 'lucide-react';
import type { SubgraphEdge, SubgraphNode, SubgraphPayload } from '../types/api';

interface InteractiveEntityGraphProps {
  graphKey: string;
  subgraph: SubgraphPayload;
  heightClass?: string;
}

interface PositionedNode extends SubgraphNode {
  x: number;
  y: number;
}

interface GraphViewState {
  positions: Record<string, { x: number; y: number }>;
  pan: { x: number; y: number };
  zoom: number;
}

interface DragSession {
  mode: 'node' | 'pan';
  nodeId?: string;
  startClientX: number;
  startClientY: number;
  origX: number;
  origY: number;
  scale: number;
  zoom: number;
  moved: boolean;
}

const VIEW_WIDTH = 560;
const VIEW_HEIGHT = 270;

function nodeColor(node: SubgraphNode): { fill: string; stroke: string; text: string } {
  if (node.is_flagged) {
    return { fill: '#4c0519', stroke: '#f43f5e', text: '#fecdd3' };
  }
  if (node.is_target) {
    return { fill: '#1e1b4b', stroke: '#818cf8', text: '#e0e7ff' };
  }
  if (node.node_type === 'device' || node.node_type === 'ip') {
    return node.degree >= 2
      ? { fill: '#451a03', stroke: '#f59e0b', text: '#fde68a' }
      : { fill: '#0f172a', stroke: '#38bdf8', text: '#bae6fd' };
  }
  if (node.node_type === 'counterparty') {
    return { fill: '#042f2e', stroke: '#2dd4bf', text: '#ccfbf1' };
  }
  return { fill: '#1e293b', stroke: '#64748b', text: '#cbd5e1' };
}

function computeBasePositions(nodes: SubgraphNode[]): Record<string, { x: number; y: number }> {
  const cx = VIEW_WIDTH / 2;
  const cy = VIEW_HEIGHT / 2;

  const targets = nodes.filter((n) => n.is_target);
  const directInfra = nodes.filter((n) => !n.is_target && (n.node_type === 'device' || n.node_type === 'ip'));
  const counterparties = nodes.filter((n) => !n.is_target && n.node_type === 'counterparty');
  const peers = nodes.filter((n) => !n.is_target && (n.node_type === 'customer' || n.node_type === 'account'));

  const positions: Record<string, { x: number; y: number }> = {};

  targets.forEach((n, idx) => {
    positions[n.id] = {
      x: cx - (targets.length - 1) * 35 + idx * 70,
      y: cy,
    };
  });

  const placeArc = (
    items: SubgraphNode[],
    radiusX: number,
    radiusY: number,
    startAngle: number,
    endAngle: number,
  ) => {
    const count = items.length;
    items.forEach((n, idx) => {
      const t = count === 1 ? 0.5 : idx / (count - 1);
      const angle = startAngle + t * (endAngle - startAngle);
      positions[n.id] = {
        x: cx + Math.cos(angle) * radiusX,
        y: cy + Math.sin(angle) * radiusY,
      };
    });
  };

  placeArc(directInfra, 135, 95, -Math.PI * 0.85, -Math.PI * 0.15);
  placeArc(counterparties, 175, 95, Math.PI * 0.15, Math.PI * 0.85);
  placeArc(peers, 235, 108, -Math.PI * 0.92, Math.PI * 0.92);

  nodes.forEach((n, idx) => {
    if (!positions[n.id]) {
      const angle = (idx / Math.max(nodes.length, 1)) * Math.PI * 2;
      positions[n.id] = {
        x: cx + Math.cos(angle) * 190,
        y: cy + Math.sin(angle) * 100,
      };
    }
  });

  return positions;
}

const DEFAULT_VIEW: GraphViewState = {
  positions: {},
  pan: { x: 0, y: 0 },
  zoom: 1,
};

export function InteractiveEntityGraph({
  graphKey,
  subgraph,
  heightClass = 'h-64',
}: InteractiveEntityGraphProps) {
  const [viewByKey, setViewByKey] = useState<Record<string, GraphViewState>>({});
  const [selectedByKey, setSelectedByKey] = useState<Record<string, string | null>>({});
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [showAllEdgeLabels, setShowAllEdgeLabels] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);

  const dragRef = useRef<DragSession | null>(null);

  const viewState = viewByKey[graphKey] ?? DEFAULT_VIEW;
  const selectedNodeId = selectedByKey[graphKey] ?? null;
  const activeFocusId = hoveredNodeId ?? selectedNodeId;

  const basePositions = useMemo(() => computeBasePositions(subgraph.nodes), [subgraph.nodes]);

  const positionedNodes = useMemo<PositionedNode[]>(() => {
    return subgraph.nodes.map((n) => {
      const pos = viewState.positions[n.id] ?? basePositions[n.id] ?? { x: VIEW_WIDTH / 2, y: VIEW_HEIGHT / 2 };
      return { ...n, x: pos.x, y: pos.y };
    });
  }, [subgraph.nodes, viewState.positions, basePositions]);

  const nodeById = useMemo(() => {
    const map: Record<string, PositionedNode> = {};
    for (const n of positionedNodes) {
      map[n.id] = n;
    }
    return map;
  }, [positionedNodes]);

  const connectedEdges = useMemo(() => {
    return subgraph.edges.filter((e) => nodeById[e.source] && nodeById[e.target]);
  }, [subgraph.edges, nodeById]);

  const { connectedNodeIds, incidentEdgeIndexes } = useMemo(() => {
    const nodeIds = new Set<string>();
    const edgeIdxs = new Set<number>();
    if (!activeFocusId) {
      return { connectedNodeIds: nodeIds, incidentEdgeIndexes: edgeIdxs };
    }
    nodeIds.add(activeFocusId);
    connectedEdges.forEach((edge, idx) => {
      if (edge.source === activeFocusId || edge.target === activeFocusId) {
        edgeIdxs.add(idx);
        nodeIds.add(edge.source);
        nodeIds.add(edge.target);
      }
    });
    return { connectedNodeIds: nodeIds, incidentEdgeIndexes: edgeIdxs };
  }, [activeFocusId, connectedEdges]);

  const inspectedNode = (selectedNodeId ? nodeById[selectedNodeId] : null) ?? (hoveredNodeId ? nodeById[hoveredNodeId] : null);

  const inspectedConnections = useMemo(() => {
    if (!inspectedNode) return [] as { edge: SubgraphEdge; neighbor: PositionedNode; direction: 'out' | 'in' }[];
    const items: { edge: SubgraphEdge; neighbor: PositionedNode; direction: 'out' | 'in' }[] = [];
    for (const edge of connectedEdges) {
      if (edge.source === inspectedNode.id && nodeById[edge.target]) {
        items.push({ edge, neighbor: nodeById[edge.target], direction: 'out' });
      } else if (edge.target === inspectedNode.id && nodeById[edge.source]) {
        items.push({ edge, neighbor: nodeById[edge.source], direction: 'in' });
      }
    }
    return items;
  }, [inspectedNode, connectedEdges, nodeById]);

  const updateView = (updater: (prev: GraphViewState) => GraphViewState) => {
    setViewByKey((prev) => ({
      ...prev,
      [graphKey]: updater(prev[graphKey] ?? DEFAULT_VIEW),
    }));
  };

  const getScale = (svgEl: SVGSVGElement): number => {
    const rect = svgEl.getBoundingClientRect();
    const scale = Math.min(rect.width / VIEW_WIDTH, rect.height / VIEW_HEIGHT);
    return scale > 0 ? scale : 1;
  };

  const handleCanvasPointerDown = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const svgEl = e.currentTarget;
    svgEl.setPointerCapture(e.pointerId);
    dragRef.current = {
      mode: 'pan',
      startClientX: e.clientX,
      startClientY: e.clientY,
      origX: viewState.pan.x,
      origY: viewState.pan.y,
      scale: getScale(svgEl),
      zoom: viewState.zoom,
      moved: false,
    };
  };

  const handleNodePointerDown = (node: PositionedNode, e: ReactPointerEvent<SVGGElement>) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    const svgEl = e.currentTarget.ownerSVGElement;
    if (!svgEl) return;
    svgEl.setPointerCapture(e.pointerId);
    dragRef.current = {
      mode: 'node',
      nodeId: node.id,
      startClientX: e.clientX,
      startClientY: e.clientY,
      origX: node.x,
      origY: node.y,
      scale: getScale(svgEl),
      zoom: viewState.zoom,
      moved: false,
    };
  };

  const handlePointerMove = (e: ReactPointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const dxPx = e.clientX - drag.startClientX;
    const dyPx = e.clientY - drag.startClientY;
    if (!drag.moved && Math.hypot(dxPx, dyPx) > 3) {
      drag.moved = true;
    }
    if (!drag.moved) return;

    if (drag.mode === 'node' && drag.nodeId) {
      const targetId = drag.nodeId;
      const nextX = drag.origX + dxPx / (drag.scale * drag.zoom);
      const nextY = drag.origY + dyPx / (drag.scale * drag.zoom);
      updateView((prev) => ({
        ...prev,
        positions: {
          ...prev.positions,
          [targetId]: { x: nextX, y: nextY },
        },
      }));
    } else if (drag.mode === 'pan') {
      const nextPanX = drag.origX + dxPx / drag.scale;
      const nextPanY = drag.origY + dyPx / drag.scale;
      updateView((prev) => ({
        ...prev,
        pan: { x: nextPanX, y: nextPanY },
      }));
    }
  };

  const handlePointerUp = (e: ReactPointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    if (!drag) return;

    if (drag.mode === 'node' && drag.nodeId) {
      const clickedId = drag.nodeId;
      setSelectedByKey((prev) => ({
        ...prev,
        [graphKey]: drag.moved ? clickedId : prev[graphKey] === clickedId ? null : clickedId,
      }));
    } else if (drag.mode === 'pan' && !drag.moved) {
      setSelectedByKey((prev) => ({ ...prev, [graphKey]: null }));
    }
  };

  const zoomAtCenter = (factor: number) => {
    updateView((prev) => {
      const nextZoom = Math.min(2.8, Math.max(0.55, Number((prev.zoom * factor).toFixed(2))));
      const ratio = nextZoom / prev.zoom;
      const cx = VIEW_WIDTH / 2;
      const cy = VIEW_HEIGHT / 2;
      return {
        ...prev,
        zoom: nextZoom,
        pan: {
          x: cx - (cx - prev.pan.x) * ratio,
          y: cy - (cy - prev.pan.y) * ratio,
        },
      };
    });
  };

  const resetView = () => {
    setViewByKey((prev) => ({ ...prev, [graphKey]: DEFAULT_VIEW }));
    setSelectedByKey((prev) => ({ ...prev, [graphKey]: null }));
    setHoveredNodeId(null);
  };

  const renderCanvas = (canvasHeightClass: string) => (
    <div className="rounded-lg bg-slate-950 border border-slate-800/90 overflow-hidden">
      {/* Non-Overlapping Canvas Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-1.5 px-2.5 py-1.5 border-b border-slate-800/80 bg-slate-900/70">
        <span className="text-[10px] font-mono text-slate-400">
          Drag nodes or pan · {Math.round(viewState.zoom * 100)}%
        </span>
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            onClick={() => zoomAtCenter(1.25)}
            title="Zoom in"
            className="p-1 rounded text-slate-300 hover:text-white hover:bg-slate-800"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => zoomAtCenter(0.8)}
            title="Zoom out"
            className="p-1 rounded text-slate-300 hover:text-white hover:bg-slate-800"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setShowAllEdgeLabels((v) => !v)}
            title="Toggle all edge labels"
            className={`p-1 rounded ${
              showAllEdgeLabels ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:text-white hover:bg-slate-800'
            }`}
          >
            <Tag className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={resetView}
            title="Reset node positions & zoom"
            className="p-1 rounded text-slate-300 hover:text-white hover:bg-slate-800"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setIsExpanded((v) => !v)}
            title={isExpanded ? 'Collapse graph' : 'Expand graph'}
            className="p-1 rounded text-cyan-300 hover:text-white hover:bg-slate-800"
          >
            {isExpanded ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${VIEW_WIDTH} ${VIEW_HEIGHT}`}
        className={`w-full ${canvasHeightClass} select-none touch-none cursor-grab active:cursor-grabbing`}
        onPointerDown={handleCanvasPointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
      >
        <g transform={`translate(${viewState.pan.x}, ${viewState.pan.y}) scale(${viewState.zoom})`}>
          {/* Edges */}
          {connectedEdges.map((edge, idx) => {
            const src = nodeById[edge.source];
            const dst = nodeById[edge.target];
            const isFlagged = src.is_flagged || dst.is_flagged;
            const isIncident = incidentEdgeIndexes.has(idx);
            const dimmed = Boolean(activeFocusId) && !isIncident;

            const stroke = isIncident
              ? isFlagged
                ? '#fb7185'
                : '#38bdf8'
              : isFlagged
                ? '#f43f5e'
                : '#334155';

            const midX = (src.x + dst.x) / 2;
            const midY = (src.y + dst.y) / 2;
            const showLabel = isIncident || showAllEdgeLabels;

            return (
              <g key={`${edge.source}-${edge.target}-${edge.relation}-${idx}`}>
                <line
                  x1={src.x}
                  y1={src.y}
                  x2={dst.x}
                  y2={dst.y}
                  stroke={stroke}
                  strokeWidth={isIncident ? 2.4 : isFlagged ? 1.8 : 1.15}
                  strokeDasharray={edge.relation === 'owns_account' ? '3 2' : undefined}
                  opacity={dimmed ? 0.16 : 0.92}
                />
                {showLabel && !dimmed && (
                  <g transform={`translate(${midX}, ${midY})`} className="pointer-events-none">
                    <rect
                      x={-Math.max(24, edge.relation.length * 2.9)}
                      y={-7}
                      width={Math.max(48, edge.relation.length * 5.8)}
                      height={12}
                      rx={3}
                      fill="#020617"
                      fillOpacity={0.9}
                      stroke={isIncident ? '#38bdf8' : '#334155'}
                      strokeWidth={0.6}
                    />
                    <text
                      y={1.5}
                      textAnchor="middle"
                      fill={isIncident ? '#bae6fd' : '#94a3b8'}
                      fontSize={7.2}
                      fontFamily="monospace"
                    >
                      {edge.relation}
                      {edge.weight > 1 ? ` ×${edge.weight}` : ''}
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {/* Nodes */}
          {positionedNodes.map((node) => {
            const palette = nodeColor(node);
            const isSelected = selectedNodeId === node.id;
            const isHovered = hoveredNodeId === node.id;
            const isConnected = connectedNodeIds.has(node.id);
            const dimmed = Boolean(activeFocusId) && !isConnected;
            const radius = node.is_target ? 15 : node.is_flagged ? 14 : 11;

            return (
              <g
                key={node.id}
                transform={`translate(${node.x}, ${node.y})`}
                onPointerDown={(e) => handleNodePointerDown(node, e)}
                onPointerEnter={() => setHoveredNodeId(node.id)}
                onPointerLeave={() => setHoveredNodeId((prev) => (prev === node.id ? null : prev))}
                opacity={dimmed ? 0.24 : 1}
                className="cursor-move"
              >
                {(isSelected || isHovered) && (
                  <circle
                    r={radius + 6}
                    fill="none"
                    stroke="#38bdf8"
                    strokeWidth={1.5}
                    opacity={0.85}
                  />
                )}
                {node.is_flagged && (
                  <circle
                    r={radius + 3.5}
                    fill="none"
                    stroke="#f43f5e"
                    strokeWidth={1.2}
                    strokeDasharray="2 2"
                  />
                )}
                <circle
                  r={radius}
                  fill={palette.fill}
                  stroke={isSelected ? '#ffffff' : palette.stroke}
                  strokeWidth={isSelected ? 2.3 : 1.6}
                />
                <text
                  y={radius + 11}
                  textAnchor="middle"
                  fill={palette.text}
                  fontSize={8.5}
                  fontFamily="monospace"
                >
                  {node.id}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );

  const renderInspector = () => (
    <div className="mt-2 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-indigo-500 inline-block" /> Target
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-rose-500 inline-block" /> Flagged
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" /> Shared Dev/IP
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-teal-400 inline-block" /> Counterparty
          </span>
        </div>
        {inspectedNode && (
          <span className="font-mono text-cyan-300">
            {inspectedNode.node_type}: {inspectedNode.label} (deg={inspectedNode.degree})
          </span>
        )}
      </div>

      {inspectedNode && (
        <div className="rounded-lg bg-slate-950/90 border border-slate-800 px-3 py-2 text-[11px] space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-200">
              Connections for <span className="font-mono text-cyan-300">{inspectedNode.id}</span> ({inspectedConnections.length} links)
            </span>
            {selectedNodeId && (
              <button
                type="button"
                onClick={() => setSelectedByKey((prev) => ({ ...prev, [graphKey]: null }))}
                className="text-[10px] font-mono text-slate-400 hover:text-white"
              >
                Clear pin
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {inspectedConnections.map(({ edge, neighbor, direction }, i) => (
              <button
                key={`${edge.relation}-${neighbor.id}-${i}`}
                type="button"
                onClick={() => setSelectedByKey((prev) => ({ ...prev, [graphKey]: neighbor.id }))}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700/80 font-mono text-[10px] text-slate-200"
              >
                <span className="text-slate-400">{direction === 'out' ? '→' : '←'}</span>
                <span className="text-cyan-300">{edge.relation}</span>
                <span className="text-slate-500">·</span>
                <span className={neighbor.is_flagged ? 'text-rose-300 font-semibold' : 'text-white'}>
                  {neighbor.id}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );

  return (
    <>
      {renderCanvas(heightClass)}
      {renderInspector()}

      {isExpanded && (
        <div className="fixed inset-0 z-50 bg-slate-950/85 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-5xl rounded-xl bg-slate-900 border border-indigo-700/60 p-4 shadow-2xl space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-sm font-semibold text-white">
                  Interactive Entity Graph Explorer · {graphKey}
                </h4>
                <p className="text-[11px] text-slate-400">
                  Drag any node to separate overlapping edges, hover/click a node to trace direct links, or drag background to pan.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setIsExpanded(false)}
                className="px-2.5 py-1 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
              >
                Close Expanded View
              </button>
            </div>
            {renderCanvas('h-[460px]')}
            {renderInspector()}
          </div>
        </div>
      )}
    </>
  );
}
