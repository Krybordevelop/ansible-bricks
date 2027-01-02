import { useEffect, useMemo } from 'react';
import {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type NodeProps,
  type NodeTypes,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { useTranslation } from 'react-i18next';
import { FolderTree, Server } from 'lucide-react';
import {
  buildInventoryGraphLayout,
  type GroupNodeData,
  type HostNodeData,
  type InventoryFlowNode,
} from '../../lib/inventory-layout';
import { cn } from '../../lib/utils';
import type { InventoryTopologyResponse } from '../../types/api';

export interface InventoryTargetSelection {
  type: 'group' | 'host';
  name: string;
}

interface InventoryGraphProps {
  topology: InventoryTopologyResponse;
  search: string;
  groupFilter: string;
  selectedTarget: InventoryTargetSelection | null;
  onSelectTarget: (target: InventoryTargetSelection) => void;
}

function GroupNode({ data }: NodeProps<InventoryFlowNode>) {
  const { t } = useTranslation('inventory');
  const nodeData = data as GroupNodeData;

  return (
    <div
      data-testid={`graph-node-group-${nodeData.name}`}
      data-highlighted={nodeData.highlighted ? 'true' : 'false'}
      className={cn(
        'w-[236px] rounded-xl border bg-slate-900/95 px-3.5 py-2.5 shadow-lg transition-all cursor-pointer',
        nodeData.selectedTarget
          ? 'border-sky-400 ring-2 ring-sky-400/50 bg-slate-900'
          : nodeData.highlighted
            ? 'border-amber-400 ring-2 ring-amber-400/40 bg-slate-900'
            : 'border-sky-500/40 hover:border-sky-400/80',
        nodeData.dimmed && 'opacity-35'
      )}
    >
      <Handle
        type="target"
        position={Position.Top}
        className="!h-2.5 !w-2.5 !border-slate-900 !bg-sky-400"
      />
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-sky-500/15 text-sky-300">
            <FolderTree className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <span className="truncate font-mono text-xs font-semibold text-white">
            {nodeData.name}
          </span>
        </div>
        <span className="shrink-0 rounded-full border border-sky-500/30 bg-sky-500/10 px-1.5 py-0.5 text-[10px] font-medium text-sky-300">
          {t('graph.groupNodeBadge')}
        </span>
      </div>
      <div className="mt-2 flex items-center gap-2 text-[11px] text-slate-400">
        <span>{t('graph.childrenCount', { count: nodeData.childrenCount })}</span>
        <span aria-hidden="true">·</span>
        <span>{t('graph.hostsCount', { count: nodeData.hostsCount })}</span>
        <span aria-hidden="true">·</span>
        <span>{t('graph.varsCount', { count: nodeData.varsCount })}</span>
      </div>
      <Handle
        type="source"
        position={Position.Bottom}
        className="!h-2.5 !w-2.5 !border-slate-900 !bg-sky-400"
      />
    </div>
  );
}

function HostNode({ data }: NodeProps<InventoryFlowNode>) {
  const { t } = useTranslation('inventory');
  const nodeData = data as HostNodeData;

  return (
    <div
      data-testid={`graph-node-host-${nodeData.name}`}
      data-highlighted={nodeData.highlighted ? 'true' : 'false'}
      className={cn(
        'w-[216px] rounded-xl border bg-slate-900/95 px-3.5 py-2.5 shadow-lg transition-all cursor-pointer',
        nodeData.selectedTarget
          ? 'border-emerald-400 ring-2 ring-emerald-400/50 bg-slate-900'
          : nodeData.highlighted
            ? 'border-amber-400 ring-2 ring-amber-400/40 bg-slate-900'
            : 'border-emerald-500/40 hover:border-emerald-400/80',
        nodeData.dimmed && 'opacity-35'
      )}
    >
      <Handle
        type="target"
        position={Position.Top}
        className="!h-2.5 !w-2.5 !border-slate-900 !bg-emerald-400"
      />
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-emerald-500/15 text-emerald-300">
            <Server className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <span className="truncate font-mono text-xs font-semibold text-white">
            {nodeData.name}
          </span>
        </div>
        <span className="shrink-0 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
          {t('graph.hostNodeBadge')}
        </span>
      </div>
      <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-slate-400">
        <span className="truncate font-mono">{nodeData.groups.join(', ')}</span>
        <span className="shrink-0">{t('graph.varsCount', { count: nodeData.varsCount })}</span>
      </div>
    </div>
  );
}

const NODE_TYPES: NodeTypes = {
  inventoryGroup: GroupNode,
  inventoryHost: HostNode,
};

function FitViewOnChange({ layoutKey }: { layoutKey: string }) {
  const { fitView } = useReactFlow();

  useEffect(() => {
    const id = requestAnimationFrame(() => {
      void fitView({ padding: 0.2, duration: 150 });
    });
    return () => cancelAnimationFrame(id);
  }, [fitView, layoutKey]);

  return null;
}

function InventoryGraphCanvas({
  nodes,
  edges,
  layoutKey,
  onSelectTarget,
}: {
  nodes: InventoryFlowNode[];
  edges: Edge[];
  layoutKey: string;
  onSelectTarget: (target: InventoryTargetSelection) => void;
}) {
  const { t } = useTranslation('inventory');

  return (
    <div
      className="h-[540px] w-full rounded-2xl border border-slate-800/90 bg-slate-950/90 overflow-hidden"
      aria-label={t('graph.ariaLabel')}
      role="region"
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        className="dark"
        fitView
        fitViewOptions={{ padding: 0.2 }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable
        proOptions={{ hideAttribution: true }}
        onNodeClick={(_event, node) => {
          const data = node.data;
          onSelectTarget({ type: data.kind, name: data.name });
        }}
      >
        <Background color="#334155" gap={20} />
        <Controls showInteractive={false} />
        <MiniMap
          pannable
          zoomable
          nodeColor={(node) =>
            node.type === 'inventoryGroup' ? '#38bdf8' : '#34d399'
          }
          maskColor="rgba(2, 6, 23, 0.72)"
        />
        <FitViewOnChange layoutKey={layoutKey} />
      </ReactFlow>
    </div>
  );
}

export function InventoryGraph({
  topology,
  search,
  groupFilter,
  selectedTarget,
  onSelectTarget,
}: InventoryGraphProps) {
  const { t } = useTranslation('inventory');

  const { nodes, edges } = useMemo(
    () =>
      buildInventoryGraphLayout(topology, {
        search,
        groupFilter,
        selectedTarget,
      }),
    [topology, search, groupFilter, selectedTarget]
  );

  const layoutKey = `${topology.inventory_path}:${topology.groups.length}:${topology.hosts.length}:${groupFilter}`;

  if (nodes.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/50 py-16 px-4 text-center">
        <p className="text-sm text-slate-400">{t('graph.empty')}</p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800/80 bg-slate-900/60 px-4 py-2 text-xs text-slate-300">
        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-2">
            <span className="h-0.5 w-5 bg-sky-400" aria-hidden="true" />
            <span>{t('graph.legendGroupChild')}</span>
          </span>
          <span className="inline-flex items-center gap-2">
            <span
              className="h-0.5 w-5 border-t-2 border-dashed border-emerald-400"
              aria-hidden="true"
            />
            <span>{t('graph.legendGroupHost')}</span>
          </span>
        </div>
        <span className="text-slate-400">{t('graph.legendHint')}</span>
      </div>

      <ReactFlowProvider>
        <InventoryGraphCanvas
          nodes={nodes}
          edges={edges}
          layoutKey={layoutKey}
          onSelectTarget={onSelectTarget}
        />
      </ReactFlowProvider>
    </div>
  );
}
