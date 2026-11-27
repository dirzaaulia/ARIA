"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ariaApi } from "@/shared/api/client";
import type { FileTreeNode } from "@/shared/api/types";

export interface ExplorerNode {
  id: string;
  name: string;
  isDir: boolean;
  hasChildren: boolean;
  children?: ExplorerNode[];
  loaded?: boolean;
}

function toExplorerNodes(items: FileTreeNode[]): ExplorerNode[] {
  return items.map((n) => ({
    id: n.path,
    name: n.name,
    isDir: n.is_dir,
    hasChildren: Boolean(n.has_children),
    children: n.is_dir ? [] : undefined,
    loaded: false,
  }));
}

function buildSearchTree(items: FileTreeNode[]): ExplorerNode[] {
  const roots: ExplorerNode[] = [];
  const byId = new Map<string, ExplorerNode>();
  const sorted = [...items].sort((a, b) => a.path.split("/").length - b.path.split("/").length);

  for (const item of sorted) {
    const parts = item.path.split("/");
    let parentId = "";
    for (let i = 0; i < parts.length; i++) {
      const seg = parts[i];
      if (!seg) continue;
      const curId = parentId ? `${parentId}/${seg}` : seg;
      const isTarget = i === parts.length - 1;
      const isDir = isTarget ? item.is_dir : true;
      if (!byId.has(curId)) {
        const node: ExplorerNode = {
          id: curId,
          name: seg,
          isDir,
          hasChildren: isDir,
          children: isDir ? [] : undefined,
          loaded: true,
        };
        byId.set(curId, node);
        if (!parentId) {
          roots.push(node);
        } else {
          byId.get(parentId)?.children?.push(node);
        }
      }
      parentId = curId;
    }
  }
  return roots;
}

function patchNodeChildren(
  nodes: ExplorerNode[],
  targetId: string,
  children: ExplorerNode[]
): ExplorerNode[] {
  return nodes.map((node) => {
    if (node.id === targetId) {
      return { ...node, children, loaded: true, hasChildren: children.length > 0 };
    }
    if (node.children?.length) {
      return { ...node, children: patchNodeChildren(node.children, targetId, children) };
    }
    return node;
  });
}

function findLoadedFlag(nodes: ExplorerNode[], targetId: string): boolean {
  for (const n of nodes) {
    if (n.id === targetId) return Boolean(n.loaded);
    if (n.children?.length && findLoadedFlag(n.children, targetId)) return true;
  }
  return false;
}

export function useLazyFileTree(workspaceId: string, conversationId: string | null, query: string) {
  const [nodes, setNodes] = useState<ExplorerNode[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadingDirs, setLoadingDirs] = useState<Record<string, boolean>>({});
  const inFlight = useRef(new Set<string>());

  const refreshRoot = useCallback(async () => {
    if (!workspaceId) {
      setNodes([]);
      return;
    }
    setLoading(true);
    try {
      const trimmed = query.trim();
      const raw = await ariaApi.getWorkspaceTree(workspaceId, {
        q: trimmed || undefined,
        conversationId,
      });
      setNodes(trimmed ? buildSearchTree(raw) : toExplorerNodes(raw));
    } catch {
      setNodes([]);
    } finally {
      setLoading(false);
    }
  }, [workspaceId, conversationId, query]);

  useEffect(() => {
    void refreshRoot();
  }, [refreshRoot]);

  const loadChildren = useCallback(
    async (dirPath: string, force = false) => {
      if (!workspaceId || query.trim()) return;
      if (!force && findLoadedFlag(nodes, dirPath)) return;
      if (inFlight.current.has(dirPath)) return;
      inFlight.current.add(dirPath);
      setLoadingDirs((prev) => ({ ...prev, [dirPath]: true }));
      try {
        const raw = await ariaApi.getWorkspaceTree(workspaceId, {
          subpath: dirPath,
          conversationId,
        });
        setNodes((prev) => patchNodeChildren(prev, dirPath, toExplorerNodes(raw)));
      } finally {
        inFlight.current.delete(dirPath);
        setLoadingDirs((prev) => ({ ...prev, [dirPath]: false }));
      }
    },
    [workspaceId, conversationId, query, nodes]
  );

  const createEntry = useCallback(
    async (relPath: string, isDir: boolean) => {
      if (!workspaceId) return;
      await ariaApi.createFsEntry(workspaceId, relPath, isDir, conversationId);
      const parentDir = relPath.includes("/") ? relPath.slice(0, relPath.lastIndexOf("/")) : "";
      if (parentDir) {
        await loadChildren(parentDir, true);
      } else {
        await refreshRoot();
      }
    },
    [workspaceId, conversationId, loadChildren, refreshRoot]
  );

  const renameEntry = useCallback(
    async (oldPath: string, newName: string) => {
      if (!workspaceId || !newName.trim()) return;
      const parentDir = oldPath.includes("/") ? oldPath.slice(0, oldPath.lastIndexOf("/")) : "";
      const newPath = parentDir ? `${parentDir}/${newName.trim()}` : newName.trim();
      if (newPath === oldPath) return;
      await ariaApi.renameFsEntry(workspaceId, oldPath, newPath, conversationId);
      if (parentDir) {
        await loadChildren(parentDir, true);
      } else {
        await refreshRoot();
      }
    },
    [workspaceId, conversationId, loadChildren, refreshRoot]
  );

  return { nodes, loading, loadingDirs, refreshRoot, loadChildren, createEntry, renameEntry };
}
