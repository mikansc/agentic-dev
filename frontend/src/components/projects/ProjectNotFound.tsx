import { List } from 'lucide-react';
import { Button, EmptyState, Row, SmartLink } from '../ui';
import { useShell } from '../layout/ShellContext';

export function ProjectNotFound() {
  const { openAllProjects } = useShell();
  return (
    <EmptyState
      role="alert"
      title="Projeto não encontrado"
      description="Este projeto não existe mais ou o endereço está incorreto."
      action={
        <Row>
          <Button type="button" onClick={openAllProjects}>
            <List size={14} /> Visualizar todos
          </Button>
          <SmartLink to="/">Ir para o início</SmartLink>
        </Row>
      }
    />
  );
}
