import type { ComponentType } from 'react';
import { IssuesSourceScreen } from './IssuesSourceScreen';

export interface IdeaSourceScreenProps {
  projectId: string;
  /** Hands the idea's text to the composer and closes the modal. */
  onImport: (text: string) => void;
}

/** Somewhere ideas can be imported from: adding one is registering it here with its screen. */
export interface IdeaSource {
  id: string;
  label: string;
  description: string;
  Screen: ComponentType<IdeaSourceScreenProps>;
}

export const IDEA_SOURCES: IdeaSource[] = [
  {
    id: 'github-issues',
    label: 'Issues do repositório',
    description: 'Navegue pelas issues abertas no GitHub.',
    Screen: IssuesSourceScreen,
  },
];
