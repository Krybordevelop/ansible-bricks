import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../hooks/useAuth';
import { projectsApi } from '../lib/api-client';
import { getLocalizedErrorMessage } from '../lib/errors';
import type { ProjectResponse } from '../types/api';

export interface ProjectContextValue {
  projects: ProjectResponse[];
  activeProjectId: string | null;
  activeProject: ProjectResponse | null;
  loading: boolean;
  error: string | null;
  setActiveProjectId: (projectId: string | null) => void;
  refreshProjects: () => Promise<void>;
  upsertProjectInState: (project: ProjectResponse) => void;
  removeProjectFromState: (projectId: string) => void;
}

export const ProjectContext = createContext<ProjectContextValue | null>(null);

interface ProjectProviderProps {
  children: ReactNode;
}

export function ProjectProvider({ children }: ProjectProviderProps) {
  const { status } = useAuth();
  const { t } = useTranslation('errors');

  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [activeProjectId, setActiveProjectIdState] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await projectsApi.list({ limit: 200, offset: 0 }, signal);
        if (signal?.aborted) {
          return;
        }
        setProjects(res.items);
        setActiveProjectIdState((prev) => {
          if (prev && res.items.some((item) => item.id === prev)) {
            return prev;
          }
          return res.items[0]?.id ?? null;
        });
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        if (!signal?.aborted) {
          setError(getLocalizedErrorMessage(err, t));
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [t]
  );

  useEffect(() => {
    if (status !== 'authenticated') {
      setProjects([]);
      setActiveProjectIdState(null);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    void loadProjects(controller.signal);
    return () => controller.abort();
  }, [status, loadProjects]);

  const setActiveProjectId = useCallback((projectId: string | null) => {
    setActiveProjectIdState(projectId);
  }, []);

  const refreshProjects = useCallback(async () => {
    if (status !== 'authenticated') {
      return;
    }
    await loadProjects();
  }, [status, loadProjects]);

  const upsertProjectInState = useCallback((project: ProjectResponse) => {
    setProjects((prev) => {
      const exists = prev.some((item) => item.id === project.id);
      if (exists) {
        return prev.map((item) => (item.id === project.id ? project : item));
      }
      return [project, ...prev];
    });
    setActiveProjectIdState((prev) => prev ?? project.id);
  }, []);

  const removeProjectFromState = useCallback((projectId: string) => {
    setProjects((prev) => {
      const remaining = prev.filter((item) => item.id !== projectId);
      setActiveProjectIdState((current) => {
        if (current !== projectId) {
          return current;
        }
        return remaining[0]?.id ?? null;
      });
      return remaining;
    });
  }, []);

  const activeProject = useMemo(
    () => projects.find((item) => item.id === activeProjectId) ?? null,
    [projects, activeProjectId]
  );

  const value = useMemo<ProjectContextValue>(
    () => ({
      projects,
      activeProjectId,
      activeProject,
      loading,
      error,
      setActiveProjectId,
      refreshProjects,
      upsertProjectInState,
      removeProjectFromState,
    }),
    [
      projects,
      activeProjectId,
      activeProject,
      loading,
      error,
      setActiveProjectId,
      refreshProjects,
      upsertProjectInState,
      removeProjectFromState,
    ]
  );

  return <ProjectContext.Provider value={value}>{children}</ProjectContext.Provider>;
}
