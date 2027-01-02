import { useContext } from 'react';
import { ProjectContext, type ProjectContextValue } from '../contexts/ProjectContext';

export function useProjects(): ProjectContextValue {
  const context = useContext(ProjectContext);
  if (!context) {
    throw new Error('useProjects must be used within a ProjectProvider');
  }
  return context;
}
