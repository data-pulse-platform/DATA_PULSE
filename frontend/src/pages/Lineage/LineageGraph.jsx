import { useMemo, useRef, useState } from "react";
import { Maximize2 } from "lucide-react";

const NODE_WIDTH = 220;
const NODE_HEIGHT = 72;
const COLUMN_X = [64, 394, 724];
const ROW_HEIGHT = 112;
const COMPONENT_GAP = 72;

function assetName(asset, id) {
  return asset?.qualified_name || "Asset details unavailable";
}

function compareNodes(left, right) {
  return assetName(left.asset, left.id).localeCompare(assetName(right.asset, right.id));
}

function buildGraph(relationships) {
  const nodes = new Map();
  const edgesById = new Map();

  function addNode(id, asset) {
    const node = nodes.get(id) ?? {
      id,
      asset,
      incoming: 0,
      outgoing: 0,
    };
    if (!node.asset && asset) node.asset = asset;
    nodes.set(id, node);
  }

  relationships.forEach((relationship) => {
    addNode(relationship.upstream_asset_id, relationship.upstream_asset);
    addNode(relationship.downstream_asset_id, relationship.downstream_asset);
    if (!edgesById.has(relationship.lineage_relationship_id)) {
      edgesById.set(relationship.lineage_relationship_id, relationship);
      nodes.get(relationship.upstream_asset_id).outgoing += 1;
      nodes.get(relationship.downstream_asset_id).incoming += 1;
    }
  });

  const adjacency = new Map([...nodes.keys()].map((id) => [id, new Set()]));
  edgesById.forEach((edge) => {
    adjacency.get(edge.upstream_asset_id).add(edge.downstream_asset_id);
    adjacency.get(edge.downstream_asset_id).add(edge.upstream_asset_id);
  });

  const components = [];
  const visited = new Set();
  [...nodes.keys()].sort().forEach((startId) => {
    if (visited.has(startId)) return;
    const component = [];
    const queue = [startId];
    visited.add(startId);
    while (queue.length) {
      const currentId = queue.shift();
      component.push(nodes.get(currentId));
      for (const neighborId of adjacency.get(currentId)) {
        if (!visited.has(neighborId)) {
          visited.add(neighborId);
          queue.push(neighborId);
        }
      }
    }
    component.sort(compareNodes);
    components.push(component);
  });
  components.sort((left, right) => compareNodes(left[0], right[0]));

  const positions = new Map();
  let componentTop = 42;
  for (const component of components) {
    const columns = [[], [], []];
    component.forEach((node) => {
      const column = node.incoming === 0 ? 0 : node.outgoing === 0 ? 2 : 1;
      columns[column].push(node);
    });
    const rowCount = Math.max(...columns.map((column) => column.length), 1);
    columns.forEach((column, columnIndex) => {
      column.forEach((node, rowIndex) => {
        positions.set(node.id, {
          ...node,
          x: COLUMN_X[columnIndex],
          y:
            componentTop +
            rowIndex * ROW_HEIGHT +
            ((rowCount - column.length) * ROW_HEIGHT) / 2,
        });
      });
    });
    componentTop += rowCount * ROW_HEIGHT + COMPONENT_GAP;
  }

  const maxY = Math.max(
    520,
    ...[...positions.values()].map((position) => position.y + NODE_HEIGHT + 48),
  );
  const edges = [...edgesById.values()];
  const parallelTotals = new Map();
  edges.forEach((edge) => {
    const key = `${edge.upstream_asset_id}:${edge.downstream_asset_id}`;
    parallelTotals.set(key, (parallelTotals.get(key) ?? 0) + 1);
  });
  const parallelSeen = new Map();
  const positionedEdges = edges.map((edge) => {
    const key = `${edge.upstream_asset_id}:${edge.downstream_asset_id}`;
    const seen = parallelSeen.get(key) ?? 0;
    parallelSeen.set(key, seen + 1);
    return {
      ...edge,
      parallelOffset:
        (seen - (parallelTotals.get(key) - 1) / 2) * 24,
    };
  });

  return {
    nodes: [...positions.values()],
    edges: positionedEdges,
    positions,
    width: 1200,
    height: maxY,
  };
}

function edgeGeometry(edge, positions) {
  const source = positions.get(edge.upstream_asset_id);
  const target = positions.get(edge.downstream_asset_id);
  const sourceY = source.y + NODE_HEIGHT / 2;
  const targetY = target.y + NODE_HEIGHT / 2;
  if (source.x === target.x) {
    const startX = source.x + NODE_WIDTH;
    const loopX = startX + 54 + Math.abs(edge.parallelOffset);
    const curveOffset = edge.parallelOffset;
    return {
      path: `M ${startX} ${sourceY} C ${loopX} ${sourceY + curveOffset}, ${loopX} ${targetY + curveOffset}, ${startX} ${targetY}`,
      labelX: loopX + 8,
      labelY: (sourceY + targetY) / 2 + curveOffset,
      labelAnchor: "start",
    };
  }

  const sourceIsLeft = source.x < target.x;
  const startX = source.x + (sourceIsLeft ? NODE_WIDTH : 0);
  const endX = target.x + (sourceIsLeft ? 0 : NODE_WIDTH);
  const controlX = (startX + endX) / 2;
  return {
    path: `M ${startX} ${sourceY} C ${controlX} ${sourceY + edge.parallelOffset}, ${controlX} ${targetY + edge.parallelOffset}, ${endX} ${targetY}`,
    labelX: controlX,
    labelY: (sourceY + targetY) / 2 + edge.parallelOffset - 8,
    labelAnchor: "middle",
  };
}

function shorten(value, maxLength = 28) {
  if (value.length <= maxLength) return value;
  return `${value.slice(0, maxLength - 1)}…`;
}

function relationshipLabel(value) {
  return value.replaceAll("_", " ");
}

export default function LineageGraph({
  relationships,
  selectedAssetId,
  onSelectAsset,
  onResetView,
}) {
  const viewportRef = useRef(null);
  const [focusedAssetId, setFocusedAssetId] = useState(null);
  const graph = useMemo(() => buildGraph(relationships), [relationships]);

  const incidentIds = useMemo(() => {
    if (!selectedAssetId) return null;
    return new Set(
      graph.edges
        .filter(
          (edge) =>
            edge.upstream_asset_id === selectedAssetId ||
            edge.downstream_asset_id === selectedAssetId,
        )
        .map((edge) => edge.lineage_relationship_id),
    );
  }, [graph.edges, selectedAssetId]);

  return (
    <section className="rounded-xl border border-zinc-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-100 px-4 py-3 sm:px-5">
        <div>
          <h3 className="text-sm font-600 text-ink">Relationship graph</h3>
          <p className="mt-1 text-xs text-zinc-500">
            Scroll to pan. Select an asset node to inspect its details.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            if (viewportRef.current) {
              viewportRef.current.scrollTo({ left: 0, top: 0, behavior: "smooth" });
            }
            onResetView();
          }}
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-zinc-200 bg-white px-3 text-xs font-600 text-zinc-700 transition hover:bg-zinc-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#9A86C3]"
        >
          <Maximize2 size={14} />
          Reset view
        </button>
      </div>
      <div
        ref={viewportRef}
        className="max-h-[70vh] min-h-[420px] overflow-auto"
        aria-label="Scrollable data lineage graph"
      >
        <svg
          width={graph.width}
          height={graph.height}
          viewBox={`0 0 ${graph.width} ${graph.height}`}
          role="group"
          aria-label="Directed graph of persisted lineage relationships"
          className="block"
        >
          <defs>
            <marker
              id="lineage-arrow-active"
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0,0 L8,4 L0,8 z" fill="#78658F" />
            </marker>
            <marker
              id="lineage-arrow-inactive"
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0,0 L8,4 L0,8 z" fill="#A1A1AA" />
            </marker>
          </defs>
          <text
            x={COLUMN_X[0] + NODE_WIDTH / 2}
            y="24"
            textAnchor="middle"
            fontSize="11"
            fontWeight="600"
            fill="#71717A"
          >
            Upstream only
          </text>
          <text
            x={COLUMN_X[1] + NODE_WIDTH / 2}
            y="24"
            textAnchor="middle"
            fontSize="11"
            fontWeight="600"
            fill="#71717A"
          >
            Connected assets
          </text>
          <text
            x={COLUMN_X[2] + NODE_WIDTH / 2}
            y="24"
            textAnchor="middle"
            fontSize="11"
            fontWeight="600"
            fill="#71717A"
          >
            Downstream only
          </text>
          {graph.edges.map((edge) => {
            const geometry = edgeGeometry(edge, graph.positions);
            const active = edge.is_active;
            const highlighted =
              !incidentIds || incidentIds.has(edge.lineage_relationship_id);
            const label = relationshipLabel(edge.relationship_type);
            const labelWidth = Math.max(72, label.length * 6.5 + 16);
            const labelLeft =
              geometry.labelAnchor === "middle"
                ? geometry.labelX - labelWidth / 2
                : geometry.labelX;
            return (
              <g
                key={edge.lineage_relationship_id}
                opacity={highlighted ? 1 : 0.22}
              >
                <path
                  d={geometry.path}
                  fill="none"
                  stroke={active ? "#78658F" : "#A1A1AA"}
                  strokeWidth={active ? 2 : 1.5}
                  strokeDasharray={active ? undefined : "6 5"}
                  markerEnd={`url(#lineage-arrow-${active ? "active" : "inactive"})`}
                />
                <rect
                  x={labelLeft}
                  y={geometry.labelY - 12}
                  width={labelWidth}
                  height="22"
                  rx="6"
                  fill="#FFFFFF"
                  stroke="#E4E4E7"
                />
                <text
                  x={
                    geometry.labelAnchor === "middle"
                      ? geometry.labelX
                      : labelLeft + 8
                  }
                  y={geometry.labelY + 3}
                  textAnchor={
                    geometry.labelAnchor === "middle" ? "middle" : "start"
                  }
                  fontSize="11"
                  fill="#52525B"
                >
                  {label}
                </text>
              </g>
            );
          })}
          {graph.nodes.map((node) => {
            const selected = node.id === selectedAssetId;
            const name = assetName(node.asset, node.id);
            const type = node.asset?.asset_type ?? "Metadata unavailable";
            return (
              <g
                key={node.id}
                role="button"
                tabIndex={0}
                aria-pressed={selected}
                aria-label={`Select asset ${name}, ID ${node.id}`}
                onClick={() => onSelectAsset(node)}
                onFocus={() => setFocusedAssetId(node.id)}
                onBlur={() => setFocusedAssetId(null)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelectAsset(node);
                  }
                }}
                className="cursor-pointer"
              >
                <title>{node.asset?.qualified_name ?? `Asset ${node.id}`}</title>
                <rect
                  x={node.x}
                  y={node.y}
                  width={NODE_WIDTH}
                  height={NODE_HEIGHT}
                  rx="10"
                  fill={selected ? "#C7B6E5" : "#FFFFFF"}
                  stroke={selected || focusedAssetId === node.id ? "#78658F" : "#D4D4D8"}
                  strokeWidth={selected || focusedAssetId === node.id ? 2 : 1}
                />
                <text
                  x={node.x + 14}
                  y={node.y + 25}
                  fontSize="12"
                  fontWeight="600"
                  fill="#191820"
                >
                  {shorten(name)}
                </text>
                <text
                  x={node.x + 14}
                  y={node.y + 45}
                  fontSize="10"
                  fill="#71717A"
                >
                  {shorten(type, 24)} · {node.id.slice(0, 8)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-2 border-t border-zinc-100 px-4 py-3 text-xs text-zinc-500 sm:px-5">
        <span className="inline-flex items-center gap-2">
          <span className="h-0.5 w-5 bg-[#78658F]" />
          Active relationship
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="w-5 border-t border-dashed border-zinc-400" />
          Inactive relationship
        </span>
      </div>
    </section>
  );
}
