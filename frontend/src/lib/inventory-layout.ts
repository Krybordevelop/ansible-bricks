import dagre from '@dagrejs/dagre';
import { MarkerType, type Edge, type Node } from '@xyflow/react';
import type { InventoryTopologyResponse } from '../types/api';

export interface GroupNodeData extends Record<string, unknown> {
  kind: 'group';
  name: string;
  childrenCount: number;
  hostsCount: number;
  varsCount: number;
  highlighted: boolean;
  dimmed: boolean;
  selectedTarget: boolean;
}

export interface HostNodeData extends Record<string, unknown> {
  kind: 'host';
  name: string;
  groups: string[];
  varsCount: number;
  highlighted: boolean;
  dimmed: boolean;
  selectedTarget: boolean;
}

export type InventoryFlowNodeData = GroupNodeData | HostNodeData;
export type InventoryFlowNode = Node<InventoryFlowNodeData>;

export interface InventoryLayoutOptions {
  search: string;
  groupFilter: string;
  selectedTarget: { type: 'group' | 'host'; name: string } | null;
}

const GROUP_NODE_WIDTH = 236;
const GROUP_NODE_HEIGHT = 86;
const HOST_NODE_WIDTH = 216;
const HOST_NODE_HEIGHT = 76;

function collectDescendantGroups(
  rootGroup: string,
  childrenMap: Map<string, string[]>
): Set<string> {
  const visited = new Set<string>([rootGroup]);
  const queue = [rootGroup];
  while (queue.length > 0) {
    const current = queue.shift()!;
    const children = childrenMap.get(current) ?? [];
    for (const child of children) {
      if (!visited.has(child)) {
        visited.add(child);
        queue.push(child);
      }
    }
  }
  return visited;
}

export function buildInventoryGraphLayout(
  topology: InventoryTopologyResponse,
  options: InventoryLayoutOptions
): { nodes: InventoryFlowNode[]; edges: Edge[] } {
  const normalizedSearch = options.search.trim().toLowerCase();
  const hasSearch = normalizedSearch.length > 0;
  const hasGroupFilter = options.groupFilter !== 'all' && options.groupFilter.length > 0;

  const childrenMap = new Map<string, string[]>();
  for (const group of topology.groups) {
    childrenMap.set(group.name, group.children);
  }

  const allowedGroups = hasGroupFilter
    ? collectDescendantGroups(options.groupFilter, childrenMap)
    : new Set(topology.groups.map((g) => g.name));

  const visibleGroups = topology.groups.filter((g) => allowedGroups.has(g.name));
  const visibleGroupNames = new Set(visibleGroups.map((g) => g.name));

  const visibleHosts = topology.hosts.filter((h) => {
    if (!hasGroupFilter) {
      return true;
    }
    return h.groups.some((gName) => visibleGroupNames.has(gName));
  });
  const visibleHostNames = new Set(visibleHosts.map((h) => h.name));

  const dagreGraph = new dagre.graphlib.Graph();
  dagreGraph.setDefaultEdgeLabel(() => ({}));
  dagreGraph.setGraph({
    rankdir: 'TB',
    nodesep: 48,
    ranksep: 80,
    marginx: 24,
    marginy: 24,
  });

  for (const group of visibleGroups) {
    dagreGraph.setNode(`group:${group.name}`, {
      width: GROUP_NODE_WIDTH,
      height: GROUP_NODE_HEIGHT,
    });
  }

  for (const host of visibleHosts) {
    dagreGraph.setNode(`host:${host.name}`, {
      width: HOST_NODE_WIDTH,
      height: HOST_NODE_HEIGHT,
    });
  }

  const visibleEdges = topology.edges.filter((edge) => {
    if (edge.kind === 'group_child') {
      return visibleGroupNames.has(edge.source) && visibleGroupNames.has(edge.target);
    }
    return visibleGroupNames.has(edge.source) && visibleHostNames.has(edge.target);
  });

  for (const edge of visibleEdges) {
    const sourceId = `group:${edge.source}`;
    const targetId = edge.kind === 'group_child' ? `group:${edge.target}` : `host:${edge.target}`;
    dagreGraph.setEdge(sourceId, targetId);
  }

  dagre.layout(dagreGraph);

  const nodes: InventoryFlowNode[] = [];

  for (const group of visibleGroups) {
    const nodeId = `group:${group.name}`;
    const pos = dagreGraph.node(nodeId);
    const varKeys = Object.keys(group.vars);
    const matchesSearch =
      hasSearch &&
      (group.name.toLowerCase().includes(normalizedSearch) ||
        varKeys.some((k) => k.toLowerCase().includes(normalizedSearch)));

    nodes.push({
      id: nodeId,
      type: 'inventoryGroup',
      position: {
        x: (pos?.x ?? 0) - GROUP_NODE_WIDTH / 2,
        y: (pos?.y ?? 0) - GROUP_NODE_HEIGHT / 2,
      },
      data: {
        kind: 'group',
        name: group.name,
        childrenCount: group.children.length,
        hostsCount: group.hosts.length,
        varsCount: varKeys.length,
        highlighted: matchesSearch,
        dimmed: hasSearch && !matchesSearch,
        selectedTarget:
          options.selectedTarget?.type === 'group' && options.selectedTarget.name === group.name,
      },
    });
  }

  for (const host of visibleHosts) {
    const nodeId = `host:${host.name}`;
    const pos = dagreGraph.node(nodeId);
    const varKeys = Object.keys(host.vars);
    const matchesSearch =
      hasSearch &&
      (host.name.toLowerCase().includes(normalizedSearch) ||
        host.groups.some((g) => g.toLowerCase().includes(normalizedSearch)) ||
        varKeys.some((k) => k.toLowerCase().includes(normalizedSearch)));

    nodes.push({
      id: nodeId,
      type: 'inventoryHost',
      position: {
        x: (pos?.x ?? 0) - HOST_NODE_WIDTH / 2,
        y: (pos?.y ?? 0) - HOST_NODE_HEIGHT / 2,
      },
      data: {
        kind: 'host',
        name: host.name,
        groups: host.groups,
        varsCount: varKeys.length,
        highlighted: matchesSearch,
        dimmed: hasSearch && !matchesSearch,
        selectedTarget:
          options.selectedTarget?.type === 'host' && options.selectedTarget.name === host.name,
      },
    });
  }

  const edges: Edge[] = visibleEdges.map((edge) => {
    const sourceId = `group:${edge.source}`;
    const targetId = edge.kind === 'group_child' ? `group:${edge.target}` : `host:${edge.target}`;
    const isGroupChild = edge.kind === 'group_child';
    return {
      id: `edge:${edge.kind}:${edge.source}->${edge.target}`,
      source: sourceId,
      target: targetId,
      type: 'smoothstep',
      animated: false,
      style: isGroupChild
        ? { stroke: '#38bdf8', strokeWidth: 2 }
        : { stroke: '#34d399', strokeWidth: 1.75, strokeDasharray: '6 4' },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color: isGroupChild ? '#38bdf8' : '#34d399',
        width: 16,
        height: 16,
      },
    };
  });

  return { nodes, edges };
}
