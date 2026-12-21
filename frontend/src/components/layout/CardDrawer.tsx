import { useQuery, useQueryClient } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { useEffect, useEffectEvent, useRef } from 'react';
import { useSearchParams } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { TaskCard } from '../../types/api';
import { LogViewer } from '../terminal/LogViewer';
import { useToast } from '../ui';

export interface SeedCard {
  card: TaskCard;
  /** Previous key kept during a cross-board move rewrite so the drawer does not remount or refetch (D10). */
  aliasKey?: string;
}

interface Props {
  projectId: string;
  seed: SeedCard | null;
  onClearSeed: () => void;
  onClose: () => void;
  onKeyChange: (nextKey: string, card: TaskCard) => void;
}

/**
 * Single source of the card drawer inside `ProjectLayout`: reads `?card=<key>`, reuses the clicked
 * card when keys match, otherwise resolves the card by key (including archived cards) and clears `card`
 * with a toast on 404 (D10, D11).
 */
export function CardDrawer({ projectId, seed, onClearSeed, onClose, onKeyChange }: Props) {
  const [params] = useSearchParams();
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const rawCard = params.get('card');
  const cardKey = rawCard ? rawCard.trim() || null : null;

  const seedMatches = !!cardKey && !!seed && (seed.card.key === cardKey || seed.aliasKey === cardKey);
  const initialCard = seedMatches ? seed.card : undefined;

  // Clear the seed only when `cardKey` transitions away from a previously active key, avoiding
  // premature clearing during React Router's `startTransition` right after `openCard`.
  const prevCardKeyRef = useRef<string | null>(cardKey);
  const clearSeedIfStale = useEffectEvent((nextKey: string | null) => {
    if (seed && seed.card.key !== nextKey && seed.aliasKey !== nextKey) {
      onClearSeed();
    }
  });
  useEffect(() => {
    const prev = prevCardKeyRef.current;
    if (prev === cardKey) return;
    prevCardKeyRef.current = cardKey;
    if (prev !== null) clearSeedIfStale(cardKey);
  }, [cardKey]);

  const query = useQuery({
    queryKey: queryKeys.cardByKey(projectId, cardKey ?? ''),
    queryFn: () => api.getCardByKey(projectId, cardKey!),
    enabled: Boolean(cardKey && !initialCard),
    retry: false,
  });

  const handleFetchError = useEffectEvent((missingKey: string) => {
    if (initialCard || !query.error) return;
    if (isAxiosError(query.error) && query.error.response?.status === 404) {
      queryClient.removeQueries({ queryKey: queryKeys.cardByKey(projectId, missingKey), exact: true });
      showToast({ message: 'Card não encontrado' });
      onClose();
      return;
    }
    showToast({ message: errorMessage(query.error) });
  });

  const hasError = Boolean(query.error);
  useEffect(() => {
    if (!cardKey || !hasError) return;
    handleFetchError(cardKey);
  }, [cardKey, hasError, query.errorUpdatedAt]);

  const resolvedCard = initialCard ?? query.data;
  if (!cardKey || !resolvedCard) return null;

  return <LogViewer key={resolvedCard.id} card={resolvedCard} onClose={onClose} onKeyChange={onKeyChange} />;
}
