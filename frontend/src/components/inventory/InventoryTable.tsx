import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Eye, FolderTree, Server, Trash2 } from 'lucide-react';
import { cn } from '../../lib/utils';
import type {
  InventoryGroupNode,
  InventoryHostNode,
  InventoryTopologyResponse,
} from '../../types/api';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import {
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeaderCell,
  TableRow,
} from '../ui/Table';
import type { InventoryTargetSelection } from './InventoryGraph';

interface InventoryTableProps {
  topology: InventoryTopologyResponse;
  search: string;
  groupFilter: string;
  canEdit: boolean;
  onInspect: (target: InventoryTargetSelection) => void;
  onDeleteGroup: (group: InventoryGroupNode) => void;
  onDeleteHost: (host: InventoryHostNode) => void;
}

type TableSubTab = 'hosts' | 'groups';

export function InventoryTable({
  topology,
  search,
  groupFilter,
  canEdit,
  onInspect,
  onDeleteGroup,
  onDeleteHost,
}: InventoryTableProps) {
  const { t } = useTranslation('inventory');
  const [subTab, setSubTab] = useState<TableSubTab>('hosts');

  const normalizedSearch = search.trim().toLowerCase();

  const descendantGroups = useMemo(() => {
    if (groupFilter === 'all') {
      return null;
    }
    const childrenMap = new Map<string, string[]>();
    for (const g of topology.groups) {
      childrenMap.set(g.name, g.children);
    }
    const visited = new Set<string>([groupFilter]);
    const queue = [groupFilter];
    while (queue.length > 0) {
      const current = queue.shift()!;
      for (const child of childrenMap.get(current) ?? []) {
        if (!visited.has(child)) {
          visited.add(child);
          queue.push(child);
        }
      }
    }
    return visited;
  }, [topology.groups, groupFilter]);

  const filteredHosts = useMemo(() => {
    return topology.hosts.filter((host) => {
      if (descendantGroups && !host.groups.some((g) => descendantGroups.has(g))) {
        return false;
      }
      if (!normalizedSearch) {
        return true;
      }
      return (
        host.name.toLowerCase().includes(normalizedSearch) ||
        host.groups.some((g) => g.toLowerCase().includes(normalizedSearch)) ||
        Object.keys(host.vars).some((k) => k.toLowerCase().includes(normalizedSearch))
      );
    });
  }, [topology.hosts, descendantGroups, normalizedSearch]);

  const filteredGroups = useMemo(() => {
    return topology.groups.filter((group) => {
      if (descendantGroups && !descendantGroups.has(group.name)) {
        return false;
      }
      if (!normalizedSearch) {
        return true;
      }
      return (
        group.name.toLowerCase().includes(normalizedSearch) ||
        group.parent_groups.some((p) => p.toLowerCase().includes(normalizedSearch)) ||
        group.hosts.some((h) => h.toLowerCase().includes(normalizedSearch)) ||
        Object.keys(group.vars).some((k) => k.toLowerCase().includes(normalizedSearch))
      );
    });
  }, [topology.groups, descendantGroups, normalizedSearch]);

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label={t('toolbar.tableView')} className="inline-flex rounded-xl border border-slate-800 bg-slate-900/80 p-1">
        <button
          type="button"
          role="tab"
          aria-selected={subTab === 'hosts'}
          onClick={() => setSubTab('hosts')}
          className={cn(
            'inline-flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
            subTab === 'hosts'
              ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-500/35'
              : 'text-slate-400 hover:text-slate-100 border border-transparent'
          )}
        >
          <Server className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{t('table.hostsTab', { count: filteredHosts.length })}</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={subTab === 'groups'}
          onClick={() => setSubTab('groups')}
          className={cn(
            'inline-flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
            subTab === 'groups'
              ? 'bg-sky-500/20 text-sky-200 border border-sky-500/35'
              : 'text-slate-400 hover:text-slate-100 border border-transparent'
          )}
        >
          <FolderTree className="h-3.5 w-3.5" aria-hidden="true" />
          <span>{t('table.groupsTab', { count: filteredGroups.length })}</span>
        </button>
      </div>

      {subTab === 'hosts' ? (
        filteredHosts.length === 0 ? (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 py-14 px-4 text-center text-sm text-slate-400">
            {t('table.emptyHosts')}
          </div>
        ) : (
          <TableContainer>
            <Table>
              <caption className="sr-only">{t('table.hostsCaption')}</caption>
              <TableHead>
                <tr>
                  <TableHeaderCell>{t('table.hostName')}</TableHeaderCell>
                  <TableHeaderCell>{t('table.groups')}</TableHeaderCell>
                  <TableHeaderCell>{t('table.variables')}</TableHeaderCell>
                  <TableHeaderCell className="text-right">{t('table.actions')}</TableHeaderCell>
                </tr>
              </TableHead>
              <TableBody>
                {filteredHosts.map((host) => {
                  const varCount = Object.keys(host.vars).length;
                  return (
                    <TableRow key={host.name}>
                      <TableCell>
                        <button
                          type="button"
                          onClick={() => onInspect({ type: 'host', name: host.name })}
                          className="font-mono font-medium text-emerald-300 hover:text-emerald-200 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded cursor-pointer"
                        >
                          {host.name}
                        </button>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-wrap gap-1.5">
                          {host.groups.map((groupName) => (
                            <Badge key={groupName} variant="outline" className="font-mono text-[11px]">
                              {groupName}
                            </Badge>
                          ))}
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge variant={varCount > 0 ? 'primary' : 'default'}>
                          {t('summary.varsCount', { count: varCount })}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="inline-flex items-center justify-end gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => onInspect({ type: 'host', name: host.name })}
                            leftIcon={<Eye className="h-3.5 w-3.5" aria-hidden="true" />}
                          >
                            {t('table.inspect')}
                          </Button>
                          {canEdit && (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => onDeleteHost(host)}
                              leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                              className="text-rose-300 hover:bg-rose-500/15 hover:text-rose-200"
                            >
                              {t('table.delete')}
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        )
      ) : filteredGroups.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 py-14 px-4 text-center text-sm text-slate-400">
          {t('table.emptyGroups')}
        </div>
      ) : (
        <TableContainer>
          <Table>
            <caption className="sr-only">{t('table.groupsCaption')}</caption>
            <TableHead>
              <tr>
                <TableHeaderCell>{t('table.groupName')}</TableHeaderCell>
                <TableHeaderCell>{t('table.parentGroups')}</TableHeaderCell>
                <TableHeaderCell>{t('table.children')}</TableHeaderCell>
                <TableHeaderCell>{t('table.hosts')}</TableHeaderCell>
                <TableHeaderCell>{t('table.variables')}</TableHeaderCell>
                <TableHeaderCell className="text-right">{t('table.actions')}</TableHeaderCell>
              </tr>
            </TableHead>
            <TableBody>
              {filteredGroups.map((group) => {
                const isAll = group.name === 'all';
                const varCount = Object.keys(group.vars).length;
                return (
                  <TableRow key={group.name}>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => onInspect({ type: 'group', name: group.name })}
                          className="font-mono font-medium text-sky-300 hover:text-sky-200 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded cursor-pointer"
                        >
                          {group.name}
                        </button>
                        {isAll && (
                          <Badge variant="default" className="text-[10px]">
                            {t('table.reservedGroupBadge')}
                          </Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell>
                      {group.parent_groups.length === 0 ? (
                        <span className="text-xs text-slate-500">{t('table.none')}</span>
                      ) : (
                        <div className="flex flex-wrap gap-1">
                          {group.parent_groups.map((parent) => (
                            <Badge key={parent} variant="outline" className="font-mono text-[11px]">
                              {parent}
                            </Badge>
                          ))}
                        </div>
                      )}
                    </TableCell>
                    <TableCell className="text-xs text-slate-300">{group.children.length}</TableCell>
                    <TableCell className="text-xs text-slate-300">{group.hosts.length}</TableCell>
                    <TableCell>
                      <Badge variant={varCount > 0 ? 'primary' : 'default'}>
                        {t('summary.varsCount', { count: varCount })}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="inline-flex items-center justify-end gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => onInspect({ type: 'group', name: group.name })}
                          leftIcon={<Eye className="h-3.5 w-3.5" aria-hidden="true" />}
                        >
                          {t('table.inspect')}
                        </Button>
                        {canEdit && (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={isAll}
                            title={isAll ? t('table.reservedGroupTooltip') : undefined}
                            onClick={() => onDeleteGroup(group)}
                            leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                            className="text-rose-300 hover:bg-rose-500/15 hover:text-rose-200 disabled:text-slate-500"
                          >
                            {t('table.delete')}
                          </Button>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </div>
  );
}
