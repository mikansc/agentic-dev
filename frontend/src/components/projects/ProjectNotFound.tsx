import { List } from 'lucide-react';
import { Link } from 'react-router';
import { Button, Muted, Panel, Row } from '../../styles/ui';
import { useShell } from '../layout/ShellContext';

export function ProjectNotFound() {
  const { openAllProjects } = useShell();
  return (
    <Panel role="alert" style={{ display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'flex-start' }}>
      <h1 style={{ margin: 0, fontSize: 18 }}>Projeto não encontrado</h1>
      <Muted>Este projeto não existe mais ou o endereço está incorreto.</Muted>
      <Row>
        <Button type="button" onClick={openAllProjects}>
          <List size={14} /> Visualizar todos
        </Button>
        <Link to="/">Ir para o início</Link>
      </Row>
    </Panel>
  );
}
